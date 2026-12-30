"""Contrato comum e utilitarios multiplataforma para ``stark.os_integration``."""

from __future__ import annotations

import os
import sys
from collections.abc import Iterable
from pathlib import Path
from typing import Any, Protocol

IS_WINDOWS: bool = sys.platform == "win32"
IS_MACOS: bool = sys.platform == "darwin"
IS_LINUX: bool = sys.platform.startswith("linux")


def plataforma_atual() -> str:
    """Retorna ``'win32'``, ``'darwin'`` ou ``'linux'``."""
    if sys.platform == "win32":
        return "win32"
    if sys.platform == "darwin":
        return "darwin"
    if sys.platform.startswith("linux"):
        return "linux"
    return sys.platform


def pasta_dados_padrao() -> Path:
    r"""Pasta padrao de dados do usuario em cada sistema operacional.

    - Windows: ``%APPDATA%\Stark`` (fallback ``~/AppData/Roaming/Stark``)
    - macOS:   ``~/Library/Application Support/Stark``
    - Linux:   ``$XDG_CONFIG_HOME/stark`` (fallback ``~/.config/stark``)
    """
    if sys.platform == "win32":
        appdata = os.getenv("APPDATA", "").strip()
        base = Path(appdata) if appdata else Path.home() / "AppData" / "Roaming"
        return base / "Stark"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "Stark"
    xdg = os.getenv("XDG_CONFIG_HOME", "").strip()
    base = Path(xdg) if xdg else Path.home() / ".config"
    return base / "stark"


class OSIntegration(Protocol):
    """Interface minima esperada dos modulos windows.py, linux.py e macos.py."""

    def list_windows(self, excluded_processes: Iterable[str] = ()) -> list[Any]: ...
    def close_window(self, hwnd: int) -> None: ...
    def kill_process(self, image_name: str) -> bool: ...
    def confirm_dialog(
        self, title: str, message: str, timeout_s: float | None = None
    ) -> bool: ...
    def show_message(self, title: str, message: str) -> None: ...
    def open_with_shell(self, target: str | Path) -> None: ...
    def acquire_single_instance(self, name: str = "stark") -> bool: ...
    def criar_evento_mostrar(self) -> bool: ...
    def sinalizar_mostrar(self) -> bool: ...
    def esperar_mostrar(self, timeout_ms: int = 500) -> bool: ...
