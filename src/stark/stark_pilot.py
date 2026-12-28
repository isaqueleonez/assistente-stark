from __future__ import annotations

import os
import re
import threading
import time
from typing import Any, Callable

from . import stark_desktop
from .stark_engines import EngineRegistry

ROUNDS = 8
IDLE_S = 300.0
DOUBLE_ESC_WINDOW_S = 1.0
ESC_STALL_S = 0.25
MOUSE_ABORT_PX = 40
SELF_ESC_GRACE_S = 0.5

_RUN = threading.Lock()
_STOP = threading.Event()
_last_self_esc_ts = 0.0

_FILE_EXT_RE = re.compile(r"\.(?:py|ts|tsx|js|jsx|md|rs|sh|zip|json|yaml|yml|txt|csv|pdf)$", re.IGNORECASE)
_INDEX_PHRASE_RE = re.compile(r"\b(\d+[ºªo]?|primeiro|segundo|terceiro|first|second|third|\d+(?:st|nd|rd|th))\s+item\b", re.IGNORECASE)
_OPEN_FIRST_RE = re.compile(r"^\s*(?:abre|abrir|abra|open)\s+(?:o|a|the)?\s*(?P<target>.+?)\s*$", re.IGNORECASE)
_QUESTION_RE = re.compile(r"(\?\s*$|^\s*(?:como|o que|qual|quais|por que|porque|quando|onde|quem|how|what|why|when|where)\b)", re.IGNORECASE)

PILOT_SYSTEM = (
    "Você controla o Windows passo a passo emitindo UM comando por linha.\n"
    "Comandos permitidos:\n"
    "open <app ou url>\n"
    "click <id>\n"
    "point <x> <y>\n"
    "type <texto>\n"
    "press <combo>\n"
    "scroll <numero>\n"
    "wait <segundos>\n"
    "say <frase curta>\n"
    "done <resumo>\n"
    "Nunca explique fora desses comandos."
)


def is_a_request(text: str) -> bool:
    clean = (text or "").strip()
    if not clean or _QUESTION_RE.search(clean):
        return False
    return True


def _plain_elements(elements: list[dict[str, Any]], limit: int = 80) -> str:
    lines: list[str] = []
    for it in elements[:limit]:
        label = it.get("name") or f"sem rótulo"
        ctype = it.get("type") or "Control"
        lines.append(f"[{it['id']}] {label} ({ctype})")
    return "\n".join(lines)


def _unseen_numbers(summary: str, screen_text: str) -> list[str]:
    nums = set(re.findall(r"\b\d+(?:[.,]\d+)?\b", summary))
    seen = set(re.findall(r"\b\d+(?:[.,]\d+)?\b", screen_text))
    return sorted(nums - seen)


def _watch_esc(stop_evt: threading.Event, on_abort: Callable[[str], None]) -> None:
    prev_down = False
    last_tap = 0.0
    last_tick = time.monotonic()
    while not stop_evt.is_set():
        now = time.monotonic()
        if now - last_tick > ESC_STALL_S:
            stop_evt.set()
            on_abort("Monitoramento de teclado atrasou (>0,25s); piloto parado por segurança.")
            return
        last_tick = now
        down = stark_desktop.is_esc_down()
        if down and not prev_down and (now - _last_self_esc_ts > SELF_ESC_GRACE_S):
            if now - last_tap <= DOUBLE_ESC_WINDOW_S:
                stop_evt.set()
                on_abort("Piloto interrompido por duplo Esc.")
                return
            last_tap = now
        prev_down = down
        time.sleep(0.025)


def run_pilot(
    goal: str,
    engines: EngineRegistry,
    run_tool_fn: Callable[[str, dict[str, Any]], dict[str, Any]],
    say_fn: Callable[[str], None] = lambda _m: None,
) -> dict[str, Any]:
    global _last_self_esc_ts

    if not is_a_request(goal):
        return {"ok": False, "route": "brain", "reason": "Parece pergunta, não comando operacional."}
    if not _RUN.acquire(blocking=False):
        return {"ok": False, "error": "Modo piloto já está em execução."}

    _STOP.clear()
    last_activity = time.monotonic()
    abort_reason: list[str] = []

    def _mark_abort(msg: str) -> None:
        abort_reason.append(msg)

    watcher = threading.Thread(target=_watch_esc, args=(_STOP, _mark_abort), daemon=True)
    watcher.start()

    try:
        # Atalho direto para "abre X" sem gastar chamada de LLM
        m_open = _OPEN_FIRST_RE.match(goal)
        if m_open and not _INDEX_PHRASE_RE.search(goal):
            target = m_open.group("target").strip()
            if not _FILE_EXT_RE.search(target):
                res = run_tool_fn("open_app_or_url", {"target": target})
                return {"ok": bool(res.get("ok")), "shortcut": True, "result": res}

        start_cursor = stark_desktop.get_cursor_pos()
        history_notes: list[str] = []
        pilot_model = os.environ.get("STARK_PILOT_MODEL") or os.environ.get("STARK_MODEL") or None

        for round_idx in range(1, ROUNDS + 1):
            if _STOP.is_set():
                return {"ok": False, "aborted": True, "reason": abort_reason[0] if abort_reason else "Parado."}
            if time.monotonic() - last_activity > IDLE_S:
                return {"ok": False, "aborted": True, "reason": "Tempo de inatividade excedido (5 min)."}

            snap = stark_desktop.desktop_elements(force=True)
            elements = snap.get("elements") or []
            screen_txt = _plain_elements(elements)
            messages = [
                {"role": "system", "content": PILOT_SYSTEM},
                {
                    "role": "user",
                    "content": (
                        f"Objetivo: {goal}\n"
                        f"Ronda: {round_idx}/{ROUNDS}\n"
                        f"Janela: {snap.get('title', '')}\n"
                        f"Histórico: {' | '.join(history_notes[-6:])}\n"
                        f"Elementos:\n{screen_txt}"
                    ),
                },
            ]

            raw_lines: list[str] = []
            for tok, _eng in engines.stream(messages, model=pilot_model):
                if _STOP.is_set():
                    return {"ok": False, "aborted": True, "reason": abort_reason[0] if abort_reason else "Parado."}
                raw_lines.append(tok)

            plan = [ln.strip() for ln in "".join(raw_lines).splitlines() if ln.strip()]
            if not plan:
                return {"ok": False, "error": "Modelo não retornou comandos para o piloto."}

            for line in plan:
                if _STOP.is_set():
                    return {"ok": False, "aborted": True, "reason": abort_reason[0] if abort_reason else "Parado."}
                cur = stark_desktop.get_cursor_pos()
                if cur and start_cursor:
                    if abs(cur[0] - start_cursor[0]) > MOUSE_ABORT_PX or abs(cur[1] - start_cursor[1]) > MOUSE_ABORT_PX:
                        return {"ok": False, "aborted": True, "reason": "Movimento manual do rato detectado (>40px)."}

                parts = line.split(" ", 1)
                cmd = parts[0].lower()
                arg = parts[1].strip() if len(parts) > 1 else ""
                last_activity = time.monotonic()

                if cmd == "done":
                    unseen = _unseen_numbers(arg, screen_txt)
                    warn = f" (números não vistos na tela: {', '.join(unseen)})" if unseen else ""
                    say_fn(arg + warn)
                    return {"ok": True, "summary": arg + warn, "rounds": round_idx}
                if cmd == "say":
                    say_fn(arg)
                    continue
                if cmd == "wait":
                    time.sleep(min(float(arg or 1), 10.0))
                    continue
                if cmd == "open":
                    res = run_tool_fn("open_app_or_url", {"target": arg})
                elif cmd == "click" and arg.isdigit():
                    res = run_tool_fn("desktop_click", {"elem_id": int(arg)})
                elif cmd == "point":
                    xy = arg.split()
                    if len(xy) != 2:
                        continue
                    res = run_tool_fn("desktop_point", {"x": int(xy[0]), "y": int(xy[1])})
                elif cmd == "type":
                    res = run_tool_fn("desktop_type", {"text": arg})
                elif cmd == "press":
                    if "esc" in arg.lower():
                        _last_self_esc_ts = time.monotonic()
                    res = run_tool_fn("desktop_keys", {"combo": arg})
                elif cmd == "scroll":
                    res = run_tool_fn("desktop_scroll", {"clicks": int(arg or -3)})
                else:
                    continue

                if res.get("needs_confirmation"):
                    return {"ok": False, "needs_confirmation": True, "pending": res}
                history_notes.append(f"{cmd}({arg[:30]})->{res.get('ok')}")
                start_cursor = stark_desktop.get_cursor_pos()

        return {"ok": False, "error": f"Limite de {ROUNDS} rondas atingido."}
    finally:
        _STOP.set()
        _RUN.release()