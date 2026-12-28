from __future__ import annotations

import ctypes
import os
import re
import sys
import time
from typing import Any

IS_WINDOWS = sys.platform == "win32"

SNAPSHOT_TTL = 15.0
SNAPSHOT_MAX = 400
DRIFT_PX = 12
MAX_TYPE_CHARS = 2000
TYPE_DELAY_MS = int(os.environ.get("STARK_TYPE_DELAY_MS", "20"))

_RISKY_LABEL_RE = re.compile(
    r"\b(excluir|apagar|deletar|remover|enviar|send|delete|remove|formatar|pagar|comprar|finalizar|confirmar compra)\b",
    re.IGNORECASE,
)
_DROP_RISKY_RE = re.compile(r"\b(lixeira|recycle\s*bin)\b", re.IGNORECASE)
_SECRET_FIELD_RE = re.compile(r"\b(senha|password|passphrase|pin|cvv|token|chave\s+privada)\b", re.IGNORECASE)
_CHAT_HINT_RE = re.compile(r"\b(whatsapp|telegram|discord|slack|teams|chat|mensagem|message)\b", re.IGNORECASE)

_RISKY_COMBOS = {
    frozenset({"alt", "f4"}),
    frozenset({"ctrl", "w"}),
    frozenset({"ctrl", "q"}),
    frozenset({"ctrl", "shift", "delete"}),
    frozenset({"alt", "ctrl", "delete"}),
    frozenset({"win", "l"}),
}

_KEY_ALIASES = {
    "control": "ctrl",
    "ctl": "ctrl",
    "windows": "win",
    "super": "win",
    "meta": "win",
    "escape": "esc",
    "return": "enter",
    "del": "delete",
}

_VK_MAP = {
    "ctrl": 0x11, "alt": 0x12, "shift": 0x10, "win": 0x5B,
    "enter": 0x0D, "esc": 0x1B, "tab": 0x09, "space": 0x20,
    "backspace": 0x08, "delete": 0x2E, "home": 0x24, "end": 0x23,
    "pgup": 0x21, "pgdn": 0x22, "left": 0x25, "up": 0x26,
    "right": 0x27, "down": 0x28,
    "f4": 0x73, "f5": 0x74, "f11": 0x7A, "f12": 0x7B,
}

_last_snapshot: dict[str, Any] = {"ts": 0.0, "hwnd": 0, "title": "", "items": []}


def _win_guard() -> dict[str, Any] | None:
    if not IS_WINDOWS:
        return {"ok": False, "error": "desktop_control disponível apenas no Windows."}
    return None


def normalize_combo(combo: str) -> list[str]:
    parts = [p.strip().lower() for p in re.split(r"[+\s]+", combo or "") if p.strip()]
    return [_KEY_ALIASES.get(p, p) for p in parts]


def is_risky_combo(combo: str) -> bool:
    return frozenset(normalize_combo(combo)) in _RISKY_COMBOS


if IS_WINDOWS:
    from ctypes import wintypes

    user32 = ctypes.windll.user32
    ole32 = ctypes.windll.ole32

    INPUT_KEYBOARD = 1
    KEYEVENTF_KEYUP = 0x0002
    KEYEVENTF_UNICODE = 0x0004
    MOUSEEVENTF_LEFTDOWN = 0x0002
    MOUSEEVENTF_LEFTUP = 0x0004
    MOUSEEVENTF_WHEEL = 0x0800

    class MOUSEINPUT(ctypes.Structure):
        _fields_ = [
            ("dx", wintypes.LONG),
            ("dy", wintypes.LONG),
            ("mouseData", wintypes.DWORD),
            ("dwFlags", wintypes.DWORD),
            ("time", wintypes.DWORD),
            ("dwExtraInfo", ctypes.POINTER(ctypes.c_ulong)),
        ]

    class KEYBDINPUT(ctypes.Structure):
        _fields_ = [
            ("wVk", wintypes.WORD),
            ("wScan", wintypes.WORD),
            ("dwFlags", wintypes.DWORD),
            ("time", wintypes.DWORD),
            ("dwExtraInfo", ctypes.POINTER(ctypes.c_ulong)),
        ]

    class HARDWAREINPUT(ctypes.Structure):
        _fields_ = [
            ("uMsg", wintypes.DWORD),
            ("wParamL", wintypes.WORD),
            ("wParamH", wintypes.WORD),
        ]

    class _INPUT_UNION(ctypes.Union):
        _fields_ = [("mi", MOUSEINPUT), ("ki", KEYBDINPUT), ("hi", HARDWAREINPUT)]

    class INPUT(ctypes.Structure):
        _fields_ = [("type", wintypes.DWORD), ("union", _INPUT_UNION)]

    def _init_com_mta() -> None:
        ole32.CoInitializeEx(None, 0)  # COINIT_MULTITHREADED

    def _send_unicode_char(ch: str) -> None:
        code = ord(ch)
        down = INPUT(type=INPUT_KEYBOARD, union=_INPUT_UNION(ki=KEYBDINPUT(0, code, KEYEVENTF_UNICODE, 0, None)))
        up = INPUT(
            type=INPUT_KEYBOARD,
            union=_INPUT_UNION(ki=KEYBDINPUT(0, code, KEYEVENTF_UNICODE | KEYEVENTF_KEYUP, 0, None)),
        )
        arr = (INPUT * 2)(down, up)
        user32.SendInput(2, arr, ctypes.sizeof(INPUT))

    def _send_vk(vk: int, up: bool = False) -> None:
        flags = KEYEVENTF_KEYUP if up else 0
        inp = INPUT(type=INPUT_KEYBOARD, union=_INPUT_UNION(ki=KEYBDINPUT(vk, 0, flags, 0, None)))
        user32.SendInput(1, ctypes.byref(inp), ctypes.sizeof(INPUT))

    def _press_combo(keys: list[str]) -> None:
        vks: list[int] = []
        for k in keys:
            if k in _VK_MAP:
                vks.append(_VK_MAP[k])
            elif len(k) == 1:
                vks.append(ord(k.upper()))
        for vk in vks:
            _send_vk(vk, up=False)
            time.sleep(0.015)
        for vk in reversed(vks):
            _send_vk(vk, up=True)
            time.sleep(0.01)

    def _get_cursor_pos() -> tuple[int, int]:
        pt = wintypes.POINT()
        user32.GetCursorPos(ctypes.byref(pt))
        return pt.x, pt.y

    def _window_title(hwnd: int) -> str:
        length = user32.GetWindowTextLengthW(hwnd)
        if length <= 0:
            return ""
        buf = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(hwnd, buf, length + 1)
        return buf.value

    def _is_ignored_window(title: str) -> bool:
        low = title.lower()
        return not title.strip() or ("stark" in low and ("assistente" in low or "hud" in low))

    def _foreground_info() -> tuple[int, str]:
        hwnd = user32.GetForegroundWindow()
        return hwnd, _window_title(hwnd)


def get_cursor_pos() -> tuple[int, int] | None:
    if not IS_WINDOWS:
        return None
    return _get_cursor_pos()


def is_esc_down() -> bool:
    if not IS_WINDOWS:
        return False
    return bool(user32.GetAsyncKeyState(0x1B) & 0x8000)


def _load_uia():
    try:
        import uiautomation as auto  # type: ignore
        return auto
    except ImportError:
        return None


def desktop_elements(max_items: int = SNAPSHOT_MAX, force: bool = False) -> dict[str, Any]:
    err = _win_guard()
    if err:
        return err
    now = time.time()
    hwnd, title = _foreground_info()
    if _is_ignored_window(title):
        return {"ok": False, "error": "Janela ativa pertence ao próprio HUD Stark ou está sem título."}
    if (
        not force
        and _last_snapshot["hwnd"] == hwnd
        and now - _last_snapshot["ts"] < SNAPSHOT_TTL
    ):
        return {"ok": True, "cached": True, "title": title, "elements": _last_snapshot["items"]}

    auto = _load_uia()
    if auto is None:
        return {"ok": False, "error": "Instale 'uiautomation' no venv para ler elementos da tela."}

    _init_com_mta()
    root = auto.ControlFromHandle(hwnd)
    items: list[dict[str, Any]] = []
    has_secret = False

    for ctrl, depth in auto.WalkControl(root, maxDepth=12):
        if len(items) >= max_items:
            break
        rect = ctrl.BoundingRectangle
        if not rect or rect.width() <= 0 or rect.height() <= 0:
            continue
        name = (ctrl.Name or "").strip()
        ctype = (ctrl.ControlTypeName or "").replace("Control", "")
        if not name and ctype not in {"Edit", "Button", "CheckBox", "ComboBox", "Hyperlink", "ListItem"}:
            continue
        is_pw = bool(getattr(ctrl, "IsPassword", False))
        if is_pw or _SECRET_FIELD_RE.search(name):
            has_secret = True
        cx = rect.left + rect.width() // 2
        cy = rect.top + rect.height() // 2
        items.append({
            "id": len(items) + 1,
            "name": name[:80],
            "type": ctype,
            "x": cx,
            "y": cy,
            "password": is_pw,
            "depth": depth,
        })

    _last_snapshot.update({"ts": now, "hwnd": hwnd, "title": title, "items": items, "has_secret": has_secret})
    return {"ok": True, "cached": False, "title": title, "has_secret": has_secret, "elements": items}


def screen_has_secret_field() -> bool:
    snap = desktop_elements(force=False)
    return bool(snap.get("has_secret"))


def _resolve_target(elem_id: int) -> tuple[dict[str, Any] | None, str | None]:
    items = _last_snapshot.get("items") or []
    match = next((it for it in items if it["id"] == int(elem_id)), None)
    if not match:
        return None, f"Elemento #{elem_id} não encontrado no snapshot atual."
    refreshed = desktop_elements(force=True)
    if not refreshed.get("ok"):
        return None, refreshed.get("error")
    moved = next(
        (it for it in refreshed["elements"] if it["name"] == match["name"] and it["type"] == match["type"]),
        None,
    )
    if not moved:
        return None, f"Elemento #{elem_id} desapareceu antes do clique."
    if abs(moved["x"] - match["x"]) > DRIFT_PX or abs(moved["y"] - match["y"]) > DRIFT_PX:
        return None, f"Elemento #{elem_id} deslocou mais de {DRIFT_PX}px; atualize o snapshot."
    return moved, None


def desktop_click(elem_id: int, confirmed: bool = False) -> dict[str, Any]:
    err = _win_guard()
    if err:
        return err
    target, reason = _resolve_target(elem_id)
    if reason or target is None:
        return {"ok": False, "error": reason}
    if _RISKY_LABEL_RE.search(target["name"]) and not confirmed:
        return {"ok": False, "needs_confirmation": True, "action": "desktop_click", "target": target}
    user32.SetCursorPos(int(target["x"]), int(target["y"]))
    user32.mouse_event(MOUSEEVENTF_LEFTDOWN, 0, 0, 0, 0)
    time.sleep(0.03)
    user32.mouse_event(MOUSEEVENTF_LEFTUP, 0, 0, 0, 0)
    return {"ok": True, "clicked": target["name"] or f"#{elem_id}", "x": target["x"], "y": target["y"]}


def desktop_point(x: int, y: int) -> dict[str, Any]:
    err = _win_guard()
    if err:
        return err
    user32.SetCursorPos(int(x), int(y))
    user32.mouse_event(MOUSEEVENTF_LEFTDOWN, 0, 0, 0, 0)
    time.sleep(0.03)
    user32.mouse_event(MOUSEEVENTF_LEFTUP, 0, 0, 0, 0)
    return {"ok": True, "x": int(x), "y": int(y)}


def desktop_scroll(clicks: int = -3) -> dict[str, Any]:
    err = _win_guard()
    if err:
        return err
    delta = int(clicks) * 120
    user32.mouse_event(MOUSEEVENTF_WHEEL, 0, 0, delta, 0)
    return {"ok": True, "delta": delta}


def desktop_drag(x1: int, y1: int, x2: int, y2: int, target_label: str = "", confirmed: bool = False) -> dict[str, Any]:
    err = _win_guard()
    if err:
        return err
    if _DROP_RISKY_RE.search(target_label or "") and not confirmed:
        return {"ok": False, "needs_confirmation": True, "action": "desktop_drag", "target": target_label}
    steps = 20
    user32.SetCursorPos(int(x1), int(y1))
    user32.mouse_event(MOUSEEVENTF_LEFTDOWN, 0, 0, 0, 0)
    try:
        for i in range(1, steps + 1):
            nx = int(x1 + (x2 - x1) * i / steps)
            ny = int(y1 + (y2 - y1) * i / steps)
            user32.SetCursorPos(nx, ny)
            time.sleep(0.012)
    finally:
        user32.mouse_event(MOUSEEVENTF_LEFTUP, 0, 0, 0, 0)
    return {"ok": True, "from": [x1, y1], "to": [x2, y2]}


def desktop_type(text: str) -> dict[str, Any]:
    err = _win_guard()
    if err:
        return err
    if len(text) > MAX_TYPE_CHARS:
        return {"ok": False, "error": f"Texto excede limite de {MAX_TYPE_CHARS} caracteres."}
    _, title = _foreground_info()
    auto = _load_uia()
    if auto is not None:
        _init_com_mta()
        focused = auto.GetFocusedControl()
        if focused and (
            getattr(focused, "IsPassword", False)
            or _SECRET_FIELD_RE.search(focused.Name or "")
        ):
            return {"ok": False, "error": "Escrita bloqueada em campo de senha ou segredo."}

    is_chat = bool(_CHAT_HINT_RE.search(title))
    delay = max(0, TYPE_DELAY_MS) / 1000.0
    for ch in text:
        if ch == "\n" and is_chat:
            _press_combo(["shift", "enter"])
        elif ch == "\n":
            _press_combo(["enter"])
        else:
            _send_unicode_char(ch)
        if delay:
            time.sleep(delay)
    return {"ok": True, "typed_chars": len(text)}


def desktop_keys(combo: str, confirmed: bool = False) -> dict[str, Any]:
    err = _win_guard()
    if err:
        return err
    keys = normalize_combo(combo)
    if not keys:
        return {"ok": False, "error": "Atalho vazio."}
    _, title = _foreground_info()
    enter_sends = _CHAT_HINT_RE.search(title) and keys in (["enter"], ["ctrl", "enter"])
    if (is_risky_combo(combo) or enter_sends) and not confirmed:
        return {"ok": False, "needs_confirmation": True, "action": "desktop_keys", "combo": "+".join(keys)}
    _press_combo(keys)
    return {"ok": True, "combo": "+".join(keys)}