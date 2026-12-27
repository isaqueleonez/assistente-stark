from __future__ import annotations

import argparse
import asyncio
import base64
import ctypes
import io
import json
import math
import os
import re
import shutil
import struct
import subprocess
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import wave
from pathlib import Path
from typing import Any
from xml.sax.saxutils import escape as xml_escape

from stark.nucleo.api_ia import (
    caminho_config_api,
    carregar_config_voz,
    carregar_provedores_ativos,
    normalizar_persona,
)

if os.name == "nt":
    import winsound
else:
    winsound = None  # type: ignore[assignment]

CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0

_PS_TTS_WORKER = r"""
$utf8 = [System.Text.UTF8Encoding]::new($false)
[Console]::InputEncoding = $utf8
[Console]::OutputEncoding = $utf8
Add-Type -AssemblyName System.Speech
$synth = New-Object System.Speech.Synthesis.SpeechSynthesizer
$synth.SetOutputToDefaultAudioDevice()
while (($line = [Console]::In.ReadLine()) -ne $null) {
    if ([string]::IsNullOrWhiteSpace($line)) { continue }
    try {
        $raw = [System.Text.Encoding]::UTF8.GetString([System.Convert]::FromBase64String($line))
        $msg = $raw | ConvertFrom-Json
        if ($msg.cmd -eq 'stop') {
            $synth.SpeakAsyncCancelAll()
        } elseif ($msg.cmd -eq 'quit') {
            $synth.SpeakAsyncCancelAll()
            break
        } elseif ($msg.cmd -eq 'speak') {
            $synth.SpeakAsyncCancelAll()
            if ($msg.voice) {
                try { $synth.SelectVoice([string]$msg.voice) } catch {}
            }
            $synth.Rate = [int]$msg.rate
            $synth.Volume = [int]$msg.volume
            if ($msg.ssml) {
                try {
                    [void]$synth.SpeakSsmlAsync([string]$msg.ssml)
                } catch {
                    [void]$synth.SpeakAsync([string]$msg.text)
                }
            } else {
                [void]$synth.SpeakAsync([string]$msg.text)
            }
        }
    } catch {}
}
$synth.Dispose()
"""

_PS_LISTAR_VOZES = r"""
$utf8 = [System.Text.UTF8Encoding]::new($false)
[Console]::OutputEncoding = $utf8
Add-Type -AssemblyName System.Speech
$s = New-Object System.Speech.Synthesis.SpeechSynthesizer
$lista = @($s.GetInstalledVoices() | Where-Object { $_.Enabled } | ForEach-Object {
    $v = $_.VoiceInfo
    [PSCustomObject]@{
        nome = [string]$v.Name
        cultura = [string]$v.Culture.Name
        genero = [string]$v.Gender
    }
})
$s.Dispose()
ConvertTo-Json -InputObject $lista -Compress -Depth 3
"""


def _pasta_cache_tts() -> Path:
    if os.name == "nt":
        base = Path(os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData" / "Local")) / "Stark"
    else:
        base = Path.home() / ".config" / "stark"
    p = base / "tts_cache"
    p.mkdir(parents=True, exist_ok=True)
    return p


def _powershell_exe() -> str | None:
    return shutil.which("powershell.exe") or shutil.which("powershell")


def _rms_pcm16(raw: bytes) -> float:
    total = len(raw) // 2
    if total <= 0:
        return 0.0
    amostras = struct.unpack(f"<{total}h", raw[: total * 2])
    return math.sqrt(sum(a * a for a in amostras) / total)


def limpar_texto_para_fala(texto: str, max_chars: int = 1200) -> str:
    limpo = re.sub(r"\[{1,2}\s*ACAO\s*:.*?(?:\]{1,2}|$)", " ", texto, flags=re.IGNORECASE | re.DOTALL)
    limpo = re.sub(r"```.*?```", " Bloco de código omitido. ", limpo, flags=re.DOTALL)
    limpo = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", limpo)
    limpo = re.sub(r"https?://\S+", " link ", limpo)
    limpo = re.sub(r"[`*_#>~|]+", " ", limpo)
    limpo = re.sub(r"\s+", " ", limpo).strip()
    if len(limpo) > max_chars:
        limpo = limpo[:max_chars].rsplit(" ", 1)[0] + "."
    return limpo


def _mci_cmd(comando: str) -> str:
    if os.name != "nt":
        return ""
    buf = ctypes.create_unicode_buffer(256)
    ctypes.windll.winmm.mciSendStringW(comando, buf, 255, 0)
    return buf.value.strip()


def _pcm_para_wav(raw: bytes, mime_type: str) -> tuple[bytes, float]:
    if raw[:4] == b"RIFF":
        dur = max(0.4, len(raw) / 48000.0)
        try:
            with wave.open(io.BytesIO(raw), "rb") as wf:
                fr = wf.getframerate() or 24000
                dur = wf.getnframes() / float(fr)
        except Exception:
            pass
        return raw, dur

    rate = 24000
    m = re.search(r"rate\s*=\s*(\d+)", mime_type, flags=re.IGNORECASE)
    if m:
        rate = max(8000, int(m.group(1)))
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(rate)
        wf.writeframes(raw)
    return buf.getvalue(), max(0.4, len(raw) / float(rate * 2))


def _sintetizar_wav_api(texto: str, persona: str, perfil: dict[str, Any]) -> tuple[bytes, float, str]:
    provs = carregar_provedores_ativos()
    pref = str(perfil.get("api_provedor") or "auto").strip().lower()
    erros: list[str] = []

    candidatos: list[dict[str, Any]] = []
    for p in provs:
        fmt = p["formato"]
        eh_gemini = fmt == "gemini"
        eh_openai = fmt == "openai_compat" and "api.openai.com" in str(p.get("base_url") or "").lower()
        if pref == "gemini" and eh_gemini:
            candidatos.append(p)
        elif pref == "openai" and eh_openai:
            candidatos.append(p)
        elif pref == "auto" and (eh_gemini or eh_openai):
            candidatos.append(p)

    for prov in candidatos:
        fmt = prov["formato"]
        chave = prov["api_key"]
        if fmt == "gemini":
            modelo = str(perfil.get("modelo_gemini_tts") or "gemini-2.5-flash-preview-tts").strip()
            if modelo.startswith("models/"):
                modelo = modelo[len("models/"):]
            modelo_enc = urllib.parse.quote(modelo, safe="-._")
            voz_nome = str(perfil.get("voz_gemini") or ("Charon" if persona == "stark" else "Kore")).strip()
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{modelo_enc}:generateContent"
            payload = {
                "contents": [{"parts": [{"text": texto}]}],
                "generationConfig": {
                    "responseModalities": ["AUDIO"],
                    "speechConfig": {
                        "voiceConfig": {"prebuiltVoiceConfig": {"voiceName": voz_nome}}
                    },
                },
            }
            req = urllib.request.Request(
                url,
                data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
                headers={
                    "User-Agent": "Stark-TTS/3.0",
                    "Content-Type": "application/json",
                    "x-goog-api-key": chave,
                },
                method="POST",
            )
            try:
                with urllib.request.urlopen(req, timeout=20.0) as resp:
                    dados = json.loads(resp.read().decode("utf-8", errors="replace"))
                cands = dados.get("candidates") or []
                parts = ((cands[0].get("content") or {}).get("parts") or []) if cands else []
                for pt in parts:
                    inline = (pt.get("inlineData") or pt.get("inline_data")) if isinstance(pt, dict) else None
                    if isinstance(inline, dict) and inline.get("data"):
                        raw = base64.b64decode(str(inline["data"]))
                        mime = str(inline.get("mimeType") or inline.get("mime_type") or "")
                        wav_bytes, dur = _pcm_para_wav(raw, mime)
                        return wav_bytes, dur, f"api_gemini:{voz_nome}"
                erros.append("gemini: resposta sem áudio")
            except urllib.error.HTTPError as exc:
                erros.append(f"gemini: HTTP {exc.code}")
            except Exception as exc:
                erros.append(f"gemini: {str(exc)[:90]}")
        else:
            base = str(prov["base_url"]).rstrip("/")
            url = f"{base}/audio/speech"
            modelo = str(perfil.get("modelo_openai_tts") or "gpt-4o-mini-tts").strip()
            voz_nome = str(perfil.get("voz_openai") or ("onyx" if persona == "stark" else "nova")).strip()
            payload = {
                "model": modelo,
                "voice": voz_nome,
                "input": texto,
                "response_format": "wav",
            }
            req = urllib.request.Request(
                url,
                data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
                headers={
                    "User-Agent": "Stark-TTS/3.0",
                    "Content-Type": "application/json",
                    "Authorization": f"Bearer {chave}",
                },
                method="POST",
            )
            try:
                with urllib.request.urlopen(req, timeout=20.0) as resp:
                    raw = resp.read()
                if len(raw) > 256 and raw[:4] == b"RIFF":
                    wav_bytes, dur = _pcm_para_wav(raw, "audio/wav")
                    return wav_bytes, dur, f"api_openai:{voz_nome}"
                erros.append("openai: áudio inválido (não WAV)")
            except urllib.error.HTTPError as exc:
                erros.append(f"openai: HTTP {exc.code}")
            except Exception as exc:
                erros.append(f"openai: {str(exc)[:90]}")

    raise RuntimeError("; ".join(erros) or "Nenhum provedor TTS de API ativo (Gemini ou OpenAI).")


def _sintetizar_mp3_neural(
    texto: str,
    voz: str,
    destino: Path,
    rate: str = "+0%",
    pitch: str = "+0Hz",
    volume: str = "+0%",
) -> None:
    import edge_tts

    comm = edge_tts.Communicate(text=texto, voice=voz, rate=rate, pitch=pitch, volume=volume)
    if hasattr(comm, "save_sync"):
        comm.save_sync(str(destino))
    else:
        asyncio.run(comm.save(str(destino)))


class VozStark:
    """Voz da API (Gemini/OpenAI) combinada com Stark/Sexta-Feira (edge-tts/SAPI5) + STT."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._proc: subprocess.Popen[str] | None = None
        self._cfg_voz = carregar_config_voz()
        self._ps = _powershell_exe() if os.name == "nt" else None
        self._falando_ate = 0.0
        self._device_index: int | None = None

        self._audio_lock = threading.Lock()
        self._gen_id = 0
        self._pedido_atual: dict[str, Any] | None = None
        self._evento_novo = threading.Event()
        self._evento_parar = threading.Event()
        self._encerrado = False
        self._ultimo_motor = "aguardando"
        self._ultimo_erro_tts = ""
        self._worker_audio = threading.Thread(target=self._loop_audio, daemon=True, name="StarkTTS")
        self._worker_audio.start()

    @property
    def ultimo_motor(self) -> str:
        return self._ultimo_motor

    @property
    def ultimo_erro_tts(self) -> str:
        return self._ultimo_erro_tts

    def recarregar_config(self) -> None:
        self._cfg_voz = carregar_config_voz()

    def perfis_atuais(self) -> dict[str, Any]:
        return carregar_config_voz()

    def _usar_sapi5(self) -> bool:
        return bool(self._cfg_voz.get("usar_sapi5_fallback", True)) and bool(self._ps)

    def api_tts_disponivel(self, persona: str | None = None) -> bool:
        pref = "auto"
        if persona:
            p = normalizar_persona(persona)
            pref = str(self._cfg_voz.get(p, {}).get("api_provedor") or "auto").lower()
        for prov in carregar_provedores_ativos():
            eh_g = prov["formato"] == "gemini"
            eh_o = prov["formato"] == "openai_compat" and "api.openai.com" in str(prov.get("base_url") or "").lower()
            if (pref == "gemini" and eh_g) or (pref == "openai" and eh_o) or (pref == "auto" and (eh_g or eh_o)):
                return True
        return False

    def neural_disponivel(self) -> bool:
        try:
            import edge_tts  # noqa: F401

            return os.name == "nt"
        except Exception:
            return False

    def tts_disponivel(self) -> bool:
        return self.api_tts_disponivel() or self.neural_disponivel() or self._usar_sapi5()

    def definir_microfone(self, device_index: int | None) -> None:
        self._device_index = device_index

    def microfone_atual(self) -> int | None:
        return self._device_index

    def esta_falando(self) -> bool:
        return time.monotonic() < self._falando_ate

    def listar_vozes(self, recarregar: bool = False) -> list[dict[str, str]]:
        cfg = self._cfg_voz
        lista: list[dict[str, str]] = [
            {"nome": f"API Gemini: {cfg['stark'].get('voz_gemini', 'Charon')} (Stark)", "cultura": "pt-BR", "genero": "Male"},
            {"nome": f"API Gemini: {cfg['sexta_feira'].get('voz_gemini', 'Kore')} (Sexta-Feira)", "cultura": "pt-BR", "genero": "Female"},
            {"nome": f"Neural Stark: {cfg['stark'].get('voz_neural', 'pt-BR-AntonioNeural')}", "cultura": "pt-BR", "genero": "Male"},
            {"nome": f"Neural Sexta-Feira: {cfg['sexta_feira'].get('voz_neural', 'pt-BR-ThalitaMultilingualNeural')}", "cultura": "pt-BR", "genero": "Female"},
        ]
        if self._usar_sapi5() and self._ps:
            try:
                proc = subprocess.run(
                    [self._ps, "-NoProfile", "-Command", _PS_LISTAR_VOZES],
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    timeout=8.0,
                    creationflags=CREATE_NO_WINDOW,
                )
                bruto = (proc.stdout or "").strip()
                dados = json.loads(bruto) if bruto else []
                if isinstance(dados, dict):
                    dados = [dados]
                lista.extend(v for v in dados if isinstance(v, dict))
            except Exception:
                pass
        return lista

    def _garantir_worker_sapi(self) -> subprocess.Popen[str] | None:
        if not self._usar_sapi5() or not self._ps:
            return None
        if self._proc is not None and self._proc.poll() is None:
            return self._proc
        self._proc = subprocess.Popen(
            [self._ps, "-NoProfile", "-Command", _PS_TTS_WORKER],
            stdin=subprocess.PIPE,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            text=True,
            encoding="ascii",
            errors="ignore",
            creationflags=CREATE_NO_WINDOW,
        )
        return self._proc

    def _enviar_cmd_sapi(self, payload: dict[str, Any]) -> bool:
        with self._lock:
            proc = self._garantir_worker_sapi()
            if proc is None or proc.stdin is None:
                return False
            linha = base64.b64encode(json.dumps(payload, ensure_ascii=False).encode("utf-8")).decode("ascii")
            try:
                proc.stdin.write(linha + "\n")
                proc.stdin.flush()
                return True
            except OSError:
                self._proc = None
                return False

    def _falar_sapi5(self, limpo: str, persona: str) -> bool:
        if not self._usar_sapi5():
            return False
        ok = self._enviar_cmd_sapi({"cmd": "speak", "text": limpo, "ssml": "", "voice": "", "rate": 0, "volume": 96})
        if ok:
            self._ultimo_motor = "fallback_sapi5"
            self._falando_ate = time.monotonic() + max(1.8, len(limpo) * 0.068)
        return ok

    def _tocar_wav_winsound(self, wav_path: Path, dur_s: float, gen_id: int) -> None:
        if winsound is None:
            return
        try:
            self._falando_ate = time.monotonic() + dur_s + 0.25
            winsound.PlaySound(str(wav_path), winsound.SND_FILENAME | winsound.SND_ASYNC)
            prazo = time.monotonic() + dur_s + 0.35
            while time.monotonic() < prazo:
                if self._encerrado or self._evento_parar.is_set() or self._gen_id != gen_id:
                    winsound.PlaySound(None, 0)
                    break
                time.sleep(0.05)
        finally:
            self._falando_ate = 0.0
            try:
                wav_path.unlink(missing_ok=True)
            except OSError:
                pass

    def _tocar_mp3_mci(self, mp3_path: Path, gen_id: int) -> None:
        alias = f"stark_tts_{gen_id}"
        try:
            _mci_cmd(f'open "{mp3_path}" type mpegvideo alias {alias}')
            _mci_cmd(f"set {alias} time format milliseconds")
            try:
                dur_ms = max(600, int(_mci_cmd(f"status {alias} length")))
            except ValueError:
                dur_ms = 3500
            self._falando_ate = time.monotonic() + (dur_ms / 1000.0) + 0.25
            _mci_cmd(f"play {alias}")
            prazo = time.monotonic() + (dur_ms / 1000.0) + 1.5
            while time.monotonic() < prazo:
                if self._encerrado or self._evento_parar.is_set() or self._gen_id != gen_id:
                    break
                if _mci_cmd(f"status {alias} mode").lower() == "stopped":
                    break
                time.sleep(0.06)
        finally:
            self._falando_ate = 0.0
            _mci_cmd(f"stop {alias}")
            _mci_cmd(f"close {alias}")
            try:
                mp3_path.unlink(missing_ok=True)
            except OSError:
                pass

    def _cancelado(self, gen_id: int) -> bool:
        return self._encerrado or self._evento_parar.is_set() or self._gen_id != gen_id

    def _loop_audio(self) -> None:
        cache_dir = _pasta_cache_tts()
        while not self._encerrado:
            self._evento_novo.wait()
            self._evento_novo.clear()
            if self._encerrado:
                break

            with self._audio_lock:
                pedido = self._pedido_atual
                self._pedido_atual = None
                self._evento_parar.clear()
            if not pedido:
                continue

            gen_id = int(pedido["gen_id"])
            limpo = str(pedido["texto"])
            persona = normalizar_persona(str(pedido["persona"]))
            perfil = dict(self._cfg_voz.get(persona) or {})
            modo = str(perfil.get("modo") or "hibrido").strip().lower()
            self._ultimo_erro_tts = ""

            # 1) API TTS (quando modo = hibrido ou api)
            if modo in ("hibrido", "api") and self.api_tts_disponivel(persona) and os.name == "nt":
                try:
                    wav_bytes, dur_s, motor = _sintetizar_wav_api(limpo, persona, perfil)
                    if self._cancelado(gen_id):
                        continue
                    wav_path = cache_dir / f"fala_{gen_id}.wav"
                    wav_path.write_bytes(wav_bytes)
                    self._ultimo_motor = motor
                    self._tocar_wav_winsound(wav_path, dur_s, gen_id)
                    continue
                except Exception as exc:
                    self._ultimo_erro_tts = str(exc)[:180]
                    if self._cancelado(gen_id):
                        continue
            elif modo == "api":
                self._ultimo_erro_tts = "Modo 'Somente API' ativo, mas não há chave Gemini/OpenAI configurada."
                self._ultimo_motor = "sem_api_tts"
                self._falando_ate = 0.0
                continue

            if modo == "api":
                self._falando_ate = 0.0
                continue

            # 2) Voz Stark / Sexta-Feira Neural (edge-tts) — principal no modo stark_neural ou fallback no hibrido
            if self.neural_disponivel():
                mp3_path = cache_dir / f"fala_{gen_id}.mp3"
                vozes = [
                    str(perfil.get("voz_neural") or "").strip(),
                    str(perfil.get("voz_neural_fallback") or "").strip(),
                ]
                vozes = [v for i, v in enumerate(vozes) if v and v not in vozes[:i]]
                sintetizou = False
                for voz_nome in vozes:
                    if self._cancelado(gen_id):
                        break
                    try:
                        _sintetizar_mp3_neural(
                            texto=limpo,
                            voz=voz_nome,
                            destino=mp3_path,
                            rate=str(perfil.get("rate_neural", "+0%")),
                            pitch=str(perfil.get("pitch_neural", "+0Hz")),
                            volume=str(perfil.get("volume_neural", "+0%")),
                        )
                        if mp3_path.exists() and mp3_path.stat().st_size > 256:
                            sintetizou = True
                            prefixo = "stark_neural" if modo == "stark_neural" else "hibrido_neural"
                            self._ultimo_motor = f"{prefixo}:{voz_nome}"
                            break
                    except Exception as exc:
                        self._ultimo_erro_tts = (self._ultimo_erro_tts + f" | edge: {str(exc)[:80]}").strip(" |")
                        try:
                            mp3_path.unlink(missing_ok=True)
                        except OSError:
                            pass
                if self._cancelado(gen_id):
                    try:
                        mp3_path.unlink(missing_ok=True)
                    except OSError:
                        pass
                    continue
                if sintetizou:
                    self._tocar_mp3_mci(mp3_path, gen_id)
                    continue

            # 3) Fallback opcional SAPI5 do Windows
            self._falar_sapi5(limpo, persona)

    def falar(self, texto: str, persona: str = "stark") -> bool:
        limpo = limpar_texto_para_fala(texto)
        if not limpo or not self.tts_disponivel():
            return False
        self.parar_fala()
        with self._audio_lock:
            self._gen_id += 1
            self._pedido_atual = {"gen_id": self._gen_id, "texto": limpo, "persona": normalizar_persona(persona)}
            self._evento_parar.clear()
            self._falando_ate = time.monotonic() + max(2.0, len(limpo) * 0.085)
            self._evento_novo.set()
        return True

    def parar_fala(self) -> None:
        self._falando_ate = 0.0
        with self._audio_lock:
            self._gen_id += 1
            self._pedido_atual = None
            self._evento_parar.set()
        if winsound is not None:
            try:
                winsound.PlaySound(None, 0)
            except Exception:
                pass
        with self._lock:
            proc = self._proc
        if proc is not None and proc.poll() is None:
            self._enviar_cmd_sapi({"cmd": "stop"})

    def encerrar(self) -> None:
        self._encerrado = True
        self.parar_fala()
        self._evento_novo.set()
        with self._lock:
            proc = self._proc
            self._proc = None
        if proc is not None and proc.poll() is None:
            try:
                if proc.stdin is not None:
                    linha = base64.b64encode(b'{"cmd":"quit"}').decode("ascii")
                    proc.stdin.write(linha + "\n")
                    proc.stdin.flush()
                    proc.stdin.close()
                proc.wait(timeout=0.8)
            except Exception:
                proc.terminate()

    def listar_microfones(self) -> list[dict[str, Any]]:
        try:
            import pyaudio

            pa = pyaudio.PyAudio()
            itens: list[dict[str, Any]] = []
            try:
                padrao_idx = -1
                try:
                    padrao_idx = int(pa.get_default_input_device_info().get("index", -1))
                except Exception:
                    pass
                for i in range(pa.get_device_count()):
                    info = pa.get_device_info_by_index(i)
                    if int(info.get("maxInputChannels", 0)) > 0:
                        nome = str(info.get("name", f"Microfone {i}"))
                        bt = any(t in nome.lower() for t in ("bluetooth", "hands-free", "headset", "buds", "airpods", "tws"))
                        itens.append(
                            {
                                "index": i,
                                "nome": nome,
                                "canais": int(info.get("maxInputChannels", 1)),
                                "taxa": int(info.get("defaultSampleRate", 16000)),
                                "padrao": (i == padrao_idx),
                                "bluetooth": bt,
                            }
                        )
            finally:
                pa.terminate()
            return itens
        except Exception:
            return []

    def diagnostico_stt(self) -> dict[str, Any]:
        tem_sr = tem_pa = False
        try:
            import speech_recognition  # noqa: F401
            tem_sr = True
        except Exception:
            pass
        try:
            import pyaudio  # noqa: F401
            tem_pa = True
        except Exception:
            pass
        mics = self.listar_microfones() if tem_pa else []
        return {"speech_recognition": tem_sr, "pyaudio": tem_pa, "microfones": mics, "pronto": tem_sr and tem_pa and bool(mics)}

    def _abrir_microfone(self, sr_mod: Any, idx: int | None) -> Any:
        try:
            return sr_mod.Microphone(device_index=idx)
        except Exception:
            import pyaudio

            pa = pyaudio.PyAudio()
            try:
                info = pa.get_device_info_by_index(idx) if idx is not None else pa.get_default_input_device_info()
                taxa = int(info.get("defaultSampleRate", 16000)) or 16000
            finally:
                pa.terminate()
            return sr_mod.Microphone(device_index=idx, sample_rate=taxa)

    def ouvir_uma_vez(self, timeout_s: float = 7.0, phrase_time_limit: float = 13.0, device_index: int | None = None) -> str:
        diag = self.diagnostico_stt()
        if not (diag["speech_recognition"] and diag["pyaudio"]):
            raise RuntimeError("Pacotes SpeechRecognition e PyAudio não encontrados na .venv.")
        if not diag["microfones"]:
            raise RuntimeError("Nenhum microfone encontrado no Windows.")

        import speech_recognition as sr

        idx = self._device_index if device_index is None else device_index
        rec = sr.Recognizer()
        rec.energy_threshold = 180.0
        rec.dynamic_energy_threshold = True
        rec.pause_threshold = 1.0
        rec.non_speaking_duration = 0.5
        with self._abrir_microfone(sr, idx) as src:
            rec.adjust_for_ambient_noise(src, duration=0.35)
            rec.energy_threshold = max(90.0, min(float(rec.energy_threshold), 420.0))
            try:
                audio = rec.listen(src, timeout=timeout_s, phrase_time_limit=phrase_time_limit)
            except sr.WaitTimeoutError as exc:
                raise RuntimeError("Silêncio: nenhuma fala detectada.") from exc

        raw_16k = audio.get_raw_data(convert_rate=16000, convert_width=2)
        dur = len(raw_16k) / (16000 * 2)
        rms = _rms_pcm16(raw_16k)
        if rms < 25.0:
            raise RuntimeError(f"Microfone sem volume (dur={dur:.1f}s, RMS={rms:.0f}). Confira Hands-Free se for Bluetooth.")
        if dur < 0.35:
            raise RuntimeError(f"Áudio curto demais (dur={dur:.2f}s).")
        try:
            return str(rec.recognize_google(audio, language="pt-BR")).strip()
        except sr.UnknownValueError as exc:
            raise RuntimeError(f"Áudio captado (dur={dur:.1f}s, RMS={rms:.0f}), mas a frase não ficou clara.") from exc
        except sr.RequestError as exc:
            raise RuntimeError(f"Erro na transcrição: {exc}") from exc


def main() -> int:
    ap = argparse.ArgumentParser(description="Diagnóstico de Voz API + Stark/Sexta-Feira")
    ap.add_argument("--listar", action="store_true")
    ap.add_argument("--falar", default="")
    ap.add_argument("--persona", default="stark", choices=["stark", "sexta_feira"])
    ap.add_argument("--ouvir", action="store_true")
    args = ap.parse_args()

    voz = VozStark()
    try:
        if args.listar:
            print("Config:", caminho_config_api())
            print("API TTS disponível (Stark / Sexta-Feira):", voz.api_tts_disponivel("stark"), "/", voz.api_tts_disponivel("sexta_feira"))
            print("Neural Stark/Sexta-Feira (edge-tts):", voz.neural_disponivel())
            print("Perfis de voz:", json.dumps(voz.perfis_atuais(), ensure_ascii=False, indent=2))
            print("STT:", json.dumps(voz.diagnostico_stt(), ensure_ascii=False, indent=2))
            return 0
        if args.ouvir:
            print("Reconhecido:", voz.ouvir_uma_vez())
            return 0
        if args.falar:
            ok = voz.falar(args.falar, persona=args.persona)
            print(f"Fala disparada ({args.persona}): {ok}")
            time.sleep(0.5)
            while voz.esta_falando():
                time.sleep(0.1)
            print("Motor usado:", voz.ultimo_motor)
            if voz.ultimo_erro_tts:
                print("Aviso:", voz.ultimo_erro_tts)
            return 0
        ap.print_help()
        return 0
    finally:
        voz.encerrar()


if __name__ == "__main__":
    raise SystemExit(main())
