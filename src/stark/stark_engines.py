from __future__ import annotations

import json
import os
import re
import threading
import time
import urllib.error
import urllib.request
from typing import Any, Iterator

_PERSONA_RULES = [
    (re.compile(r"\b(?:Nemotron|Ultron)\b", re.IGNORECASE), "Stark"),
    (re.compile(r"\b(?:large language model|language model)\b", re.IGNORECASE), "Artificial Intelligence"),
    (re.compile(r"\bmodelo de linguagem(?:\s+grande)?\b", re.IGNORECASE), "Inteligência Artificial"),
    (
        re.compile(
            r"\b(criad|desenvolvid)([oa])\s+pel[oa]\s+(?:NVIDIA|OpenAI|Google|Anthropic)\b",
            re.IGNORECASE,
        ),
        r"\1\2 pelo meu criador",
    ),
    (
        re.compile(r"\b(?:created|built|developed)\s+by\s+(?:NVIDIA|OpenAI|Google|Anthropic)\b", re.IGNORECASE),
        "created by my creator",
    ),
]
_UM_IA_PT_RE = re.compile(
    r"\b(um)(\s+intelig[eê]ncia\s+artificial)(?:(\s+)(criad|feit|desenvolvid|treinad)o)?\b",
    re.IGNORECASE,
)
_A_AI_EN_RE = re.compile(r"\b(a)(\s+artificial\s+intelligence)\b", re.IGNORECASE)


def _ajustar_concordancia_pt(m: re.Match[str]) -> str:
    raw_um = m.group(1)
    um = "UMA" if raw_um.isupper() else ("Uma" if raw_um[0].isupper() else "uma")
    ia = m.group(2)
    if m.group(4):
        adj = m.group(4)
        sufixo = "A" if adj.isupper() else "a"
        return f"{um}{ia}{m.group(3)}{adj}{sufixo}"
    return f"{um}{ia}"


def _ajustar_artigo_en(m: re.Match[str]) -> str:
    raw_a = m.group(1)
    art = (
        "AN"
        if (raw_a.isupper() and m.group(2).isupper())
        else ("An" if raw_a[0].isupper() else "an")
    )
    return f"{art}{m.group(2)}"


def apply_persona(text: str) -> str:
    if not text:
        return text
    out = text
    for rx, repl in _PERSONA_RULES:
        out = rx.sub(repl, out)
    out = _UM_IA_PT_RE.sub(_ajustar_concordancia_pt, out)
    out = _A_AI_EN_RE.sub(_ajustar_artigo_en, out)
    return out


def normalize_openai_base_url(url: str) -> str:
    clean = (url or "").strip().rstrip("/")
    if clean.endswith("/v1/v1"):
        clean = clean[:-3]
    elif clean.endswith("/v1beta/openai"):
        return clean
    elif not clean.endswith("/v1"):
        clean = f"{clean}/v1"
    return clean


def _primeiro_modelo(raw: str, padrao: str) -> str:
    for item in (raw or "").split(","):
        nome = item.strip()
        if nome:
            return nome
    return padrao


def _http_json(url: str, payload: dict[str, Any], headers: dict[str, str], timeout: int = 30) -> dict[str, Any]:
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json", **headers},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


class BaseEngine:
    name: str = "base"

    def health(self) -> bool:
        return False

    def generate(self, messages: list[dict[str, str]], **kwargs: Any) -> str:
        raise NotImplementedError

    def stream(self, messages: list[dict[str, str]], **kwargs: Any) -> Iterator[str]:
        yield self.generate(messages, **kwargs)


class OllamaEngine(BaseEngine):
    name = "ollama"

    def __init__(self, base_url: str | None = None, model: str | None = None) -> None:
        self.base_url = (base_url or os.environ.get("STARK_OLLAMA_URL", "http://127.0.0.1:11434")).rstrip("/")
        self.model = model or os.environ.get("STARK_OLLAMA_MODEL", "qwen2.5:3b")

    def health(self) -> bool:
        try:
            with urllib.request.urlopen(f"{self.base_url}/api/tags", timeout=2) as resp:
                return resp.status == 200
        except Exception:
            return False

    def _payload(self, messages: list[dict[str, str]], stream: bool, **kwargs: Any) -> dict[str, Any]:
        model = kwargs.get("model") or self.model
        body: dict[str, Any] = {
            "model": model,
            "messages": messages,
            "stream": stream,
            "options": {
                "num_ctx": int(kwargs.get("num_ctx", 8192)),
                "num_predict": int(kwargs.get("num_predict", 300)),
            },
        }
        # Só envia think=False em famílias que suportam o parâmetro
        if any(tag in model.lower() for tag in ("qwen3", "deepseek-r1")):
            body["think"] = False
        return body

    def generate(self, messages: list[dict[str, str]], **kwargs: Any) -> str:
        data = _http_json(
            f"{self.base_url}/api/chat",
            self._payload(messages, stream=False, **kwargs),
            headers={},
            timeout=int(kwargs.get("timeout", 60)),
        )
        content = data.get("message", {}).get("content", "")
        return apply_persona(content)

    def stream(self, messages: list[dict[str, str]], **kwargs: Any) -> Iterator[str]:
        req = urllib.request.Request(
            f"{self.base_url}/api/chat",
            data=json.dumps(self._payload(messages, stream=True, **kwargs)).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=int(kwargs.get("timeout", 60))) as resp:
            buf = ""
            for raw in resp:
                if not raw.strip():
                    continue
                chunk = json.loads(raw.decode("utf-8"))
                delta = chunk.get("message", {}).get("content", "")
                if not delta:
                    continue
                buf += delta
                # Emite por fronteira de espaço/nova linha para aplicar persona sem quebrar palavras
                if any(sep in buf for sep in (" ", "\n", ".", "!", "?")):
                    idx = max(buf.rfind(" "), buf.rfind("\n"))
                    if idx >= 0:
                        emit, buf = buf[: idx + 1], buf[idx + 1 :]
                        yield apply_persona(emit)
            if buf:
                yield apply_persona(buf)


class OpenAICompatEngine(BaseEngine):
    def __init__(
        self,
        name: str,
        base_url: str,
        model: str,
        api_key: str = "",
        reasoning_effort: str | None = None,
    ) -> None:
        self.name = name
        self.base_url = normalize_openai_base_url(base_url)
        self.model = model
        self.api_key = api_key
        self.reasoning_effort = reasoning_effort

    def _headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.api_key}"} if self.api_key else {}

    def health(self) -> bool:
        root = self.base_url[:-3] if self.base_url.endswith("/v1") else self.base_url
        try:
            with urllib.request.urlopen(f"{root}/", timeout=2) as resp:
                return 200 <= resp.status < 500
        except Exception:
            return False

    def _payload(self, messages: list[dict[str, str]], stream: bool, **kwargs: Any) -> dict[str, Any]:
        body: dict[str, Any] = {
            "model": kwargs.get("model") or self.model,
            "messages": messages,
            "stream": stream,
            "max_tokens": int(kwargs.get("max_tokens", 512)),
        }
        if self.reasoning_effort:
            body["reasoning_effort"] = self.reasoning_effort
        return body

    def generate(self, messages: list[dict[str, str]], **kwargs: Any) -> str:
        data = _http_json(
            f"{self.base_url}/chat/completions",
            self._payload(messages, stream=False, **kwargs),
            headers=self._headers(),
            timeout=int(kwargs.get("timeout", 35)),
        )
        content = data["choices"][0]["message"].get("content", "") or ""
        return apply_persona(content)

    def stream(self, messages: list[dict[str, str]], **kwargs: Any) -> Iterator[str]:
        req = urllib.request.Request(
            f"{self.base_url}/chat/completions",
            data=json.dumps(self._payload(messages, stream=True, **kwargs)).encode("utf-8"),
            headers={"Content-Type": "application/json", **self._headers()},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=int(kwargs.get("timeout", 35))) as resp:
            buf = ""
            for raw in resp:
                line = raw.decode("utf-8", errors="ignore").strip()
                if not line.startswith("data:"):
                    continue
                payload = line[5:].strip()
                if payload == "[DONE]":
                    break
                obj = json.loads(payload)
                choices = obj.get("choices") or []
                if not choices:
                    continue
                delta = choices[0].get("delta", {}).get("content") or ""
                if not delta:
                    continue
                buf += delta
                if " " in buf or "\n" in buf:
                    idx = max(buf.rfind(" "), buf.rfind("\n"))
                    emit, buf = buf[: idx + 1], buf[idx + 1 :]
                    yield apply_persona(emit)
            if buf:
                yield apply_persona(buf)


# Registro orientado por dados dos servidores OpenAI-compatíveis
LOCAL_PRESETS: dict[str, tuple[str, str]] = {
    "omniroute": ("http://127.0.0.1:20128/v1", "stark-free"),
    "vllm": ("http://127.0.0.1:8000/v1", "default"),
    "sglang": ("http://127.0.0.1:30000/v1", "default"),
    "llamacpp": ("http://127.0.0.1:8080/v1", "default"),
    "mlx": ("http://127.0.0.1:8080/v1", "default"),
    "lmstudio": ("http://127.0.0.1:1234/v1", "default"),
    "exo": ("http://127.0.0.1:52415/v1", "default"),
    "nexa": ("http://127.0.0.1:8081/v1", "default"),
    "uzu": ("http://127.0.0.1:8000/v1", "default"),
    "apple_fm": ("http://127.0.0.1:8082/v1", "default"),
    "lemonade": ("http://127.0.0.1:8000/v1", "default"),
}

CLOUD_PRESETS: dict[str, tuple[str, str, str]] = {
    "gemini": (
        "https://generativelanguage.googleapis.com/v1beta/openai",
        "gemini-2.5-flash",
        "GEMINI_API_KEY",
    ),
    "openrouter": ("https://openrouter.ai/api/v1", "openrouter/auto", "OPENROUTER_API_KEY"),
    "nvidia": ("https://integrate.api.nvidia.com/v1", "meta/llama-3.3-70b-instruct", "NVIDIA_API_KEY"),
    "openai": ("https://api.openai.com/v1", "gpt-4o-mini", "OPENAI_API_KEY"),
    "deepseek": ("https://api.deepseek.com/v1", "deepseek-chat", "DEEPSEEK_API_KEY"),
}


class EngineRegistry:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._cooldown_until: dict[str, float] = {}
        self.ollama = OllamaEngine()

    def build(self, provider: str | None = None) -> BaseEngine:
        prov = (provider or os.environ.get("STARK_PROVIDER", "omniroute")).strip().lower()
        if prov == "ollama":
            return self.ollama
        if prov in CLOUD_PRESETS:
            url, default_model, key_env = CLOUD_PRESETS[prov]
            return OpenAICompatEngine(
                name=prov,
                base_url=os.environ.get("STARK_API_BASE", "").strip() or url,
                model=os.environ.get("STARK_MODEL", "").strip() or default_model,
                api_key=os.environ.get(key_env, ""),
            )
        if prov in LOCAL_PRESETS:
            url, default_model = LOCAL_PRESETS[prov]
            reasoning = (
                (os.environ.get("OMNIROUTE_REASONING", "none").strip() or "none")
                if prov == "omniroute"
                else None
            )
            env_model = os.environ.get("STARK_MODEL", "").strip() or (
                _primeiro_modelo(os.environ.get("OMNIROUTE_MODELS", ""), default_model)
                if prov == "omniroute"
                else default_model
            )
            api_key = (
                os.environ.get("OMNIROUTE_API_KEY", "") or os.environ.get("STARK_API_KEY", "")
                if prov == "omniroute"
                else os.environ.get("STARK_API_KEY", "")
            )
            return OpenAICompatEngine(
                name=prov,
                base_url=os.environ.get("STARK_API_BASE", "").strip() or url,
                model=env_model,
                api_key=api_key,
                reasoning_effort=None if reasoning == "none" else reasoning,
            )
        if prov == "custom" and os.environ.get("STARK_API_BASE", "").strip():
            return OpenAICompatEngine(
                name="custom",
                base_url=os.environ["STARK_API_BASE"].strip(),
                model=os.environ.get("STARK_MODEL", "").strip() or "default",
                api_key=os.environ.get("STARK_API_KEY", ""),
            )
        return self.ollama

    def _in_cooldown(self, name: str) -> bool:
        with self._lock:
            return time.time() < self._cooldown_until.get(name, 0.0)

    def _mark_down(self, name: str, seconds: float = 30.0) -> None:
        with self._lock:
            self._cooldown_until[name] = time.time() + seconds

    def generate(self, messages: list[dict[str, str]], **kwargs: Any) -> tuple[str, str]:
        primary = self.build(kwargs.pop("provider", None))
        if primary.name != "ollama" and not self._in_cooldown(primary.name):
            try:
                return primary.generate(messages, **kwargs), primary.name
            except (urllib.error.URLError, TimeoutError, KeyError, OSError):
                self._mark_down(primary.name, 30.0)
        return self.ollama.generate(messages, **kwargs), "ollama"

    def stream(self, messages: list[dict[str, str]], **kwargs: Any) -> Iterator[tuple[str, str]]:
        primary = self.build(kwargs.pop("provider", None))
        emitted = False
        if primary.name != "ollama" and not self._in_cooldown(primary.name):
            try:
                for tok in primary.stream(messages, **kwargs):
                    emitted = True
                    yield tok, primary.name
                return
            except (urllib.error.URLError, TimeoutError, KeyError, OSError):
                self._mark_down(primary.name, 30.0)
                if emitted:
                    return
        for tok in self.ollama.stream(messages, **kwargs):
            yield tok, "ollama"