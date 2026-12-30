"""Integracao com o sistema operacional macOS (osascript / AppKit)."""

from __future__ import annotations

from dataclasses import dataclass
import os
import re
import subprocess
import sys
import time
from collections.abc import Iterable
from pathlib import Path

from stark.os_integration.base import pasta_dados_padrao

IS_MACOS: bool = sys.platform == "darwin"
_TIMEOUT_S = 5.0
_LOCKS_ATIVOS: dict[str, object] = {}
_MAPA_JANELAS: dict[int, tuple[int, str]] = {}


@dataclass(frozen=True)
class Window:
    """Uma janela aberta (mesmo formato da versao Windows)."""

    process: str
    title: str
    hwnd: int  # id da janela X11 (inteiro), como o wmctrl mostra


def _rodar(
    comando: list[str], timeout: float = _TIMEOUT_S
) -> subprocess.CompletedProcess[str]:
    try:
        return subprocess.run(
            comando,
            capture_output=True,
            text=True,
            check=False,
            timeout=timeout,
        )
    except (OSError, subprocess.TimeoutExpired):
        return subprocess.CompletedProcess(comando, returncode=1, stdout="", stderr="")


def _pasta_dados() -> Path:
    pasta = pasta_dados_padrao()
    pasta.mkdir(parents=True, exist_ok=True)
    return pasta


def list_windows(excluded_processes: Iterable[str] = ()) -> list[Window]:
    """Lista janelas visiveis no macOS via System Events (exige permissao de Acessibilidade)."""
    if not IS_MACOS:
        return []
    excluidos = {p.lower().removesuffix(".exe") for p in excluded_processes if p}
    script = (
        'tell application "System Events"\n'
        "    set saida to {}\n"
        "    repeat with p in (every process whose background only is false)\n"
        "        set pName to name of p\n"
        "        set pId to unix id of p\n"
        "        try\n"
        "            repeat with w in (every window of p)\n"
        "                set wTitle to name of w\n"
        '                set end of saida to (pId as text) & "|||" & pName & "|||" & wTitle\n'
        "            end repeat\n"
        "        end try\n"
        "    end repeat\n"
        "    set AppleScript's text item delimiters to linefeed\n"
        "    return saida as text\n"
        "end tell"
    )
    res = _rodar(["osascript", "-e", script], timeout=8.0)
    if res.returncode != 0 or not res.stdout.strip():
        return []

    janelas: list[Window] = []
    novo_mapa: dict[int, tuple[int, str]] = {}
    for idx, linha in enumerate(res.stdout.splitlines(), start=1):
        if "|||" not in linha:
            continue
        pid_s, proc_nome, titulo = linha.split("|||", 2)
        if proc_nome.strip().lower() in excluidos:
            continue
        try:
            pid = int(pid_s.strip())
        except ValueError:
            continue
        hwnd = pid * 1000 + idx
        titulo = titulo.strip()
        proc_nome = proc_nome.strip()
        novo_mapa[hwnd] = (pid, titulo)
        janelas.append(Window(process=proc_nome, title=titulo, hwnd=hwnd))
    _MAPA_JANELAS.clear()
    _MAPA_JANELAS.update(novo_mapa)
    return janelas


def close_window(hwnd: int) -> None:
    """Tenta fechar uma janela de forma educada via AppleScript."""
    if not IS_MACOS:
        return
    alvo = _MAPA_JANELAS.get(hwnd)
    if not alvo:
        return
    pid, titulo = alvo
    script = (
        "on run argv\n"
        "    set alvoPid to (item 1 of argv) as integer\n"
        "    set alvoTit to item 2 of argv\n"
        '    tell application "System Events"\n'
        "        set p to first process whose unix id is alvoPid\n"
        "        try\n"
        "            set w to first window of p whose name is alvoTit\n"
        "            try\n"
        '                click (first button of w whose subrole is "AXCloseButton")\n'
        "            on error\n"
        "                tell w to close\n"
        "            end try\n"
        "        end try\n"
        "    end tell\n"
        "end run"
    )
    _rodar(["osascript", "-e", script, "--", str(pid), titulo], timeout=5.0)


def kill_process(image_name: str) -> bool:
    """Encerra processo pelo nome exato (sem diferenciar maiusculas)."""
    if not IS_MACOS or not image_name.strip():
        return False
    nome = image_name.strip().removesuffix(".exe")
    res = _rodar(["pkill", "-ix", nome], timeout=5.0)
    return res.returncode == 0


def confirm_dialog(title: str, message: str, timeout_s: float | None = None) -> bool:
    """Exibe dialogo de confirmacao nativo no macOS."""
    if not IS_MACOS:
        return False
    giving_up = ""
    timeout_cmd = 120.0
    if timeout_s is not None and timeout_s > 0:
        segs = max(1, round(timeout_s))
        giving_up = f" giving up after {segs}"
        timeout_cmd = float(segs + 10)
    script = (
        "on run argv\n"
        "    set r to display dialog (item 2 of argv) with title (item 1 of argv) "
        f'buttons {{"Cancelar", "OK"}} default button "OK"{giving_up}\n'
        '    if gave up of r then return "TIMEOUT"\n'
        "    return button returned of r\n"
        "end run"
    )
    res = _rodar(["osascript", "-e", script, "--", title, message], timeout=timeout_cmd)
    return res.returncode == 0 and res.stdout.strip() == "OK"


def show_message(title: str, message: str) -> None:
    """Exibe aviso nativo no macOS."""
    if not IS_MACOS:
        return
    script = (
        "on run argv\n"
        "    display dialog (item 2 of argv) with title (item 1 of argv) "
        'buttons {"OK"} default button "OK"\n'
        "end run"
    )
    _rodar(["osascript", "-e", script, "--", title, message], timeout=60.0)


def open_with_shell(target: str | Path) -> None:
    """Abre arquivo, pasta ou URL usando o comando ``open`` do macOS."""
    if not IS_MACOS:
        return
    subprocess.Popen(["open", str(target)], start_new_session=True)


def acquire_single_instance(name: str = "stark") -> bool:
    """Impede duas instancias simultaneas usando ``fcntl.flock``."""
    if not IS_MACOS:
        return True
    import fcntl

    seguro = re.sub(r"[^A-Za-z0-9_.-]+", "_", name).strip("_") or "stark"
    caminho = _pasta_dados() / f".{seguro}.lock"
    arq = caminho.open("a+", encoding="utf-8")
    try:
        fcntl.flock(arq.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        arq.close()
        return False
    _LOCKS_ATIVOS[seguro] = arq
    return True


def _caminho_sinal() -> Path:
    return _pasta_dados() / ".mostrar_stark"


def criar_evento_mostrar() -> bool:
    if not IS_MACOS:
        return False
    try:
        _pasta_dados()
        return True
    except OSError:
        return False


def sinalizar_mostrar() -> bool:
    if not IS_MACOS:
        return False
    try:
        _caminho_sinal().write_text(str(time.time()), encoding="utf-8")
        return True
    except OSError:
        return False


def esperar_mostrar(timeout_ms: int = 500) -> bool:
    if not IS_MACOS:
        return False
    sinal = _caminho_sinal()
    limite = time.monotonic() + max(0.0, timeout_ms / 1000.0)
    while True:
        if sinal.exists():
            try:
                sinal.unlink(missing_ok=True)
            except OSError:
                pass
            return True
        if time.monotonic() >= limite:
            return False
        time.sleep(0.05)


def bloquear_tela() -> bool:
    """Coloca a tela em repouso/bloqueio no macOS."""
    if not IS_MACOS:
        return False
    return _rodar(["pmset", "displaysleepnow"], timeout=5.0).returncode == 0


def ambiente_grafico() -> bool:
    return IS_MACOS and not bool(os.environ.get("SSH_TTY"))


def midia_atual() -> str | None:
    """Consulta Music ou Spotify em execucao via osascript."""
    if not IS_MACOS:
        return None
    for app in ("Spotify", "Music"):
        script = (
            f'if application "{app}" is running then\n'
            f'    tell application "{app}"\n'
            "        if player state is playing then\n"
            '            return (name of current track) & " - " & (artist of current track)\n'
            "        end if\n"
            "    end tell\n"
            "end if\n"
            'return ""'
        )
        res = _rodar(["osascript", "-e", script], timeout=3.0)
        if res.returncode == 0 and res.stdout.strip():
            return res.stdout.strip()
    return None


def comando_midia(acao: str) -> bool:
    """acao: ``'play-pause'``, ``'next'`` ou ``'previous'``."""
    mapa = {"play-pause": "playpause", "next": "next track", "previous": "previous track"}
    cmd = mapa.get(acao)
    if not IS_MACOS or not cmd:
        return False
    for app in ("Spotify", "Music"):
        script = (
            f'if application "{app}" is running then\n'
            f'    tell application "{app}" to {cmd}\n'
            '    return "OK"\n'
            "end if\n"
            'return ""'
        )
        res = _rodar(["osascript", "-e", script], timeout=3.0)
        if res.returncode == 0 and res.stdout.strip() == "OK":
            return True
    return False


def ajustar_volume(delta_percent: int) -> bool:
    """Ajusta o volume de saida em porcentagem relativa."""
    if not IS_MACOS:
        return False
    script = (
        f"set cur to output volume of (get volume settings)\n"
        f"set novo to cur + ({int(delta_percent)})\n"
        "if novo < 0 then set novo to 0\n"
        "if novo > 100 then set novo to 100\n"
        "set volume output volume novo"
    )
    return _rodar(["osascript", "-e", script], timeout=3.0).returncode == 0


def alternar_mudo() -> bool:
    """Alterna o mudo da saida de audio no macOS."""
    if not IS_MACOS:
        return False
    script = (
        "set m to output muted of (get volume settings)\n"
        "set volume output muted (not m)"
    )
    return _rodar(["osascript", "-e", script], timeout=3.0).returncode == 0
