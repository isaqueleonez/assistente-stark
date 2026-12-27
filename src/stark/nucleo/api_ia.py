from __future__ import annotations

import base64
import json
import os
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import deque
from pathlib import Path
from typing import Any

PROVEDORES_PRESET: dict[str, dict[str, Any]] = {
    "gemini": {
        "rotulo": "Google Gemini",
        "formato": "gemini",
        "base_url": "",
        "modelos": ["gemini-2.5-flash", "gemini-2.5-pro", "gemini-2.0-flash"],
    },
    "openai": {
        "rotulo": "OpenAI",
        "formato": "openai_compat",
        "base_url": "https://api.openai.com/v1",
        "modelos": ["gpt-4o-mini", "gpt-4o", "gpt-4.1-mini"],
    },
    "anthropic": {
        "rotulo": "Anthropic (Claude)",
        "formato": "anthropic",
        "base_url": "https://api.anthropic.com/v1",
        "modelos": ["claude-sonnet-4-20250514", "claude-3-5-haiku-latest"],
    },
    "groq": {
        "rotulo": "Groq (OpenAI-compat)",
        "formato": "openai_compat",
        "base_url": "https://api.groq.com/openai/v1",
        "modelos": ["llama-3.3-70b-versatile"],
    },
    "openrouter": {
        "rotulo": "OpenRouter (OpenAI-compat)",
        "formato": "openai_compat",
        "base_url": "https://openrouter.ai/api/v1",
        "modelos": ["google/gemini-2.5-flash", "openai/gpt-4o-mini"],
    },
    "custom": {
        "rotulo": "Personalizado (OpenAI-compat)",
        "formato": "openai_compat",
        "base_url": "",
        "modelos": [],
    },
}

PERSONAS_PROMPT: dict[str, str] = {
    "stark": (
        "Você é Stark, um assistente de IA elegante, objetivo e levemente irônico no estilo Jarvis, "
        "rodando no Windows do usuário em português do Brasil. Responda de forma curta, direta e natural, "
        "sem citar Ollama, modelo local, mentores ou memória local."
    ),
    "sexta_feira": (
        "Você é Sexta-Feira (F.R.I.D.A.Y.), uma assistente de IA ágil, precisa e acolhedora, "
        "rodando no Windows do usuário em português do Brasil. Responda de forma curta, direta e natural, "
        "sem citar Ollama, modelo local, mentores ou memória local."
    ),
}

VOZ_PADRAO: dict[str, Any] = {
    "usar_sapi5_fallback": True,
    "stark": {
        "modo": "hibrido",
        "api_provedor": "auto",
        "modelo_gemini_tts": "gemini-2.5-flash-preview-tts",
        "voz_gemini": "Charon",
        "modelo_openai_tts": "gpt-4o-mini-tts",
        "voz_openai": "onyx",
        "voz_neural": "pt-BR-AntonioNeural",
        "voz_neural_fallback": "pt-PT-DuarteNeural",
        "rate_neural": "-4%",
        "pitch_neural": "-6Hz",
        "volume_neural": "+0%",
    },
    "sexta_feira": {
        "modo": "hibrido",
        "api_provedor": "auto",
        "modelo_gemini_tts": "gemini-2.5-flash-preview-tts",
        "voz_gemini": "Kore",
        "modelo_openai_tts": "gpt-4o-mini-tts",
        "voz_openai": "nova",
        "voz_neural": "pt-BR-ThalitaMultilingualNeural",
        "voz_neural_fallback": "pt-BR-FranciscaNeural",
        "rate_neural": "+2%",
        "pitch_neural": "+0Hz",
        "volume_neural": "+0%",
    },
}


def normalizar_persona(persona: str | None) -> str:
    p = str(persona or "stark").strip().lower().replace("-", "_").replace(" ", "_")
    if "sexta" in p or "friday" in p:
        return "sexta_feira"
    return "stark"


def caminho_config_api() -> Path:
    if os.name == "nt":
        base = Path(os.environ.get("APPDATA") or (Path.home() / "AppData" / "Roaming")) / "Stark"
    else:
        base = Path.home() / ".config" / "stark"
    base.mkdir(parents=True, exist_ok=True)
    return base / "api_config.json"


def _mascarar_erro(msg: str, chave: str) -> str:
    if chave and len(chave) >= 6:
        msg = msg.replace(chave, "<CHAVE>")
    return re.sub(r"\s+", " ", msg).strip()[:240]


def normalizar_item_provedor(item: dict[str, Any], idx: int = 1) -> dict[str, Any]:
    prov = str(item.get("provedor") or "gemini").strip().lower()
    if prov not in PROVEDORES_PRESET:
        if "gemini" in prov:
            prov = "gemini"
        elif "anthropic" in prov or "claude" in prov:
            prov = "anthropic"
        elif "openai" in prov:
            prov = "openai"
        elif "groq" in prov:
            prov = "groq"
        elif "openrouter" in prov:
            prov = "openrouter"
        else:
            prov = "custom"
    preset = PROVEDORES_PRESET[prov]
    formato = str(item.get("formato") or preset["formato"]).strip().lower()
    if formato not in ("gemini", "openai_compat", "anthropic"):
        formato = str(preset["formato"])
    base_url = str(item.get("base_url") or preset["base_url"]).strip()
    modelo = str(item.get("modelo") or (preset["modelos"][0] if preset["modelos"] else "")).strip()
    return {
        "id": str(item.get("id") or f"prov_{idx}"),
        "nome": str(item.get("nome") or preset["rotulo"]).strip() or preset["rotulo"],
        "provedor": prov,
        "formato": formato,
        "base_url": base_url,
        "modelo": modelo,
        "api_key": str(item.get("api_key") or "").strip(),
        "ativo": bool(item.get("ativo", True)),
        "prioridade": int(item.get("prioridade", idx)),
    }


def config_padrao() -> dict[str, Any]:
    return {
        "provedores": [],
        "voz": {
            "usar_sapi5_fallback": bool(VOZ_PADRAO["usar_sapi5_fallback"]),
            "stark": dict(VOZ_PADRAO["stark"]),
            "sexta_feira": dict(VOZ_PADRAO["sexta_feira"]),
        },
    }


def carregar_config() -> dict[str, Any]:
    cfg = config_padrao()
    arq = caminho_config_api()
    if not arq.exists():
        return cfg
    try:
        lido = json.loads(arq.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return cfg
    if not isinstance(lido, dict):
        return cfg

    provs = lido.get("provedores") or []
    if isinstance(provs, list):
        lista = [
            normalizar_item_provedor(p, idx=i + 1)
            for i, p in enumerate(provs)
            if isinstance(p, dict)
        ]
        lista.sort(key=lambda x: (int(x.get("prioridade", 100)), x.get("nome", "")))
        cfg["provedores"] = lista

    voz_lida = lido.get("voz")
    if isinstance(voz_lida, dict):
        if "usar_sapi5_fallback" in voz_lida:
            cfg["voz"]["usar_sapi5_fallback"] = bool(voz_lida["usar_sapi5_fallback"])
        for persona in ("stark", "sexta_feira"):
            if isinstance(voz_lida.get(persona), dict):
                cfg["voz"][persona].update(voz_lida[persona])
    return cfg


def salvar_config(cfg: dict[str, Any]) -> Path:
    arq = caminho_config_api()
    limpa = config_padrao()
    provs = cfg.get("provedores") or []
    if isinstance(provs, list):
        lista = [
            normalizar_item_provedor(p, idx=i + 1)
            for i, p in enumerate(provs)
            if isinstance(p, dict)
        ]
        lista.sort(key=lambda x: (int(x.get("prioridade", 100)), x.get("nome", "")))
        limpa["provedores"] = lista

    voz_in = cfg.get("voz")
    if isinstance(voz_in, dict):
        if "usar_sapi5_fallback" in voz_in:
            limpa["voz"]["usar_sapi5_fallback"] = bool(voz_in["usar_sapi5_fallback"])
        for persona in ("stark", "sexta_feira"):
            if isinstance(voz_in.get(persona), dict):
                limpa["voz"][persona].update(voz_in[persona])

    arq.write_text(json.dumps(limpa, ensure_ascii=False, indent=2), encoding="utf-8")
    return arq


def carregar_provedores_ativos() -> list[dict[str, Any]]:
    cfg = carregar_config()
    return [
        p for p in cfg["provedores"]
        if p.get("ativo", True) and str(p.get("api_key") or "").strip() and str(p.get("modelo") or "").strip()
    ]


def carregar_config_voz() -> dict[str, Any]:
    return carregar_config()["voz"]


def _post_json(url: str, headers: dict[str, str], payload: dict[str, Any], timeout_s: float) -> dict[str, Any]:
    hdr = {"User-Agent": "Stark-API/3.0", **headers}
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(url, data=body, headers=hdr, method="POST")
    with urllib.request.urlopen(req, timeout=timeout_s) as resp:
        return json.loads(resp.read().decode("utf-8", errors="replace"))


def _chamar_gemini(
    prov: dict[str, Any],
    system_txt: str,
    mensagens: list[dict[str, str]],
    imagem_png: bytes | None = None,
    timeout_s: float = 25.0,
) -> str:
    modelo = str(prov["modelo"]).strip()
    if modelo.startswith("models/"):
        modelo = modelo[len("models/"):]
    modelo_enc = urllib.parse.quote(modelo, safe="-._")
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{modelo_enc}:generateContent"

    contents: list[dict[str, Any]] = []
    for i, msg in enumerate(mensagens):
        role = "model" if msg["role"] == "assistant" else "user"
        parts: list[dict[str, Any]] = [{"text": msg["content"]}]
        if imagem_png and i == len(mensagens) - 1 and role == "user":
            parts.append(
                {
                    "inlineData": {
                        "mimeType": "image/png",
                        "data": base64.b64encode(imagem_png).decode("ascii"),
                    }
                }
            )
        contents.append({"role": role, "parts": parts})

    payload: dict[str, Any] = {
        "systemInstruction": {"parts": [{"text": system_txt}]},
        "contents": contents,
        "generationConfig": {"temperature": 0.55},
    }
    headers = {"Content-Type": "application/json", "x-goog-api-key": prov["api_key"]}
    resp = _post_json(url, headers, payload, timeout_s)
    cands = resp.get("candidates") or []
    if not cands:
        raise RuntimeError("Resposta vazia do Gemini.")
    parts = (cands[0].get("content") or {}).get("parts") or []
    textos = [str(pt.get("text") or "") for pt in parts if isinstance(pt, dict) and pt.get("text")]
    out = "\n".join(textos).strip()
    if not out:
        raise RuntimeError("Gemini retornou sem texto.")
    return out


def _chamar_openai_compat(
    prov: dict[str, Any],
    system_txt: str,
    mensagens: list[dict[str, str]],
    imagem_png: bytes | None = None,
    timeout_s: float = 25.0,
) -> str:
    base = (str(prov.get("base_url") or "").strip() or "https://api.openai.com/v1").rstrip("/")
    url = base if base.endswith("/chat/completions") else f"{base}/chat/completions"

    msgs_api: list[dict[str, Any]] = [{"role": "system", "content": system_txt}]
    for i, msg in enumerate(mensagens):
        if imagem_png and i == len(mensagens) - 1 and msg["role"] == "user":
            b64 = base64.b64encode(imagem_png).decode("ascii")
            msgs_api.append(
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": msg["content"]},
                        {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{b64}"}},
                    ],
                }
            )
        else:
            msgs_api.append({"role": msg["role"], "content": msg["content"]})

    payload: dict[str, Any] = {
        "model": prov["modelo"],
        "messages": msgs_api,
        "temperature": 0.55,
    }
    headers = {"Content-Type": "application/json", "Authorization": f"Bearer {prov['api_key']}"}
    resp = _post_json(url, headers, payload, timeout_s)
    choices = resp.get("choices") or []
    if not choices:
        raise RuntimeError("Resposta vazia da API OpenAI-compatível.")
    return str((choices[0].get("message") or {}).get("content") or "").strip()


def _chamar_anthropic(
    prov: dict[str, Any],
    system_txt: str,
    mensagens: list[dict[str, str]],
    imagem_png: bytes | None = None,
    timeout_s: float = 25.0,
) -> str:
    base = (str(prov.get("base_url") or "").strip() or "https://api.anthropic.com/v1").rstrip("/")
    url = base if base.endswith("/messages") else f"{base}/messages"

    msgs_api: list[dict[str, Any]] = []
    for i, msg in enumerate(mensagens):
        if imagem_png and i == len(mensagens) - 1 and msg["role"] == "user":
            b64 = base64.b64encode(imagem_png).decode("ascii")
            msgs_api.append(
                {
                    "role": "user",
                    "content": [
                        {
                            "type": "image",
                            "source": {"type": "base64", "media_type": "image/png", "data": b64},
                        },
                        {"type": "text", "text": msg["content"]},
                    ],
                }
            )
        else:
            msgs_api.append({"role": msg["role"], "content": msg["content"]})

    payload: dict[str, Any] = {
        "model": prov["modelo"],
        "system": system_txt,
        "messages": msgs_api,
        "max_tokens": 900,
    }
    headers = {
        "Content-Type": "application/json",
        "x-api-key": prov["api_key"],
        "anthropic-version": "2023-06-01",
    }
    resp = _post_json(url, headers, payload, timeout_s)
    blocos = resp.get("content") or []
    textos = [str(b.get("text") or "") for b in blocos if isinstance(b, dict) and b.get("type") == "text"]
    return "\n".join(textos).strip()


def testar_provedor(prov: dict[str, Any], timeout_s: float = 12.0) -> tuple[bool, str]:
    p = normalizar_item_provedor(prov)
    if not p["api_key"]:
        return False, "Informe a chave de API antes de testar."
    if not p["modelo"]:
        return False, "Informe o ID do modelo antes de testar."
    t0 = time.monotonic()
    try:
        sys_txt = "Responda apenas OK."
        msgs = [{"role": "user", "content": "Responda apenas OK."}]
        if p["formato"] == "gemini":
            txt = _chamar_gemini(p, sys_txt, msgs, timeout_s=timeout_s)
        elif p["formato"] == "anthropic":
            txt = _chamar_anthropic(p, sys_txt, msgs, timeout_s=timeout_s)
        else:
            txt = _chamar_openai_compat(p, sys_txt, msgs, timeout_s=timeout_s)
        ms = int((time.monotonic() - t0) * 1000)
        return True, f"OK ({ms} ms) — {p['nome']} ({p['modelo']}): {txt[:60]}"
    except urllib.error.HTTPError as exc:
        det = ""
        try:
            det = exc.read().decode("utf-8", errors="replace")
        except Exception:
            pass
        return False, f"HTTP {exc.code}: {_mascarar_erro(det or str(exc), p['api_key'])}"
    except Exception as exc:
        return False, f"Erro: {_mascarar_erro(str(exc), p['api_key'])}"


class ClienteIA:
    """Cliente ultra-leve 100% API na nuvem. Sem Ollama, sem SQLite, sem memória persistente."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._contexto_ram: dict[str, deque[dict[str, str]]] = {
            "stark": deque(maxlen=6),
            "sexta_feira": deque(maxlen=6),
        }
        self._ultimo_status = "Aguardando consulta"

    def servidor_online(self) -> bool:
        return bool(carregar_provedores_ativos())

    def provedor_principal(self) -> dict[str, Any] | None:
        provs = carregar_provedores_ativos()
        return provs[0] if provs else None

    def status_provedor(self) -> str:
        p = self.provedor_principal()
        if not p:
            return "Sem chave API ativa"
        return f"{p['provedor'].upper()} ({p['modelo']})"

    def limpar_contexto_ram(self, persona: str | None = None) -> None:
        with self._lock:
            if persona:
                self._contexto_ram[normalizar_persona(persona)].clear()
            else:
                for q in self._contexto_ram.values():
                    q.clear()

    def _enviar(
        self,
        system_txt: str,
        mensagens: list[dict[str, str]],
        imagem_png: bytes | None = None,
        timeout_s: float = 25.0,
    ) -> tuple[bool, str]:
        provs = carregar_provedores_ativos()
        if not provs:
            return False, "Nenhuma chave API ativa. Abra o Holograma API & Voz para configurar."
        erros: list[str] = []
        for prov in provs:
            try:
                fmt = prov["formato"]
                if fmt == "gemini":
                    txt = _chamar_gemini(prov, system_txt, mensagens, imagem_png, timeout_s)
                elif fmt == "anthropic":
                    txt = _chamar_anthropic(prov, system_txt, mensagens, imagem_png, timeout_s)
                else:
                    txt = _chamar_openai_compat(prov, system_txt, mensagens, imagem_png, timeout_s)
                if txt:
                    self._ultimo_status = f"OK via {prov['nome']} ({prov['modelo']})"
                    return True, txt
            except urllib.error.HTTPError as exc:
                det = ""
                try:
                    det = exc.read().decode("utf-8", errors="replace")
                except Exception:
                    pass
                erros.append(f"{prov['nome']}: HTTP {exc.code} {_mascarar_erro(det, prov['api_key'])}")
            except Exception as exc:
                erros.append(f"{prov['nome']}: {_mascarar_erro(str(exc), prov['api_key'])}")
        self._ultimo_status = "Erro na API"
        return False, "Falha ao consultar API: " + " | ".join(erros)

    def responder(
        self,
        mensagem: str,
        persona: str = "stark",
        contexto_extra: str = "",
        usar_contexto_ram: bool = True,
    ) -> str:
        p = normalizar_persona(persona)
        sys_txt = PERSONAS_PROMPT[p]
        if contexto_extra:
            sys_txt = f"{sys_txt}\n\n{contexto_extra.strip()}"

        with self._lock:
            hist = list(self._contexto_ram[p]) if usar_contexto_ram else []
        ok, txt = self._enviar(sys_txt, [*hist, {"role": "user", "content": mensagem}], None, 25.0)
        if ok and usar_contexto_ram:
            with self._lock:
                self._contexto_ram[p].append({"role": "user", "content": mensagem})
                self._contexto_ram[p].append({"role": "assistant", "content": txt})
        return txt

    def responder_com_imagem(
        self,
        mensagem: str,
        imagem_png: bytes,
        persona: str = "stark",
        contexto_extra: str = "",
    ) -> str:
        p = normalizar_persona(persona)
        sys_txt = (
            f"{PERSONAS_PROMPT[p]}\n"
            "Você está recebendo uma captura real da tela do Windows do usuário. "
            "Responda apenas com base no que aparece na imagem, de forma objetiva e curta."
        )
        if contexto_extra:
            sys_txt = f"{sys_txt}\n\n{contexto_extra.strip()}"
        _ok, txt = self._enviar(sys_txt, [{"role": "user", "content": mensagem}], imagem_png, 35.0)
        return txt
