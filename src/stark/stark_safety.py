from __future__ import annotations

import json
import os
import re
import sqlite3
import threading
import time
from pathlib import Path
from typing import Any

MASK = "[hidden]"
MAX_ACTION_FIELD = 500
MAX_ACTION_ROWS = 5000

_FALLBACK_SEGREDOS: frozenset[str] = frozenset(
    {
        "GEMINI_API_KEY",
        "ELEVENLABS_API_KEY",
        "ELEVENLABS_VOICE_ID",
        "GROQ_API_KEY",
        "OPENROUTER_API_KEY",
        "OPENAI_API_KEY",
        "ANTHROPIC_API_KEY",
        "EMAIL_SENHA_APP",
        "STARK_RENDER_TOKEN",
        "STARK_VOICE_PIN",
        "STARK_WINDOWS_PIN",
        "JARVIS_VOICE_PIN",
    }
)

_FALLBACK_PLACEHOLDERS: frozenset[str] = frozenset(
    {
        "cole_sua_chave_aqui",
        "sua_chave_aqui",
        "sua-chave-aqui",
        "coloque_sua_chave_aqui",
        "your_api_key_here",
        "your-api-key",
        "changeme",
        "xxx",
    }
)

_ENV_SECRET_KEY_RE = re.compile(
    r"(KEY|TOKEN|PASSWORD|PASSWD|SENHA|SECRET|API_KEY|AUTH|CREDENTIAL|PRIVATE|VOICE_ID|_ICS|_PIN)$",
    re.IGNORECASE,
)

# Correspondência estrita para texto comum (evita mascarar "monkey", "primary_key", etc.)
_TEXT_SECRET_NAMES = {
    "password", "passwd", "pwd", "senha", "secret", "segredo",
    "token", "api_key", "apikey", "access_token", "refresh_token",
    "client_secret", "private_key", "auth_token", "secret_key",
    "access_key", "authorization", "cookie", "set-cookie", "cvv", "pin",
    "email_senha_app", "stark_render_token", "elevenlabs_voice_id",
    "stark_voice_pin", "stark_windows_pin", "jarvis_voice_pin",
}
_TEXT_SECRET_PARTS = {"password", "passwd", "senha", "secret", "token", "apikey", "cvv"}
_SAFE_KEY_SUFFIXES = ("primary_key", "foreign_key", "sort_key", "cache_key", "hotkey", "monkey")

_PEM_RE = re.compile(
    r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----[\s\S]*?-----END [A-Z0-9 ]*PRIVATE KEY-----"
)
_TOKEN_RES = [
    re.compile(r"\bsk-[A-Za-z0-9_-]{16,}\b"),              # OpenAI / OpenRouter / Anthropic / Stripe
    re.compile(r"\bgsk_[A-Za-z0-9_-]{20,}\b"),             # Groq
    re.compile(r"\bnvapi-[A-Za-z0-9_-]{16,}\b"),           # NVIDIA
    re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}\b"),         # GitHub classic
    re.compile(r"\bgithub_pat_[A-Za-z0-9_]{20,}\b"),       # GitHub fine-grained
    re.compile(r"\bAKIA[0-9A-Z]{16}\b"),                   # AWS
    re.compile(r"\bAIza[0-9A-Za-z_-]{30,}\b"),             # Google / AI Studio
    re.compile(r"\bxox[baprs]-[0-9A-Za-z-]{10,}\b"),       # Slack
    re.compile(r"\b\d{8,10}:[A-Za-z0-9_-]{30,}\b"),        # Telegram bot
    re.compile(r"\beyJ[A-Za-z0-9_-]{10,}\.eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\b"),  # JWT
]
_AUTH_HEADER_RE = re.compile(
    r"(?im)^((?:authorization|cookie|set-cookie)\s*:\s*)(.+)$"
)
_BEARER_RE = re.compile(r"(?i)\b(Bearer\s+)[A-Za-z0-9._~+/=-]{8,}")
_URL_PARAM_RE = re.compile(
    r"(?i)([?&](?:token|key|api_key|apikey|access_token|secret|password|sig|signature)=)([^&#\s]+)"
)
_JSON_FIELD_RE = re.compile(
    r'(?i)("(?:password|passwd|pwd|senha|email_senha_app|secret|token|stark_render_token|'
    r'api_key|apikey|access_token|refresh_token|client_secret|authorization|'
    r'cvv|pin|private_key|elevenlabs_voice_id)"\s*:\s*")([^"]*)(")'
)
_OTP_RE = re.compile(
    r"(?i)\b((?:c[oó]digo(?:\s+de\s+verifica[cç][aã]o)?|otp|2fa|mfa|verification\s+code)"
    r"[^\d\n]{0,20})(\d{4,8})\b"
)
_CARD_RE = re.compile(r"(?<!\d)\d(?:[ -]?\d){12,18}(?!\d)")

_QUOTED_VAL_RE = re.compile(
    r"""^("(?:[^"\\]|\\.)*"|'(?:[^'\\]|\\.)*')([\s\S]*)$"""
)
_ALREADY_MASKED_PREFIX_RE = re.compile(
    rf"^{re.escape(MASK)}(?:[\s,;)\].:!?]|$)"
)
_KV_INLINE_RE = re.compile(
    r"(?<![A-Za-z0-9_.\-])([A-Za-z0-9_.\-]{2,64})(\s*=\s*)"
    r"""("(?:[^"\\]|\\.)*"|'(?:[^'\\]|\\.)*'|[^\s&;,)\]"']+)"""
)

_env_cache_lock = threading.Lock()
_env_cache_sig: tuple[Any, ...] | None = None
_env_cache_vals: list[str] = []


def _config_secrets() -> frozenset[str]:
    try:
        from stark import config

        segredos = getattr(config, "_SEGREDOS", None)
        if segredos:
            return frozenset(segredos)
    except Exception:
        pass
    return _FALLBACK_SEGREDOS


def _is_placeholder(value: str) -> bool:
    try:
        from stark import config

        fn = getattr(config, "_is_placeholder", None)
        if callable(fn):
            return bool(fn(value))
    except Exception:
        pass
    norm = value.strip().strip("\"'").lower()
    return not norm or norm in _FALLBACK_PLACEHOLDERS or norm.startswith("<")


def _default_db_path() -> Path:
    override = os.environ.get("STARK_DB_PATH")
    if override:
        return Path(override)
    try:
        from stark import armazenamento

        return armazenamento.pasta_usuario() / "stark.db"
    except Exception:
        return Path("data/stark.db")


def _env_files_to_watch() -> list[Path]:
    files: list[Path] = []
    extra = os.environ.get("STARK_KEYS_FILE")
    if extra:
        files.append(Path(extra))
    try:
        from stark import armazenamento, config

        if not config.congelado():
            files.append(config.raiz_projeto() / ".env")
        files.append(armazenamento.caminho_env_usuario())
    except Exception:
        files.append(Path(".env"))
    # Remove duplicados preservando ordem
    seen: set[str] = set()
    unique: list[Path] = []
    for p in files:
        key = str(p)
        if key not in seen:
            seen.add(key)
            unique.append(p)
    return unique


def _name_is_secret(name: str) -> bool:
    clean = name.strip().strip('"').strip("'").lower()
    if not clean or clean in _SAFE_KEY_SUFFIXES or clean.endswith(_SAFE_KEY_SUFFIXES):
        return False
    if clean in _TEXT_SECRET_NAMES or clean.upper() in _config_secrets():
        return True
    parts = [p for p in re.split(r"[^a-z0-9]+", clean) if p]
    return any(p in _TEXT_SECRET_PARTS for p in parts)


def _env_key_is_secret(key: str) -> bool:
    return key.upper() in _config_secrets() or bool(_ENV_SECRET_KEY_RE.search(key))


def _luhn_ok(digits: str) -> bool:
    if not (13 <= len(digits) <= 19) or not digits.isdigit():
        return False
    total = 0
    for i, ch in enumerate(reversed(digits)):
        d = int(ch)
        if i % 2 == 1:
            d *= 2
            if d > 9:
                d -= 9
        total += d
    return total % 10 == 0


def _read_env_text(path: Path) -> str:
    try:
        from stark.armazenamento import ler_texto_env

        return ler_texto_env(path)
    except Exception:
        return path.read_text(encoding="utf-8", errors="ignore")


def _read_env_file_values(path: Path) -> list[str]:
    values: list[str] = []
    if not path.is_file():
        return values
    try:
        for raw in _read_env_text(path).splitlines():
            line = raw.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            k = k.strip()
            v = v.strip().strip('"').strip("'")
            if len(v) >= 8 and not _is_placeholder(v) and (_env_key_is_secret(k) or _name_is_secret(k)):
                values.append(v)
    except (OSError, UnicodeDecodeError, ValueError):
        return []
    return values


def _known_secret_values() -> list[str]:
    global _env_cache_sig, _env_cache_vals
    env_files = _env_files_to_watch()
    env_secrets = tuple(
        sorted(
            (k, v)
            for k, v in os.environ.items()
            if len(v) >= 8 and _env_key_is_secret(k) and not _is_placeholder(v)
        )
    )
    file_sig: list[Any] = []
    for p in env_files:
        try:
            file_sig.append((str(p), p.stat().st_mtime_ns))
        except OSError:
            file_sig.append((str(p), None))
    sig = (env_secrets, tuple(file_sig))

    with _env_cache_lock:
        if _env_cache_sig == sig:
            return _env_cache_vals
        found: set[str] = {v for _k, v in env_secrets}
        for p in env_files:
            found.update(_read_env_file_values(p))
        _env_cache_vals = sorted(found, key=len, reverse=True)
        _env_cache_sig = sig
        return _env_cache_vals


def _mask_inline_kv(m: re.Match[str]) -> str:
    key, sep, val = m.group(1), m.group(2), m.group(3)
    if not _name_is_secret(key):
        return m.group(0)
    if len(val) >= 2 and val[0] == val[-1] and val[0] in ("'", '"'):
        inner = val[1:-1]
        if not inner or inner == MASK:
            return m.group(0)
        return f"{key}{sep}{val[0]}{MASK}{val[0]}"
    if val == MASK:
        return m.group(0)
    return f"{key}{sep}{MASK}"


def _redact_kv_lines(text: str) -> str:
    """Passagem linear em KEY=value (preserva texto apos valor citado ou ja mascarado)."""
    out: list[str] = []
    for line in text.splitlines(keepends=True):
        if line.endswith("\r\n"):
            body, end = line[:-2], "\r\n"
        elif line.endswith("\n"):
            body, end = line[:-1], "\n"
        else:
            body, end = line, ""

        eq = body.find("=")
        if 0 < eq <= 64 and ":" not in body[:eq]:
            key = body[:eq].strip()
            if re.fullmatch(r"[A-Za-z0-9_.\-]+", key) and _name_is_secret(key):
                rest = body[eq + 1 :]
                rest_l = rest.lstrip()
                ws = rest[: len(rest) - len(rest_l)]
                if not rest_l:
                    out.append(line)
                    continue
                mq = _QUOTED_VAL_RE.match(rest_l)
                if mq:
                    quoted, tail = mq.group(1), mq.group(2)
                    q = quoted[0]
                    inner = quoted[1:-1]
                    masked_q = quoted if not inner else f"{q}{MASK}{q}"
                    tail_clean = _KV_INLINE_RE.sub(_mask_inline_kv, tail) if tail else ""
                    out.append(f"{body[:eq]}={ws}{masked_q}{tail_clean}{end}")
                    continue
                if _ALREADY_MASKED_PREFIX_RE.match(rest_l):
                    out.append(_KV_INLINE_RE.sub(_mask_inline_kv, body) + end)
                    continue
                out.append(f"{body[:eq]}={ws}{MASK}{end}")
                continue

        out.append(_KV_INLINE_RE.sub(_mask_inline_kv, body) + end)
    return "".join(out)


def redact(text: Any) -> str:
    """Mascara segredos antes de enviar para LLM em nuvem ou gravar no SQLite."""
    if text is None:
        return ""
    s = text if isinstance(text, str) else str(text)
    if not s:
        return s

    for secret in _known_secret_values():
        if secret in s:
            s = s.replace(secret, MASK)

    s = _PEM_RE.sub(MASK, s)
    for rx in _TOKEN_RES:
        s = rx.sub(MASK, s)

    s = _AUTH_HEADER_RE.sub(lambda m: f"{m.group(1)}{MASK}", s)
    s = _BEARER_RE.sub(lambda m: f"{m.group(1)}{MASK}", s)
    s = _URL_PARAM_RE.sub(lambda m: f"{m.group(1)}{MASK}", s)
    s = _JSON_FIELD_RE.sub(lambda m: f"{m.group(1)}{MASK}{m.group(3)}", s)
    s = _OTP_RE.sub(lambda m: f"{m.group(1)}{MASK}", s)
    s = _redact_kv_lines(s)

    def _mask_card(m: re.Match[str]) -> str:
        digits = re.sub(r"\D", "", m.group(0))
        return MASK if _luhn_ok(digits) else m.group(0)

    return _CARD_RE.sub(_mask_card, s)


def _safe_clip(obj: Any, limit: int = MAX_ACTION_FIELD) -> str:
    try:
        raw = obj if isinstance(obj, str) else json.dumps(obj, ensure_ascii=False, default=str)
    except Exception:
        raw = str(obj)
    clean = redact(raw)
    return clean if len(clean) <= limit else clean[: limit - 3] + "..."


class StarkDB:
    def __init__(self, db_path: str | Path | None = None) -> None:
        self.path = Path(db_path) if db_path else _default_db_path()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._conn = sqlite3.connect(str(self.path), timeout=5.0, check_same_thread=False)
        self._conn.execute("PRAGMA journal_mode=WAL;")
        self._init_schema()

    def _init_schema(self) -> None:
        with self._lock:
            self._conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS actions (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    ts REAL NOT NULL,
                    tool TEXT NOT NULL,
                    args TEXT NOT NULL,
                    result TEXT NOT NULL,
                    status TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS memory (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL,
                    updated_at REAL NOT NULL
                );
                CREATE TABLE IF NOT EXISTS reminders (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    due_ts REAL NOT NULL,
                    text TEXT NOT NULL,
                    done INTEGER NOT NULL DEFAULT 0
                );
                CREATE TABLE IF NOT EXISTS kv (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                );
                """
            )
            self._conn.commit()

    def log_action(self, tool: str, args: Any, result: Any, status: str = "ok") -> None:
        with self._lock:
            self._conn.execute(
                "INSERT INTO actions (ts, tool, args, result, status) VALUES (?, ?, ?, ?, ?)",
                (time.time(), tool, _safe_clip(args), _safe_clip(result), status),
            )
            self._conn.execute(
                """
                DELETE FROM actions
                WHERE id NOT IN (
                    SELECT id FROM actions ORDER BY id DESC LIMIT ?
                )
                """,
                (MAX_ACTION_ROWS,),
            )
            self._conn.commit()

    def recent_actions(self, limit: int = 20) -> list[dict[str, Any]]:
        with self._lock:
            cur = self._conn.execute(
                "SELECT id, ts, tool, args, result, status FROM actions ORDER BY id DESC LIMIT ?",
                (int(limit),),
            )
            cols = ["id", "ts", "tool", "args", "result", "status"]
            return [dict(zip(cols, row)) for row in cur.fetchall()]

    def set_kv(self, key: str, value: Any) -> None:
        encoded = redact(json.dumps(value, ensure_ascii=False, default=str))
        with self._lock:
            self._conn.execute(
                "INSERT INTO kv (key, value) VALUES (?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                (key, encoded),
            )
            self._conn.commit()

    def get_kv(self, key: str, default: Any = None) -> Any:
        with self._lock:
            row = self._conn.execute("SELECT value FROM kv WHERE key = ?", (key,)).fetchone()
        if not row:
            return default
        try:
            return json.loads(row[0])
        except json.JSONDecodeError:
            return row[0]


_default_db: StarkDB | None = None
_default_db_lock = threading.Lock()


def get_db() -> StarkDB:
    global _default_db
    with _default_db_lock:
        if _default_db is None:
            _default_db = StarkDB()
        return _default_db


def log_action(tool: str, args: Any, result: Any, status: str = "ok") -> None:
    get_db().log_action(tool, args, result, status)