"""Captura continua de audio do PC (WASAPI loopback) e mixagem 16 kHz mono."""

from __future__ import annotations

import json
import logging
import os
import threading
import time
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

TARGET_RATE = 16_000
MAX_BUFFER_BYTES = 12_800  # ~400 ms em 16 kHz mono PCM16
TRIM_BUFFER_BYTES = 4_096  # ~128 ms mantidos em caso de overflow
DEFAULT_VOLUME_PC = 0.5
STATE_CACHE_S = 0.25
DEVICE_CHECK_S = 2.0
RETRY_OPEN_S = 3.0


def caminho_estado() -> Path:
    """Ficheiro JSON partilhado entre o modo voz e a ilha grafica."""
    from stark.os_integration.base import pasta_dados_padrao

    return pasta_dados_padrao() / "ouvir_pc_ao_vivo.json"


def normalizar_volume(volume: Any) -> float:
    """Aceita 0.1..1.0 ou percentagem 10..100 e devolve 0.1..1.0."""
    try:
        val = float(volume)
    except (TypeError, ValueError):
        return DEFAULT_VOLUME_PC
    if val > 1.0:
        val /= 100.0
    return round(max(0.1, min(1.0, val)), 2)


def _ler_estado_disco() -> dict[str, Any]:
    arq = caminho_estado()
    if not arq.is_file():
        return {"ativo": False, "volume_pc": DEFAULT_VOLUME_PC}
    try:
        dados = json.loads(arq.read_text(encoding="utf-8"))
        if not isinstance(dados, dict):
            return {"ativo": False, "volume_pc": DEFAULT_VOLUME_PC}
        return {
            "ativo": bool(dados.get("ativo", False)),
            "volume_pc": normalizar_volume(dados.get("volume_pc", DEFAULT_VOLUME_PC)),
        }
    except Exception:  # noqa: BLE001
        return {"ativo": False, "volume_pc": DEFAULT_VOLUME_PC}


def definir_estado(ativo: bool, volume_pc: float | None = None) -> dict[str, Any]:
    """Atualiza de forma atomica o estado de ouvir PC ao vivo no disco."""
    atual = _ler_estado_disco()
    novo = {
        "ativo": bool(ativo),
        "volume_pc": normalizar_volume(atual["volume_pc"] if volume_pc is None else volume_pc),
        "atualizado_em": time.time(),
    }
    arq = caminho_estado()
    arq.parent.mkdir(parents=True, exist_ok=True)
    tmp = arq.with_suffix(".tmp")
    tmp.write_text(json.dumps(novo, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, arq)
    return {"ativo": novo["ativo"], "volume_pc": novo["volume_pc"]}


def mixar_pcm16(
    mic_data: bytes,
    pc_data: bytes,
    *,
    pc_gain: float = DEFAULT_VOLUME_PC,
    mic_gain: float = 1.0,
) -> bytes:
    """Mistura dois blocos PCM16 mono 16 kHz com limitacao contra saturacao."""
    if not pc_data or pc_gain <= 0.0:
        return mic_data
    import numpy as np

    n_mic = len(mic_data) - (len(mic_data) % 2)
    n_pc = len(pc_data) - (len(pc_data) % 2)
    if n_mic <= 0:
        return mic_data
    mic = np.frombuffer(mic_data[:n_mic], dtype=np.int16).astype(np.float32)
    if mic_gain != 1.0:
        mic = mic * mic_gain
    if n_pc > 0:
        pc = np.frombuffer(pc_data[: min(n_mic, n_pc)], dtype=np.int16).astype(np.float32)
        mic[: len(pc)] += pc * float(pc_gain)
    return np.clip(mic, -32768.0, 32767.0).astype(np.int16).tobytes()


class PcLoopbackManager:
    """Gere o loopback WASAPI em modo callback com buffer PCM16 16 kHz mono."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._buf_lock = threading.Lock()
        self._buf = bytearray()
        self._pa: Any = None
        self._pyaudio: Any = None
        self._stream: Any = None
        self._device_name = ""
        self._default_out_name = ""
        self._src_channels = 1
        self._src_rate = TARGET_RATE
        self._resample_pos = 1.0
        self._prev_sample = 0.0
        self._estado_cache: dict[str, Any] = {"ativo": False, "volume_pc": DEFAULT_VOLUME_PC}
        self._estado_cache_em = 0.0
        self._ultima_checagem_dev = 0.0
        self._proxima_tentativa = 0.0

    @property
    def aberto(self) -> bool:
        return self._stream is not None

    @property
    def dispositivo(self) -> str:
        return self._device_name

    def ler_estado(self) -> dict[str, Any]:
        agora = time.monotonic()
        if agora - self._estado_cache_em >= STATE_CACHE_S:
            self._estado_cache = _ler_estado_disco()
            self._estado_cache_em = agora
        return self._estado_cache

    def pode_tentar_abrir(self) -> bool:
        return time.monotonic() >= self._proxima_tentativa

    def precisa_verificar_dispositivo(self) -> bool:
        return (time.monotonic() - self._ultima_checagem_dev) >= DEVICE_CHECK_S

    def _escolher_loopback(self, pa: Any, pyaudio: Any) -> tuple[dict[str, Any], str]:
        wasapi = pa.get_host_api_info_by_type(pyaudio.paWASAPI)
        padrao = pa.get_device_info_by_index(wasapi["defaultOutputDevice"])
        nome_padrao = str(padrao.get("name", "")).strip()
        if padrao.get("isLoopbackDevice"):
            return padrao, nome_padrao

        todos = list(pa.get_loopback_device_info_generator())
        if not todos:
            raise RuntimeError("Nenhum dispositivo WASAPI loopback encontrado.")

        alvo = nome_padrao.lower()

        def _chave(d: dict[str, Any]) -> tuple[bool, bool, bool, int, float]:
            nome = str(d.get("name", "")).strip().lower()
            match_exato = bool(alvo) and alvo in nome
            eh_stereo = "hands-free" not in nome
            return (
                not match_exato,
                not eh_stereo,
                int(d.get("maxInputChannels", 0)) < 1,
                -int(d.get("maxInputChannels", 0)),
                -float(d.get("defaultSampleRate", 0)),
            )

        escolhido = sorted(todos, key=_chave)[0]
        return escolhido, nome_padrao

    def _ao_receber_audio(self, in_data: bytes, _frame_count: int, _time_info: Any, _status: int):
        if in_data:
            try:
                pcm16k = self._converter_para_16k_mono(in_data)
                if pcm16k:
                    with self._buf_lock:
                        self._buf.extend(pcm16k)
                        if len(self._buf) > MAX_BUFFER_BYTES:
                            corte = len(self._buf) - TRIM_BUFFER_BYTES
                            if corte % 2 != 0:
                                corte += 1
                            del self._buf[:corte]
            except Exception:  # noqa: BLE001 - callback de audio nunca pode lancar excecao
                pass
        return (None, self._pyaudio.paContinue)

    def _converter_para_16k_mono(self, raw: bytes) -> bytes:
        import numpy as np

        n_bytes = len(raw) - (len(raw) % 2)
        if n_bytes < 2:
            return b""
        src = np.frombuffer(raw[:n_bytes], dtype=np.int16)
        ch = max(1, int(self._src_channels))
        if ch > 1:
            n_frames = len(src) // ch
            if n_frames <= 0:
                return b""
            mono = src[: n_frames * ch].reshape(n_frames, ch).astype(np.float32).mean(axis=1)
        else:
            if int(self._src_rate) == TARGET_RATE:
                return raw[:n_bytes]
            mono = src.astype(np.float32)

        if int(self._src_rate) == TARGET_RATE:
            return np.clip(mono, -32768.0, 32767.0).astype(np.int16).tobytes()

        n = len(mono)
        if n == 0:
            return b""
        step = float(self._src_rate) / float(TARGET_RATE)
        if self._resample_pos >= n:
            self._resample_pos -= n
            self._prev_sample = float(mono[-1])
            return b""

        pos = np.arange(self._resample_pos, n, step, dtype=np.float64)
        ext = np.empty(n + 1, dtype=np.float32)
        ext[0] = self._prev_sample
        ext[1:] = mono
        out = np.interp(pos, np.arange(n + 1, dtype=np.float64), ext)
        self._resample_pos = float(pos[-1]) + step - n
        self._prev_sample = float(mono[-1])
        return np.clip(out, -32768.0, 32767.0).astype(np.int16).tobytes()

    def garantir_aberto(self) -> bool:
        """Abre o loopback WASAPI ou reabre se a saida padrao do Windows mudar."""
        agora = time.monotonic()
        with self._lock:
            self._ultima_checagem_dev = agora
            if self._stream is not None and self._pa is not None and self._pyaudio is not None:
                try:
                    ativo = bool(self._stream.is_active())
                    wasapi = self._pa.get_host_api_info_by_type(self._pyaudio.paWASAPI)
                    padrao = self._pa.get_device_info_by_index(wasapi["defaultOutputDevice"])
                    nome_atual = str(padrao.get("name", "")).strip()
                    if ativo and nome_atual == self._default_out_name:
                        return True
                    logger.info(
                        "saida WASAPI mudou (%r -> %r) ou stream parou; reabrindo loopback",
                        self._default_out_name,
                        nome_atual,
                    )
                except Exception:  # noqa: BLE001
                    pass
                self._fechar_sem_lock()

            if agora < self._proxima_tentativa:
                return False

            if os.name != "nt":
                self._proxima_tentativa = agora + 3600.0
                return False

            try:
                import pyaudiowpatch as pyaudio

                pa = pyaudio.PyAudio()
                try:
                    lb, nome_padrao = self._escolher_loopback(pa, pyaudio)
                    ch = max(1, int(lb["maxInputChannels"]))
                    rate = int(lb["defaultSampleRate"])
                    self._pyaudio = pyaudio
                    self._src_channels = ch
                    self._src_rate = rate
                    self._resample_pos = 1.0
                    self._prev_sample = 0.0
                    self._device_name = str(lb.get("name", ""))
                    self._default_out_name = nome_padrao

                    stream = pa.open(
                        format=pyaudio.paInt16,
                        channels=ch,
                        rate=rate,
                        input=True,
                        input_device_index=lb["index"],
                        frames_per_buffer=1024,
                        stream_callback=self._ao_receber_audio,
                    )
                    self._pa = pa
                    self._stream = stream
                    stream.start_stream()
                    logger.info(
                        "loopback PC ao vivo aberto: %s (%dch, %d Hz)",
                        self._device_name,
                        ch,
                        rate,
                    )
                    return True
                except Exception:
                    try:
                        pa.terminate()
                    except Exception:  # noqa: BLE001
                        pass
                    raise
            except Exception as exc:  # noqa: BLE001
                self._proxima_tentativa = time.monotonic() + RETRY_OPEN_S
                logger.warning("falha ao abrir loopback PC ao vivo: %s", exc)
                return False

    def ler_pcm16k(self, n_amostras: int) -> bytes:
        """Consome ate n_amostras em 16 kHz mono; devolve b'' se estiver em silencio."""
        alvo = max(0, int(n_amostras)) * 2
        if alvo <= 0:
            return b""
        with self._buf_lock:
            if not self._buf:
                return b""
            n = min(len(self._buf), alvo)
            if n % 2 != 0:
                n -= 1
            if n <= 0:
                return b""
            dados = bytes(self._buf[:n])
            del self._buf[:n]
        if len(dados) < alvo:
            dados += bytes(alvo - len(dados))
        return dados

    def descartar_buffer(self) -> None:
        with self._buf_lock:
            self._buf.clear()

    def _fechar_sem_lock(self) -> None:
        stream, self._stream = self._stream, None
        pa, self._pa = self._pa, None
        # Fecha o stream fora de _buf_lock para evitar deadlock com o callback do PortAudio.
        if stream is not None:
            try:
                if stream.is_active():
                    stream.stop_stream()
            except Exception:  # noqa: BLE001
                pass
            try:
                stream.close()
            except Exception:  # noqa: BLE001
                pass
        if pa is not None:
            try:
                pa.terminate()
            except Exception:  # noqa: BLE001
                pass
        self._device_name = ""
        self._default_out_name = ""
        with self._buf_lock:
            self._buf.clear()

    def fechar(self) -> None:
        with self._lock:
            self._fechar_sem_lock()
