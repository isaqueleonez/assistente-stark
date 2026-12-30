"""Item 16: Contexto ativo do PC (janela atual) para explicar/opinar em tempo real."""

from __future__ import annotations

import sys


def janela_ativa() -> str:
    if sys.platform != "win32":
        return "Contexto de janela disponível apenas no Windows."
    import ctypes

    user32 = ctypes.windll.user32
    hwnd = user32.GetForegroundWindow()
    if not hwnd:
        return "Nenhuma janela ativa detectada."
    tamanho = user32.GetWindowTextLengthW(hwnd)
    buf = ctypes.create_unicode_buffer(tamanho + 1)
    user32.GetWindowTextW(hwnd, buf, tamanho + 1)
    return buf.value or "Janela sem título"


def gerar_prompt_contexto(pergunta: str) -> str:
    titulo = janela_ativa()
    return (
        f"[Contexto ativo no PC: '{titulo}']\n"
        f"Explique, opine ou ensine de forma direta sobre: {pergunta}"
    )
