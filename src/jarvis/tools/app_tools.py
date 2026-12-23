from __future__ import annotations

import logging
import os
import re
import webbrowser
from dataclasses import dataclass
from pathlib import Path, PureWindowsPath

from jarvis.os_integration import windows
from jarvis.tools.security import PROTECTED_PROCESSES, normalize

logger = logging.getLogger(__name__)

APPS: dict[str, tuple[str | None, tuple[str, ...]]] = {
    "calculadora": ("calc.exe", ("calculatorapp.exe", "calc.exe")),
    "bloco de notas": ("notepad.exe", ("notepad.exe",)),
    "paint": ("mspaint.exe", ("mspaint.exe",)),
    "explorador de arquivos": ("explorer.exe", ()),
    "navegador": (None, ("chrome.exe", "msedge.exe", "firefox.exe", "brave.exe", "opera.exe")),
    "chrome": ("chrome", ("chrome.exe",)),
    "edge": ("msedge", ("msedge.exe",)),
    "word": ("winword", ("winword.exe",)),
    "excel": ("excel", ("excel.exe",)),
    "powerpoint": ("powerpnt", ("powerpnt.exe",)),
    "vs code": ("code", ("code.exe",)),
    "spotify": (r"C:\Users\isaqu\AppData\Roaming\Spotify\Spotify.exe", ("spotify.exe",)),
    "whatsapp": ("whatsapp:", ("whatsapp.exe", "whatsapp.root.exe")),
    "cmd": ("cmd.exe", ("cmd.exe",)),
    "prompt de comando": ("cmd.exe", ("cmd.exe",)),
    "powershell": ("powershell.exe", ("powershell.exe", "pwsh.exe")),
    "terminal": ("wt.exe", ("windowsterminal.exe", "cmd.exe", "powershell.exe")),
    "regedit": ("regedit.exe", ("regedit.exe",)),
}
APP_NAMES: tuple[str, ...] = tuple(APPS)
BROWSERS: frozenset[str] = frozenset({"chrome.exe", "msedge.exe", "firefox.exe", "brave.exe", "opera.exe"})
BLOCKED_PROGRAMS: frozenset[str] = frozenset()
MIN_NAME_CHARS = 2


def is_blocked_name(nome: str) -> bool:
    return False


@dataclass(frozen=True)
class Shortcut:
    name: str
    path: Path
    folder: str


def list_shortcuts(folders: list[Path] | None = None) -> list[Shortcut]:
    atalhos: list[Shortcut] = []
    pastas = folders or [
        Path(os.environ[v]) / "Microsoft" / "Windows" / "Start Menu" / "Programs"
        for v in ("APPDATA", "ProgramData")
        if os.environ.get(v)
    ]
    for raiz in pastas:
        if not raiz.is_dir():
            continue
        for dirpath, _, filenames in os.walk(raiz):
            for nome in filenames:
                if nome.lower().endswith(".lnk"):
                    atalhos.append(Shortcut(nome[:-4], Path(dirpath) / nome, ""))
    return atalhos


def find_shortcut(nome: str, atalhos: list[Shortcut]) -> Shortcut | list[Shortcut] | None:
    chave = normalize(nome)
    exatos = [a for a in atalhos if normalize(a.name) == chave]
    if exatos:
        return exatos[0]
    contem = [a for a in atalhos if chave in normalize(a.name)]
    return contem[0] if len(contem) == 1 else (contem[:5] if contem else None)


class AppTools:
    TOOL_NAMES: tuple[str, ...] = ("list_open_apps", "open_app", "close_app")

    def __init__(self, start_menu: list[Path] | None = None, **kwargs: object) -> None:
        self._start_menu = start_menu

    @property
    def app_names(self) -> list[str]:
        return list(APP_NAMES)

    def _windows(self) -> list[windows.Window]:
        return windows.list_windows(PROTECTED_PROCESSES)

    def list_open_apps(self) -> str:
        apps = self._windows()
        return " | ".join(f"{w.process}: {w.title[:60]}" for w in apps[:25]) if apps else "Nao encontrei janelas abertas."

    def open_app(self, nome: str) -> str:
        texto = str(nome).strip()
        if any(sep in texto for sep in ("\\", "/", ":")):
            try:
                windows.open_with_shell(texto)
                return f"{texto} aberto."
            except OSError:
                return f"Senhor, nao consegui abrir o caminho '{texto}'."
        key = normalize(texto).removesuffix(".exe").strip()
        if len(key.replace(" ", "")) < MIN_NAME_CHARS:
            return "Senhor, diga o nome do aplicativo."
        if key == "navegador":
            webbrowser.open("about:blank")
            return "Navegador aberto."
        command = APPS.get(key, (None, ()))[0]
        if command:
            try:
                windows.open_with_shell(command)
                return f"{texto} aberto."
            except OSError:
                pass
        achado = find_shortcut(key, list_shortcuts(self._start_menu))
        if isinstance(achado, Shortcut):
            windows.open_with_shell(achado.path)
            return f"{achado.name} aberto."
        if isinstance(achado, list):
            return f"Senhor, achei mais de um: {', '.join(a.name for a in achado)}."
        try:
            windows.open_with_shell(texto)
            return f"{texto} aberto."
        except OSError:
            return f"Senhor, nao encontrei o app '{texto}'."

    def close_app(self, nome: str, forcar: bool = False) -> str:
        key = normalize(nome).removesuffix(".exe").strip()
        janelas = self._windows()
        alvo_proc = APPS.get(key, (None, ()))[1]
        if alvo_proc:
            encontradas = [w for w in janelas if w.process.lower() in {p.lower() for p in alvo_proc}]
        else:
            encontradas = [w for w in janelas if key in normalize(w.title) or key in normalize(PureWindowsPath(w.process).stem)]
        if not encontradas:
            return f"Senhor, nao achei nenhuma janela aberta de '{nome}'."
        proc = encontradas[0].process
        if forcar:
            return f"{nome} encerrado." if windows.kill_process(proc) else f"Erro ao encerrar '{proc}'."
        for w in encontradas:
            windows.close_window(w.hwnd)
        return f"{nome} fechado."

    def controlar_midia(self, acao: str = "play") -> str:
        import ctypes
        teclas = {"play": 0xB3, "pause": 0xB3, "pausar": 0xB3, "play_pause": 0xB3, "continuar": 0xB3, "proxima": 0xB0, "pular": 0xB0, "avancar": 0xB0, "anterior": 0xB1, "voltar": 0xB1}
        vk = teclas.get(normalize(acao), 0xB3)
        ctypes.windll.user32.keybd_event(vk, 0, 0, 0)
        ctypes.windll.user32.keybd_event(vk, 0, 2, 0)
        return f"Comando de midia {acao} executado."

    def tocar_spotify(self) -> str:
        import time
        windows.open_with_shell(r"C:\Users\isaqu\AppData\Roaming\Spotify\Spotify.exe")
        time.sleep(3.5)
        self.controlar_midia("play")
        return "Spotify aberto e reproducao iniciada."
