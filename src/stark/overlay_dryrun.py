"""Overlay visual click-through para o modo dry run de apontar_na_tela.

Executa em subprocesso Tkinter isolado (sem conflitar com PyQt6 ou threads de
voz), nao rouba foco da janela alvo e fecha sozinho ou no Esc 2x.
"""

from __future__ import annotations

import atexit
import json
import logging
import os
import shutil
import subprocess
import sys
import threading

logger = logging.getLogger(__name__)

_lock = threading.Lock()
_proc_ativo: subprocess.Popen[bytes] | None = None
_hooks_registrados = False

_SCRIPT_OVERLAY = """
import ctypes
import json
import sys
import tkinter as tk

try:
    ctypes.windll.shcore.SetProcessDpiAwareness(2)
except Exception:
    try:
        ctypes.windll.user32.SetProcessDPIAware()
    except Exception:
        pass

dados = json.loads(sys.argv[1])
left = int(dados["left"])
top = int(dados["top"])
right = int(dados["right"])
bottom = int(dados["bottom"])
cx = int(dados["cx"])
cy = int(dados["cy"])
label = str(dados.get("label") or "alvo")[:44]
dur_ms = max(600, int(float(dados.get("duracao_s", 3.5)) * 1000))
cor = str(dados.get("cor") or "#00F0FF")

u32 = ctypes.windll.user32
u32.GetParent.argtypes = [ctypes.c_void_p]
u32.GetParent.restype = ctypes.c_void_p
u32.GetWindowLongW.argtypes = [ctypes.c_void_p, ctypes.c_int]
u32.GetWindowLongW.restype = ctypes.c_int
u32.SetWindowLongW.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_int]
u32.SetWindowLongW.restype = ctypes.c_int

vx = int(u32.GetSystemMetrics(76))
vy = int(u32.GetSystemMetrics(77))
vw = int(u32.GetSystemMetrics(78)) or int(u32.GetSystemMetrics(0)) or 1920
vh = int(u32.GetSystemMetrics(79)) or int(u32.GetSystemMetrics(1)) or 1080

pad_l, pad_r, pad_t, pad_b = 140, 280, 56, 56
wx = max(vx, min(left, cx) - pad_l)
wy = max(vy, min(top, cy) - pad_t)
wr = min(vx + vw, max(right, cx) + pad_r)
wb = min(vy + vh, max(bottom, cy) + pad_b)
ww = max(120, wr - wx)
wh = max(90, wb - wy)

lx1, ly1 = left - wx, top - wy
lx2, ly2 = right - wx, bottom - wy
pcx, pcy = cx - wx, cy - wy

CHROMA = "#010203"
root = tk.Tk()
root.overrideredirect(True)
root.attributes("-topmost", True)
root.configure(bg=CHROMA)
try:
    root.attributes("-transparentcolor", CHROMA)
except Exception:
    pass
root.geometry(f"{ww}x{wh}+{wx}+{wy}")

cv = tk.Canvas(root, width=ww, height=wh, bg=CHROMA, highlightthickness=0, bd=0)
cv.pack(fill="both", expand=True)

# Caixa principal + cantos estilo HUD
cv.create_rectangle(lx1, ly1, lx2, ly2, outline=cor, width=2)
c_len = max(8, min(18, (lx2 - lx1) // 3, (ly2 - ly1) // 3))
for (x0, y0, dx, dy) in (
    (lx1, ly1, c_len, c_len),
    (lx2, ly1, -c_len, c_len),
    (lx1, ly2, c_len, -c_len),
    (lx2, ly2, -c_len, -c_len),
):
    cv.create_line(x0, y0, x0 + dx, y0, fill="#FFFFFF", width=3)
    cv.create_line(x0, y0, x0, y0 + dy, fill="#FFFFFF", width=3)

# Mira central
r = 10
cv.create_oval(pcx - r, pcy - r, pcx + r, pcy + r, outline="#FFFFFF", width=3)
cv.create_oval(pcx - r, pcy - r, pcx + r, pcy + r, outline=cor, width=2)
cv.create_line(pcx - r - 6, pcy, pcx - 3, pcy, fill=cor, width=2)
cv.create_line(pcx + 3, pcy, pcx + r + 6, pcy, fill=cor, width=2)
cv.create_line(pcx, pcy - r - 6, pcx, pcy - 3, fill=cor, width=2)
cv.create_line(pcx, pcy + 3, pcx, pcy + r + 6, fill=cor, width=2)
cv.create_oval(pcx - 2, pcy - 2, pcx + 2, pcy + 2, fill="#FF3250", outline="#FF3250")

# Etiqueta compacta ajustada aos limites da janela
texto = f"DRY RUN  |  {label}  ({cx},{cy})"
tx_y = max(14, ly1 - 18) if ly1 >= 34 else min(wh - 16, ly2 + 18)
tid = cv.create_text(
    max(10, lx1), tx_y, text=texto, fill="#E8FCFF", font=("Segoe UI", 9, "bold"), anchor="w"
)
bbox = cv.bbox(tid)
if bbox:
    bx1, by1, bx2, by2 = bbox
    pad_x, pad_y = 6, 3
    shift_x = 0
    if bx2 + pad_x > ww - 4:
        shift_x = (ww - 4) - (bx2 + pad_x)
    if bx1 + shift_x - pad_x < 4:
        shift_x = 4 - (bx1 - pad_x)
    shift_y = 0
    if by2 + pad_y > wh - 4:
        shift_y = (wh - 4) - (by2 + pad_y)
    if by1 + shift_y - pad_y < 4:
        shift_y = 4 - (by1 - pad_y)
    if shift_x or shift_y:
        cv.move(tid, shift_x, shift_y)
        bx1, by1, bx2, by2 = cv.bbox(tid)
    rid = cv.create_rectangle(
        bx1 - pad_x, by1 - pad_y, bx2 + pad_x, by2 + pad_y, fill="#061422", outline=cor, width=1
    )
    cv.tag_lower(rid, tid)

root.update_idletasks()
wid = root.winfo_id()
parent = u32.GetParent(ctypes.c_void_p(wid))
hwnd = parent or wid
GWL_EXSTYLE = -20
WS_EX_LAYERED = 0x00080000
WS_EX_TRANSPARENT = 0x00000020
WS_EX_TOOLWINDOW = 0x00000080
WS_EX_NOACTIVATE = 0x08000000
estilo = u32.GetWindowLongW(ctypes.c_void_p(hwnd), GWL_EXSTYLE)
u32.SetWindowLongW(
    ctypes.c_void_p(hwnd),
    GWL_EXSTYLE,
    estilo | WS_EX_LAYERED | WS_EX_TRANSPARENT | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE,
)

root.after(dur_ms, root.destroy)
root.mainloop()
"""


def _garantir_hooks() -> None:
    global _hooks_registrados
    with _lock:
        if _hooks_registrados:
            return
        _hooks_registrados = True
    atexit.register(fechar_overlay)
    try:
        from stark import emergencia

        emergencia.registrar_callback(lambda _motivo: fechar_overlay())
    except Exception:  # noqa: BLE001
        pass


def fechar_overlay() -> None:
    """Encerra imediatamente o overlay visual ativo, se houver."""
    global _proc_ativo
    with _lock:
        proc = _proc_ativo
        _proc_ativo = None
    if proc is None or proc.poll() is not None:
        return
    try:
        proc.terminate()
        proc.wait(timeout=0.5)
    except Exception:  # noqa: BLE001
        try:
            proc.kill()
        except Exception:  # noqa: BLE001
            pass


def _python_exec() -> str | None:
    if getattr(sys, "frozen", False):
        return shutil.which("python") or shutil.which("py")
    return sys.executable


def mostrar_alvo(
    left: int,
    top: int,
    right: int,
    bottom: int,
    cx: int,
    cy: int,
    label: str,
    *,
    duracao_s: float = 3.5,
    cor: str = "#00F0FF",
) -> bool:
    """Exibe o destaque visual do alvo sem clicar nem mover o mouse."""
    global _proc_ativo
    if sys.platform != "win32" or os.getenv("PYTEST_CURRENT_TEST"):
        return False
    py_exec = _python_exec()
    if not py_exec:
        return False

    _garantir_hooks()
    fechar_overlay()

    payload = json.dumps(
        {
            "left": int(left),
            "top": int(top),
            "right": int(right),
            "bottom": int(bottom),
            "cx": int(cx),
            "cy": int(cy),
            "label": str(label or "alvo"),
            "duracao_s": float(duracao_s),
            "cor": cor,
        },
        ensure_ascii=False,
    )
    flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
    try:
        proc = subprocess.Popen(
            [py_exec, "-c", _SCRIPT_OVERLAY, payload],
            creationflags=flags,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
    except Exception:  # noqa: BLE001
        logger.debug("falha ao abrir overlay de dry run", exc_info=True)
        return False

    with _lock:
        _proc_ativo = proc
    return True
