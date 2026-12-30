"""Skill modular: captura de áudio do PC via WASAPI Loopback + transcrição local."""

from __future__ import annotations
import sys

import os
import threading
import time
import wave
from pathlib import Path

import numpy as np

from stark.skills.contexto_ativo import janela_ativa

_MODELOS_CACHE: dict[str, object] = {}
_MODELOS_LOCK = threading.Lock()
_ULTIMO_DISPOSITIVO = ""


def _pico_int16(data: bytes) -> int:
    n = len(data) - (len(data) % 2)
    if n < 2:
        return 0
    return int(np.max(np.abs(np.frombuffer(data[:n], dtype=np.int16).astype(np.int32))))


def _candidatos_loopback(pa, pyaudio) -> list[dict]:
    wasapi = pa.get_host_api_info_by_type(pyaudio.paWASAPI)
    padrao = pa.get_device_info_by_index(wasapi["defaultOutputDevice"])
    if padrao.get("isLoopbackDevice"):
        return [padrao]

    todos = list(pa.get_loopback_device_info_generator())
    if not todos:
        raise RuntimeError("Nenhum dispositivo WASAPI loopback encontrado.")

    nome_padrao = str(padrao.get("name", "")).strip().lower()

    def _chave(d: dict) -> tuple[bool, bool, bool, int, float]:
        nome = str(d.get("name", "")).strip().lower()
        match_exato = bool(nome_padrao) and nome_padrao in nome
        eh_stereo = "hands-free" not in nome
        return (
            not match_exato,
            not eh_stereo,
            int(d.get("maxInputChannels", 0)) < 1,
            -int(d.get("maxInputChannels", 0)),
            -float(d.get("defaultSampleRate", 0)),
        )

    return sorted(todos, key=_chave)


def _escolher_loopback(pa, pyaudio) -> dict:
    return _candidatos_loopback(pa, pyaudio)[0]


def _capturar_dispositivo(
    pa,
    pyaudio,
    dispositivo: dict,
    duracao: float,
    probe_s: float = 1.0,
    exigir_audio: bool = False,
) -> tuple[bytes, int, int, int]:
    canais = max(1, int(dispositivo["maxInputChannels"]))
    taxa = int(dispositivo["defaultSampleRate"])
    chunks: list[bytes] = []

    def _cb(in_data, frame_count, time_info, status):
        if in_data:
            chunks.append(in_data)
        return (None, pyaudio.paContinue)

    stream = pa.open(
        format=pyaudio.paInt16,
        channels=canais,
        rate=taxa,
        input=True,
        input_device_index=dispositivo["index"],
        frames_per_buffer=1024,
        stream_callback=_cb,
    )
    try:
        inicio = time.monotonic()
        fim_probe = inicio + min(probe_s, duracao)
        fim_total = inicio + duracao
        stream.start_stream()

        while time.monotonic() < fim_probe:
            time.sleep(0.05)

        parcial = b"".join(list(chunks))
        if not parcial:
            return b"", canais, taxa, 0

        pico_parcial = _pico_int16(parcial)
        if exigir_audio and pico_parcial <= 15:
            return parcial, canais, taxa, pico_parcial

        while time.monotonic() < fim_total:
            time.sleep(0.05)

        raw = b"".join(list(chunks))
        return raw, canais, taxa, _pico_int16(raw)
    finally:
        try:
            if stream.is_active():
                stream.stop_stream()
        except Exception:  # noqa: BLE001
            pass
        try:
            stream.close()
        except Exception:  # noqa: BLE001
            pass


def _wav_para_float32_16k(wav_path: Path) -> np.ndarray:
    """Lê o WAV com wave+numpy (sem PyAV) e entrega mono 16 kHz float32."""
    with wave.open(str(wav_path), "rb") as wf:
        canais = wf.getnchannels()
        taxa = wf.getframerate()
        largura = wf.getsampwidth()
        bruto = wf.readframes(wf.getnframes())

    if largura == 2:
        audio = np.frombuffer(bruto, dtype=np.int16).astype(np.float32) / 32768.0
    elif largura == 4:
        audio = np.frombuffer(bruto, dtype=np.int32).astype(np.float32) / 2147483648.0
    elif largura == 1:
        audio = (np.frombuffer(bruto, dtype=np.uint8).astype(np.float32) - 128.0) / 128.0
    else:
        raise ValueError(f"Profundidade de bits não suportada: {largura * 8}-bit")

    if canais > 1:
        audio = audio.reshape(-1, canais).mean(axis=1)

    if taxa != 16000 and len(audio) > 0:
        if taxa % 16000 == 0:
            fator = taxa // 16000
            n = len(audio) // fator
            audio = audio[: n * fator].reshape(n, fator).mean(axis=1)
        else:
            novo_tam = int(round(len(audio) * 16000 / taxa))
            idx_origem = np.linspace(0.0, 1.0, len(audio), endpoint=False)
            idx_destino = np.linspace(0.0, 1.0, novo_tam, endpoint=False)
            audio = np.interp(idx_destino, idx_origem, audio).astype(np.float32)

    pico = float(np.max(np.abs(audio))) if len(audio) else 0.0
    if 0.005 < pico < 0.85:
        audio = audio * (0.9 / pico)

    return np.ascontiguousarray(audio, dtype=np.float32)


def _obter_modelo(modelo: str):
    with _MODELOS_LOCK:
        if modelo not in _MODELOS_CACHE:
            from faster_whisper import WhisperModel

            _MODELOS_CACHE[modelo] = WhisperModel(modelo, device="cpu", compute_type="int8")
        return _MODELOS_CACHE[modelo]


def _gravar_loopback_linux(duracao: float) -> Path:
    import select
    import shutil
    import subprocess
    import tempfile
    import wave

    if not shutil.which("parec") or not shutil.which("pactl"):
        raise RuntimeError(
            "Para ouvir o audio do PC no Linux, instale pipewire-pulse/pulseaudio-utils (pactl e parec)."
        )

    fonte = ""
    r_sink = subprocess.run(
        ["pactl", "get-default-sink"], capture_output=True, text=True, check=False, timeout=3
    )
    sink = r_sink.stdout.strip()
    if r_sink.returncode == 0 and sink:
        fonte = f"{sink}.monitor"
    else:
        r_list = subprocess.run(
            ["pactl", "list", "short", "sources"],
            capture_output=True, text=True, check=False, timeout=3,
        )
        for linha in r_list.stdout.splitlines():
            partes = linha.split()
            if len(partes) >= 2 and ".monitor" in partes[1]:
                fonte = partes[1]
                break
    if not fonte:
        raise RuntimeError("Nenhuma fonte monitor de audio encontrada no PipeWire/PulseAudio.")

    proc = subprocess.Popen(
        ["parec", f"--device={fonte}", "--format=s16le", "--rate=16000", "--channels=1"],
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
    )
    try:
        alvo_bytes = int(duracao * 32000)
        partes_audio: list[bytes] = []
        lido = 0
        limite = time.monotonic() + duracao + 2.0
        assert proc.stdout is not None
        while lido < alvo_bytes and time.monotonic() < limite:
            restante = max(0.05, limite - time.monotonic())
            pronto, _, _ = select.select([proc.stdout], [], [], restante)
            if not pronto:
                break
            bloco = proc.stdout.read1(min(8192, alvo_bytes - lido))
            if not bloco:
                break
            partes_audio.append(bloco)
            lido += len(bloco)
        raw = b"".join(partes_audio)
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=2.0)
        except subprocess.TimeoutExpired:
            proc.kill()

    if not raw:
        raise RuntimeError(f"O monitor de audio '{fonte}' nao entregou dados.")

    fd, nome_tmp = tempfile.mkstemp(prefix="stark_loopback_", suffix=".wav")
    os.close(fd)
    with wave.open(nome_tmp, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(16000)
        wf.writeframes(raw)
    return Path(nome_tmp)


def gravar_loopback(segundos: int = 8) -> Path:
    """Grava o áudio de saída do sistema (WASAPI no Windows; monitor PipeWire/PulseAudio no Linux)."""
    duracao_req = float(max(2, min(30, int(segundos))))
    if sys.platform.startswith("linux"):
        return _gravar_loopback_linux(duracao_req)
    if sys.platform == "darwin":
        raise RuntimeError(
            "Ouvir audio do sistema no macOS exige driver virtual de loopback (ex.: BlackHole)."
        )

    import pyaudiowpatch as pyaudio

    global _ULTIMO_DISPOSITIVO
    duracao = float(max(2, min(30, int(segundos))))

    pa = pyaudio.PyAudio()
    try:
        candidatos = _candidatos_loopback(pa, pyaudio)
        melhor: tuple[bytes, int, int, int, str] | None = None
        ultimo_erro: Exception | None = None

        for idx_cand, cand in enumerate(candidatos):
            nome = str(cand.get("name", ""))
            try:
                raw, canais, taxa, pico = _capturar_dispositivo(
                    pa,
                    pyaudio,
                    cand,
                    duracao=duracao,
                    probe_s=(2.5 if idx_cand == 0 else 1.0),
                    exigir_audio=(len(candidatos) > 1),
                )
            except Exception as exc:  # noqa: BLE001
                ultimo_erro = exc
                continue

            if not raw:
                continue

            if melhor is None or pico > melhor[3]:
                melhor = (raw, canais, taxa, pico, nome)

            if pico > 15:
                break

        if melhor is None:
            detalhe = f" ({ultimo_erro})" if ultimo_erro else ""
            raise RuntimeError(f"Nenhum loopback WASAPI entregou áudio{detalhe}.")

        raw_ok, canais_ok, taxa_ok, _pico_ok, nome_ok = melhor
        _ULTIMO_DISPOSITIVO = nome_ok

        _env_dir = os.getenv("STARK_DATA_DIR", "").strip()
        if _env_dir:
            pasta = Path(_env_dir)
        elif os.name == "nt" and Path(r"E:\StarkData").exists():
            pasta = Path(r"E:\StarkData")
        else:
            try:
                from stark.armazenamento import pasta_usuario as _pasta_usuario
                pasta = _pasta_usuario() / "StarkData"
            except Exception:  # noqa: BLE001
                pasta = Path.home() / "StarkData"
        pasta.mkdir(parents=True, exist_ok=True)
        wav_path = pasta / "ultimo_audio_pc.wav"
        with wave.open(str(wav_path), "wb") as wf:
            wf.setnchannels(canais_ok)
            wf.setsampwidth(pa.get_sample_size(pyaudio.paInt16))
            wf.setframerate(taxa_ok)
            wf.writeframes(raw_ok)
        return wav_path
    finally:
        pa.terminate()


def transcrever_wav(wav_path: Path, modelo: str = "small") -> str:
    """Transcreve localmente usando faster-whisper sem depender do PyAV."""
    audio_16k = _wav_para_float32_16k(wav_path)
    if len(audio_16k) == 0 or float(np.max(np.abs(audio_16k))) < 0.005:
        return ""

    model = _obter_modelo(modelo)
    segmentos, _ = model.transcribe(
        audio_16k,
        language="pt",
        beam_size=5,
        temperature=0.0,
        vad_filter=False,
        condition_on_previous_text=False,
    )
    return " ".join(s.text.strip() for s in segmentos if s.text.strip()).strip()


def ouvir_pc(segundos: int = 8) -> dict[str, str]:
    """Escuta o PC por alguns segundos e devolve janela ativa + transcrição."""
    wav = gravar_loopback(segundos=segundos)
    texto = transcrever_wav(wav)
    janela = janela_ativa()
    return {
        "dispositivo": _ULTIMO_DISPOSITIVO,
        "janela": janela,
        "transcricao": texto or "(nenhuma fala clara detectada)",
        "prompt_contexto": (
            f"[Janela ativa: {janela}]\n"
            f"[Áudio ouvido do PC]: {texto}\n"
            "Explique, opine ou ensine de forma direta sobre o que está acontecendo."
        ),
    }
