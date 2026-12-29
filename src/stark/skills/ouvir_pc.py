"""Skill modular: captura de áudio do PC via WASAPI Loopback + transcrição local."""

from __future__ import annotations

import os
import wave
from pathlib import Path

import numpy as np

from stark.skills.contexto_ativo import janela_ativa

_MODELOS_CACHE: dict[str, object] = {}


def _escolher_loopback(pa, pyaudio) -> dict:
    wasapi = pa.get_host_api_info_by_type(pyaudio.paWASAPI)
    padrao = pa.get_device_info_by_index(wasapi["defaultOutputDevice"])
    if padrao.get("isLoopbackDevice"):
        return padrao

    candidatos = list(pa.get_loopback_device_info_generator())
    exatos = [d for d in candidatos if padrao["name"] in d["name"]]
    if not exatos:
        exatos = candidatos
    if not exatos:
        raise RuntimeError("Nenhum dispositivo WASAPI loopback encontrado.")

    return max(
        exatos,
        key=lambda d: (
            "hands-free" not in d["name"].lower(),
            int(d.get("maxInputChannels", 0)),
            float(d.get("defaultSampleRate", 0)),
        ),
    )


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
    if modelo not in _MODELOS_CACHE:
        from faster_whisper import WhisperModel

        _MODELOS_CACHE[modelo] = WhisperModel(modelo, device="cpu", compute_type="int8")
    return _MODELOS_CACHE[modelo]


def gravar_loopback(segundos: int = 8) -> Path:
    """Grava o áudio de saída padrão do Windows (WASAPI loopback) em um WAV."""
    import pyaudiowpatch as pyaudio

    pa = pyaudio.PyAudio()
    try:
        loopback = _escolher_loopback(pa, pyaudio)
        canais = int(loopback["maxInputChannels"])
        taxa = int(loopback["defaultSampleRate"])
        chunk = 1024

        stream = pa.open(
            format=pyaudio.paInt16,
            channels=canais,
            rate=taxa,
            input=True,
            input_device_index=loopback["index"],
            frames_per_buffer=chunk,
        )
        frames = [
            stream.read(chunk, exception_on_overflow=False)
            for _ in range(int(taxa / chunk * segundos))
        ]
        stream.stop_stream()
        stream.close()

        pasta = Path(os.getenv("STARK_DATA_DIR", r"E:\StarkData"))
        pasta.mkdir(parents=True, exist_ok=True)
        wav_path = pasta / "ultimo_audio_pc.wav"
        with wave.open(str(wav_path), "wb") as wf:
            wf.setnchannels(canais)
            wf.setsampwidth(pa.get_sample_size(pyaudio.paInt16))
            wf.setframerate(taxa)
            wf.writeframes(b"".join(frames))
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
        "janela": janela,
        "transcricao": texto or "(nenhuma fala clara detectada)",
        "prompt_contexto": (
            f"[Janela ativa: {janela}]\n"
            f"[Áudio ouvido do PC]: {texto}\n"
            "Explique, opine ou ensine de forma direta sobre o que está acontecendo."
        ),
    }