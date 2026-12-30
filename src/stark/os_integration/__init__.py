"""Integracao com o sistema operacional usada pelas ferramentas do Stark."""

from __future__ import annotations

import sys

from stark.os_integration.base import (
    IS_LINUX,
    IS_MACOS,
    IS_WINDOWS,
    pasta_dados_padrao,
)

if IS_WINDOWS:
    from stark.os_integration.windows import (
        Window,
        acquire_single_instance,
        close_window,
        confirm_dialog,
        criar_evento_mostrar,
        esperar_mostrar,
        kill_process,
        list_windows,
        open_with_shell,
        show_message,
        sinalizar_mostrar,
    )
elif IS_MACOS:
    from stark.os_integration.macos import (
        Window,
        acquire_single_instance,
        close_window,
        confirm_dialog,
        criar_evento_mostrar,
        esperar_mostrar,
        kill_process,
        list_windows,
        open_with_shell,
        show_message,
        sinalizar_mostrar,
    )
elif IS_LINUX:
    from stark.os_integration.linux import (
        Window,
        acquire_single_instance,
        close_window,
        confirm_dialog,
        criar_evento_mostrar,
        esperar_mostrar,
        kill_process,
        list_windows,
        open_with_shell,
        show_message,
        sinalizar_mostrar,
    )
else:
    raise RuntimeError(f"Sistema operacional nao suportado: {sys.platform}")

__all__ = [
    "IS_LINUX",
    "IS_MACOS",
    "IS_WINDOWS",
    "Window",
    "acquire_single_instance",
    "close_window",
    "confirm_dialog",
    "criar_evento_mostrar",
    "esperar_mostrar",
    "kill_process",
    "list_windows",
    "open_with_shell",
    "pasta_dados_padrao",
    "show_message",
    "sinalizar_mostrar",
]
