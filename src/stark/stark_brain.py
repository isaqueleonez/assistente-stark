from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import threading
import time
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Callable, Iterator

from . import stark_desktop, stark_pilot, stark_safety
from .stark_engines import EngineRegistry

PENDING_SECONDS = 120.0
OWNER_FRESH_SECONDS = 15.0
MAX_TOOL_ROUNDS = 12
MAX_VOICE_BYTES = 16000 * 2 * 30  # 30s PCM16 mono 16kHz = 960 KB

ALWAYS_ALLOWED_DEFAULT = {
    "aumentar_volume",
    "abaixar_volume",
    "mutar_volume",
    "play_pause_musica",
    "proxima_musica",
    "musica_anterior",
    "horas_atuais",
    "get_weather",
    "desktop_elements",
}

_THINK_BLOCK_RE = re.compile(r"<think>[\s\S]*?</think>", re.IGNORECASE)
_TEXT_TOOL_RE = re.compile(r'```(?:json|tool)?\s*(\{[\s\S]*?"tool"\s*:[\s\S]*?\})\s*```', re.IGNORECASE)
_YES_RE = re.compile(
    r"^\s*(?:sim|pode|pode\s+fazer|confirmo|confirmar|manda|executa|executar|ok|beleza|yes|confirm|go\s+ahead)[!.]?\s*$",
    re.IGNORECASE,
)
_NEGATED_OR_Q_RE = re.compile(r"(\?\s*$|\b(?:n[ãa]o|nunca|como|qual|por\s*que)\b)", re.IGNORECASE)

_HEARD_FIXES: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"\b(?:edje|édige)\b", re.IGNORECASE), "edge"),
    (re.compile(r"\b(?:vs\s*c[óo]digo|v\s*s\s*code)\b", re.IGNORECASE), "vscode"),
    (re.compile(r"\b(?:j[áa]rvis|ultron)\b", re.IGNORECASE), "Stark"),
]

_KNOWN_APPS: dict[str, str] = {
    "vscode": "code",
    "edge": "msedge",
    "brave": "brave",
    "chrome": "chrome",
    "calculadora": "calc",
    "bloco de notas": "notepad",
    "explorer": "explorer",
    "terminal": "wt",
}

_INSTANT_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("horas_atuais", re.compile(r"^\s*(?:que\s+horas\s+s[ãa]o|horas?|hora\s+atual)\s*\??\s*$", re.IGNORECASE)),
    ("aumentar_volume", re.compile(r"\b(?:aumenta|aumentar|sobe|subir)\s+(?:o\s+)?volume(?:\s+em\s+(?P<pct>\d+))?", re.IGNORECASE)),
    ("abaixar_volume", re.compile(r"\b(?:abaixa|abaixar|diminui|diminuir|baixa)\s+(?:o\s+)?volume(?:\s+em\s+(?P<pct>\d+))?", re.IGNORECASE)),
    ("mutar_volume", re.compile(r"\b(?:muta|mutar|silencia|silenciar|tirar?\s+o\s+som)\b", re.IGNORECASE)),
    ("play_pause_musica", re.compile(r"\b(?:play|pause|pausa|pausar|continua|continuar)\s*(?:a\s+)?(?:m[úu]sica|som)?\b", re.IGNORECASE)),
    ("proxima_musica", re.compile(r"\b(?:pr[óo]xima|pula|pular)\s+(?:m[úu]sica|faixa)\b", re.IGNORECASE)),
    ("musica_anterior", re.compile(r"\b(?:volta|voltar|anterior)\s+(?:a\s+)?(?:m[úu]sica|faixa)\b", re.IGNORECASE)),
    ("open_app_or_url", re.compile(r"^\s*(?:abre|abrir|abra)\s+(?:o|a)?\s*(?P<target>[a-zA-Z0-9._:/\- ]{2,60})\s*$", re.IGNORECASE)),
    ("bloquear_pc", re.compile(r"^\s*(?:bloqueia|bloquear|trava|travar)\s+(?:o\s+)?pc\s*$", re.IGNORECASE)),
]


def _normalize_heard(text: str) -> str:
    out = (text or "").strip()
    for rx, repl in _HEARD_FIXES:
        out = rx.sub(repl, out)
    return out


class PermissionManager:
    def __init__(self, path: str | Path | None = None) -> None:
        self.path = Path(path or os.environ.get("STARK_PERMISSOES_PATH", "permissoes.json"))
        self._lock = threading.Lock()
        self._mtime: int | None = None
        self._data: dict[str, Any] = {}

    def _reload_if_needed(self) -> None:
        try:
            st = self.path.stat().st_mtime_ns
        except OSError:
            return
        with self._lock:
            if self._mtime == st:
                return
            try:
                self._data = json.loads(self.path.read_text(encoding="utf-8"))
                self._mtime = st
            except (OSError, json.JSONDecodeError):
                pass

    def policy(self, tool: str) -> str:
        """Retorna 'allow', 'confirm' ou 'deny'."""
        self._reload_if_needed()
        data = self._data or {}
        if tool in (data.get("bloqueadas") or []):
            return "deny"
        if tool in (data.get("sempre_permitidas") or []):
            return "allow"
        val = data.get(tool)
        if isinstance(val, str) and val.lower() in {"allow", "sempre", "liberada"}:
            return "allow"
        if isinstance(val, str) and val.lower() in {"deny", "bloqueada"}:
            return "deny"
        if isinstance(val, bool):
            return "allow" if val else "confirm"
        if tool in ALWAYS_ALLOWED_DEFAULT:
            return "allow"
        return "confirm"


class PendingStore:
    def __init__(self, ttl: float = PENDING_SECONDS) -> None:
        self.ttl = ttl
        self._lock = threading.Lock()
        self._items: dict[str, dict[str, Any]] = {}

    def put(self, key: str, tool: str, args: dict[str, Any], summary: str) -> dict[str, Any]:
        entry = {
            "id": key,
            "tool": tool,
            "args": args,
            "summary": summary,
            "expires_at": time.time() + self.ttl,
        }
        with self._lock:
            self._purge_unlocked()
            self._items[key] = entry
        return entry

    def pop_valid(self, key: str = "last") -> dict[str, Any] | None:
        with self._lock:
            self._purge_unlocked()
            if key == "last" and self._items:
                last_k = next(reversed(self._items))
                return self._items.pop(last_k)
            return self._items.pop(key, None)

    def count(self) -> int:
        with self._lock:
            self._purge_unlocked()
            return len(self._items)

    def _purge_unlocked(self) -> None:
        now = time.time()
        for k in [k for k, v in self._items.items() if v["expires_at"] < now]:
            del self._items[k]


def _strip_think(text: str) -> str:
    return _THINK_BLOCK_RE.sub("", text).strip()


def _parse_text_tool_calls(text: str) -> list[dict[str, Any]]:
    calls: list[dict[str, Any]] = []
    for m in _TEXT_TOOL_RE.finditer(text or ""):
        try:
            obj = json.loads(m.group(1))
            if isinstance(obj.get("tool"), str):
                calls.append({"tool": obj["tool"], "args": obj.get("args") or {}})
        except json.JSONDecodeError:
            continue
    return calls


class StarkBrain:
    def __init__(
        self,
        engines: EngineRegistry | None = None,
        permissions: PermissionManager | None = None,
        tools_enabled_fn: Callable[[], bool] = lambda: True,
        owner_lock_fn: Callable[[], bool] | None = None,
        voice_verified_ts_fn: Callable[[], float] | None = None,
        media_handler: Callable[[str, dict[str, Any]], dict[str, Any]] | None = None,
    ) -> None:
        self.engines = engines or EngineRegistry()
        self.permissions = permissions or PermissionManager()
        self.pending = PendingStore()
        self.tools_enabled_fn = tools_enabled_fn
        # Se STARK_REQUIRE_OWNER_LOCK=1 sem verificador ligado, falha fechado (False)
        require_lock = os.environ.get("STARK_REQUIRE_OWNER_LOCK", "0") == "1"
        self.owner_lock_fn = owner_lock_fn or (lambda: not require_lock)
        self.voice_verified_ts_fn = voice_verified_ts_fn
        self.media_handler = media_handler
        self._last_screen_sig = ""
        self._stalled = 0

    def _unverified_spoken_reply(self, is_voice: bool) -> bool:
        if not is_voice or self.voice_verified_ts_fn is None:
            return False
        return (time.time() - self.voice_verified_ts_fn()) > OWNER_FRESH_SECONDS

    def _approved(self, is_voice: bool = False) -> tuple[bool, str]:
        """Revalida estado das ferramentas E owner_lock (corrige brecha do Ultron)."""
        if not self.tools_enabled_fn():
            return False, "Ferramentas desativadas no momento."
        if not self.owner_lock_fn():
            return False, "Bloqueado pelo owner_lock."
        if self._unverified_spoken_reply(is_voice):
            return False, "Voz do proprietário não verificada nos últimos 15s."
        return True, ""

    def run_tool(
        self,
        tool: str,
        args: dict[str, Any],
        confirmed: bool = False,
        is_voice: bool = False,
    ) -> dict[str, Any]:
        if not self.tools_enabled_fn():
            res = {"ok": False, "error": "Ferramentas desativadas."}
            stark_safety.log_action(tool, args, res, status="blocked")
            return res

        if not self.owner_lock_fn():
            res = {"ok": False, "error": "Bloqueado pelo owner_lock."}
            stark_safety.log_action(tool, args, res, status="blocked")
            return res

        policy = self.permissions.policy(tool)
        if policy == "deny":
            res = {"ok": False, "error": f"Ferramenta '{tool}' bloqueada em permissoes.json."}
            stark_safety.log_action(tool, args, res, status="denied")
            return res

        if policy == "confirm" and not confirmed:
            if self._unverified_spoken_reply(is_voice):
                return {"ok": False, "error": "Voz não verificada para pedir confirmação."}
            item = self.pending.put("last", tool, args, f"Executar {tool} com {args}")
            res = {"ok": False, "needs_confirmation": True, "pending": item}
            stark_safety.log_action(tool, args, res, status="pending")
            return res

        res = self._dispatch_tool(tool, args, confirmed=confirmed)
        safe_res = json.loads(stark_safety.redact(json.dumps(res, ensure_ascii=False, default=str)))
        stark_safety.log_action(tool, args, safe_res, status="ok" if res.get("ok") else "error")
        return safe_res

    def _dispatch_tool(self, tool: str, args: dict[str, Any], confirmed: bool) -> dict[str, Any]:
        if tool == "horas_atuais":
            return {"ok": True, "hora": time.strftime("%H:%M")}
        if tool in {
            "aumentar_volume", "abaixar_volume", "mutar_volume",
            "play_pause_musica", "proxima_musica", "musica_anterior",
        }:
            if self.media_handler:
                return self.media_handler(tool, args)
            return {"ok": False, "error": "media_handler não conectado ao SystemTools."}
        if tool == "bloquear_pc":
            if sys.platform == "win32":
                subprocess.Popen(["rundll32.exe", "user32.dll,LockWorkStation"])
            elif sys.platform == "darwin":
                from stark.os_integration import macos as macos_os

                macos_os.bloquear_tela()
            elif sys.platform.startswith("linux"):
                from stark.os_integration import linux as linux_os

                linux_os.bloquear_tela()
                return {"ok": True}
            return {"ok": False, "error": "Bloqueio de PC configurado apenas para Windows."}
        if tool == "open_app_or_url":
            target = str(args.get("target", "")).strip()
            if not target:
                return {"ok": False, "error": "Destino vazio."}
            if target.startswith(("http://", "https://")):
                import webbrowser
                webbrowser.open(target)
                return {"ok": True, "opened": target}
            cmd = _KNOWN_APPS.get(target.lower())
            if not cmd:
                return {"ok": False, "error": f"App '{target}' não está na lista de apps conhecidos."}
            subprocess.Popen(cmd, shell=False)
            return {"ok": True, "opened": cmd}
        if tool == "get_weather":
            return self._get_weather(str(args.get("city") or os.environ.get("STARK_HOME_CITY", "Natal")))
        if tool == "desktop_elements":
            return stark_desktop.desktop_elements(force=bool(args.get("force", False)))
        if tool == "desktop_click":
            return stark_desktop.desktop_click(int(args["elem_id"]), confirmed=confirmed)
        if tool == "desktop_point":
            return stark_desktop.desktop_point(int(args["x"]), int(args["y"]))
        if tool == "desktop_scroll":
            return stark_desktop.desktop_scroll(int(args.get("clicks", -3)))
        if tool == "desktop_drag":
            return stark_desktop.desktop_drag(
                int(args["x1"]), int(args["y1"]), int(args["x2"]), int(args["y2"]),
                target_label=str(args.get("target_label", "")),
                confirmed=confirmed,
            )
        if tool == "desktop_type":
            return stark_desktop.desktop_type(str(args["text"]))
        if tool == "desktop_keys":
            return stark_desktop.desktop_keys(str(args["combo"]), confirmed=confirmed)
        return {"ok": False, "error": f"Ferramenta desconhecida: {tool}"}

    def _get_weather(self, city: str) -> dict[str, Any]:
        # Usa STARK_HOME_CITY ou cidade informada (sem adivinhar por IP)
        q = urllib.parse.urlencode({"q": city, "format": "json", "limit": 1})
        req = urllib.request.Request(
            f"https://nominatim.openstreetmap.org/search?{q}",
            headers={"User-Agent": "assistente-stark/2.0"},
        )
        try:
            with urllib.request.urlopen(req, timeout=8) as r:
                geo = json.loads(r.read().decode("utf-8"))
            if not geo:
                return {"ok": False, "error": f"Cidade '{city}' não encontrada."}
            lat, lon = geo[0]["lat"], geo[0]["lon"]
            w_url = (
                f"https://api.open-meteo.com/v1/forecast?latitude={lat}&longitude={lon}"
                "&current=temperature_2m,relative_humidity_2m,weather_code"
            )
            with urllib.request.urlopen(w_url, timeout=8) as r:
                weather = json.loads(r.read().decode("utf-8")).get("current", {})
            return {"ok": True, "city": city, "current": weather}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    def confirm_pending(self, key: str = "last", is_voice: bool = False) -> dict[str, Any]:
        ok, reason = self._approved(is_voice=is_voice)
        if not ok:
            return {"ok": False, "error": reason}
        pending = self.pending.pop_valid(key)
        if not pending:
            return {"ok": False, "error": "Nenhuma ação pendente ou o prazo de 120s expirou."}
        return self.run_tool(pending["tool"], pending["args"], confirmed=True, is_voice=is_voice)

    def _try_instant(self, text: str, is_voice: bool) -> dict[str, Any] | None:
        if _NEGATED_OR_Q_RE.search(text):
            return None
        for tool, rx in _INSTANT_PATTERNS:
            m = rx.search(text)
            if not m:
                continue
            args = {k: v.strip() for k, v in m.groupdict().items() if v is not None}
            return self.run_tool(tool, args, is_voice=is_voice)
        return None

    def handle_stream(self, user_text: str, is_voice: bool = False) -> Iterator[str]:
        clean = _normalize_heard(user_text)

        # Confirmação explícita da ação pendente
        if _YES_RE.match(clean) and self.pending.count() > 0:
            res = self.confirm_pending("last", is_voice=is_voice)
            yield json.dumps({"event": "tool", "data": res}, ensure_ascii=False) + "\x1e"
            return

        # Atalho instantâneo sem passar pelo LLM
        instant = self._try_instant(clean, is_voice=is_voice)
        if instant is not None:
            yield json.dumps({"event": "instant", "data": instant}, ensure_ascii=False) + "\x1e"
            return

        messages: list[dict[str, str]] = [
            {
                "role": "system",
                "content": (
                    "Você é o Stark, assistente pessoal criado pelo meu criador. "
                    "Responda em português do Brasil de forma objetiva. "
                    "Se precisar usar uma ferramenta, emita um bloco JSON ```json\n{\"tool\": \"nome\", \"args\": {}}\n```."
                ),
            },
            {"role": "user", "content": stark_safety.redact(clean)},
        ]

        for _round in range(MAX_TOOL_ROUNDS):
            buf: list[str] = []
            for tok, eng in self.engines.stream(messages):
                buf.append(tok)
                yield json.dumps({"event": "token", "engine": eng, "text": tok}, ensure_ascii=False) + "\x1e"

            full = _strip_think("".join(buf))
            calls = _parse_text_tool_calls(full)
            if not calls:
                break

            results: list[dict[str, Any]] = []
            for call in calls:
                res = self.run_tool(call["tool"], call["args"], is_voice=is_voice)
                results.append({"tool": call["tool"], "result": res})
                yield json.dumps({"event": "tool", "tool": call["tool"], "data": res}, ensure_ascii=False) + "\x1e"
                if res.get("needs_confirmation"):
                    return

            sig = json.dumps(results, sort_keys=True, ensure_ascii=False)
            if sig == self._last_screen_sig:
                self._stalled += 1
            else:
                self._stalled = 0
                self._last_screen_sig = sig
            if self._stalled >= 2:
                yield json.dumps({"event": "stop", "reason": "Sem alteração após 2 tentativas."}, ensure_ascii=False) + "\x1e"
                return

            messages.append({"role": "assistant", "content": full})
            messages.append({
                "role": "user",
                "content": "Resultado das ferramentas (já redigido): " + stark_safety.redact(sig),
            })


def build_router(brain: StarkBrain):
    """Cria o APIRouter FastAPI com proteção CSRF, Host, JSON e limite de áudio."""
    from fastapi import APIRouter, HTTPException, Request
    from fastapi.responses import StreamingResponse

    router = APIRouter(prefix="/v1/stark", tags=["stark"])
    extra_origins = {
        o.strip()
        for o in os.environ.get("STARK_ALLOWED_ORIGINS", "").split(",")
        if o.strip()
    }
    allowed_origins = {
        "http://tauri.localhost",
        "https://stark-ai-4o27.onrender.com",
        *{f"http://127.0.0.1:{p}" for p in range(5173, 5183)},
        *{f"http://localhost:{p}" for p in range(5173, 5183)},
        *extra_origins,
    }

    def _check_request(request: Request, require_json: bool = False) -> None:
        origin = request.headers.get("origin")
        if origin and origin not in allowed_origins:
            raise HTTPException(status_code=403, detail="Origem não autorizada.")
        if require_json:
            ctype = request.headers.get("content-type", "")
            if "application/json" not in ctype.lower():
                raise HTTPException(status_code=415, detail="Use Content-Type: application/json.")

    @router.get("/status")
    def status(request: Request) -> dict[str, Any]:
        _check_request(request)
        return {
            "ok": True,
            "platform": sys.platform,
            "provider": brain.engines.build().name,
            "ollama_online": brain.engines.ollama.health(),
            "tools_enabled": brain.tools_enabled_fn(),
            "pending_confirmations": brain.pending.count(),
        }

    @router.post("/chat")
    async def chat(request: Request) -> StreamingResponse:
        _check_request(request, require_json=True)
        body = await request.json()
        text = str(body.get("message", "")).strip()
        is_voice = bool(body.get("voice", False))
        return StreamingResponse(brain.handle_stream(text, is_voice=is_voice), media_type="text/plain")

    @router.post("/confirm")
    async def confirm(request: Request) -> dict[str, Any]:
        _check_request(request, require_json=True)
        body = await request.json()
        return brain.confirm_pending(str(body.get("id", "last")), is_voice=bool(body.get("voice", False)))

    @router.post("/pilot")
    async def pilot(request: Request) -> dict[str, Any]:
        _check_request(request, require_json=True)
        body = await request.json()
        goal = str(body.get("goal", "")).strip()
        return stark_pilot.run_pilot(goal, brain.engines, lambda t, a: brain.run_tool(t, a))

    @router.get("/mobile/config")
    def mobile_config(request: Request, paid: int = 0) -> dict[str, Any]:
        """Configuração enxuta pro stark-mobile (Flutter). Nunca expõe email/Telegram/calendário."""
        _check_request(request)
        ok, reason = brain._approved()
        if not ok:
            raise HTTPException(status_code=403, detail=reason)
        data: dict[str, Any] = {
            "provider": brain.engines.build().name,
            "ollama_model": brain.engines.ollama.model,
            "render_url": "https://stark-ai-4o27.onrender.com",
        }
        if paid == 1:
            data["paid_providers_configured"] = [
                name for name, (_u, _m, env_k) in [
                    ("gemini", ("", "", "GEMINI_API_KEY")),
                    ("openrouter", ("", "", "OPENROUTER_API_KEY")),
                    ("nvidia", ("", "", "NVIDIA_API_KEY")),
                    ("openai", ("", "", "OPENAI_API_KEY")),
                ]
                if os.environ.get(env_k)
            ]
        return data

    @router.post("/voice/check")
    async def voice_check(request: Request) -> dict[str, Any]:
        """Lê PCM16 em stream limitado a 30s para não estourar RAM."""
        _check_request(request)
        total = 0
        async for chunk in request.stream():
            total += len(chunk)
            if total > MAX_VOICE_BYTES:
                raise HTTPException(status_code=413, detail="Áudio excede o limite de 30s.")
        return {"ok": True, "bytes_received": total}

    return router