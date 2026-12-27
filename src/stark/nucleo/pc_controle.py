from __future__ import annotations

import ctypes
import os
import re
import subprocess
import unicodedata
from datetime import datetime
from pathlib import Path
from typing import Any

CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0

KEYEVENTF_KEYUP = 0x0002
WM_CLOSE = 0x0010
SW_MAXIMIZE = 3
SW_MINIMIZE = 6
SW_RESTORE = 9

VK_VOLUME_MUTE = 0xAD
VK_VOLUME_DOWN = 0xAE
VK_VOLUME_UP = 0xAF
VK_MEDIA_NEXT_TRACK = 0xB0
VK_MEDIA_PREV_TRACK = 0xB1
VK_MEDIA_STOP = 0xB2
VK_MEDIA_PLAY_PAUSE = 0xB3
VK_LWIN = 0x5B
VK_MENU = 0x12
VK_TAB = 0x09
VK_D = 0x44


def _normalizar(texto: str) -> str:
    limpo = unicodedata.normalize("NFKD", texto or "").encode("ascii", "ignore").decode("ascii")
    limpo = re.sub(r"[^a-z0-9\s]+", " ", limpo.lower())
    return re.sub(r"\s+", " ", limpo).strip()


def _user32() -> Any:
    if os.name != "nt":
        return None
    u32 = ctypes.windll.user32
    u32.GetForegroundWindow.restype = ctypes.c_void_p
    u32.ShowWindow.argtypes = [ctypes.c_void_p, ctypes.c_int]
    u32.ShowWindow.restype = ctypes.c_bool
    u32.SetForegroundWindow.argtypes = [ctypes.c_void_p]
    u32.SetForegroundWindow.restype = ctypes.c_bool
    u32.PostMessageW.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_void_p, ctypes.c_void_p]
    u32.PostMessageW.restype = ctypes.c_bool
    u32.IsWindowVisible.argtypes = [ctypes.c_void_p]
    u32.IsWindowVisible.restype = ctypes.c_bool
    u32.GetWindowTextLengthW.argtypes = [ctypes.c_void_p]
    u32.GetWindowTextLengthW.restype = ctypes.c_int
    u32.GetWindowTextW.argtypes = [ctypes.c_void_p, ctypes.c_wchar_p, ctypes.c_int]
    u32.GetWindowTextW.restype = ctypes.c_int
    u32.GetWindowThreadProcessId.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_ulong)]
    u32.GetWindowThreadProcessId.restype = ctypes.c_ulong
    return u32


class ControlePC:
    """Controle seguro do Windows sem dependências externas (volume, mídia, janelas, pastas, print)."""

    def _pressionar_tecla(self, vk: int, vezes: int = 1) -> bool:
        u32 = _user32()
        if u32 is None:
            return False
        for _ in range(max(1, min(int(vezes), 50))):
            u32.keybd_event(vk, 0, 0, 0)
            u32.keybd_event(vk, 0, KEYEVENTF_KEYUP, 0)
        return True

    def _atalho_duplo(self, vk_mod: int, vk_tecla: int) -> bool:
        u32 = _user32()
        if u32 is None:
            return False
        u32.keybd_event(vk_mod, 0, 0, 0)
        u32.keybd_event(vk_tecla, 0, 0, 0)
        u32.keybd_event(vk_tecla, 0, KEYEVENTF_KEYUP, 0)
        u32.keybd_event(vk_mod, 0, KEYEVENTF_KEYUP, 0)
        return True

    def volume_mais(self, passos: int = 5) -> tuple[bool, str]:
        if not self._pressionar_tecla(VK_VOLUME_UP, passos):
            return False, "Controle de volume disponível apenas no Windows."
        return True, f"Volume aumentado (~{max(1, min(passos, 50)) * 2}%)."

    def volume_menos(self, passos: int = 5) -> tuple[bool, str]:
        if not self._pressionar_tecla(VK_VOLUME_DOWN, passos):
            return False, "Controle de volume disponível apenas no Windows."
        return True, f"Volume reduzido (~{max(1, min(passos, 50)) * 2}%)."

    def volume_mudo(self) -> tuple[bool, str]:
        if not self._pressionar_tecla(VK_VOLUME_MUTE, 1):
            return False, "Controle de áudio disponível apenas no Windows."
        return True, "Áudio do PC alternado (mudo / som)."

    def media_play_pause(self) -> tuple[bool, str]:
        if not self._pressionar_tecla(VK_MEDIA_PLAY_PAUSE, 1):
            return False, "Controle de mídia disponível apenas no Windows."
        return True, "Comando play/pause enviado."

    def media_proxima(self) -> tuple[bool, str]:
        if not self._pressionar_tecla(VK_MEDIA_NEXT_TRACK, 1):
            return False, "Controle de mídia disponível apenas no Windows."
        return True, "Avançando para a próxima faixa."

    def media_anterior(self) -> tuple[bool, str]:
        if not self._pressionar_tecla(VK_MEDIA_PREV_TRACK, 1):
            return False, "Controle de mídia disponível apenas no Windows."
        return True, "Voltando para a faixa anterior."

    def media_parar(self) -> tuple[bool, str]:
        if not self._pressionar_tecla(VK_MEDIA_STOP, 1):
            return False, "Controle de mídia disponível apenas no Windows."
        return True, "Reprodução de mídia interrompida."

    def minimizar_tudo(self) -> tuple[bool, str]:
        if not self._atalho_duplo(VK_LWIN, VK_D):
            return False, "Disponível apenas no Windows."
        return True, "Área de trabalho exibida (janelas minimizadas)."

    def alternar_janela(self) -> tuple[bool, str]:
        if not self._atalho_duplo(VK_MENU, VK_TAB):
            return False, "Disponível apenas no Windows."
        return True, "Alternando para a próxima janela."

    def minimizar_janela_ativa(self) -> tuple[bool, str]:
        u32 = _user32()
        if u32 is None:
            return False, "Disponível apenas no Windows."
        hwnd = u32.GetForegroundWindow()
        if not hwnd:
            return False, "Nenhuma janela ativa encontrada."
        u32.ShowWindow(hwnd, SW_MINIMIZE)
        return True, "Janela ativa minimizada."

    def maximizar_janela_ativa(self) -> tuple[bool, str]:
        u32 = _user32()
        if u32 is None:
            return False, "Disponível apenas no Windows."
        hwnd = u32.GetForegroundWindow()
        if not hwnd:
            return False, "Nenhuma janela ativa encontrada."
        u32.ShowWindow(hwnd, SW_MAXIMIZE)
        return True, "Janela ativa maximizada."

    def fechar_janela_ativa(self) -> tuple[bool, str]:
        u32 = _user32()
        if u32 is None:
            return False, "Disponível apenas no Windows."
        hwnd = u32.GetForegroundWindow()
        if not hwnd:
            return False, "Nenhuma janela ativa encontrada."
        pid = ctypes.c_ulong(0)
        u32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if pid.value == os.getpid():
            return False, "A janela em foco é do próprio Stark; por segurança use 'fechar chat' ou 'fechar olho de deus'."
        u32.PostMessageW(hwnd, WM_CLOSE, 0, 0)
        return True, "Pedido de fechamento enviado à janela ativa."

    def bloquear_pc(self) -> tuple[bool, str]:
        u32 = _user32()
        if u32 is None:
            return False, "Disponível apenas no Windows."
        ok = bool(u32.LockWorkStation())
        return ok, "Estação bloqueada." if ok else "Não foi possível bloquear a tela."

    def listar_janelas(self) -> list[dict[str, Any]]:
        u32 = _user32()
        if u32 is None:
            return []
        janelas: list[dict[str, Any]] = []
        ignorar = {"program manager", "windows input experience", "settings", "microsoft text input application"}
        proc_type = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)

        def _cb(hwnd: int, _lparam: int) -> bool:
            if not u32.IsWindowVisible(hwnd):
                return True
            tam = u32.GetWindowTextLengthW(hwnd)
            if tam <= 0:
                return True
            buf = ctypes.create_unicode_buffer(tam + 1)
            u32.GetWindowTextW(hwnd, buf, tam + 1)
            titulo = buf.value.strip()
            if not titulo or titulo.lower() in ignorar:
                return True
            pid = ctypes.c_ulong(0)
            u32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            janelas.append({"hwnd": int(hwnd), "titulo": titulo, "pid": int(pid.value)})
            return True

        u32.EnumWindows(proc_type(_cb), 0)
        return janelas

    def focar_janela(self, termo: str) -> tuple[bool, str]:
        q = _normalizar(termo)
        if not q:
            return False, "Informe qual janela deseja focar."
        u32 = _user32()
        if u32 is None:
            return False, "Disponível apenas no Windows."
        for j in self.listar_janelas():
            if q in _normalizar(str(j["titulo"])):
                hwnd = ctypes.c_void_p(int(j["hwnd"]))
                u32.ShowWindow(hwnd, SW_RESTORE)
                u32.SetForegroundWindow(hwnd)
                return True, f"Janela em foco: {j['titulo']}."
        return False, f"Nenhuma janela aberta corresponde a '{termo}'."

    def abrir_pasta(self, nome_pasta: str) -> tuple[bool, str]:
        home = Path.home()
        local = Path(os.environ.get("LOCALAPPDATA") or (home / "AppData" / "Local")) / "Stark"
        mapa: dict[str, tuple[str, Path]] = {
            "downloads": ("Downloads", home / "Downloads"),
            "download": ("Downloads", home / "Downloads"),
            "documentos": ("Documentos", home / "Documents"),
            "documents": ("Documentos", home / "Documents"),
            "desktop": ("Área de Trabalho", home / "Desktop"),
            "area de trabalho": ("Área de Trabalho", home / "Desktop"),
            "imagens": ("Imagens", home / "Pictures"),
            "fotos": ("Imagens", home / "Pictures"),
            "prints": ("Prints do Stark", home / "Pictures" / "Stark_Prints"),
            "videos": ("Vídeos", home / "Videos"),
            "musicas": ("Músicas", home / "Music"),
            "stark": ("Dados do Stark", local),
            "pasta do stark": ("Dados do Stark", local),
            "projeto": ("Pasta do Projeto", Path.cwd()),
        }
        q = _normalizar(nome_pasta)
        alvo: tuple[str, Path] | None = None
        for chave, info in mapa.items():
            if chave == q or chave in q:
                alvo = info
                break
        if alvo is None:
            return False, f"Pasta '{nome_pasta}' não reconhecida."
        rotulo, caminho = alvo
        if rotulo in ("Prints do Stark", "Dados do Stark"):
            caminho.mkdir(parents=True, exist_ok=True)
        if not caminho.exists():
            return False, f"Pasta {rotulo} não encontrada em {caminho}."
        if os.name == "nt":
            os.startfile(str(caminho))
            return True, f"Abrindo pasta {rotulo}."
        return False, "Abertura de pastas configurada apenas para Windows."

    def tirar_print_fallback(self) -> tuple[bool, str]:
        if os.name != "nt":
            return False, "Captura de tela configurada apenas para Windows."
        pasta = Path.home() / "Pictures" / "Stark_Prints"
        pasta.mkdir(parents=True, exist_ok=True)
        arq = pasta / f"stark_print_{datetime.now().strftime('%Y%m%d_%H%M%S')}.png"
        arq_ps = str(arq).replace("'", "''")
        ps = (
            "Add-Type -AssemblyName System.Windows.Forms,System.Drawing; "
            "$b = [System.Windows.Forms.SystemInformation]::VirtualScreen; "
            "$bmp = New-Object System.Drawing.Bitmap $b.Width, $b.Height; "
            "$g = [System.Drawing.Graphics]::FromImage($bmp); "
            "$g.CopyFromScreen($b.Left, $b.Top, 0, 0, $bmp.Size); "
            f"$bmp.Save('{arq_ps}', [System.Drawing.Imaging.ImageFormat]::Png); "
            "$g.Dispose(); $bmp.Dispose();"
        )
        try:
            res = subprocess.run(
                ["powershell", "-NoProfile", "-Command", ps],
                capture_output=True,
                text=True,
                timeout=10.0,
                creationflags=CREATE_NO_WINDOW,
            )
            if res.returncode == 0 and arq.exists():
                return True, f"Print salvo em {arq}."
            return False, f"Falha ao capturar tela: {res.stderr.strip()}"
        except Exception as exc:
            return False, f"Erro ao tirar print: {exc}"