import time
import re
import logging
import os
import shutil
import sys
from pathlib import Path
from dotenv import load_dotenv

def _pasta_dados_sistema() -> Path:
    """Pasta padrao de dados alinhada com stark.os_integration.base."""
    if sys.platform == "win32":
        appdata = os.environ.get("APPDATA", "").strip()
        return (Path(appdata) if appdata else Path.home() / "AppData" / "Roaming") / "Stark"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "Stark"
    xdg = os.environ.get("XDG_CONFIG_HOME", "").strip()
    return (Path(xdg) if xdg else Path.home() / ".config") / "stark"


PASTA_DADOS_STARK = _pasta_dados_sistema()
PASTA_DADOS_STARK.mkdir(parents=True, exist_ok=True)

ARQUIVO_ENV = PASTA_DADOS_STARK / ".env"
ARQUIVO_LOG = PASTA_DADOS_STARK / "stark.log"

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    handlers=[
        logging.FileHandler(ARQUIVO_LOG, encoding="utf-8"),
        logging.StreamHandler(sys.stdout),
    ],
)
logger = logging.getLogger("Stark")

def carregar_configuracao_env():
    if getattr(sys, "frozen", False):
        pasta_base = Path(sys.executable).resolve().parent
    else:
        pasta_base = Path(__file__).resolve().parent

    env_local = pasta_base / ".env"

    if not ARQUIVO_ENV.exists() and env_local.exists():
        try:
            shutil.copy2(env_local, ARQUIVO_ENV)
            logger.info("Arquivo .env copiado automaticamente para %s", ARQUIVO_ENV)
        except Exception as e:
            logger.warning("Nao foi possivel copiar o .env para AppData: %s", e)

    if ARQUIVO_ENV.exists():
        load_dotenv(dotenv_path=ARQUIVO_ENV, override=True)
        logger.info("Configuracao carregada de: %s", ARQUIVO_ENV)
    elif env_local.exists():
        load_dotenv(dotenv_path=env_local, override=True)
        logger.info("Configuracao carregada de (local): %s", env_local)
    else:
        logger.warning("Nenhum arquivo .env encontrado em %s ou %s", ARQUIVO_ENV, env_local)

carregar_configuracao_env()

from pathlib import Path
import sys
import os
import json
import runpy
import subprocess
import datetime
import math
import calendar
import ctypes
import asyncio
import psutil
import requests
import threading
import webbrowser
import tempfile
from PyQt6.QtCore import Qt, QTimer, QPropertyAnimation, QRect, QEasingCurve, QPointF, QObject, pyqtSignal
from PyQt6.QtGui import QMovie, QPixmap, QColor, QPainter, QBrush, QPen, QRadialGradient, QPolygonF
from PyQt6.QtWidgets import (
    QApplication, QWidget, QLabel, QPushButton, QHBoxLayout, QVBoxLayout,
    QStackedWidget, QFrame, QProgressBar, QSlider, QGridLayout,
    QInputDialog, QCheckBox, QScrollArea, QMessageBox,
    QDialog, QComboBox, QLineEdit
)

try:
    import screen_brightness_control as sbc
    TEM_SBC = True
except Exception:
    TEM_SBC = False

try:
    from winsdk.windows.media.control import GlobalSystemMediaTransportControlsSessionManager as MediaManager
    TEM_WINSDK = True
except Exception:
    TEM_WINSDK = False


def obter_pasta_base():
    """Retorna a pasta real do projeto ou a pasta onde o Stark.exe está instalado."""
    if getattr(sys, "frozen", False):
        return os.path.dirname(sys.executable)
    return os.path.dirname(os.path.abspath(__file__))


def obter_pasta_dados():
    """Retorna uma pasta gravável pelo usuário mesmo quando instalado em Program Files."""
    if getattr(sys, "frozen", False):
        pasta = str(PASTA_DADOS_STARK)
        os.makedirs(pasta, exist_ok=True)
        return pasta
    return os.path.dirname(os.path.abspath(__file__))


# ==========================================================
# CONFIGURAÇÕES GERAISF
# ==========================================================
def _ler_versao():
    candidatos = []
    if hasattr(sys, "_MEIPASS"):
        candidatos.append(os.path.join(sys._MEIPASS, "VERSION"))
    if getattr(sys, "frozen", False):
        candidatos.append(os.path.join(os.path.dirname(sys.executable), "VERSION"))
    candidatos.append(os.path.join(os.path.dirname(os.path.abspath(__file__)), "VERSION"))
    candidatos.append(os.path.join(os.getcwd(), "VERSION"))

    for caminho in candidatos:
        try:
            if os.path.isfile(caminho):
                with open(caminho, "r", encoding="utf-8-sig") as f:
                    v = f.read().strip().lstrip("\ufeff").lstrip("vV")
                    if v:
                        return v
        except Exception:
            continue
    return "0.0.0"


VERSAO_ATUAL = "2.0.27"
REPO_GITHUB = "isaqueleonez/assistente-stark"
URL_RELEASES_API = f"https://api.github.com/repos/{REPO_GITHUB}/releases/latest"

def _buscar_release_mais_recente(repo_github: str, versao_atual: str = "0.0.0"):
    """Retorna (tag, url_download, erro) usando API do GitHub com fallback web sem rate limit."""
    import os as _os
    import re as _re
    import urllib.parse as _up
    import requests as _req

    ua = f"Stark/{versao_atual}"
    headers_api = {"Accept": "application/vnd.github+json", "User-Agent": ua}
    token = (_os.environ.get("GITHUB_TOKEN") or "").strip()
    if token:
        headers_api["Authorization"] = f"Bearer {token}"

    erro_api = ""
    url_api = f"https://api.github.com/repos/{repo_github}/releases/latest"
    try:
        r = _req.get(url_api, headers=headers_api, timeout=8)
        if r.status_code == 200:
            dados = r.json()
            tag = str(dados.get("tag_name", "")).strip()
            url_pagina = str(dados.get("html_url", f"https://github.com/{repo_github}/releases"))
            url_download = url_pagina
            for asset in dados.get("assets", []):
                nome = str(asset.get("name", "")).lower()
                combina = (
                    (nome == "instalar_stark.exe" or nome.endswith(".exe"))
                    if sys.platform == "win32"
                    else (nome.endswith(".dmg") or (nome.endswith(".zip") and "mac" in nome))
                    if sys.platform == "darwin"
                    else (nome.endswith(".appimage") or (nome.endswith(".tar.gz") and "linux" in nome))
                )
                if combina:
                    cand = str(asset.get("browser_download_url", url_pagina))
                    if cand.startswith(f"https://github.com/{repo_github}/"):
                        url_download = cand
                    break
            if tag:
                return tag, url_download, ""
            erro_api = "API retornou sem tag_name"
        elif r.status_code in (403, 429):
            erro_api = f"API GitHub HTTP {r.status_code} (rate limit)"
        else:
            erro_api = f"API GitHub HTTP {r.status_code}"
    except Exception as exc:
        erro_api = f"API GitHub: {exc}"

    # Fallback sem limite da API: segue o redirect web de /releases/latest
    try:
        url_latest_web = f"https://github.com/{repo_github}/releases/latest"
        rw = _req.get(
            url_latest_web,
            headers={"User-Agent": ua},
            allow_redirects=False,
            timeout=8,
        )
        loc = rw.headers.get("Location", "")
        m = _re.search(r"/releases/tag/([^/?#]+)", loc)
        if m:
            tag = _up.unquote(m.group(1)).strip()
            url_pagina = f"https://github.com/{repo_github}/releases/tag/{tag}"
            _ver_sem_v = tag.lstrip("vV")
            if sys.platform == "win32":
                url_exe = f"https://github.com/{repo_github}/releases/download/{tag}/Instalar_Stark.exe"
            elif sys.platform == "darwin":
                url_exe = f"https://github.com/{repo_github}/releases/download/{tag}/Stark-macOS-{_ver_sem_v}.dmg"
            else:
                url_exe = f"https://github.com/{repo_github}/releases/download/{tag}/Stark-Linux-{_ver_sem_v}.tar.gz"
            url_download = url_pagina
            try:
                rh = _req.head(url_exe, headers={"User-Agent": ua}, allow_redirects=True, timeout=8)
                if rh.status_code == 200:
                    url_download = url_exe
                elif rh.status_code == 405:
                    with _req.get(url_exe, headers={"User-Agent": ua}, stream=True, timeout=8) as rg:
                        if rg.status_code == 200:
                            url_download = url_exe
            except Exception:
                pass
            return tag, url_download, ""
        return "", "", f"{erro_api}; fallback web HTTP {rw.status_code}"
    except Exception as exc:
        return "", "", f"{erro_api}; fallback web: {exc}"

CIDADE_PADRAO = "Natal"
ARQUIVO_TAREFAS = os.path.join(obter_pasta_dados(), "tarefas_stark.json")

PROVEDORES_IA = {
    "Gemini (Google)": ("GEMINI_API_KEY", "https://aistudio.google.com/apikey"),
    "NVIDIA (NIM / Build)": ("NVIDIA_API_KEY", "https://build.nvidia.com/"),
    "Claude (Anthropic)": ("ANTHROPIC_API_KEY", "https://console.anthropic.com/settings/keys"),
    "Codex / OpenAI": ("OPENAI_API_KEY", "https://platform.openai.com/api-keys"),
    "Groq": ("GROQ_API_KEY", "https://console.groq.com/keys"),
    "OpenRouter": ("OPENROUTER_API_KEY", "https://openrouter.ai/keys"),
}

RENDER_URL_PADRAO = "https://stark-ai-4o27.onrender.com"

LARGURA_COMPACTA = 165
ALTURA_COMPACTA = 44

LARGURA_EXPANDIDA = 604
ALTURA_EXPANDIDA = 230

PAGINAS = [
    "Mídia",
    "Clima",
    "Notícias",
    "Meu PC",
    "Redes",
    "Apps",
    "Casa",
    "Localização",
    "Bloqueio",
    "Sistema",
    "Calendário",
    "Hora",
]

# Códigos de tecla de mídia do Windows (fallback se winsdk não estiver instalado)
VK_MEDIA_NEXT_TRACK = 0xB0
VK_MEDIA_PREV_TRACK = 0xB1
VK_MEDIA_PLAY_PAUSE = 0xB3


def enviar_tecla_midia(vk_code):
    if sys.platform == "win32":
        ctypes.windll.user32.keybd_event(vk_code, 0, 0, 0)
        ctypes.windll.user32.keybd_event(vk_code, 0, 2, 0)
        return
    mapa = {
        VK_MEDIA_PLAY_PAUSE: "play-pause",
        VK_MEDIA_NEXT_TRACK: "next",
        VK_MEDIA_PREV_TRACK: "previous",
    }
    acao = mapa.get(vk_code)
    if not acao:
        return
    if sys.platform == "darwin":
        try:
            from stark.os_integration import macos

            macos.comando_midia(acao)
        except Exception:
            pass
    elif sys.platform.startswith("linux") and shutil.which("playerctl"):
        import subprocess

        subprocess.Popen(
            ["playerctl", acao],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )


# ==========================================================
# WIDGET DOS OLHOS ESTILO HOMEM DE FERRO (CIANO / REATOR ARC)
# ==========================================================
class HologramaStark(QWidget):
    """Holograma orbital flutuante com animacoes de ocioso, ouvindo, pensando e falando."""

    clicado = pyqtSignal()
    arrastado = pyqtSignal(int, int)

    MAPA_ESTADOS = {
        "idle": "ocioso",
        "ocioso": "ocioso",
        "listening": "ouvindo",
        "ouvindo": "ouvindo",
        "thinking": "pensando",
        "pensando": "pensando",
        "speaking": "falando",
        "falando": "falando",
        "respondendo": "falando",
        "offline": "ocioso",
    }

    CORES_ESTADO = {
        "ocioso": (0.0, 229.0, 255.0),
        "ouvindo": (0.0, 245.0, 255.0),
        "pensando": (124.0, 107.0, 255.0),
        "falando": (143.0, 235.0, 255.0),
    }

    def __init__(self, parent=None, tamanho=96):
        super().__init__(parent)
        self._tamanho = max(64, int(tamanho))
        self.setFixedSize(self._tamanho, self._tamanho)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip("Clique: menu holografico | Arraste: mover | Botao direito: opcoes")

        self._estado = "ocioso"
        self._voz_ativa = False
        self._bloqueado = False
        self._nivel_alvo = 0.0
        self._nivel = 0.0
        self._tempo = 0.0
        self._ultimo_t = None
        self._ultima_fala_t = 0.0
        self._cor = [0.0, 229.0, 255.0]
        self._cor_alvo = [0.0, 229.0, 255.0]

        self._drag_origem = None
        self._win_origem = None
        self._moveu_drag = False

        import random
        rng = random.Random(42)
        self._particulas = [
            {
                "angulo": (math.pi * 2.0 * i) / 24.0 + rng.random() * 0.4,
                "raio_frac": 0.24 + rng.random() * 0.54,
                "vel": (0.30 + rng.random() * 0.50) * (1 if i % 2 == 0 else -1),
                "tam": 0.9 + rng.random() * 1.3,
                "fase": rng.random() * math.pi * 2.0,
            }
            for i in range(24)
        ]

        self._parar_mic = threading.Event()
        self._mic_thread = None

        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)
        self._timer.start(30)  # ~33 FPS suave

        self._iniciar_monitor_mic()

    def estado_atual(self) -> str:
        return self._estado

    def nivel_atual(self) -> float:
        return self._nivel_alvo

    def ultima_fala_ts(self) -> float:
        return self._ultima_fala_t

    def definir_estado(self, novo_estado: str):
        canonico = self.MAPA_ESTADOS.get(str(novo_estado or "").strip().lower(), "ocioso")
        if canonico == self._estado:
            return
        self._estado = canonico
        self._cor_alvo = list(self.CORES_ESTADO.get(canonico, (0.0, 229.0, 255.0)))
        self.update()

    def definir_voz_ativa(self, ativa: bool):
        self._voz_ativa = bool(ativa)

    def definir_bloqueado(self, ativo: bool):
        self._bloqueado = bool(ativo)
        self.update()

    def definir_nivel_audio(self, valor: float):
        import time
        v = max(0.0, min(1.0, float(valor or 0.0)))
        if v >= 0.12:
            self._ultima_fala_t = time.monotonic()
        if v > self._nivel_alvo:
            self._nivel_alvo = v
        else:
            self._nivel_alvo = self._nivel_alvo * 0.65 + v * 0.35

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_origem = event.globalPosition().toPoint()
            self._win_origem = self.window().pos()
            self._moveu_drag = False
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self._drag_origem is not None and (event.buttons() & Qt.MouseButton.LeftButton):
            delta = event.globalPosition().toPoint() - self._drag_origem
            if delta.manhattanLength() > 6:
                self._moveu_drag = True
            if self._moveu_drag and self._win_origem is not None:
                novo_pos = self._win_origem + delta
                self.arrastado.emit(novo_pos.x(), novo_pos.y())
                event.accept()
                return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and self._drag_origem is not None:
            foi_arraste = self._moveu_drag
            self._drag_origem = None
            self._win_origem = None
            self._moveu_drag = False
            if not foi_arraste:
                self.clicado.emit()
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def _iniciar_monitor_mic(self):
        self._mic_thread = threading.Thread(target=self._loop_mic, daemon=True, name="StarkHoloMicRMS")
        self._mic_thread.start()

    def _rms_int16(self, raw_bytes: bytes) -> float:
        import array
        amostras = array.array("h")
        amostras.frombytes(raw_bytes[: len(raw_bytes) - (len(raw_bytes) % 2)])
        if not amostras:
            return 0.0
        passo = max(1, len(amostras) // 256)
        soma = 0.0
        qtd = 0
        for v in amostras[::passo]:
            soma += float(v) * float(v)
            qtd += 1
        rms = math.sqrt(soma / max(1, qtd))
        return min(1.0, max(0.0, (rms - 260.0) / 3400.0))

    def _loop_mic(self):
        try:
            import sounddevice as sd

            def _cb(indata, frames, time_info, status):
                if self._parar_mic.is_set():
                    return
                try:
                    self.definir_nivel_audio(self._rms_int16(bytes(indata)))
                except Exception:
                    pass

            with sd.RawInputStream(samplerate=16000, blocksize=512, channels=1, dtype="int16", callback=_cb):
                while not self._parar_mic.is_set():
                    self._parar_mic.wait(0.25)
            return
        except Exception:
            pass

        pa = None
        stream = None
        try:
            import pyaudio
            pa = pyaudio.PyAudio()
            stream = pa.open(
                format=pyaudio.paInt16,
                channels=1,
                rate=16000,
                input=True,
                frames_per_buffer=512,
            )
            while not self._parar_mic.is_set():
                dados = stream.read(512, exception_on_overflow=False)
                self.definir_nivel_audio(self._rms_int16(dados))
        except Exception:
            pass
        finally:
            try:
                if stream is not None:
                    stream.stop_stream()
                    stream.close()
            except Exception:
                pass
            try:
                if pa is not None:
                    pa.terminate()
            except Exception:
                pass

    def parar(self):
        self._parar_mic.set()
        if self._timer.isActive():
            self._timer.stop()

    def _tick(self):
        import time
        agora = time.monotonic()
        dt = 0.03 if self._ultimo_t is None else min(0.05, max(0.005, agora - self._ultimo_t))
        self._ultimo_t = agora

        vel_mapa = {
            "ocioso": 0.55,
            "ouvindo": 1.25,
            "pensando": 2.45,
            "falando": 1.60,
        }
        vel = vel_mapa.get(self._estado, 0.55)
        if self._nivel_alvo > 0.05:
            vel = max(vel, 1.05 + self._nivel_alvo * 1.15)

        self._tempo += dt * vel
        self._nivel_alvo = max(0.0, self._nivel_alvo - dt * 1.55)
        self._nivel += (self._nivel_alvo - self._nivel) * min(1.0, dt * 14.0)
        for i in range(3):
            self._cor[i] += (self._cor_alvo[i] - self._cor[i]) * min(1.0, dt * 7.0)
        self.update()

    def _qcor(self, alpha_01: float) -> QColor:
        a = max(0, min(255, int(round(alpha_01 * 255))))
        return QColor(int(self._cor[0]), int(self._cor[1]), int(self._cor[2]), a)

    def _desenhar_orbita(self, p, cx, cy, r_base, escala_y, inc_rad, dash, alpha, rot_rad, esp):
        p.save()
        p.translate(cx, cy)
        p.rotate(math.degrees(inc_rad))
        p.rotate(math.degrees(rot_rad))
        pen_glow = QPen(self._qcor(alpha * 0.34), max(1.8, esp * 2.2))
        pen_main = QPen(self._qcor(alpha), max(0.9, esp))
        if dash:
            pen_main.setStyle(Qt.PenStyle.CustomDashLine)
            pen_main.setDashPattern(dash)
            pen_glow.setStyle(Qt.PenStyle.CustomDashLine)
            pen_glow.setDashPattern(dash)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(pen_glow)
        p.drawEllipse(QPointF(0.0, 0.0), r_base, r_base * escala_y)
        p.setPen(pen_main)
        p.drawEllipse(QPointF(0.0, 0.0), r_base, r_base * escala_y)
        p.restore()

    def paintEvent(self, event):
        from PyQt6.QtCore import QRectF

        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)

        w = float(self.width())
        h = float(self.height())
        tam = min(w, h)
        cx = w / 2.0
        cy = h / 2.0
        raio = tam * 0.36
        esc = max(0.45, tam / 164.0)

        perfis = {
            "ocioso": (0.035, 0.78, 0.0),
            "ouvindo": (0.085, 0.96, 0.90),
            "pensando": (0.070, 0.95, 0.45),
            "falando": (0.135, 1.0, 1.15),
        }
        pulso, brilho, ondas = perfis.get(self._estado, perfis["ocioso"])
        nivel = self._nivel
        if self._estado == "falando":
            nivel_efetivo = max(nivel, 0.35 + 0.35 * abs(math.sin(self._tempo * 4.4)))
        else:
            nivel_efetivo = nivel

        t = self._tempo
        respiracao = 1.0 + math.sin(t * 2.3) * pulso + nivel_efetivo * 0.14

        # 1. Halo externo luminoso (substitui qualquer fundo de caixa)
        halo = QRadialGradient(cx, cy, raio * 1.38)
        halo.setColorAt(0.0, self._qcor((0.36 + nivel_efetivo * 0.18) * brilho))
        halo.setColorAt(0.48, self._qcor(0.14 * brilho))
        halo.setColorAt(1.0, self._qcor(0.0))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(halo))
        p.drawEllipse(QPointF(cx, cy), raio * 1.38, raio * 1.38)

        # 2. Disco escuro sutil bem no miolo para destacar contra fundos claros
        disco = QRadialGradient(cx, cy, raio * 0.92)
        disco.setColorAt(0.0, QColor(4, 16, 28, 120))
        disco.setColorAt(0.75, QColor(4, 14, 24, 90))
        disco.setColorAt(1.0, QColor(4, 14, 24, 0))
        p.setBrush(QBrush(disco))
        p.drawEllipse(QPointF(cx, cy), raio * 0.92, raio * 0.92)

        # 3. 36 marcacoes giratorias
        p.save()
        p.translate(cx, cy)
        p.rotate(math.degrees(t * 0.18))
        r_ticks = raio * 1.06
        for i in range(36):
            a = (math.pi * 2.0 * i) / 36.0
            longo = (i % 6 == 0)
            r1 = r_ticks - (3.4 if longo else 1.7) * max(0.85, esc * 1.3)
            r2 = r_ticks + (2.7 if longo else 1.2) * max(0.85, esc * 1.3)
            p.setPen(QPen(self._qcor(0.78 if longo else 0.32), 1.3 if longo else 0.8))
            p.drawLine(QPointF(math.cos(a) * r1, math.sin(a) * r1), QPointF(math.cos(a) * r2, math.sin(a) * r2))
        p.restore()

        # 4. Colchetes laterais
        r_brk = raio * 1.22
        rect_brk = QRectF(cx - r_brk, cy - r_brk, r_brk * 2.0, r_brk * 2.0)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(self._qcor(0.62), max(1.1, 1.8 * esc)))
        p.drawArc(rect_brk, -26 * 16, 52 * 16)
        p.drawArc(rect_brk, 154 * 16, 52 * 16)

        # 5. Arcos giratorios duplos de varredura no estado PENSANDO
        if self._estado == "pensando":
            r_scan = raio * 1.15
            rect_scan = QRectF(cx - r_scan, cy - r_scan, r_scan * 2.0, r_scan * 2.0)
            ang_deg = int((t * 165.0) % 360)
            p.setPen(QPen(QColor(190, 175, 255, 235), 2.1))
            p.drawArc(rect_scan, ang_deg * 16, 68 * 16)
            p.drawArc(rect_scan, (ang_deg + 180) * 16, 68 * 16)

        # 6. Anel base
        p.setPen(QPen(self._qcor(0.50 + nivel_efetivo * 0.30), max(1.0, 1.6 * esc)))
        p.drawEllipse(QPointF(cx, cy), raio * 0.94, raio * 0.94)

        # 7. Quatro orbitas inclinadas
        self._desenhar_orbita(p, cx, cy, raio * 0.92 * respiracao, 0.42, t * 0.48, None, 0.84, 0.2, 1.9 * esc)
        self._desenhar_orbita(p, cx, cy, raio * 0.86 * respiracao, 0.46, -t * 0.40 + 1.05, [5.0, 3.5], 0.68, 0.1, 1.4 * esc)
        self._desenhar_orbita(p, cx, cy, raio * 0.74 * respiracao, 0.54, t * 0.65 + 2.1, None, 0.70, 0.3, 1.3 * esc)
        self._desenhar_orbita(p, cx, cy, raio * 0.58 * respiracao, 0.35, -t * 0.90, [3.0, 3.0], 0.60, 0.0, 1.1 * esc)

        # 8. Barras de onda reativas a voz (ouvindo / pensando / falando)
        energia_onda = max(ondas, 0.55 + nivel * 0.45 if nivel > 0.04 else 0.0)
        if energia_onda > 0.10:
            amp_base = max(nivel_efetivo * 1.35, 0.35 * energia_onda)
            barras = 28
            p.save()
            p.translate(cx, cy)
            for b in range(barras):
                ab = (math.pi * 2.0 * b) / barras + t * 0.22
                onda = abs(math.sin(t * (6.2 if self._estado == "falando" else 5.2) + b * 0.85))
                comp = max(1.8, (2.2 + onda * 7.5 * amp_base) * max(0.85, esc * 1.25))
                r_ini = raio * 1.03
                p.setPen(QPen(self._qcor(min(1.0, 0.52 + onda * 0.42 + nivel_efetivo * 0.2)), 1.45))
                p.drawLine(
                    QPointF(math.cos(ab) * r_ini, math.sin(ab) * r_ini),
                    QPointF(math.cos(ab) * (r_ini + comp), math.sin(ab) * (r_ini + comp)),
                )
            p.restore()

        # 9. Aneis concentricos expansivos ao responder (falando) ou detectar fala forte
        if self._estado == "falando":
            for idx in range(2):
                fase = (t * 0.75 + idx * 0.5) % 1.0
                r_onda = raio * (0.85 + fase * 0.48)
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.setPen(QPen(self._qcor((1.0 - fase) * 0.65), 1.3))
                p.drawEllipse(QPointF(cx, cy), r_onda, r_onda)
        elif nivel > 0.08:
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(self._qcor(min(0.78, nivel * 0.85)), 1.2))
            r_pulso = raio * (0.98 + nivel * 0.28)
            p.drawEllipse(QPointF(cx, cy), r_pulso, r_pulso)

        # 10. Particulas orbitais
        p.setPen(Qt.PenStyle.NoPen)
        for pt in self._particulas:
            ap = pt["angulo"] + t * pt["vel"]
            rp = raio * pt["raio_frac"] * (0.94 + 0.08 * math.sin(t * 2.0 + pt["fase"]) + nivel_efetivo * 0.06)
            px = cx + math.cos(ap) * rp
            py = cy + math.sin(ap) * rp * 0.72
            p.setBrush(QBrush(self._qcor(0.42 + 0.45 * abs(math.sin(t * 1.8 + pt["fase"])))))
            rt = max(0.85, pt["tam"] * esc * 1.35)
            p.drawEllipse(QPointF(px, py), rt, rt)

        # 11. Nucleo central
        r_nuc = raio * 0.40 * respiracao
        nuc = QRadialGradient(cx, cy, r_nuc)
        nuc.setColorAt(0.0, QColor(255, 255, 255, 255))
        nuc.setColorAt(0.32, self._qcor(0.96))
        nuc.setColorAt(0.72, self._qcor(0.28))
        nuc.setColorAt(1.0, self._qcor(0.0))
        p.setBrush(QBrush(nuc))
        p.drawEllipse(QPointF(cx, cy), r_nuc, r_nuc)

        # 12. Arco indicador de microfone ligado (voz ativa / ouvindo)
        if self._voz_ativa or self._estado == "ouvindo":
            pulso_mic = 0.65 + 0.35 * math.sin(t * 5.2)
            r_mic = raio * 1.26
            rect_mic = QRectF(cx - r_mic, cy - r_mic, r_mic * 2.0, r_mic * 2.0)
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(self._qcor(pulso_mic), 2.0))
            p.drawArc(rect_mic, -162 * 16, 42 * 16)

        # 13. Cadeado (Menu de Bloqueio na Etapa 3)
        if self._bloqueado:
            lx = cx + raio * 0.66
            ly = cy - raio * 0.66
            s = max(0.65, esc * 1.35)
            p.setBrush(QBrush(QColor(4, 18, 28, 235)))
            p.setPen(QPen(self._qcor(0.95), 1.3))
            p.drawArc(QRectF(lx - 3.2 * s, ly - 6.8 * s, 6.4 * s, 6.4 * s), 0, 180 * 16)
            p.drawRoundedRect(QRectF(lx - 4.6 * s, ly - 3.6 * s, 9.2 * s, 7.2 * s), 1.5, 1.5)


OlhosStark = HologramaStark


# ==========================================================
# CARD 0: MÍDIA (CONTROLES DO WINDOWS / SPOTIFY SEM POPUP)
# ==========================================================
class _MolduraCardMidia(QFrame):
    """Moldura HUD translucida com cantoneiras ciano estilo Stark."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, False)

    def paintEvent(self, event):
        from PyQt6.QtCore import QPointF, QRectF
        from PyQt6.QtGui import QColor, QLinearGradient, QPainter, QPainterPath, QPen

        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect()).adjusted(1.0, 1.0, -1.0, -1.0)

        path = QPainterPath()
        path.addRoundedRect(r, 14.0, 14.0)

        grad = QLinearGradient(r.topLeft(), r.bottomRight())
        grad.setColorAt(0.0, QColor(4, 24, 38, 175))
        grad.setColorAt(0.55, QColor(3, 16, 28, 155))
        grad.setColorAt(1.0, QColor(6, 28, 44, 175))
        p.fillPath(path, grad)

        p.save()
        p.setClipPath(path)
        p.setPen(QPen(QColor(0, 229, 255, 10), 1.0))
        y = r.top() + 3.0
        while y < r.bottom():
            p.drawLine(QPointF(r.left(), y), QPointF(r.right(), y))
            y += 4.0
        p.restore()

        p.setPen(QPen(QColor(0, 229, 255, 72), 1.0))
        p.drawPath(path)

        # Cantoneiras luminosas HUD
        L = 13.0
        pen_c = QPen(QColor(0, 229, 255, 225), 1.9)
        pen_c.setCapStyle(Qt.PenCapStyle.RoundCap)
        pen_c.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        p.setPen(pen_c)
        x0, y0, x1, y1 = r.left() + 1.0, r.top() + 1.0, r.right() - 1.0, r.bottom() - 1.0
        # Superior esquerdo / direito
        p.drawLine(QPointF(x0, y0 + L), QPointF(x0, y0))
        p.drawLine(QPointF(x0, y0), QPointF(x0 + L, y0))
        p.drawLine(QPointF(x1 - L, y0), QPointF(x1, y0))
        p.drawLine(QPointF(x1, y0), QPointF(x1, y0 + L))
        # Inferior esquerdo / direito
        p.drawLine(QPointF(x0, y1 - L), QPointF(x0, y1))
        p.drawLine(QPointF(x0, y1), QPointF(x0 + L, y1))
        p.drawLine(QPointF(x1 - L, y1), QPointF(x1, y1))
        p.drawLine(QPointF(x1, y1), QPointF(x1, y1 - L))
        p.end()


class _CapaHoloMidia(QWidget):
    """Orbital holografico com aneis giratorios e capa do album (ou nota vetorial)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(88, 88)
        self._angulo = 0.0
        self._pulso = 0.0
        self._tocando = False
        self._pixmap = None
        self._capa_hash = None

    def definir_tocando(self, tocando: bool):
        if self._tocando != bool(tocando):
            self._tocando = bool(tocando)
            self.update()

    def definir_capa_bytes(self, dados: bytes | None):
        if not dados:
            if self._pixmap is not None:
                self._pixmap = None
                self._capa_hash = None
                self.update()
            return
        chave = (len(dados), dados[:48], dados[-48:])
        if chave == self._capa_hash:
            return
        from PyQt6.QtGui import QPixmap

        pix = QPixmap()
        if pix.loadFromData(dados) and not pix.isNull():
            alvo = 58
            escalado = pix.scaled(
                alvo,
                alvo,
                Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                Qt.TransformationMode.SmoothTransformation,
            )
            ox = max(0, (escalado.width() - alvo) // 2)
            oy = max(0, (escalado.height() - alvo) // 2)
            self._pixmap = escalado.copy(ox, oy, alvo, alvo)
            self._capa_hash = chave
        else:
            self._pixmap = None
            self._capa_hash = None
        self.update()

    def avancar(self, dt: float):
        import math

        vel = 48.0 if self._tocando else 10.0
        self._angulo = (self._angulo + vel * dt) % 360.0
        self._pulso = (self._pulso + (3.6 if self._tocando else 1.2) * dt) % (2.0 * math.pi)
        self.update()

    def paintEvent(self, event):
        import math

        from PyQt6.QtCore import QPointF, QRectF
        from PyQt6.QtGui import (
            QColor,
            QPainter,
            QPainterPath,
            QPen,
            QPolygonF,
            QRadialGradient,
        )

        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)

        cx, cy = self.width() / 2.0, self.height() / 2.0
        pulso = 0.5 + 0.5 * math.sin(self._pulso)

        # Halo radial externo
        glow = QRadialGradient(QPointF(cx, cy), 44.0)
        alfa_g = int((65 + 32 * pulso) if self._tocando else (30 + 12 * pulso))
        glow.setColorAt(0.0, QColor(0, 229, 255, alfa_g))
        glow.setColorAt(0.55, QColor(0, 180, 235, alfa_g // 2))
        glow.setColorAt(1.0, QColor(0, 229, 255, 0))
        p.setBrush(glow)
        p.setPen(Qt.PenStyle.NoPen)
        p.drawEllipse(QPointF(cx, cy), 44.0, 44.0)

        # Aneis segmentados giratorios
        r_ext = QRectF(cx - 39.0, cy - 39.0, 78.0, 78.0)
        pen_ext = QPen(QColor(0, 229, 255, 215 if self._tocando else 105), 1.9)
        pen_ext.setCapStyle(Qt.PenCapStyle.RoundCap)
        p.setPen(pen_ext)
        p.setBrush(Qt.BrushStyle.NoBrush)
        for off in (0.0, 120.0, 240.0):
            p.drawArc(r_ext, int((self._angulo + off) * 16), int(74 * 16))

        r_mid = QRectF(cx - 33.5, cy - 33.5, 67.0, 67.0)
        pen_mid = QPen(QColor(135, 242, 255, 130 if self._tocando else 58), 1.0)
        pen_mid.setCapStyle(Qt.PenCapStyle.RoundCap)
        p.setPen(pen_mid)
        for off in (35.0, 215.0):
            p.drawArc(r_mid, int((-self._angulo * 1.45 + off) * 16), int(105 * 16))

        # Abertura central (capa do album ou nucleo vetorial)
        r_in = QRectF(cx - 28.0, cy - 28.0, 56.0, 56.0)
        clip = QPainterPath()
        clip.addEllipse(r_in)
        p.save()
        p.setClipPath(clip)

        if self._pixmap is not None and not self._pixmap.isNull():
            p.drawPixmap(r_in.toRect(), self._pixmap)
            # Leve filtro holografico sobre a capa
            p.fillRect(r_in, QColor(0, 38, 56, 36))
            p.setPen(QPen(QColor(0, 229, 255, 20), 1.0))
            yy = r_in.top()
            while yy < r_in.bottom():
                p.drawLine(QPointF(r_in.left(), yy), QPointF(r_in.right(), yy))
                yy += 3.0
        else:
            nuc = QRadialGradient(QPointF(cx, cy), 28.0)
            nuc.setColorAt(0.0, QColor(8, 54, 78, 240))
            nuc.setColorAt(0.65, QColor(4, 24, 38, 245))
            nuc.setColorAt(1.0, QColor(2, 12, 22, 255))
            p.fillRect(r_in, nuc)

            # Aneis internos de vinil / reator
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(QColor(0, 229, 255, 42), 0.9))
            p.drawEllipse(QPointF(cx, cy), 21.0, 21.0)
            p.setPen(QPen(QColor(0, 229, 255, 26), 0.8))
            p.drawEllipse(QPointF(cx, cy), 14.0, 14.0)

            # Nota musical dupla desenhada em vetor (sem emoji)
            cor_nota = QColor(186, 249, 255, 245) if self._tocando else QColor(0, 229, 255, 220)
            p.setBrush(cor_nota)
            p.setPen(Qt.PenStyle.NoPen)

            p.save()
            p.translate(cx - 7.0, cy + 7.2)
            p.rotate(-18.0)
            p.drawEllipse(QPointF(0, 0), 4.4, 3.2)
            p.restore()

            p.save()
            p.translate(cx + 6.5, cy + 4.4)
            p.rotate(-18.0)
            p.drawEllipse(QPointF(0, 0), 4.4, 3.2)
            p.restore()

            pen_haste = QPen(cor_nota, 2.3)
            pen_haste.setCapStyle(Qt.PenCapStyle.RoundCap)
            p.setPen(pen_haste)
            p.drawLine(QPointF(cx - 3.2, cy + 6.4), QPointF(cx - 3.2, cy - 9.0))
            p.drawLine(QPointF(cx + 10.3, cy + 3.6), QPointF(cx + 10.3, cy - 12.0))

            barra = QPolygonF([
                QPointF(cx - 4.0, cy - 9.2),
                QPointF(cx + 11.1, cy - 12.4),
                QPointF(cx + 11.1, cy - 8.2),
                QPointF(cx - 4.0, cy - 5.0),
            ])
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(cor_nota)
            p.drawPolygon(barra)

        p.restore()

        # Borda luminosa da abertura central
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(QColor(0, 229, 255, 230 if self._tocando else 135), 1.4))
        p.drawEllipse(r_in)
        p.end()


class _OndaHoloMidia(QWidget):
    """Equalizador holografico reativo ao estado de reproducao."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(22)
        self.setMinimumWidth(140)
        self._fase = 0.0
        self._tocando = False
        self._tem_midia = False
        self._barras = 26

    def definir_estado(self, tocando: bool, tem_midia: bool):
        self._tocando = bool(tocando)
        self._tem_midia = bool(tem_midia)
        self.update()

    def avancar(self, dt: float):
        import math

        vel = 5.4 if self._tocando else 2.2
        self._fase = (self._fase + vel * dt) % (200.0 * math.pi)
        self.update()

    def paintEvent(self, event):
        import math

        from PyQt6.QtCore import QRectF
        from PyQt6.QtGui import QColor, QLinearGradient, QPainter

        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w = float(self.width())
        h = float(self.height())
        n = self._barras
        gap = 3.0
        bw = max(2.2, (w - gap * (n - 1)) / n)
        p.setPen(Qt.PenStyle.NoPen)

        for i in range(n):
            x = i * (bw + gap)
            centro = 1.0 - abs((i - (n - 1) / 2.0) / ((n - 1) / 2.0)) * 0.45
            if self._tocando:
                v1 = abs(math.sin(self._fase + i * 0.52))
                v2 = abs(math.cos(self._fase * 0.71 - i * 0.34))
                v3 = 0.5 + 0.5 * math.sin(self._fase * 1.35 + i * 0.85)
                amp = max(0.18, min(0.98, (0.45 * v1 + 0.35 * v2 + 0.20 * v3) * centro + 0.10))
                bh = max(3.5, h * amp)
                y = (h - bh) / 2.0
                grad = QLinearGradient(x, y + bh, x, y)
                grad.setColorAt(0.0, QColor(0, 175, 225, 160))
                grad.setColorAt(0.55, QColor(0, 229, 255, 230))
                grad.setColorAt(1.0, QColor(200, 252, 255, 250))
                p.setBrush(grad)
                p.drawRoundedRect(QRectF(x, y, bw, bh), bw / 2.0, bw / 2.0)
            elif self._tem_midia:
                onda = 0.16 + 0.09 * (0.5 + 0.5 * math.sin(self._fase * 0.6 + i * 0.45))
                bh = max(3.0, h * onda)
                y = (h - bh) / 2.0
                p.setBrush(QColor(115, 210, 230, 120))
                p.drawRoundedRect(QRectF(x, y, bw, bh), bw / 2.0, bw / 2.0)
            else:
                scan = (self._fase * 4.2) % (n + 6)
                dist = abs(i - scan)
                pico = max(0.0, 1.0 - dist / 4.2)
                bh = 2.6 + pico * 9.0
                y = (h - bh) / 2.0
                p.setBrush(QColor(0, 229, 255, int(48 + 145 * pico)))
                p.drawRoundedRect(QRectF(x, y, bw, bh), bw / 2.0, bw / 2.0)
        p.end()


class _BotaoHoloMidia(QPushButton):
    """Botao circular holografico com icones vetoriais (sem emojis do sistema)."""

    def __init__(self, tipo: str, tamanho: int = 38, parent=None):
        super().__init__(parent)
        self._tipo = tipo
        self._tocando = False
        self._hover = False
        self.setFixedSize(tamanho, tamanho)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFlat(True)

    def definir_tocando(self, tocando: bool):
        if self._tocando != bool(tocando):
            self._tocando = bool(tocando)
            self.update()

    def enterEvent(self, event):
        self._hover = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event):
        self._hover = False
        self.update()
        super().leaveEvent(event)

    def paintEvent(self, event):
        from PyQt6.QtCore import QPointF, QRectF
        from PyQt6.QtGui import QColor, QPainter, QPen, QPolygonF, QRadialGradient

        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)

        w, h = float(self.width()), float(self.height())
        cx, cy = w / 2.0, h / 2.0
        down = self.isDown()
        hero = self._tipo == "play_pause"
        r = min(w, h) / 2.0 - (2.5 if hero else 2.0)

        if hero:
            halo = QRadialGradient(QPointF(cx, cy), r + 3.0)
            alfa_core = 135 if down else (95 if self._hover else (64 if self._tocando else 46))
            halo.setColorAt(0.0, QColor(0, 229, 255, alfa_core + 28))
            halo.setColorAt(0.75, QColor(0, 170, 225, alfa_core))
            halo.setColorAt(1.0, QColor(0, 229, 255, 0))
            p.setBrush(halo)
            p.setPen(Qt.PenStyle.NoPen)
            p.drawEllipse(QPointF(cx, cy), r + 3.0, r + 3.0)

            p.setBrush(QColor(4, 34, 52, 220))
            p.setPen(QPen(QColor(0, 229, 255, 250 if (self._hover or self._tocando) else 195), 1.8))
            p.drawEllipse(QPointF(cx, cy), r, r)

            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(QColor(190, 250, 255, 95 if self._hover else 50), 0.9))
            p.drawEllipse(QPointF(cx, cy), r - 3.6, r - 3.6)
        else:
            alfa_bg = 92 if down else (62 if self._hover else 28)
            p.setBrush(QColor(0, 229, 255, alfa_bg))
            p.setPen(QPen(QColor(0, 229, 255, 225 if self._hover else 110), 1.25))
            p.drawEllipse(QPointF(cx, cy), r, r)

        cor_ic = QColor("#FFFFFF") if (self._hover or hero) else QColor("#C6F6FF")
        p.setBrush(cor_ic)
        p.setPen(Qt.PenStyle.NoPen)

        if self._tipo == "play_pause":
            if self._tocando:
                p.drawRoundedRect(QRectF(cx - 6.8, cy - 8.0, 4.6, 16.0), 1.6, 1.6)
                p.drawRoundedRect(QRectF(cx + 2.2, cy - 8.0, 4.6, 16.0), 1.6, 1.6)
            else:
                tri = QPolygonF([
                    QPointF(cx - 5.2, cy - 8.4),
                    QPointF(cx + 8.6, cy),
                    QPointF(cx - 5.2, cy + 8.4),
                ])
                p.drawPolygon(tri)
        elif self._tipo == "prev":
            p.drawRoundedRect(QRectF(cx - 6.8, cy - 6.2, 2.5, 12.4), 1.0, 1.0)
            tri = QPolygonF([
                QPointF(cx + 6.6, cy - 6.2),
                QPointF(cx - 2.6, cy),
                QPointF(cx + 6.6, cy + 6.2),
            ])
            p.drawPolygon(tri)
        elif self._tipo == "next":
            p.drawRoundedRect(QRectF(cx + 4.3, cy - 6.2, 2.5, 12.4), 1.0, 1.0)
            tri = QPolygonF([
                QPointF(cx - 6.6, cy - 6.2),
                QPointF(cx + 2.6, cy),
                QPointF(cx - 6.6, cy + 6.2),
            ])
            p.drawPolygon(tri)
        p.end()


def _obter_modulos_smtc():
    """Carrega MediaManager e DataReader dinamicamente (winsdk ou winrt)."""
    for base in ("winsdk", "winrt"):
        try:
            mc = __import__(f"{base}.windows.media.control", fromlist=["GlobalSystemMediaTransportControlsSessionManager"])
            mgr = mc.GlobalSystemMediaTransportControlsSessionManager
            dr = None
            try:
                st = __import__(f"{base}.windows.storage.streams", fromlist=["DataReader"])
                dr = st.DataReader
            except Exception:
                pass
            return mgr, dr
        except Exception:
            continue
    return None, None


def _ler_midia_por_janela() -> tuple[str, str, str, bool, bytes | None] | None:
    """Fallback Win32 para detectar midia via titulo de janela (Spotify, navegadores, VLC)."""
    if sys.platform != "win32":
        return None
    try:
        user32 = ctypes.windll.user32
        WNDENUMPROC = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
        achados = []

        def _cb(hwnd, _lp):
            if not user32.IsWindowVisible(hwnd):
                return True
            n = user32.GetWindowTextLengthW(hwnd)
            if n <= 0:
                return True
            buf = ctypes.create_unicode_buffer(n + 1)
            user32.GetWindowTextW(hwnd, buf, n + 1)
            tit = buf.value.strip()
            if not tit:
                return True
            baixo = tit.lower()
            if "ilha stark" in baixo or "stark —" in baixo:
                return True
            achados.append(tit)
            return True

        user32.EnumWindows(WNDENUMPROC(_cb), 0)

        # 1) Spotify Desktop (quando toca, titulo vira "Artista - Musica")
        for tit in achados:
            if " - " in tit and not any(b in tit.lower() for b in (
                "google chrome", "microsoft edge", "vivaldi", "firefox", "brave", "opera", "visual studio code", "powershell"
            )):
                partes = tit.split(" - ", 1)
                art, mus = partes[0].strip(), partes[1].strip()
                if "vlc media player" in tit.lower():
                    nome_v = re.sub(r"\s*-\s*vlc media player\s*$", "", tit, flags=re.I).strip()
                    if nome_v:
                        return (nome_v, "Reproduzindo no VLC", "VLC", True, None)
                # Evita falsos positivos com pastas/apps comuns
                if art and mus and len(art) <= 60 and len(mus) <= 100 and any(
                    s.lower() in ("spotify", "spotify premium", "spotify free") for s in achados
                ) is False:
                    pass

        # 2) Navegadores com YouTube / Streaming / Musica no titulo da aba ativa
        sufixos_nav = (" - Google Chrome", " - Microsoft Edge", " - Vivaldi", " - Brave", " - Mozilla Firefox", " - Opera")
        plataformas = (
            (" - YouTube", "YouTube"),
            (" - YouTube Music", "YouTube Music"),
            (" - Spotify", "Spotify"),
            (" - Deezer", "Deezer"),
            (" - SoundCloud", "SoundCloud"),
            (" - Twitch", "Twitch"),
            (" - Netflix", "Netflix"),
            (" - Disney+", "Disney+"),
            (" - Prime Video", "Prime Video"),
            (" - Crunchyroll", "Crunchyroll"),
        )
        for tit in achados:
            if tit.lower().endswith("vlc media player"):
                nome_v = re.sub(r"\s*-\s*vlc media player\s*$", "", tit, flags=re.I).strip()
                if nome_v:
                    return (nome_v, "VLC Media Player", "VLC", True, None)
            for suf in sufixos_nav:
                if tit.endswith(suf):
                    miolo = tit[: -len(suf)].strip()
                    nav = suf.replace(" - ", "").strip()
                    for marcador, plat in plataformas:
                        if marcador.lower() in miolo.lower():
                            idx_m = miolo.lower().rfind(marcador.lower())
                            titulo_m = miolo[:idx_m].strip(" -|•")
                            if titulo_m:
                                return (titulo_m, f"{plat} · {nav}", plat, True, None)
        return None
    except Exception:
        return None


class CardMidia(QWidget):
    """Player de midia holografico com capa real, equalizador e botoes vetoriais."""

    _sinal_midia = pyqtSignal(object)
    _sinal_refresh = pyqtSignal()

    def __init__(self):
        super().__init__()
        from PyQt6.QtWidgets import QSizePolicy

        self._atualizando = False
        self._tocando = False
        self._tem_midia = False
        self._ultimo_anim = time.monotonic()

        raiz = QVBoxLayout(self)
        raiz.setContentsMargins(6, 4, 6, 4)
        raiz.setSpacing(0)

        self.moldura = _MolduraCardMidia(self)
        raiz.addWidget(self.moldura)

        lay = QHBoxLayout(self.moldura)
        lay.setContentsMargins(14, 12, 16, 12)
        lay.setSpacing(14)

        self._capa = _CapaHoloMidia(self.moldura)
        lay.addWidget(self._capa, 0, Qt.AlignmentFlag.AlignVCenter)

        info = QVBoxLayout()
        info.setContentsMargins(0, 0, 0, 0)
        info.setSpacing(4)
        info.addStretch(1)

        linha_topo = QHBoxLayout()
        linha_topo.setContentsMargins(0, 0, 0, 0)
        linha_topo.setSpacing(8)

        self.lbl_app = QLabel("● MÍDIA")
        self.lbl_app.setFixedHeight(20)
        self.lbl_app.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        self.lbl_app.setStyleSheet(
            "color: #00E5FF; font-size: 9.5px; font-weight: 700; "
            "letter-spacing: 1px; background: transparent; border: none;"
        )
        linha_topo.addWidget(self.lbl_app)

        self.lbl_status = QLabel("EM ESPERA")
        self.lbl_status.setFixedHeight(20)
        self.lbl_status.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self.lbl_status.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_status.setStyleSheet(
            "color: #8CAEC0; font-size: 8.5px; font-weight: 700; letter-spacing: 0.7px; "
            "background: rgba(0,229,255,0.08); border: 1px solid rgba(0,229,255,0.26); "
            "border-radius: 7px; padding: 0px 8px;"
        )
        linha_topo.addWidget(self.lbl_status, 0, Qt.AlignmentFlag.AlignVCenter)
        linha_topo.addStretch(1)
        info.addLayout(linha_topo)

        self.lbl_titulo = QLabel("Nada tocando")
        self.lbl_titulo.setFixedHeight(24)
        self.lbl_titulo.setStyleSheet(
            "font-size: 15px; font-weight: 700; color: #F2FDFF; background: transparent; border: none;"
        )
        info.addWidget(self.lbl_titulo)

        self.lbl_sub = QLabel("Inicie uma música ou vídeo para sincronizar")
        self.lbl_sub.setFixedHeight(18)
        self.lbl_sub.setStyleSheet(
            "font-size: 11px; color: #8AC4D6; background: transparent; border: none;"
        )
        info.addWidget(self.lbl_sub)

        info.addSpacing(6)
        self._onda = _OndaHoloMidia(self.moldura)
        info.addWidget(self._onda)
        info.addStretch(1)
        lay.addLayout(info, 1)

        div = QFrame(self.moldura)
        div.setFixedWidth(1)
        div.setFixedHeight(84)
        div.setStyleSheet("background-color: rgba(0, 229, 255, 0.24); border: none;")
        lay.addWidget(div, 0, Qt.AlignmentFlag.AlignVCenter)

        ctrls = QHBoxLayout()
        ctrls.setContentsMargins(2, 0, 0, 0)
        ctrls.setSpacing(9)

        self.btn_prev = _BotaoHoloMidia("prev", 38, self.moldura)
        self.btn_prev.setToolTip("Faixa anterior")
        self.btn_prev.clicked.connect(lambda: self._comando_midia("prev"))

        self.btn_play = _BotaoHoloMidia("play_pause", 52, self.moldura)
        self.btn_play.setToolTip("Reproduzir / Pausar")
        self.btn_play.clicked.connect(lambda: self._comando_midia("play_pause"))

        self.btn_next = _BotaoHoloMidia("next", 38, self.moldura)
        self.btn_next.setToolTip("Próxima faixa")
        self.btn_next.clicked.connect(lambda: self._comando_midia("next"))

        ctrls.addWidget(self.btn_prev, 0, Qt.AlignmentFlag.AlignVCenter)
        ctrls.addWidget(self.btn_play, 0, Qt.AlignmentFlag.AlignVCenter)
        ctrls.addWidget(self.btn_next, 0, Qt.AlignmentFlag.AlignVCenter)
        lay.addLayout(ctrls)

        # Barra compacta de musica preferida (Spotify / YouTube em segundo plano)
        from PyQt6.QtWidgets import QComboBox, QLineEdit
        barra_pref = QHBoxLayout()
        barra_pref.setContentsMargins(6, 4, 6, 0)
        barra_pref.setSpacing(6)

        lbl_pref = QLabel("FAVORITA")
        lbl_pref.setStyleSheet("color: #00E5FF; font-size: 9px; font-weight: 700; letter-spacing: 0.8px;")
        barra_pref.addWidget(lbl_pref)

        self.input_musica_pref = QLineEdit()
        self.input_musica_pref.setPlaceholderText("Música preferida ou link (Spotify / YouTube)...")
        self.input_musica_pref.setFixedHeight(26)
        self.input_musica_pref.setStyleSheet(
            "QLineEdit { background: rgba(4,24,38,210); color: #E8FBFF; "
            "border: 1px solid rgba(0,229,255,0.32); border-radius: 8px; padding: 0 8px; font-size: 11px; }"
            "QLineEdit:focus { border: 1px solid #00E5FF; }"
        )
        barra_pref.addWidget(self.input_musica_pref, 1)

        self.combo_plat_pref = QComboBox()
        self.combo_plat_pref.addItem("Spotify", "spotify")
        self.combo_plat_pref.addItem("YouTube", "youtube")
        self.combo_plat_pref.setFixedHeight(26)
        self.combo_plat_pref.setStyleSheet(
            "QComboBox { background: rgba(4,24,38,210); color: #C8F3FF; "
            "border: 1px solid rgba(0,229,255,0.32); border-radius: 8px; padding: 0 8px; font-size: 10px; font-weight: 700; }"
        )
        barra_pref.addWidget(self.combo_plat_pref)

        btn_salvar_pref = QPushButton("Salvar")
        btn_salvar_pref.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_salvar_pref.setFixedHeight(26)
        btn_salvar_pref.setStyleSheet(
            "QPushButton { background: rgba(0,229,255,0.16); color: #E6FBFF; "
            "border: 1px solid rgba(0,229,255,0.42); border-radius: 8px; padding: 0 10px; font-size: 10px; font-weight: 700; }"
            "QPushButton:hover { background: rgba(0,229,255,0.32); }"
        )
        btn_salvar_pref.clicked.connect(self._salvar_musica_preferida)
        barra_pref.addWidget(btn_salvar_pref)

        btn_tocar_pref = QPushButton("▶")
        btn_tocar_pref.setToolTip("Tocar música preferida em segundo plano")
        btn_tocar_pref.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_tocar_pref.setFixedSize(28, 26)
        btn_tocar_pref.setStyleSheet(
            "QPushButton { background: rgba(0,229,255,0.22); color: #FFFFFF; "
            "border: 1px solid rgba(0,229,255,0.55); border-radius: 8px; font-size: 11px; font-weight: 700; }"
            "QPushButton:hover { background: rgba(0,229,255,0.42); }"
        )
        btn_tocar_pref.clicked.connect(self._tocar_musica_preferida)
        barra_pref.addWidget(btn_tocar_pref)
        raiz.addLayout(barra_pref)

        self._carregar_musica_preferida()

        self._sinal_midia.connect(self._aplicar_midia)
        self._sinal_refresh.connect(lambda: QTimer.singleShot(320, self._disparar_atualizacao))

        self.timer_midia = QTimer(self)
        self.timer_midia.timeout.connect(self._disparar_atualizacao)
        self.timer_midia.start(1500)

        self.timer_anim = QTimer(self)
        self.timer_anim.setInterval(45)
        self.timer_anim.timeout.connect(self._tick_animacao)
        self.timer_anim.start()

        QTimer.singleShot(220, self._disparar_atualizacao)


    def _tick_animacao(self):
        agora = time.monotonic()
        dt = max(0.01, min(0.12, agora - self._ultimo_anim))
        self._ultimo_anim = agora
        if not self.isVisible():
            return
        self._capa.avancar(dt)
        self._onda.avancar(dt)

    def _truncar(self, texto, limite=32):
        texto = (texto or "").strip()
        return texto if len(texto) <= limite else texto[: limite - 1] + "…"

    def _disparar_atualizacao(self):
        if self._atualizando:
            return
        self._atualizando = True
        threading.Thread(target=self._ler_midia_thread, daemon=True, name="StarkMidia").start()


    @staticmethod
    async def _extrair_capa_bytes(props, cls_reader=None) -> bytes | None:
        thumb = getattr(props, "thumbnail", None)
        if not thumb:
            return None
        if cls_reader is None:
            _mgr, cls_reader = _obter_modulos_smtc()
        if cls_reader is None:
            return None
        stream = None
        reader = None
        try:
            stream = await thumb.open_read_async()
            size = int(getattr(stream, "size", 0) or 0)
            if size <= 0 or size > 4 * 1024 * 1024:
                return None
            reader = cls_reader(stream)
            loaded = await reader.load_async(size)
            if loaded <= 0:
                return None
            try:
                buf = bytearray(loaded)
                reader.read_bytes(buf)
                return bytes(buf)
            except Exception:
                try:
                    raw_buf = reader.read_buffer(loaded)
                    return bytes(raw_buf)
                except Exception:
                    return None
        except Exception:
            return None
        finally:
            if reader is not None:
                try:
                    reader.close()
                except Exception:
                    pass
            if stream is not None:
                try:
                    stream.close()
                except Exception:
                    pass


    @staticmethod
    def _selecionar_sessao(sessions):
        atual = sessions.get_current_session()
        todas = list(sessions.get_sessions())
        candidata = atual
        for s in todas:
            try:
                info = s.get_playback_info()
                if info and int(info.playback_status) == 4:
                    candidata = s
                    break
            except Exception:
                pass
        if not candidata and todas:
            candidata = todas[0]
        return candidata

    def _ler_midia_thread(self):
        resultado = None
        mgr_cls, reader_cls = _obter_modulos_smtc()
        if mgr_cls is not None:
            try:
                async def buscar():
                    sessions = await mgr_cls.request_async()
                    candidata = self._selecionar_sessao(sessions)
                    if not candidata:
                        return None
                    props = await candidata.try_get_media_properties_async()
                    app_id = getattr(candidata, "source_app_user_model_id", "") or "Mídia"
                    tocando = False
                    try:
                        info_c = candidata.get_playback_info()
                        tocando = bool(info_c and int(info_c.playback_status) == 4)
                    except Exception:
                        pass
                    titulo = (getattr(props, "title", "") or "").strip()
                    artista = (getattr(props, "artist", "") or "").strip()
                    if not titulo and not artista:
                        return None
                    capa_bytes = await self._extrair_capa_bytes(props, reader_cls)
                    return titulo, artista, app_id, tocando, capa_bytes

                resultado = asyncio.run(buscar())
            except Exception:
                resultado = None

        if resultado is None:
            resultado = _ler_midia_por_janela()

        self._sinal_midia.emit(resultado)


    def _nome_app_midia(self, app_id):
        aid = (app_id or "").lower()
        for chave, rotulo in (
            ("spotify", "Spotify"),
            ("chrome", "Chrome"),
            ("vivaldi", "Vivaldi"),
            ("msedge", "Edge"),
            ("edge", "Edge"),
            ("firefox", "Firefox"),
            ("brave", "Brave"),
            ("opera", "Opera"),
            ("vlc", "VLC"),
            ("netflix", "Netflix"),
            ("disney", "Disney+"),
            ("prime", "Prime Video"),
            ("whatsapp", "WhatsApp"),
            ("telegram", "Telegram"),
        ):
            if chave in aid:
                return rotulo
        nome = os.path.basename(app_id or "Mídia").replace(".exe", "")
        if "!" in nome:
            nome = nome.split("!")[-1]
        return nome.capitalize() if nome else "Mídia"

    def _aplicar_midia(self, resultado):
        self._atualizando = False
        if not resultado or (not resultado[0] and not resultado[1]):
            self._tocando = False
            self._tem_midia = False
            self.lbl_app.setText("● MÍDIA")
            self.lbl_status.setText("EM ESPERA")
            self.lbl_status.setStyleSheet(
                "color: #8CAEC0; font-size: 8.5px; font-weight: 700; letter-spacing: 0.6px; "
                "background: rgba(0,229,255,0.08); border: 1px solid rgba(0,229,255,0.22); "
                "border-radius: 6px; padding: 1px 6px;"
            )
            self.lbl_titulo.setText("Nada tocando")
            self.lbl_titulo.setToolTip("")
            self.lbl_sub.setText("Inicie uma música ou vídeo para sincronizar")
            self.lbl_sub.setToolTip("")
            self._capa.definir_tocando(False)
            self._capa.definir_capa_bytes(None)
            self._onda.definir_estado(False, False)
            self.btn_play.definir_tocando(False)
            return

        titulo = resultado[0] or "Sem título"
        artista = resultado[1] or "Artista desconhecido"
        app_id = resultado[2] if len(resultado) >= 3 else "Mídia"
        tocando = bool(resultado[3]) if len(resultado) >= 4 else False
        capa_bytes = resultado[4] if len(resultado) >= 5 else None

        self._tocando = tocando
        self._tem_midia = True
        nome_app = self._nome_app_midia(app_id).upper()
        self.lbl_app.setText(f"● {nome_app}")
        if tocando:
            self.lbl_status.setText("TOCANDO")
            self.lbl_status.setStyleSheet(
                "color: #E8FCFF; font-size: 8.5px; font-weight: 700; letter-spacing: 0.6px; "
                "background: rgba(0,229,255,0.22); border: 1px solid rgba(0,229,255,0.60); "
                "border-radius: 6px; padding: 1px 6px;"
            )
        else:
            self.lbl_status.setText("PAUSADO")
            self.lbl_status.setStyleSheet(
                "color: #FDE68A; font-size: 8.5px; font-weight: 700; letter-spacing: 0.6px; "
                "background: rgba(252,211,77,0.12); border: 1px solid rgba(252,211,77,0.38); "
                "border-radius: 6px; padding: 1px 6px;"
            )

        self.lbl_titulo.setText(self._truncar(titulo, 32))
        self.lbl_titulo.setToolTip(titulo)
        self.lbl_sub.setText(self._truncar(artista, 38))
        self.lbl_sub.setToolTip(artista)

        self._capa.definir_tocando(tocando)
        self._capa.definir_capa_bytes(capa_bytes)
        self._onda.definir_estado(tocando, True)
        self.btn_play.definir_tocando(tocando)

    def _comando_midia(self, acao):
        if acao == "play_pause" and self._tem_midia:
            novo_est = not self._tocando
            self._tocando = novo_est
            self._capa.definir_tocando(novo_est)
            self._onda.definir_estado(novo_est, True)
            self.btn_play.definir_tocando(novo_est)

        mgr_cls, _reader_cls = _obter_modulos_smtc()
        if mgr_cls is None:
            if sys.platform == "win32":
                mapa = {
                    "prev": VK_MEDIA_PREV_TRACK,
                    "play_pause": VK_MEDIA_PLAY_PAUSE,
                    "next": VK_MEDIA_NEXT_TRACK,
                }
                enviar_tecla_midia(mapa[acao])
            self._sinal_refresh.emit()
            return

        def executar():
            executou = False
            try:
                async def cmd():
                    nonlocal executou
                    sessions = await mgr_cls.request_async()
                    alvo = self._selecionar_sessao(sessions)
                    if not alvo:
                        return
                    if acao == "prev":
                        await alvo.try_skip_previous_async()
                    elif acao == "play_pause":
                        await alvo.try_toggle_play_pause_async()
                    elif acao == "next":
                        await alvo.try_skip_next_async()
                    executou = True

                asyncio.run(cmd())
            except Exception:
                pass
            if not executou and sys.platform == "win32":
                mapa = {
                    "prev": VK_MEDIA_PREV_TRACK,
                    "play_pause": VK_MEDIA_PLAY_PAUSE,
                    "next": VK_MEDIA_NEXT_TRACK,
                }
                enviar_tecla_midia(mapa[acao])
            self._sinal_refresh.emit()

        threading.Thread(target=executar, daemon=True, name="StarkMidiaCmd").start()

    def _carregar_musica_preferida(self):
        try:
            from stark import musica_preferida as _mp
            cfg = _mp.carregar_preferida()
            self.input_musica_pref.setText(cfg.get("musica", ""))
            idx = self.combo_plat_pref.findData(cfg.get("plataforma", "spotify"))
            if idx >= 0:
                self.combo_plat_pref.setCurrentIndex(idx)
        except Exception:
            pass

    def _salvar_musica_preferida(self):
        try:
            from stark import musica_preferida as _mp
            musica = self.input_musica_pref.text().strip()
            plat = str(self.combo_plat_pref.currentData() or "spotify")
            _mp.salvar_preferida(musica, plat)
            self.lbl_sub.setText(f"Favorita salva ({'YouTube' if plat == 'youtube' else 'Spotify'})")
        except Exception as exc:
            self.lbl_sub.setText(f"Erro ao salvar favorita: {exc}")

    def _tocar_musica_preferida(self):
        self._salvar_musica_preferida()
        try:
            from stark import musica_preferida as _mp
            ok, msg = _mp.tocar_preferida_em_segundo_plano(abaixar_volume=False, ignorar_cooldown=True)
            self.lbl_sub.setText(msg if ok else msg)
        except Exception as exc:
            self.lbl_sub.setText(f"Erro ao tocar: {exc}")




# ==========================================================
# CARD 1: CLIMA & SEMANA
# ==========================================================

# ==========================================================
# WIDGET DE ANIMA??O 3D DO CLIMA (PROFUNDIDADE E GRADIENTES)
# ==========================================================
class AnimacaoClima(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(78)
        self.condicao = "nublado"
        self.fase = 0.0
        self.base_dir = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent)) / "imagem e icone"
        self.pixmaps = {}
        self.movies = {}

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.lbl_gif = QLabel(self)
        self.lbl_gif.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_gif.hide()
        lay.addWidget(self.lbl_gif)

        if self.base_dir.exists():
            for arq in self.base_dir.iterdir():
                if not arq.is_file():
                    continue
                nome = arq.stem.lower().strip()
                ext = arq.suffix.lower()
                if ext == ".gif":
                    mv = QMovie(str(arq))
                    mv.setScaledSize(QSize(72, 72))
                    self.movies[nome] = mv
                elif ext in (".png", ".jpg", ".jpeg", ".webp"):
                    pm = QPixmap(str(arq))
                    if not pm.isNull():
                        self.pixmaps[nome] = pm.scaled(
                            68, 68,
                            Qt.AspectRatioMode.KeepAspectRatio,
                            Qt.TransformationMode.SmoothTransformation
                        )

        self.timer = QTimer(self)
        self.timer.timeout.connect(self._tick)
        self.timer.start(40)
        self._atualizar_midia()

    def _atualizar_midia(self):
        for mv in self.movies.values():
            mv.stop()
        if self.condicao in self.movies:
            self.lbl_gif.setMovie(self.movies[self.condicao])
            self.movies[self.condicao].start()
            self.lbl_gif.show()
        else:
            self.lbl_gif.hide()

    def definir_condicao(self, texto):
        t = (texto or "").lower()
        hora = datetime.datetime.now().hour
        if any(k in t for k in ("trov", "tempest", "raio")):
            nova = "tempestade"
        elif any(k in t for k in ("chuv", "garoa", "aguaceiro", "precipit")):
            nova = "chuva"
        elif any(k in t for k in ("nubl", "encober", "nuve", "parcial", "nebl")):
            nova = "nublado"
        elif any(k in t for k in ("sol", "limpo", "claro", "ensolar")):
            nova = "noite" if (hora >= 18 or hora < 5) else "sol"
        else:
            nova = "noite" if (hora >= 18 or hora < 5) else "nublado"
        if nova != self.condicao:
            self.condicao = nova
            self._atualizar_midia()
        self.update()

    def _tick(self):
        self.fase = (self.fase + 0.06) % (math.pi * 200)
        if self.condicao not in self.movies:
            self.update()

    def paintEvent(self, event):
        if self.condicao in self.movies:
            return
        pm = self.pixmaps.get(self.condicao) or self.pixmaps.get("nublado")
        if not pm and self.pixmaps:
            pm = next(iter(self.pixmaps.values()))
        if not pm:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        dx = math.sin(self.fase * 0.5) * 4
        dy = math.cos(self.fase * 0.8) * 3
        x = (self.width() - pm.width()) / 2 + dx
        y = (self.height() - pm.height()) / 2 + dy
        p.drawPixmap(int(x), int(y), pm)


def _descricao_wmo_pt(codigo: int) -> str:
    mapa = {
        0: "Céu limpo",
        1: "Predomínio de sol",
        2: "Parcialmente nublado",
        3: "Nublado",
        45: "Neblina",
        48: "Nevoeiro",
        51: "Garoa leve",
        53: "Garoa moderada",
        55: "Garoa forte",
        56: "Garoa gelada",
        57: "Garoa gelada forte",
        61: "Chuva leve",
        63: "Chuva moderada",
        65: "Chuva forte",
        66: "Chuva gelada",
        67: "Chuva gelada forte",
        71: "Neve leve",
        73: "Neve moderada",
        75: "Neve forte",
        80: "Pancadas leves",
        81: "Pancadas de chuva",
        82: "Chuva intensa",
        95: "Tempestade",
        96: "Tempestade com granizo",
        99: "Tempestade severa",
    }
    return mapa.get(int(codigo), "Tempo variável")


class GraficoClima(QWidget):
    """Grafico holografico das proximas 24h (temperatura + chance de chuva)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._pontos = []
        self._mensagem = "Carregando gráfico..."
        self.setMinimumHeight(140)

    def definir_dados(self, pontos, mensagem: str = ""):
        self._pontos = list(pontos or [])
        self._mensagem = mensagem
        self.update()

    def paintEvent(self, event):
        from PyQt6.QtCore import QPointF, QRectF, Qt
        from PyQt6.QtGui import QBrush, QColor, QFont, QLinearGradient, QPainter, QPainterPath, QPen

        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w = float(self.width())
        h = float(self.height())

        if not self._pontos or w < 60 or h < 60:
            p.setPen(QColor("#7FA3B3"))
            p.setFont(QFont("Segoe UI", 9))
            p.drawText(QRectF(0, 0, w, h), Qt.AlignmentFlag.AlignCenter, self._mensagem or "Sem dados")
            p.end()
            return

        pad_l, pad_r, pad_t, pad_b = 18.0, 18.0, 26.0, 30.0
        pw = max(10.0, w - pad_l - pad_r)
        ph = max(10.0, h - pad_t - pad_b)
        base_y = pad_t + ph

        temps = [float(pt["temp"]) for pt in self._pontos]
        t_min = min(temps)
        t_max = max(temps)
        if abs(t_max - t_min) < 1.0:
            t_min -= 2.0
            t_max += 2.0
        else:
            margem = (t_max - t_min) * 0.16
            t_min -= margem
            t_max += margem

        # Linhas de grade sutis
        p.setPen(QPen(QColor(0, 229, 255, 22), 1.0, Qt.PenStyle.DashLine))
        for frac in (0.0, 0.5, 1.0):
            gy = pad_t + ph * frac
            p.drawLine(QPointF(pad_l, gy), QPointF(pad_l + pw, gy))

        n = len(self._pontos)
        step_x = pw / max(1, n - 1)
        coords = []
        for i, pt in enumerate(self._pontos):
            x = pad_l + i * step_x
            frac = (float(pt["temp"]) - t_min) / (t_max - t_min)
            y = base_y - frac * ph
            coords.append(QPointF(x, y))

        # Barras de probabilidade de chuva
        bar_w = max(8.0, min(20.0, step_x * 0.42))
        font_chuva = QFont("Segoe UI", 7)
        p.setFont(font_chuva)
        for i, pt in enumerate(self._pontos):
            prob = max(0, min(100, int(pt.get("chuva", 0) or 0)))
            if prob > 0:
                bh = (prob / 100.0) * (ph * 0.46)
                bx = coords[i].x() - bar_w / 2.0
                by = base_y - bh
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QColor(56, 189, 248, 62))
                p.drawRoundedRect(QRectF(bx, by, bar_w, bh), 3.0, 3.0)
                if prob >= 20:
                    p.setPen(QColor(125, 211, 252, 200))
                    p.drawText(
                        QRectF(bx - 8.0, by - 11.0, bar_w + 16.0, 11.0),
                        Qt.AlignmentFlag.AlignCenter,
                        f"{prob}%",
                    )

        # Curva suave da temperatura
        curva = QPainterPath()
        curva.moveTo(coords[0])
        for i in range(1, len(coords)):
            cx = (coords[i - 1].x() + coords[i].x()) / 2.0
            curva.cubicTo(cx, coords[i - 1].y(), cx, coords[i].y(), coords[i].x(), coords[i].y())

        area = QPainterPath(curva)
        area.lineTo(coords[-1].x(), base_y)
        area.lineTo(coords[0].x(), base_y)
        area.closeSubpath()

        grad = QLinearGradient(0.0, pad_t, 0.0, base_y)
        grad.setColorAt(0.0, QColor(0, 229, 255, 88))
        grad.setColorAt(1.0, QColor(0, 229, 255, 4))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(grad))
        p.drawPath(area)

        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(QColor(0, 229, 255, 235), 2.2))
        p.drawPath(curva)

        # Pontos, temperaturas e horarios
        font_temp = QFont("Segoe UI", 8, QFont.Weight.Bold)
        font_hora = QFont("Segoe UI", 8)
        for i, pt in enumerate(self._pontos):
            c = coords[i]
            is_agora = (i == 0)
            if is_agora:
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QColor(0, 229, 255, 70))
                p.drawEllipse(c, 7.5, 7.5)
                p.setBrush(QColor("#FFFFFF"))
                p.setPen(QPen(QColor("#00E5FF"), 2.0))
                p.drawEllipse(c, 3.8, 3.8)
            else:
                p.setPen(QPen(QColor("#041521"), 1.2))
                p.setBrush(QColor("#00E5FF"))
                p.drawEllipse(c, 2.8, 2.8)

            p.setFont(font_temp)
            p.setPen(QColor("#E8FCFF") if not is_agora else QColor("#00E5FF"))
            p.drawText(
                QRectF(c.x() - 22.0, c.y() - 19.0, 44.0, 15.0),
                Qt.AlignmentFlag.AlignCenter,
                f"{int(round(pt['temp']))}°",
            )

            p.setFont(font_hora)
            p.setPen(QColor("#00E5FF") if is_agora else QColor("#8CA6B5"))
            p.drawText(
                QRectF(c.x() - 22.0, base_y + 5.0, 44.0, 16.0),
                Qt.AlignmentFlag.AlignCenter,
                pt.get("hora", ""),
            )

        p.end()


class CardClima(QWidget):
    _clima_pronto = pyqtSignal(dict)

    def __init__(self):
        super().__init__()
        self.cidade = CIDADE_PADRAO
        self._buscando = False
        self._clima_pronto.connect(self._ao_clima_pronto)

        lay = QHBoxLayout(self)
        lay.setContentsMargins(8, 6, 8, 6)
        lay.setSpacing(10)

        # Cartao esquerdo: cidade + temperatura atual + animacao
        self.box_clima = QFrame()
        self.box_clima.setFixedWidth(168)
        self.box_clima.setCursor(Qt.CursorShape.PointingHandCursor)
        self.box_clima.setStyleSheet("""
            QFrame {
                background-color: rgba(255, 255, 255, 0.06);
                border-radius: 14px;
                border: 1px solid rgba(0, 229, 255, 0.16);
            }
        """)
        self.box_clima.mousePressEvent = self._trocar_cidade
        c_lay = QVBoxLayout(self.box_clima)
        c_lay.setContentsMargins(10, 9, 10, 9)
        c_lay.setSpacing(3)

        self.lbl_cidade = QLabel(str(self.cidade))
        self.lbl_cidade.setWordWrap(True)
        self.lbl_cidade.setStyleSheet("font-size: 12px; font-weight: 700; color: #FFFFFF; border: none; background: transparent;")

        self.lbl_temp = QLabel("--°C")
        self.lbl_temp.setStyleSheet("font-size: 26px; font-weight: 700; color: #00E5FF; border: none; background: transparent;")

        self.lbl_cond = QLabel("Consultando...")
        self.lbl_cond.setWordWrap(True)
        self.lbl_cond.setStyleSheet("font-size: 10px; color: #B6E9F5; font-weight: 600; border: none; background: transparent;")

        self.anim_clima = AnimacaoClima()

        self.lbl_detalhes = QLabel("Umidade --% · Vento -- km/h")
        self.lbl_detalhes.setWordWrap(True)
        self.lbl_detalhes.setStyleSheet("font-size: 9px; color: #8CA6B5; border: none; background: transparent;")

        lbl_dica = QLabel("Clique para mudar a cidade")
        lbl_dica.setStyleSheet("font-size: 9px; color: #6B7C88; border: none; background: transparent;")

        c_lay.addWidget(self.lbl_cidade)
        c_lay.addWidget(self.lbl_temp)
        c_lay.addWidget(self.lbl_cond)
        c_lay.addStretch(1)
        c_lay.addWidget(self.anim_clima)
        c_lay.addStretch(1)
        c_lay.addWidget(self.lbl_detalhes)
        c_lay.addWidget(lbl_dica)

        # Cartao direito: grafico das proximas 24h (sem calendario)
        box_graf = QFrame()
        box_graf.setStyleSheet("""
            QFrame {
                background-color: rgba(3, 14, 24, 0.72);
                border-radius: 14px;
                border: 1px solid rgba(0, 229, 255, 0.16);
            }
        """)
        g_lay = QVBoxLayout(box_graf)
        g_lay.setContentsMargins(10, 8, 10, 8)
        g_lay.setSpacing(4)

        topo = QHBoxLayout()
        topo.setContentsMargins(0, 0, 0, 0)
        lbl_titulo = QLabel("PREVISÃO 24H")
        lbl_titulo.setStyleSheet("color: #8FEBFF; font-size: 10px; font-weight: 700; letter-spacing: 1px; border: none; background: transparent;")
        self.lbl_resumo = QLabel("Mín --° / Máx --° · Chuva --%")
        self.lbl_resumo.setStyleSheet("color: #A8CBE0; font-size: 10px; border: none; background: transparent;")
        btn_atualizar = QPushButton("↻")
        btn_atualizar.setFixedSize(22, 22)
        btn_atualizar.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_atualizar.setToolTip("Atualizar clima")
        btn_atualizar.setStyleSheet(
            "QPushButton { background: rgba(0,229,255,0.12); color: #8FEBFF; border: 1px solid rgba(0,229,255,0.32); "
            "border-radius: 11px; font-size: 12px; font-weight: 700; padding: 0; }"
            "QPushButton:hover { background: rgba(0,229,255,0.28); color: #FFFFFF; }"
        )
        btn_atualizar.clicked.connect(self.atualizar_clima)
        topo.addWidget(lbl_titulo)
        topo.addStretch(1)
        topo.addWidget(self.lbl_resumo)
        topo.addWidget(btn_atualizar)
        g_lay.addLayout(topo)

        self.grafico = GraficoClima()
        g_lay.addWidget(self.grafico, 1)

        legenda = QLabel("Linha: temperatura (°C)  ·  Barras: chance de chuva (%)")
        legenda.setStyleSheet("color: #6B8796; font-size: 9px; border: none; background: transparent;")
        g_lay.addWidget(legenda)

        lay.addWidget(self.box_clima, 0)
        lay.addWidget(box_graf, 1)

        QTimer.singleShot(500, self.atualizar_clima)

    def _trocar_cidade(self, event):
        dlg = QInputDialog(None)
        dlg.setWindowTitle("Cidade")
        dlg.setLabelText("Digite o nome da cidade:")
        dlg.setTextValue(self.cidade)
        dlg.setWindowFlags(Qt.WindowType.Dialog | Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.WindowCloseButtonHint)
        dlg.setStyleSheet(
            "QWidget { background: #1e1e2e; color: #ffffff; font-size: 13px; } "
            "QLineEdit { background: #2b2b3d; color: #ffffff; padding: 6px; border: 1px solid #45475a; border-radius: 6px; } "
            "QPushButton { background: #2b2b3d; color: #ffffff; padding: 6px 14px; border-radius: 6px; } "
            "QPushButton:hover { background: #3e405b; }"
        )
        janela = self.window()
        if janela:
            geo = janela.frameGeometry()
            dlg.adjustSize()
            dlg.move(geo.center().x() - dlg.width() // 2, geo.bottom() + 8)
        dlg.show()
        dlg.raise_()
        dlg.activateWindow()
        ok = bool(dlg.exec())
        nova = dlg.textValue()
        if ok and nova.strip():
            self.cidade = nova.strip()
            self.lbl_cidade.setText(self.cidade)
            self.atualizar_clima()

    def atualizar_clima(self):
        if self._buscando:
            return
        self._buscando = True
        cidade = self.cidade.strip() or str(CIDADE_PADRAO)

        def _worker():
            import urllib.parse as _up
            resultado = {"ok": False, "cidade": cidade, "erro": "sem conexão"}
            try:
                q = _up.quote(cidade)
                rg = requests.get(
                    f"https://geocoding-api.open-meteo.com/v1/search?name={q}&count=1&language=pt&format=json",
                    headers={"User-Agent": "StarkAssistant/2.0"},
                    timeout=6,
                )
                if rg.status_code == 200:
                    res = (rg.json().get("results") or [])
                    if res:
                        g = res[0]
                        lat = g["latitude"]
                        lon = g["longitude"]
                        nome = g.get("name") or cidade
                        rf = requests.get(
                            "https://api.open-meteo.com/v1/forecast"
                            f"?latitude={lat}&longitude={lon}"
                            "&current=temperature_2m,apparent_temperature,relative_humidity_2m,weather_code,wind_speed_10m"
                            "&hourly=temperature_2m,precipitation_probability"
                            "&timezone=auto&forecast_days=2",
                            headers={"User-Agent": "StarkAssistant/2.0"},
                            timeout=6,
                        )
                        if rf.status_code == 200:
                            d = rf.json()
                            cur = d.get("current") or {}
                            hourly = d.get("hourly") or {}
                            times = hourly.get("time") or []
                            temps = hourly.get("temperature_2m") or []
                            probs = hourly.get("precipitation_probability") or []

                            cur_h = str(cur.get("time", ""))[:13]
                            ini = 0
                            for idx, tm in enumerate(times):
                                if str(tm)[:13] == cur_h:
                                    ini = idx
                                    break
                            else:
                                ini = min(datetime.datetime.now().hour, max(0, len(times) - 1))

                            pontos = []
                            for k in range(9):
                                j = ini + k * 3
                                if j >= len(times) or j >= len(temps):
                                    break
                                t_val = temps[j]
                                if t_val is None:
                                    continue
                                pr_val = probs[j] if j < len(probs) and probs[j] is not None else 0
                                h_str = "Agora" if k == 0 else str(times[j])[11:13] + "h"
                                pontos.append({"hora": h_str, "temp": float(t_val), "chuva": int(pr_val)})

                            if pontos:
                                wcode = int(cur.get("weather_code", 2) or 2)
                                resultado = {
                                    "ok": True,
                                    "cidade": nome,
                                    "temp": float(cur.get("temperature_2m", pontos[0]["temp"])),
                                    "sensacao": float(cur.get("apparent_temperature", pontos[0]["temp"])),
                                    "umidade": int(cur.get("relative_humidity_2m", 0) or 0),
                                    "vento": float(cur.get("wind_speed_10m", 0) or 0),
                                    "condicao": _descricao_wmo_pt(wcode),
                                    "pontos": pontos,
                                }
            except Exception:
                pass

            if not resultado["ok"]:
                try:
                    q = _up.quote(cidade)
                    rw = requests.get(f"https://wttr.in/{q}?format=j1", timeout=6, headers={"User-Agent": "StarkAssistant/2.0"})
                    if rw.status_code == 200:
                        dw = rw.json()
                        cur = (dw.get("current_condition") or [{}])[0]
                        dia0 = (dw.get("weather") or [{}])[0]
                        horas = dia0.get("hourly") or []
                        pontos = []
                        for h_item in horas:
                            hh = str(h_item.get("time", "0")).zfill(4)[:2] + "h"
                            pontos.append({
                                "hora": hh,
                                "temp": float(h_item.get("tempC", 0)),
                                "chuva": int(h_item.get("chanceofrain", 0) or 0),
                            })
                        desc_list = cur.get("lang_pt") or cur.get("weatherDesc") or [{}]
                        cond_txt = str(desc_list[0].get("value", "Variável")).strip()
                        resultado = {
                            "ok": True,
                            "cidade": cidade,
                            "temp": float(cur.get("temp_C", 0)),
                            "sensacao": float(cur.get("FeelsLikeC", cur.get("temp_C", 0))),
                            "umidade": int(cur.get("humidity", 0) or 0),
                            "vento": float(cur.get("windspeedKmph", 0) or 0),
                            "condicao": cond_txt,
                            "pontos": pontos,
                        }
                except Exception:
                    pass

            self._clima_pronto.emit(resultado)

        threading.Thread(target=_worker, daemon=True, name="StarkClima").start()

    def _ao_clima_pronto(self, dados: dict):
        self._buscando = False
        if not dados.get("ok"):
            self.lbl_temp.setText("--°C")
            self.lbl_cond.setText(dados.get("erro", "indisponível"))
            self.grafico.definir_dados([], "Não foi possível carregar o gráfico agora.")
            return

        self.lbl_cidade.setText(str(dados["cidade"]))
        self.lbl_temp.setText(f"{int(round(dados['temp']))}°C")
        cond = str(dados.get("condicao", ""))
        self.lbl_cond.setText(cond)
        self.anim_clima.definir_condicao(cond)
        self.lbl_detalhes.setText(
            f"Sensação {int(round(dados['sensacao']))}° · Umidade {dados['umidade']}% · Vento {int(round(dados['vento']))} km/h"
        )
        pontos = dados.get("pontos") or []
        if pontos:
            t_min = min(p["temp"] for p in pontos)
            t_max = max(p["temp"] for p in pontos)
            ch_max = max(p.get("chuva", 0) for p in pontos)
            self.lbl_resumo.setText(f"Mín {int(round(t_min))}° / Máx {int(round(t_max))}° · Chuva {ch_max}%")
        self.grafico.definir_dados(pontos)



# ==========================================================
# CARD 2: FOCO (POMODORO)
# ==========================================================


# ==========================================================
# CARD 3: TAREFAS (SALVAS EM JSON)
# ==========================================================
class ItemNoticiaFrame(QFrame):
    """Linha clicavel para abrir noticia no navegador padrao."""

    def __init__(self, titulo: str, meta: str, url: str, parent=None):
        super().__init__(parent)
        self._url = (url or "").strip()
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setStyleSheet(
            "ItemNoticiaFrame { background: rgba(255,255,255,0.04); border: 1px solid rgba(0,229,255,0.14); border-radius: 9px; }"
            "ItemNoticiaFrame:hover { background: rgba(0,229,255,0.12); border: 1px solid rgba(0,229,255,0.42); }"
        )
        lay = QVBoxLayout(self)
        lay.setContentsMargins(9, 6, 9, 6)
        lay.setSpacing(2)

        lbl_t = QLabel(titulo)
        lbl_t.setWordWrap(True)
        lbl_t.setStyleSheet("color: #E8FCFF; font-size: 11px; font-weight: 600; background: transparent; border: none;")
        lay.addWidget(lbl_t)

        if meta:
            lbl_m = QLabel(meta)
            lbl_m.setStyleSheet("color: #79C7D9; font-size: 9px; background: transparent; border: none;")
            lay.addWidget(lbl_m)

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and self._url.startswith(("http://", "https://")):
            webbrowser.open(self._url)
        super().mousePressEvent(event)


class CardNoticias(QWidget):
    """Feed diario de noticias via RSS (sem chave de API, Windows/Linux/macOS)."""

    _noticias_prontas = pyqtSignal(str, list, str)
    _FEEDS = {
        "geral": (
            "Geral",
            [
                "https://news.google.com/rss?hl=pt-BR&gl=BR&ceid=BR:pt-419",
                "https://g1.globo.com/rss/g1/",
            ],
        ),
        "tech": (
            "Tech",
            [
                "https://news.google.com/rss/headlines/section/topic/TECHNOLOGY?hl=pt-BR&gl=BR&ceid=BR:pt-419",
            ],
        ),
        "esportes": (
            "Esportes",
            [
                "https://news.google.com/rss/headlines/section/topic/SPORTS?hl=pt-BR&gl=BR&ceid=BR:pt-419",
            ],
        ),
    }

    def __init__(self):
        super().__init__()
        self._categoria = "geral"
        self._cache = {}
        self._buscando = False
        self._noticias_prontas.connect(self._ao_receber_noticias)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(8, 6, 8, 6)
        lay.setSpacing(6)

        topo = QHBoxLayout()
        topo.setSpacing(5)
        lbl_tit = QLabel("NOTÍCIAS DO DIA")
        lbl_tit.setStyleSheet("color: #00E5FF; font-size: 11px; font-weight: 700; letter-spacing: 1px;")
        topo.addWidget(lbl_tit)
        topo.addStretch(1)

        self._botoes_cat = {}
        for chave, (rotulo, _) in self._FEEDS.items():
            btn = QPushButton(rotulo)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.clicked.connect(lambda _c=False, cat=chave: self.selecionar_categoria(cat))
            topo.addWidget(btn)
            self._botoes_cat[chave] = btn

        self.btn_refresh = QPushButton("↻")
        self.btn_refresh.setFixedSize(24, 22)
        self.btn_refresh.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_refresh.setToolTip("Atualizar notícias")
        self.btn_refresh.setStyleSheet(
            "QPushButton { background: rgba(0,229,255,0.14); color: #DDF8FF; border: 1px solid rgba(0,229,255,0.35); "
            "border-radius: 7px; font-size: 12px; font-weight: 700; padding: 0; }"
            "QPushButton:hover { background: rgba(0,229,255,0.30); color: #FFFFFF; }"
        )
        self.btn_refresh.clicked.connect(lambda: self.atualizar(forcar=True))
        topo.addWidget(self.btn_refresh)
        lay.addLayout(topo)

        self.area = QScrollArea()
        self.area.setWidgetResizable(True)
        self.area.setFrameShape(QFrame.Shape.NoFrame)
        self.area.setStyleSheet(
            "QScrollArea { background: transparent; border: none; }"
            "QScrollBar:vertical { width: 6px; background: transparent; }"
            "QScrollBar::handle:vertical { background: rgba(0,229,255,0.32); border-radius: 3px; }"
        )
        self.lista_widget = QWidget()
        self.lista_widget.setStyleSheet("background: transparent;")
        self.lista_lay = QVBoxLayout(self.lista_widget)
        self.lista_lay.setContentsMargins(0, 0, 4, 0)
        self.lista_lay.setSpacing(5)
        self.area.setWidget(self.lista_widget)
        lay.addWidget(self.area, 1)

        self.lbl_status = QLabel("Clique em uma manchete para abrir no navegador.")
        self.lbl_status.setStyleSheet("color: #7FA3B3; font-size: 9px;")
        lay.addWidget(self.lbl_status)

        self._estilizar_cats()
        self._mostrar_aviso("Abra a aba Notícias para carregar as manchetes de hoje.")

    def _estilizar_cats(self):
        for chave, btn in self._botoes_cat.items():
            if chave == self._categoria:
                btn.setStyleSheet(
                    "QPushButton { background: rgba(0,229,255,0.28); color: #FFFFFF; border: 1px solid #00E5FF; "
                    "border-radius: 7px; font-size: 10px; font-weight: 700; padding: 2px 8px; }"
                )
            else:
                btn.setStyleSheet(
                    "QPushButton { background: rgba(255,255,255,0.06); color: #A8CBE0; border: 1px solid rgba(0,229,255,0.18); "
                    "border-radius: 7px; font-size: 10px; font-weight: 600; padding: 2px 8px; }"
                    "QPushButton:hover { background: rgba(0,229,255,0.14); color: #FFFFFF; }"
                )

    def _limpar_lista(self):
        while self.lista_lay.count():
            item = self.lista_lay.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

    def _mostrar_aviso(self, msg: str):
        self._limpar_lista()
        lbl = QLabel(msg)
        lbl.setWordWrap(True)
        lbl.setStyleSheet("color: #8CA6B5; font-size: 11px; padding: 12px;")
        self.lista_lay.addWidget(lbl)
        self.lista_lay.addStretch(1)

    def _renderizar_itens(self, itens: list):
        self._limpar_lista()
        if not itens:
            self._mostrar_aviso("Nenhuma notícia encontrada agora.")
            return
        for it in itens:
            meta_partes = [p for p in (it.get("fonte", ""), it.get("tempo", "")) if p]
            card = ItemNoticiaFrame(it["titulo"], " · ".join(meta_partes), it.get("url", ""))
            self.lista_lay.addWidget(card)
        self.lista_lay.addStretch(1)

    def selecionar_categoria(self, cat: str):
        if cat not in self._FEEDS:
            return
        self._categoria = cat
        self._estilizar_cats()
        cached = self._cache.get(cat)
        if cached and (time.time() - cached[0]) < 900:
            self._renderizar_itens(cached[1])
            hora_txt = datetime.datetime.fromtimestamp(cached[0]).strftime("%H:%M")
            self.lbl_status.setText(f"{len(cached[1])} manchetes · atualizado às {hora_txt}")
            self._salvar_cache_disco()
        else:
            self.atualizar(forcar=True)

    def garantir_atualizado(self):
        cached = self._cache.get(self._categoria)
        if not cached or (time.time() - cached[0]) >= 900:
            self.atualizar(forcar=True)

    def atualizar(self, forcar: bool = False):
        cat = self._categoria
        if not forcar:
            cached = self._cache.get(cat)
            if cached and (time.time() - cached[0]) < 900:
                self._renderizar_itens(cached[1])
                return
        if self._buscando:
            return
        self._buscando = True
        self.btn_refresh.setEnabled(False)
        self.lbl_status.setText("Buscando notícias...")
        if cat not in self._cache:
            self._mostrar_aviso("Carregando manchetes do dia...")

        urls = list(self._FEEDS[cat][1])

        def _formatar_tempo(pub_raw: str) -> str:
            import email.utils as _eu
            if not pub_raw:
                return ""
            try:
                dt = _eu.parsedate_to_datetime(pub_raw)
                if dt.tzinfo is None:
                    dt = dt.replace(tzinfo=datetime.timezone.utc)
                agora = datetime.datetime.now(datetime.timezone.utc)
                seg = int((agora - dt.astimezone(datetime.timezone.utc)).total_seconds())
                if seg < 60:
                    return "agora"
                if seg < 3600:
                    return f"há {seg // 60} min"
                if seg < 86400:
                    return f"há {seg // 3600} h"
                return dt.astimezone().strftime("%d/%m %H:%M")
            except Exception:
                return ""

        def _worker():
            import html as _html
            import xml.etree.ElementTree as ET
            itens = []
            erro = ""
            for url in urls:
                try:
                    r = requests.get(url, headers={"User-Agent": "StarkAssistant/2.0"}, timeout=7)
                    if r.status_code != 200:
                        erro = f"HTTP {r.status_code}"
                        continue
                    raiz = ET.fromstring(r.content)
                    for el in raiz.findall(".//item")[:12]:
                        titulo = _html.unescape((el.findtext("title") or "").strip())
                        link = (el.findtext("link") or "").strip()
                        fonte_el = el.find("source")
                        fonte = _html.unescape((fonte_el.text or "").strip()) if fonte_el is not None else ""
                        if not fonte and " - " in titulo:
                            partes = titulo.rsplit(" - ", 1)
                            if len(partes[1]) <= 36:
                                titulo, fonte = partes[0].strip(), partes[1].strip()
                        elif fonte and titulo.endswith(f" - {fonte}"):
                            titulo = titulo[: -(len(fonte) + 3)].strip()
                        if not titulo or not link.startswith(("http://", "https://")):
                            continue
                        tempo = _formatar_tempo((el.findtext("pubDate") or "").strip())
                        itens.append({"titulo": titulo, "url": link, "fonte": fonte, "tempo": tempo})
                    if itens:
                        erro = ""
                        break
                except Exception as exc:
                    erro = str(exc)
            self._noticias_prontas.emit(cat, itens, erro)

        threading.Thread(target=_worker, daemon=True, name="StarkNoticias").start()

    def _ao_receber_noticias(self, cat: str, itens: list, erro: str):
        self._buscando = False
        self.btn_refresh.setEnabled(True)
        if itens:
            agora_ts = time.time()
            self._cache[cat] = (agora_ts, itens)
            self._salvar_cache_disco()
            if cat == self._categoria:
                self._renderizar_itens(itens)
                self.lbl_status.setText(
                    f"{len(itens)} manchetes · atualizado às {datetime.datetime.fromtimestamp(agora_ts).strftime('%H:%M')} · clique para abrir"
                )
        elif cat == self._categoria:
            self._mostrar_aviso("Não foi possível carregar as notícias agora.")
            self.lbl_status.setText(f"Falha ao atualizar: {erro or 'sem conexão'}")

    @staticmethod
    def _caminho_cache_noticias() -> Path:
        return PASTA_DADOS_STARK / "noticias_atuais.json"

    def _salvar_cache_disco(self):
        try:
            arq = self._caminho_cache_noticias()
            arq.parent.mkdir(parents=True, exist_ok=True)
            cached_atual = self._cache.get(self._categoria)
            por_cat = {
                k: {
                    "atualizado_em": float(v[0]),
                    "itens": v[1][:10],
                }
                for k, v in self._cache.items()
                if v and v[1]
            }
            payload = {
                "categoria": self._categoria,
                "atualizado_em": float(cached_atual[0]) if cached_atual else time.time(),
                "itens": (cached_atual[1][:10] if cached_atual else []),
                "por_categoria": por_cat,
            }
            tmp = arq.with_suffix(".tmp")
            tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
            os.replace(tmp, arq)
        except Exception:
            pass

    def resumo_falado(self, limite: int = 4) -> str:
        cached = self._cache.get(self._categoria)
        if not cached or not cached[1]:
            return ""
        rotulo = self._FEEDS.get(self._categoria, ("Geral", []))[0]
        partes = []
        for idx, it in enumerate(cached[1][: max(1, int(limite))], 1):
            titulo = str(it.get("titulo") or "").strip().rstrip(".")
            fonte = str(it.get("fonte") or "").strip()
            if not titulo:
                continue
            partes.append(f"{idx}. {titulo} ({fonte})" if fonte else f"{idx}. {titulo}")
        if not partes:
            return ""
        return f"Principais notícias de {rotulo}: " + "; ".join(partes) + "."



# ==========================================================
# CARD 4: MEU PC
# ==========================================================
from PyQt6.QtCore import pyqtSignal as _PcPyqtSignal


class _MolduraHUD(QFrame):
    """Moldura holografica translucida com grade sutil e cantoneiras ciano."""

    def __init__(self, parent=None, cor_acento: str = "#00E5FF"):
        super().__init__(parent)
        self._cor_acento = cor_acento
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, False)

    def definir_acento(self, cor_hex: str):
        self._cor_acento = cor_hex
        self.update()

    def paintEvent(self, event):
        from PyQt6.QtCore import QPointF, QRectF
        from PyQt6.QtGui import QColor, QLinearGradient, QPainter, QPainterPath, QPen

        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect()).adjusted(1.0, 1.0, -1.0, -1.0)
        ac = QColor(self._cor_acento)
        if not ac.isValid():
            ac = QColor("#00E5FF")

        path = QPainterPath()
        path.addRoundedRect(r, 14.0, 14.0)

        grad = QLinearGradient(r.topLeft(), r.bottomRight())
        grad.setColorAt(0.0, QColor(4, 24, 38, 178))
        grad.setColorAt(0.55, QColor(3, 15, 27, 158))
        grad.setColorAt(1.0, QColor(6, 28, 44, 178))
        p.fillPath(path, grad)

        p.save()
        p.setClipPath(path)
        p.setPen(QPen(QColor(ac.red(), ac.green(), ac.blue(), 11), 1.0))
        yy = r.top() + 3.0
        while yy < r.bottom():
            p.drawLine(QPointF(r.left(), yy), QPointF(r.right(), yy))
            yy += 4.0
        p.restore()

        p.setPen(QPen(QColor(ac.red(), ac.green(), ac.blue(), 75), 1.0))
        p.drawPath(path)

        L = 12.0
        pen_c = QPen(QColor(ac.red(), ac.green(), ac.blue(), 228), 1.8)
        pen_c.setCapStyle(Qt.PenCapStyle.RoundCap)
        p.setPen(pen_c)
        x0, y0, x1, y1 = r.left() + 1.0, r.top() + 1.0, r.right() - 1.0, r.bottom() - 1.0
        p.drawLine(QPointF(x0, y0 + L), QPointF(x0, y0))
        p.drawLine(QPointF(x0, y0), QPointF(x0 + L, y0))
        p.drawLine(QPointF(x1 - L, y0), QPointF(x1, y0))
        p.drawLine(QPointF(x1, y0), QPointF(x1, y0 + L))
        p.drawLine(QPointF(x0, y1 - L), QPointF(x0, y1))
        p.drawLine(QPointF(x0, y1), QPointF(x0 + L, y1))
        p.drawLine(QPointF(x1 - L, y1), QPointF(x1, y1))
        p.drawLine(QPointF(x1, y1), QPointF(x1, y1 - L))
        p.end()


class _ArcoHoloMetrica(QWidget):
    """Medidor circular estilo Arc Reactor compativel com API basica de QProgressBar."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._min = 0
        self._max = 100
        self._val = 0
        self.setFixedSize(78, 78)

    def setRange(self, vmin: int, vmax: int):
        self._min = int(vmin)
        self._max = max(self._min + 1, int(vmax))
        self.update()

    def setMinimum(self, vmin: int):
        self._min = int(vmin)
        self.update()

    def setMaximum(self, vmax: int):
        self._max = max(self._min + 1, int(vmax))
        self.update()

    def setValue(self, val: int):
        v = max(self._min, min(self._max, int(round(float(val)))))
        if v != self._val:
            self._val = v
            self.update()

    def value(self) -> int:
        return self._val

    def setTextVisible(self, _v: bool):
        pass

    def setFormat(self, _fmt: str):
        pass

    def setStyleSheet(self, _css: str):
        # Ignora CSS antigo (verde/amarelo) para manter paleta holografica coerente
        pass

    def setFixedHeight(self, _h: int):
        pass

    def paintEvent(self, event):
        import math

        from PyQt6.QtCore import QPointF, QRectF
        from PyQt6.QtGui import QColor, QFont, QPainter, QPen, QRadialGradient

        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)

        cx, cy = self.width() / 2.0, self.height() / 2.0
        frac = max(0.0, min(1.0, (self._val - self._min) / float(max(1, self._max - self._min))))
        pct = int(round(frac * 100))

        if pct >= 90:
            cor = QColor("#FF5C77")
        elif pct >= 75:
            cor = QColor("#FBBF24")
        else:
            cor = QColor("#00E5FF")

        glow = QRadialGradient(QPointF(cx, cy), 38.0)
        glow.setColorAt(0.0, QColor(cor.red(), cor.green(), cor.blue(), 46))
        glow.setColorAt(0.7, QColor(cor.red(), cor.green(), cor.blue(), 16))
        glow.setColorAt(1.0, QColor(cor.red(), cor.green(), cor.blue(), 0))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(glow)
        p.drawEllipse(QPointF(cx, cy), 38.0, 38.0)

        # Trilha de ticks HUD
        p.setPen(QPen(QColor(cor.red(), cor.green(), cor.blue(), 44), 1.0))
        for deg in range(0, 360, 15):
            rad = math.radians(deg)
            r1 = 35.0
            r2 = 31.5 if deg % 45 == 0 else 33.0
            p.drawLine(
                QPointF(cx + math.cos(rad) * r1, cy + math.sin(rad) * r1),
                QPointF(cx + math.cos(rad) * r2, cy + math.sin(rad) * r2),
            )

        # Trilho base
        r_arco = QRectF(cx - 27.0, cy - 27.0, 54.0, 54.0)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(QColor(255, 255, 255, 26), 5.0))
        p.drawEllipse(r_arco)

        # Arco principal
        pen_v = QPen(cor, 5.2)
        pen_v.setCapStyle(Qt.PenCapStyle.RoundCap)
        p.setPen(pen_v)
        span = -int(round(frac * 360.0 * 16.0))
        if span != 0:
            p.drawArc(r_arco, 90 * 16, span)

        # Anel interno fino
        p.setPen(QPen(QColor(cor.red(), cor.green(), cor.blue(), 82), 1.0))
        p.drawEllipse(QPointF(cx, cy), 20.5, 20.5)

        # Percentual central
        p.setPen(QColor("#F2FDFF"))
        p.setFont(QFont("Segoe UI", 11, QFont.Weight.Bold))
        p.drawText(QRectF(cx - 26, cy - 12, 52, 24), Qt.AlignmentFlag.AlignCenter, f"{pct}%")
        p.end()


class CardMeuPC(QWidget):
    _sig_status = _PcPyqtSignal(str, str, str)  # (acao, mensagem, titulo_popup)
    _CAMINHO_DIAG = r"C:\ProgramData\StarkOtimizar\diagnostico.json"

    def __init__(self):
        super().__init__()
        self._otim_tool = None
        self._otim_ativo = False
        self._diag_ativo = False
        self._status_msg = ""
        self._status_ate = 0.0
        self._cores_barras = {}
        self._dlg_diag = None

        raiz = QVBoxLayout(self)
        raiz.setContentsMargins(6, 4, 6, 4)
        raiz.setSpacing(0)

        self.moldura = _MolduraHUD(self)
        raiz.addWidget(self.moldura)

        layout = QVBoxLayout(self.moldura)
        layout.setContentsMargins(14, 10, 14, 10)
        layout.setSpacing(8)

        cab = QHBoxLayout()
        cab.setContentsMargins(0, 0, 0, 0)
        lbl_cab = QLabel("● TELEMETRIA DO SISTEMA")
        lbl_cab.setStyleSheet("color: #00E5FF; font-size: 9.5px; font-weight: 700; letter-spacing: 1px; background: transparent; border: none;")
        cab.addWidget(lbl_cab)
        cab.addStretch(1)
        lbl_tag = QLabel("STARK // DIAG")
        lbl_tag.setStyleSheet(
            "color: #8FEBFF; font-size: 8px; font-weight: 700; letter-spacing: 0.8px; "
            "background: rgba(0,229,255,0.10); border: 1px solid rgba(0,229,255,0.28); "
            "border-radius: 6px; padding: 1px 6px;"
        )
        cab.addWidget(lbl_tag)
        layout.addLayout(cab)

        grid = QHBoxLayout()
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setSpacing(8)
        self.box_cpu, self.lbl_cpu, self.bar_cpu = self._criar_metrica("PROCESSADOR")
        self.box_ram, self.lbl_ram, self.bar_ram = self._criar_metrica("MEMÓRIA RAM")
        self.box_disco, self.lbl_disco, self.bar_disco = self._criar_metrica("DISCO C:")
        grid.addWidget(self.box_cpu, 1)
        grid.addWidget(self.box_ram, 1)
        grid.addWidget(self.box_disco, 1)
        layout.addLayout(grid, 1)

        acoes = QHBoxLayout()
        acoes.setContentsMargins(0, 0, 0, 0)
        acoes.setSpacing(6)

        self.btn_otimizar = QPushButton("⚡ Otimizar PC")
        self.btn_otimizar.setFixedHeight(30)
        self.btn_otimizar.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_otimizar.setToolTip("Executa o optimizerDuck com ponto de restauração (o Windows pode pedir permissão).")
        self.btn_otimizar.setStyleSheet("""
            QPushButton {
                background-color: rgba(0, 229, 255, 0.18);
                color: #E8FCFF;
                border-radius: 9px;
                font-size: 10.5px;
                font-weight: 700;
                padding: 0 12px;
                border: 1px solid rgba(0, 229, 255, 0.50);
            }
            QPushButton:hover { background-color: rgba(0, 229, 255, 0.34); color: #FFFFFF; }
            QPushButton:disabled { background-color: rgba(255, 255, 255, 0.05); color: #71717A; border-color: rgba(255,255,255,0.08); }
        """)
        self.btn_otimizar.clicked.connect(self.executar_otimizacao)

        self.btn_diag = QPushButton("◎ Diagnosticar")
        self.btn_diag.setFixedHeight(30)
        self.btn_diag.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_diag.setToolTip("Roda o diagnóstico geral do PC (StarkDiagnosticar) em segundo plano.")
        self.btn_diag.setStyleSheet("""
            QPushButton {
                background-color: rgba(46, 213, 115, 0.14);
                color: #CEFFE0;
                border-radius: 9px;
                font-size: 10.5px;
                font-weight: 700;
                padding: 0 12px;
                border: 1px solid rgba(46, 213, 115, 0.42);
            }
            QPushButton:hover { background-color: rgba(46, 213, 115, 0.28); color: #FFFFFF; }
            QPushButton:disabled { background-color: rgba(255, 255, 255, 0.05); color: #71717A; border-color: rgba(255,255,255,0.08); }
        """)
        self.btn_diag.clicked.connect(self.executar_diagnostico)

        self.btn_ver_diag = QPushButton("Último diag.")
        self.btn_ver_diag.setFixedHeight(30)
        self.btn_ver_diag.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_ver_diag.setToolTip("Abre o último diagnostico.json salvo em C:\\ProgramData\\StarkOtimizar.")
        self.btn_ver_diag.setStyleSheet("""
            QPushButton { background-color: rgba(255,255,255,0.06); color: #CBEAF5; border-radius: 9px; font-size: 10px; font-weight: 600; padding: 0 9px; border: 1px solid rgba(0,229,255,0.22); }
            QPushButton:hover { background-color: rgba(0,229,255,0.18); color: #FFFFFF; border-color: rgba(0,229,255,0.45); }
        """)
        self.btn_ver_diag.clicked.connect(self.abrir_ultimo_diagnostico)

        btn_taskmgr = QPushButton("Gerenciador ↗")
        btn_taskmgr.setFixedHeight(30)
        btn_taskmgr.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_taskmgr.setStyleSheet("""
            QPushButton { background-color: rgba(255,255,255,0.06); color: #CBEAF5; border-radius: 9px; font-size: 10px; font-weight: 600; padding: 0 9px; border: 1px solid rgba(0,229,255,0.22); }
            QPushButton:hover { background-color: rgba(0,229,255,0.18); color: #FFFFFF; border-color: rgba(0,229,255,0.45); }
        """)
        btn_taskmgr.clicked.connect(self._abrir_gerenciador)

        acoes.addWidget(self.btn_otimizar, 1)
        acoes.addWidget(self.btn_diag, 1)
        acoes.addWidget(self.btn_ver_diag)
        acoes.addWidget(btn_taskmgr)
        layout.addLayout(acoes)

        self.lbl_info = QLabel("")
        self.lbl_info.setFixedHeight(16)
        self.lbl_info.setStyleSheet("font-size: 9.5px; color: #8AC4D6; background: transparent; border: none;")
        layout.addWidget(self.lbl_info)

        self._sig_status.connect(self._ao_status)

        self.timer = QTimer(self)
        self.timer.timeout.connect(self.atualizar)
        self.timer.start(2000)
        self.atualizar()

    def _definir_status(self, texto: str, segundos: float = 10.0, destaque: bool = False) -> None:
        import time

        limpo = " ".join(str(texto or "").split())
        if len(limpo) > 64:
            limpo = limpo[:61] + "..."
        self._status_msg = limpo
        self._status_ate = time.monotonic() + max(1.0, segundos)
        cor = "#8FEBFF" if destaque else "#94A3B8"
        self.lbl_info.setStyleSheet(f"font-size: 10px; color: {cor};")
        self.lbl_info.setText(limpo)

    def _obter_ferramenta_otimizacao(self):
        if self._otim_tool is not None:
            return self._otim_tool
        import inspect

        src_dir = os.path.join(obter_pasta_base(), "src")
        if os.path.isdir(src_dir) and src_dir not in sys.path:
            sys.path.insert(0, src_dir)

        from stark.tools import otimizacao_tools as mod_otim

        cls = None
        for _nome, obj in inspect.getmembers(mod_otim, inspect.isclass):
            if obj.__module__ == mod_otim.__name__ and hasattr(obj, "otimizar_pc") and hasattr(obj, "diagnosticar_pc"):
                cls = obj
                break
        if cls is None:
            raise RuntimeError("Classe de otimização não encontrada em stark.tools.otimizacao_tools.")

        erros = []
        for fabrica in (
            lambda: cls(),
            lambda: cls(__import__("stark.config", fromlist=["Settings"]).Settings.from_env(exigir_chave=False)),
            lambda: cls(settings=__import__("stark.config", fromlist=["Settings"]).Settings.from_env(exigir_chave=False)),
            lambda: cls(
                __import__("stark.config", fromlist=["Settings"]).Settings.from_env(exigir_chave=False),
                confirm=lambda *_a, **_kw: True,
            ),
        ):
            try:
                self._otim_tool = fabrica()
                return self._otim_tool
            except TypeError as exc:
                erros.append(str(exc))
        raise RuntimeError("Não foi possível inicializar OtimizaçãoTools: " + " | ".join(erros))

    def executar_otimizacao(self) -> None:
        import threading

        if self._otim_ativo:
            return
        self._otim_ativo = True
        self.btn_otimizar.setEnabled(False)
        self.btn_otimizar.setText("Otimizando...")
        self._definir_status("Iniciando otimização do PC...", 30.0, destaque=True)

        def _worker():
            try:
                tool = self._obter_ferramenta_otimizacao()
                msg = str(tool.otimizar_pc())
            except Exception as exc:
                msg = f"Erro ao iniciar otimização: {exc}"
            self._sig_status.emit("otimizar_fim", msg, "Otimizar PC")

        threading.Thread(target=_worker, name="stark-ui-otimizar", daemon=True).start()

    def executar_diagnostico(self) -> None:
        import threading

        if self._diag_ativo:
            return
        self._diag_ativo = True
        self.btn_diag.setEnabled(False)
        self.btn_diag.setText("Analisando...")
        self._definir_status("Rodando diagnóstico geral do PC...", 40.0, destaque=True)

        def _worker():
            try:
                tool = self._obter_ferramenta_otimizacao()
                msg = str(tool.diagnosticar_pc())
            except Exception as exc:
                msg = f"Erro ao executar diagnóstico: {exc}"
            self._sig_status.emit("diagnostico_fim", msg, "Diagnóstico do PC")

        threading.Thread(target=_worker, name="stark-ui-diagnostico", daemon=True).start()

    def _formatar_diagnostico_json(self, dados: dict) -> str:
        partes = [f"Diagnóstico salvo ({dados.get('gerado_em', '?')}):"]
        alertas = dados.get("alertas") or []
        partes.append("Alertas: " + ("; ".join(str(a) for a in alertas) if alertas else "nenhum problema crítico detectado."))

        sis = dados.get("sistema") or {}
        if sis:
            partes.append(
                f"Sistema: {sis.get('windows', '?')} | Uptime: {sis.get('uptime_horas', '?')} h | "
                f"Integridade: {sis.get('integridade_windows', '?')}"
            )
            partes.append(
                f"CPU: {sis.get('cpu_nome', '?')} (uso {sis.get('cpu_uso_pct', '?')}%) | "
                f"RAM: {sis.get('ram_uso_pct', '?')}% ({sis.get('ram_livre_gb', '?')} GB livres de {sis.get('ram_total_gb', '?')} GB)"
            )
            gpus = sis.get("gpus") or []
            if gpus:
                partes.append("GPU: " + ", ".join(f"{g.get('nome', '?')} (driver {g.get('driver', '?')})" for g in gpus))
            bat = sis.get("bateria")
            if isinstance(bat, dict) and bat.get("carga_pct") is not None:
                partes.append(f"Bateria: {bat.get('carga_pct')}% ({bat.get('status', '?')})")
            ult = sis.get("ultima_atualizacao")
            if isinstance(ult, dict):
                partes.append(f"Última atualização Windows: {ult.get('id', '?')} em {ult.get('data', '?')}")

        d_log = dados.get("discos_logicos") or []
        if d_log:
            partes.append(
                "Espaço em disco: " + ", ".join(
                    f"{d.get('unidade', '?')} {d.get('livre_gb', '?')} GB livres ({d.get('livre_pct', '?')}% de {d.get('total_gb', '?')} GB)"
                    for d in d_log
                )
            )
        d_fis = dados.get("discos_fisicos") or []
        if d_fis:
            partes.append(
                "Saúde física dos discos: " + ", ".join(
                    f"{d.get('nome', '?')} ({d.get('tipo', '?')}, saúde: {d.get('saude', '?')})"
                    for d in d_fis
                )
            )
        seg = dados.get("seguranca") or {}
        dfd = seg.get("defender") or {}
        if dfd.get("erro"):
            partes.append(f"Defender: erro ({dfd['erro']})")
        elif dfd:
            partes.append(
                f"Defender: antivírus={dfd.get('antivirus_ativo')}, tempo_real={dfd.get('tempo_real')}, "
                f"assinaturas={dfd.get('ultima_assinatura', '?')}"
            )
        fws = seg.get("firewall") or []
        if fws:
            fw_off = [str(f.get("perfil")) for f in fws if not f.get("ativo")]
            partes.append("Firewall: todos os perfis ativos." if not fw_off else "Firewall desligado em: " + ", ".join(fw_off))
        return "\n".join(partes)

    def abrir_ultimo_diagnostico(self) -> None:
        import json
        from pathlib import Path

        arq = Path(self._CAMINHO_DIAG)
        if not arq.exists():
            self._definir_status("Nenhum diagnóstico salvo ainda.", 8.0, destaque=True)
            return
        try:
            dados = json.loads(arq.read_text(encoding="utf-8-sig"))
            if not isinstance(dados, dict):
                raise ValueError("Conteúdo inválido no JSON de diagnóstico.")
            self._mostrar_relatorio("Último Diagnóstico do PC", self._formatar_diagnostico_json(dados))
        except Exception as exc:
            self._definir_status(f"Erro ao ler diagnóstico: {exc}", 10.0, destaque=True)

    def _mostrar_relatorio(self, titulo: str, texto: str) -> None:
        from PyQt6.QtWidgets import QApplication, QDialog, QTextEdit

        if self._dlg_diag is not None:
            try:
                self._dlg_diag.close()
            except Exception:
                pass

        dlg = QDialog(self)
        dlg.setWindowTitle(titulo)
        dlg.setWindowFlags(dlg.windowFlags() | Qt.WindowType.WindowStaysOnTopHint)
        dlg.resize(520, 320)
        dlg.setStyleSheet("""
            QDialog { background-color: #061826; color: #E6FBFF; border: 1px solid rgba(0,229,255,0.45); }
            QLabel { color: #8FEBFF; font-weight: bold; font-size: 12px; }
            QTextEdit { background-color: #04121D; color: #E6FBFF; border: 1px solid rgba(0,229,255,0.28); border-radius: 8px; padding: 8px; font-family: 'Consolas', 'Segoe UI', monospace; font-size: 11px; }
            QPushButton { background-color: rgba(0,229,255,0.16); color: #DDF8FF; border: 1px solid rgba(0,229,255,0.40); border-radius: 8px; padding: 5px 14px; font-weight: bold; font-size: 11px; }
            QPushButton:hover { background-color: rgba(0,229,255,0.32); color: #FFFFFF; }
        """)
        lay = QVBoxLayout(dlg)
        lay.setContentsMargins(14, 12, 14, 12)
        lay.setSpacing(8)
        lay.addWidget(QLabel(titulo))

        campo = QTextEdit()
        campo.setReadOnly(True)
        campo.setPlainText(texto)
        lay.addWidget(campo, 1)

        btns = QHBoxLayout()
        btns.addStretch(1)
        btn_copiar = QPushButton("Copiar")
        btn_copiar.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_copiar.clicked.connect(lambda: QApplication.clipboard().setText(texto))
        btn_fechar = QPushButton("Fechar")
        btn_fechar.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_fechar.clicked.connect(dlg.close)
        btns.addWidget(btn_copiar)
        btns.addWidget(btn_fechar)
        lay.addLayout(btns)

        self._dlg_diag = dlg
        dlg.show()
        dlg.raise_()
        dlg.activateWindow()

    def _ao_status(self, acao: str, msg: str, titulo_popup: str) -> None:
        if acao == "otimizar_fim":
            self._otim_ativo = False
            self.btn_otimizar.setEnabled(True)
            self.btn_otimizar.setText("Otimizar PC")
            self._definir_status(msg, 12.0, destaque=True)
            low = msg.lower()
            if any(k in low for k in ("erro", "falha", "nao esta configurado", "não está configurado", "nao consegui", "não consegui")):
                self._mostrar_relatorio(titulo_popup, msg)
            return

        if acao == "diagnostico_fim":
            self._diag_ativo = False
            self.btn_diag.setEnabled(True)
            self.btn_diag.setText("Diagnosticar")
            self._definir_status("Diagnóstico concluído." if "erro" not in msg.lower() else msg, 10.0, destaque=True)
            self._mostrar_relatorio(titulo_popup, msg)

    def _abrir_gerenciador(self):
        try:
            if sys.platform == "win32":
                os.startfile("taskmgr.exe")
            elif sys.platform == "darwin":
                import subprocess

                subprocess.Popen(["open", "-a", "Activity Monitor"])
            else:
                import subprocess

                for cmd in (
                    ["plasma-systemmonitor"],
                    ["ksysguard"],
                    ["gnome-system-monitor"],
                    ["xfce4-taskmanager"],
                    ["btop"],
                    ["htop"],
                ):
                    if shutil.which(cmd[0]):
                        subprocess.Popen(cmd, start_new_session=True)
                        return
                raise FileNotFoundError(
                    "Nenhum monitor de sistema encontrado (instale plasma-systemmonitor ou htop)."
                )
        except Exception as e:
            QMessageBox.warning(self, "Erro", f"Não foi possível abrir o Gerenciador de Tarefas:\n{e}")

    def _criar_metrica(self, titulo: str):
        box = QFrame()
        box.setStyleSheet(
            "QFrame { background: rgba(0, 229, 255, 0.045); "
            "border: 1px solid rgba(0, 229, 255, 0.22); border-radius: 12px; }"
        )
        col = QVBoxLayout(box)
        col.setContentsMargins(8, 7, 8, 7)
        col.setSpacing(3)

        lbl_t = QLabel(titulo)
        lbl_t.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lbl_t.setStyleSheet(
            "color: #8FEBFF; font-size: 9px; font-weight: 700; "
            "letter-spacing: 0.9px; background: transparent; border: none;"
        )
        col.addWidget(lbl_t)

        arco = _ArcoHoloMetrica(box)
        col.addWidget(arco, 0, Qt.AlignmentFlag.AlignCenter)

        lbl_v = QLabel("--")
        lbl_v.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lbl_v.setStyleSheet(
            "color: #E6FBFF; font-size: 10.5px; font-weight: 700; "
            "font-family: 'Consolas', 'Segoe UI', monospace; background: transparent; border: none;"
        )
        col.addWidget(lbl_v)
        return box, lbl_v, arco

    def _aplicar_cor_barra(self, chave: str, bar: QProgressBar, pct: int) -> None:
        cor = "#FF5C77" if pct >= 90 else ("#FFC048" if pct >= 70 else "#2ED573")
        if self._cores_barras.get(chave) != cor:
            self._cores_barras[chave] = cor
            bar.setStyleSheet(
                "QProgressBar { background-color: rgba(255,255,255,0.1); border-radius: 2px; border: none; } "
                f"QProgressBar::chunk {{ background-color: {cor}; border-radius: 2px; }}"
            )

    def atualizar(self):
        import time

        cpu = int(psutil.cpu_percent())
        ram = psutil.virtual_memory()
        disco = psutil.disk_usage("C:\\")
        self.lbl_cpu.setText(f"{cpu}%")
        self.bar_cpu.setValue(cpu)
        self._aplicar_cor_barra("cpu", self.bar_cpu, cpu)
        self.lbl_ram.setText(f"{ram.used/(1024**3):.1f} / {ram.total/(1024**3):.0f} GB")
        self.bar_ram.setValue(int(ram.percent))
        self._aplicar_cor_barra("ram", self.bar_ram, int(ram.percent))
        self.lbl_disco.setText(f"{disco.used/(1024**3):.1f} / {disco.total/(1024**3):.0f} GB")
        self.bar_disco.setValue(int(disco.percent))
        self._aplicar_cor_barra("disco", self.bar_disco, int(disco.percent))

        if not (self._otim_ativo or self._diag_ativo or (self._status_msg and time.monotonic() < self._status_ate)):
            self._status_msg = ""
            self.lbl_info.setStyleSheet("font-size: 10px; color: #94A3B8;")
            self.lbl_info.setText(f"{disco.free/(1024**3):.1f} GB livres no C:")


# ==========================================================
# CARD 5: BRILHO
# ==========================================================
CATALOGO_REDES_SOCIAIS = [
    # Social
    {"id": "instagram", "nome": "Instagram", "sigla": "IG", "cat": "Social", "cor": "#E1306C", "url": "https://www.instagram.com/", "tpl": "https://www.instagram.com/{u}/"},
    {"id": "facebook", "nome": "Facebook", "sigla": "FB", "cat": "Social", "cor": "#1877F2", "url": "https://www.facebook.com/", "tpl": "https://www.facebook.com/{u}"},
    {"id": "x", "nome": "X (Twitter)", "sigla": "X", "cat": "Social", "cor": "#CBD5E1", "url": "https://x.com/", "tpl": "https://x.com/{u}"},
    {"id": "threads", "nome": "Threads", "sigla": "TH", "cat": "Social", "cor": "#E2E8F0", "url": "https://www.threads.net/", "tpl": "https://www.threads.net/@{u}"},
    {"id": "tiktok", "nome": "TikTok", "sigla": "TT", "cat": "Social", "cor": "#25F4EE", "url": "https://www.tiktok.com/", "tpl": "https://www.tiktok.com/@{u}"},
    {"id": "kwai", "nome": "Kwai", "sigla": "KW", "cat": "Social", "cor": "#FF6A00", "url": "https://www.kwai.com/", "tpl": "https://www.kwai.com/@{u}"},
    {"id": "bluesky", "nome": "Bluesky", "sigla": "BS", "cat": "Social", "cor": "#0085FF", "url": "https://bsky.app/", "tpl": "https://bsky.app/profile/{u}"},
    {"id": "mastodon", "nome": "Mastodon", "sigla": "MA", "cat": "Social", "cor": "#6364FF", "url": "https://mastodon.social/", "tpl": "https://mastodon.social/@{u}"},
    {"id": "snapchat", "nome": "Snapchat", "sigla": "SC", "cat": "Social", "cor": "#FFFC00", "url": "https://web.snapchat.com/", "tpl": "https://www.snapchat.com/add/{u}"},
    {"id": "bereal", "nome": "BeReal", "sigla": "BR", "cat": "Social", "cor": "#E2E8F0", "url": "https://bereal.com/", "tpl": ""},
    {"id": "vk", "nome": "VK", "sigla": "VK", "cat": "Social", "cor": "#0077FF", "url": "https://vk.com/", "tpl": "https://vk.com/{u}"},
    # Chat
    {"id": "whatsapp", "nome": "WhatsApp Web", "sigla": "WA", "cat": "Chat", "cor": "#25D366", "url": "https://web.whatsapp.com/", "tpl": "https://wa.me/{u}"},
    {"id": "telegram", "nome": "Telegram", "sigla": "TG", "cat": "Chat", "cor": "#2AABEE", "url": "https://web.telegram.org/", "tpl": "https://t.me/{u}"},
    {"id": "discord", "nome": "Discord", "sigla": "DC", "cat": "Chat", "cor": "#5865F2", "url": "https://discord.com/app", "tpl": ""},
    {"id": "messenger", "nome": "Messenger", "sigla": "MS", "cat": "Chat", "cor": "#00B2FF", "url": "https://www.messenger.com/", "tpl": "https://m.me/{u}"},
    {"id": "signal", "nome": "Signal", "sigla": "SG", "cat": "Chat", "cor": "#3A76F0", "url": "https://signal.org/", "tpl": ""},
    {"id": "slack", "nome": "Slack", "sigla": "SL", "cat": "Chat", "cor": "#E01E5A", "url": "https://app.slack.com/", "tpl": ""},
    {"id": "teams", "nome": "Microsoft Teams", "sigla": "TM", "cat": "Chat", "cor": "#6264A7", "url": "https://teams.microsoft.com/", "tpl": ""},
    {"id": "gchat", "nome": "Google Chat", "sigla": "GC", "cat": "Chat", "cor": "#34A853", "url": "https://chat.google.com/", "tpl": ""},
    {"id": "viber", "nome": "Viber", "sigla": "VB", "cat": "Chat", "cor": "#7360F2", "url": "https://www.viber.com/", "tpl": ""},
    {"id": "line", "nome": "LINE", "sigla": "LN", "cat": "Chat", "cor": "#06C755", "url": "https://www.line.me/", "tpl": ""},
    # Video / Audio
    {"id": "youtube", "nome": "YouTube", "sigla": "YT", "cat": "Vídeo/Som", "cor": "#FF0033", "url": "https://www.youtube.com/", "tpl": "https://www.youtube.com/@{u}"},
    {"id": "ytmusic", "nome": "YouTube Music", "sigla": "YM", "cat": "Vídeo/Som", "cor": "#FF4E45", "url": "https://music.youtube.com/", "tpl": ""},
    {"id": "twitch", "nome": "Twitch", "sigla": "TW", "cat": "Vídeo/Som", "cor": "#9146FF", "url": "https://www.twitch.tv/", "tpl": "https://www.twitch.tv/{u}"},
    {"id": "kick", "nome": "Kick", "sigla": "KK", "cat": "Vídeo/Som", "cor": "#53FC18", "url": "https://kick.com/", "tpl": "https://kick.com/{u}"},
    {"id": "spotify", "nome": "Spotify", "sigla": "SP", "cat": "Vídeo/Som", "cor": "#1DB954", "url": "https://open.spotify.com/", "tpl": ""},
    {"id": "soundcloud", "nome": "SoundCloud", "sigla": "SD", "cat": "Vídeo/Som", "cor": "#FF5500", "url": "https://soundcloud.com/", "tpl": "https://soundcloud.com/{u}"},
    {"id": "deezer", "nome": "Deezer", "sigla": "DZ", "cat": "Vídeo/Som", "cor": "#A238FF", "url": "https://www.deezer.com/", "tpl": ""},
    {"id": "applemusic", "nome": "Apple Music", "sigla": "AM", "cat": "Vídeo/Som", "cor": "#FA243C", "url": "https://music.apple.com/", "tpl": ""},
    {"id": "vimeo", "nome": "Vimeo", "sigla": "VM", "cat": "Vídeo/Som", "cor": "#1AB7EA", "url": "https://vimeo.com/", "tpl": "https://vimeo.com/{u}"},
    {"id": "rumble", "nome": "Rumble", "sigla": "RB", "cat": "Vídeo/Som", "cor": "#85C742", "url": "https://rumble.com/", "tpl": ""},
    # Comunidade
    {"id": "reddit", "nome": "Reddit", "sigla": "RD", "cat": "Comunidade", "cor": "#FF4500", "url": "https://www.reddit.com/", "tpl": "https://www.reddit.com/user/{u}"},
    {"id": "pinterest", "nome": "Pinterest", "sigla": "PI", "cat": "Comunidade", "cor": "#E60023", "url": "https://www.pinterest.com/", "tpl": "https://www.pinterest.com/{u}/"},
    {"id": "linkedin", "nome": "LinkedIn", "sigla": "IN", "cat": "Comunidade", "cor": "#0A66C2", "url": "https://www.linkedin.com/", "tpl": "https://www.linkedin.com/in/{u}/"},
    {"id": "quora", "nome": "Quora", "sigla": "QR", "cat": "Comunidade", "cor": "#B92B27", "url": "https://www.quora.com/", "tpl": ""},
    {"id": "tumblr", "nome": "Tumblr", "sigla": "TB", "cat": "Comunidade", "cor": "#35465C", "url": "https://www.tumblr.com/", "tpl": "https://{u}.tumblr.com"},
    {"id": "substack", "nome": "Substack", "sigla": "SS", "cat": "Comunidade", "cor": "#FF6719", "url": "https://substack.com/", "tpl": "https://{u}.substack.com"},
    {"id": "medium", "nome": "Medium", "sigla": "MD", "cat": "Comunidade", "cor": "#CBD5E1", "url": "https://medium.com/", "tpl": "https://medium.com/@{u}"},
    {"id": "weibo", "nome": "Weibo", "sigla": "WB", "cat": "Comunidade", "cor": "#E6162D", "url": "https://weibo.com/", "tpl": ""},
    {"id": "bilibili", "nome": "Bilibili", "sigla": "BL", "cat": "Comunidade", "cor": "#FB7299", "url": "https://www.bilibili.com/", "tpl": ""},
    # Games
    {"id": "steam", "nome": "Steam", "sigla": "ST", "cat": "Games", "cor": "#66C0F4", "url": "https://store.steampowered.com/", "tpl": "https://steamcommunity.com/id/{u}"},
    {"id": "epic", "nome": "Epic Games", "sigla": "EG", "cat": "Games", "cor": "#CBD5E1", "url": "https://store.epicgames.com/", "tpl": ""},
    {"id": "playstation", "nome": "PlayStation", "sigla": "PS", "cat": "Games", "cor": "#006FCD", "url": "https://www.playstation.com/", "tpl": ""},
    {"id": "xbox", "nome": "Xbox", "sigla": "XB", "cat": "Games", "cor": "#107C10", "url": "https://www.xbox.com/", "tpl": ""},
    {"id": "roblox", "nome": "Roblox", "sigla": "RX", "cat": "Games", "cor": "#E2E8F0", "url": "https://www.roblox.com/", "tpl": ""},
    {"id": "letterboxd", "nome": "Letterboxd", "sigla": "LB", "cat": "Games", "cor": "#00E054", "url": "https://letterboxd.com/", "tpl": "https://letterboxd.com/{u}/"},
    {"id": "goodreads", "nome": "Goodreads", "sigla": "GR", "cat": "Games", "cor": "#C9B18A", "url": "https://www.goodreads.com/", "tpl": ""},
    {"id": "strava", "nome": "Strava", "sigla": "SR", "cat": "Games", "cor": "#FC4C02", "url": "https://www.strava.com/", "tpl": ""},
    # Dev & Criacao
    {"id": "github", "nome": "GitHub", "sigla": "GH", "cat": "Dev", "cor": "#CBD5E1", "url": "https://github.com/", "tpl": "https://github.com/{u}"},
    {"id": "gitlab", "nome": "GitLab", "sigla": "GL", "cat": "Dev", "cor": "#FC6D26", "url": "https://gitlab.com/", "tpl": "https://gitlab.com/{u}"},
    {"id": "behance", "nome": "Behance", "sigla": "BE", "cat": "Dev", "cor": "#1769FF", "url": "https://www.behance.net/", "tpl": "https://www.behance.net/{u}"},
    {"id": "dribbble", "nome": "Dribbble", "sigla": "DR", "cat": "Dev", "cor": "#EA4C89", "url": "https://dribbble.com/", "tpl": "https://dribbble.com/{u}"},
    {"id": "stackoverflow", "nome": "Stack Overflow", "sigla": "SO", "cat": "Dev", "cor": "#F48024", "url": "https://stackoverflow.com/", "tpl": ""},
    {"id": "devto", "nome": "Dev.to", "sigla": "DV", "cat": "Dev", "cor": "#E2E8F0", "url": "https://dev.to/", "tpl": "https://dev.to/{u}"},
    {"id": "patreon", "nome": "Patreon", "sigla": "PT", "cat": "Dev", "cor": "#FF424D", "url": "https://www.patreon.com/", "tpl": "https://www.patreon.com/{u}"},
]


def _encontrar_navegador_app() -> str | None:
    candidatos = []
    if sys.platform == "win32":
        prog = os.environ.get("ProgramFiles", r"C:\Program Files")
        prog86 = os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")
        local = os.environ.get("LOCALAPPDATA", "")
        candidatos = [
            os.path.join(prog, r"Google\Chrome\Application\chrome.exe"),
            os.path.join(prog86, r"Google\Chrome\Application\chrome.exe"),
            os.path.join(local, r"Vivaldi\Application\vivaldi.exe"),
            os.path.join(prog, r"Vivaldi\Application\vivaldi.exe"),
            os.path.join(prog, r"BraveSoftware\Brave-Browser\Application\brave.exe"),
            os.path.join(prog86, r"Microsoft\Edge\Application\msedge.exe"),
            os.path.join(prog, r"Microsoft\Edge\Application\msedge.exe"),
        ]
    elif sys.platform == "darwin":
        candidatos = [
            "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
            "/Applications/Vivaldi.app/Contents/MacOS/Vivaldi",
            "/Applications/Brave Browser.app/Contents/MacOS/Brave Browser",
            "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
        ]
    else:
        for nome in ("vivaldi", "google-chrome", "brave-browser", "chromium", "chromium-browser", "microsoft-edge"):
            w = shutil.which(nome)
            if w:
                return w
    for caminho in candidatos:
        if caminho and os.path.isfile(caminho):
            return caminho
    return None


def _abrir_url_como_app(url: str) -> None:
    alvo = (url or "").strip()
    if not alvo.startswith(("http://", "https://")):
        return
    nav = _encontrar_navegador_app()
    if nav:
        try:
            kwargs = {}
            if os.name == "nt":
                kwargs["creationflags"] = (
                    getattr(subprocess, "DETACHED_PROCESS", 0x00000008)
                    | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0x00000200)
                )
            else:
                kwargs["start_new_session"] = True
            subprocess.Popen(
                [nav, f"--app={alvo}"],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                **kwargs,
            )
            return
        except Exception:
            pass
    webbrowser.open(alvo)


def _normalizar_destino_rede(rede: dict, entrada: str) -> tuple[str, str]:
    import urllib.parse as _up

    val = (entrada or "").strip()
    url_base = str(rede.get("url") or "https://")
    if not val:
        return url_base, ""
    if val.startswith(("http://", "https://")):
        parsed = _up.urlparse(val)
        if parsed.scheme in ("http", "https") and parsed.netloc:
            return val, parsed.netloc
        return url_base, ""
    if val.startswith("www."):
        return f"https://{val}", val
    handle = val.lstrip("@").strip()
    tpl = str(rede.get("tpl") or "")
    if tpl and handle:
        safe_u = _up.quote(handle, safe="._-")
        return tpl.format(u=safe_u), f"@{handle}"
    return url_base, f"@{handle}" if handle else ""


class _BadgeRedeSocial(QWidget):
    """Emblema vetorial neon com sigla da rede social."""

    def __init__(self, sigla: str, cor_hex: str, ativo: bool = False, parent=None):
        super().__init__(parent)
        self._sigla = (sigla or "RD")[:2].upper()
        self._cor_hex = cor_hex or "#00E5FF"
        self._ativo = bool(ativo)
        self.setFixedSize(34, 34)

    def paintEvent(self, event):
        from PyQt6.QtCore import QRectF, Qt
        from PyQt6.QtGui import QColor, QFont, QPainter, QPen

        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        cor = QColor(self._cor_hex)
        if not cor.isValid():
            cor = QColor("#00E5FF")

        fundo = QColor(cor)
        fundo.setAlpha(46 if self._ativo else 24)
        borda = QColor(cor)
        borda.setAlpha(210 if self._ativo else 115)

        p.setBrush(fundo)
        p.setPen(QPen(borda, 1.4 if self._ativo else 1.0))
        p.drawRoundedRect(QRectF(1.0, 1.0, 32.0, 32.0), 9.0, 9.0)

        texto_cor = QColor("#FFFFFF") if self._ativo else cor.lighter(128)
        p.setPen(texto_cor)
        p.setFont(QFont("Segoe UI", 9, QFont.Weight.Bold))
        p.drawText(QRectF(0.0, 0.0, 34.0, 34.0), Qt.AlignmentFlag.AlignCenter, self._sigla)
        p.end()


class CardRedes(QWidget):
    """Hub de Redes Sociais vinculaveis (55 plataformas + adicionar qualquer outra)."""

    _CATS = ["Todas", "Vinculadas", "Social", "Chat", "Vídeo/Som", "Comunidade", "Games", "Dev"]

    def __init__(self):
        super().__init__()
        from PyQt6.QtCore import Qt
        from PyQt6.QtWidgets import (
            QFrame, QGridLayout, QHBoxLayout, QLabel, QLineEdit,
            QPushButton, QScrollArea, QVBoxLayout, QWidget,
        )

        self._arquivo = Path(obter_pasta_dados()) / "redes_sociais_stark.json"
        self._categoria = "Todas"
        self._vinculadas: dict[str, dict] = {}
        self._customizadas: list[dict] = []
        self._carregar_dados()

        lay = QVBoxLayout(self)
        lay.setContentsMargins(8, 5, 8, 5)
        lay.setSpacing(6)

        topo = QHBoxLayout()
        topo.setSpacing(6)
        lbl_tit = QLabel("REDES SOCIAIS")
        lbl_tit.setStyleSheet("color: #00E5FF; font-size: 11px; font-weight: 700; letter-spacing: 1px;")
        topo.addWidget(lbl_tit)

        self.lbl_qtd = QLabel("")
        self.lbl_qtd.setStyleSheet(
            "color: #8CF5B6; font-size: 9px; font-weight: 700; "
            "background: rgba(46,213,115,0.14); border: 1px solid rgba(46,213,115,0.38); "
            "border-radius: 7px; padding: 1px 7px;"
        )
        topo.addWidget(self.lbl_qtd)
        topo.addStretch(1)

        self.input_busca = QLineEdit()
        self.input_busca.setPlaceholderText("Buscar rede social...")
        self.input_busca.setClearButtonEnabled(True)
        self.input_busca.setFixedWidth(180)
        self.input_busca.setStyleSheet(
            "QLineEdit { background: rgba(255,255,255,0.06); color: #E8FCFF; "
            "border: 1px solid rgba(0,229,255,0.28); border-radius: 8px; "
            "font-size: 10px; padding: 3px 8px; }"
            "QLineEdit:focus { border: 1px solid #00E5FF; }"
        )
        self.input_busca.textChanged.connect(self.atualizar_lista)
        topo.addWidget(self.input_busca)

        btn_add = QPushButton("+ Outra")
        btn_add.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_add.setStyleSheet(
            "QPushButton { background: rgba(0,229,255,0.18); color: #FFFFFF; "
            "border: 1px solid rgba(0,229,255,0.50); border-radius: 8px; "
            "font-size: 10px; font-weight: 700; padding: 3px 10px; }"
            "QPushButton:hover { background: rgba(0,229,255,0.34); }"
        )
        btn_add.clicked.connect(self._adicionar_customizada)
        topo.addWidget(btn_add)
        lay.addLayout(topo)

        linha_cats = QHBoxLayout()
        linha_cats.setSpacing(4)
        self._btns_cat: dict[str, QPushButton] = {}
        for cat in self._CATS:
            b = QPushButton(cat)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.clicked.connect(lambda _c=False, c=cat: self._selecionar_categoria(c))
            linha_cats.addWidget(b)
            self._btns_cat[cat] = b
        linha_cats.addStretch(1)
        lay.addLayout(linha_cats)

        self.area = QScrollArea()
        self.area.setWidgetResizable(True)
        self.area.setFrameShape(QFrame.Shape.NoFrame)
        self.area.setStyleSheet(
            "QScrollArea { background: transparent; border: none; }"
            "QScrollBar:vertical { width: 6px; background: transparent; }"
            "QScrollBar::handle:vertical { background: rgba(0,229,255,0.34); border-radius: 3px; }"
        )
        self._container = QWidget()
        self._container.setStyleSheet("background: transparent;")
        self._container_lay = QVBoxLayout(self._container)
        self._container_lay.setContentsMargins(0, 0, 4, 0)
        self._container_lay.setSpacing(6)
        self._grid = QGridLayout()
        self._grid.setContentsMargins(0, 0, 0, 0)
        self._grid.setHorizontalSpacing(6)
        self._grid.setVerticalSpacing(6)
        self._grid.setColumnStretch(0, 1)
        self._grid.setColumnStretch(1, 1)
        self._container_lay.addLayout(self._grid)
        self._container_lay.addStretch(1)
        self.area.setWidget(self._container)
        lay.addWidget(self.area, 1)

        self.lbl_rodape = QLabel("Vincule apenas as redes que quiser. Abre sempre no site oficial (sem guardar senha).")
        self.lbl_rodape.setStyleSheet("color: #7FA3B3; font-size: 9px;")
        lay.addWidget(self.lbl_rodape)

        self._estilizar_cats()
        self.atualizar_lista()

    def _carregar_dados(self) -> None:
        import json

        if not self._arquivo.is_file():
            return
        try:
            dados = json.loads(self._arquivo.read_text(encoding="utf-8-sig"))
            if isinstance(dados, dict):
                vinc = dados.get("vinculadas") or {}
                cust = dados.get("customizadas") or []
                if isinstance(vinc, dict):
                    self._vinculadas = vinc
                if isinstance(cust, list):
                    self._customizadas = cust
        except Exception:
            pass

    def _salvar_dados(self) -> None:
        import json

        try:
            self._arquivo.parent.mkdir(parents=True, exist_ok=True)
            dados = {
                "vinculadas": self._vinculadas,
                "customizadas": self._customizadas,
            }
            self._arquivo.write_text(json.dumps(dados, ensure_ascii=False, indent=2), encoding="utf-8")
        except Exception:
            pass

    def _todos_itens(self) -> list[dict]:
        return list(CATALOGO_REDES_SOCIAIS) + list(self._customizadas)

    def _estilizar_cats(self) -> None:
        for cat, btn in self._btns_cat.items():
            if cat == self._categoria:
                btn.setStyleSheet(
                    "QPushButton { background: rgba(0,229,255,0.26); color: #FFFFFF; "
                    "border: 1px solid #00E5FF; border-radius: 7px; font-size: 9px; "
                    "font-weight: 700; padding: 2px 7px; }"
                )
            else:
                btn.setStyleSheet(
                    "QPushButton { background: rgba(255,255,255,0.05); color: #9EC7DA; "
                    "border: 1px solid rgba(0,229,255,0.16); border-radius: 7px; font-size: 9px; "
                    "font-weight: 600; padding: 2px 7px; }"
                    "QPushButton:hover { background: rgba(0,229,255,0.14); color: #FFFFFF; }"
                )

    def _selecionar_categoria(self, cat: str) -> None:
        self._categoria = cat
        self._estilizar_cats()
        self.atualizar_lista()

    def _estilo_dialogo(self) -> str:
        return (
            "QWidget { background-color: #0b1624; color: #eef8ff; font-family: 'Segoe UI', sans-serif; }"
            "QLabel { color: #eef8ff; font-size: 12px; }"
            "QLineEdit { background-color: #132539; color: #ffffff; border: 1px solid rgba(0,229,255,0.40); "
            "border-radius: 6px; padding: 6px 8px; font-size: 12px; }"
            "QPushButton { background-color: #16293d; color: #eef8ff; border: 1px solid rgba(0,229,255,0.35); "
            "border-radius: 6px; padding: 6px 14px; font-size: 11px; font-weight: 600; }"
            "QPushButton:hover { background-color: #1f3c58; }"
        )

    def _pedir_texto(self, titulo: str, label: str, padrao: str = "") -> tuple[bool, str]:
        from PyQt6.QtCore import Qt
        from PyQt6.QtWidgets import QInputDialog

        dlg = QInputDialog(None)
        dlg.setWindowTitle(titulo)
        dlg.setLabelText(label)
        dlg.setTextValue(padrao)
        dlg.setWindowFlags(
            Qt.WindowType.Dialog
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.WindowCloseButtonHint
        )
        dlg.setStyleSheet(self._estilo_dialogo())
        janela = self.window()
        if janela:
            geo = janela.frameGeometry()
            dlg.adjustSize()
            dlg.move(geo.center().x() - dlg.width() // 2, geo.center().y() - dlg.height() // 2)
        dlg.show()
        dlg.raise_()
        dlg.activateWindow()
        ok = bool(dlg.exec())
        return ok, dlg.textValue().strip()

    def _clicar_vincular(self, rede: dict) -> None:
        from PyQt6.QtCore import Qt
        from PyQt6.QtWidgets import QMessageBox

        nome = rede["nome"]
        msg = QMessageBox(None)
        msg.setWindowTitle("Vincular Rede Social")
        msg.setWindowFlags(
            Qt.WindowType.Dialog
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.WindowCloseButtonHint
        )
        msg.setText(
            f"Deseja vincular {nome} ao Stark?\n\n"
            "O Stark não pede senha: ele guarda apenas o atalho oficial (ou seu @perfil)."
        )
        msg.setStyleSheet(self._estilo_dialogo())
        btn_sim = msg.addButton("Sim, vincular", QMessageBox.ButtonRole.AcceptRole)
        btn_nao = msg.addButton("Não vincular", QMessageBox.ButtonRole.DestructiveRole)
        msg.addButton("Cancelar", QMessageBox.ButtonRole.RejectRole)
        msg.setDefaultButton(btn_sim)
        msg.exec()

        clicado = msg.clickedButton()
        if clicado == btn_nao:
            self.lbl_rodape.setText(f"{nome} não foi vinculada.")
            return
        if clicado != btn_sim:
            return

        ok, valor = self._pedir_texto(
            f"Vincular {nome}",
            f"Seu @usuário ou link de perfil em {nome}\n(deixe em branco para usar o site oficial):",
            "",
        )
        if not ok:
            return
        url_final, rotulo = _normalizar_destino_rede(rede, valor)
        self._vinculadas[rede["id"]] = {
            "url": url_final,
            "rotulo": rotulo or "Página oficial",
            "handle": valor,
        }
        self._salvar_dados()
        self.lbl_rodape.setText(f"{nome} vinculada com sucesso!")
        self.atualizar_lista()

    def _clicar_gerenciar(self, rede: dict) -> None:
        from PyQt6.QtCore import Qt
        from PyQt6.QtWidgets import QMessageBox

        rid = rede["id"]
        nome = rede["nome"]
        info = self._vinculadas.get(rid) or {}

        msg = QMessageBox(None)
        msg.setWindowTitle(f"Gerenciar {nome}")
        msg.setWindowFlags(
            Qt.WindowType.Dialog
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.WindowCloseButtonHint
        )
        msg.setText(
            f"{nome} está vinculada ({info.get('rotulo', 'Página oficial')}).\n"
            "O que você deseja fazer?"
        )
        msg.setStyleSheet(self._estilo_dialogo())
        btn_edit = msg.addButton("Editar @/link", QMessageBox.ButtonRole.ActionRole)
        btn_off = msg.addButton("Desvincular", QMessageBox.ButtonRole.DestructiveRole)
        eh_custom = any(c.get("id") == rid for c in self._customizadas)
        btn_rm = msg.addButton("Remover", QMessageBox.ButtonRole.DestructiveRole) if eh_custom else None
        msg.addButton("Cancelar", QMessageBox.ButtonRole.RejectRole)
        msg.exec()

        clicado = msg.clickedButton()
        if clicado == btn_edit:
            ok, valor = self._pedir_texto(
                f"Editar {nome}",
                "Novo @usuário ou link completo (vazio = site oficial):",
                str(info.get("handle") or ""),
            )
            if ok:
                url_final, rotulo = _normalizar_destino_rede(rede, valor)
                self._vinculadas[rid] = {
                    "url": url_final,
                    "rotulo": rotulo or "Página oficial",
                    "handle": valor,
                }
                self._salvar_dados()
                self.atualizar_lista()
        elif clicado == btn_off:
            self._vinculadas.pop(rid, None)
            self._salvar_dados()
            self.lbl_rodape.setText(f"{nome} desvinculada.")
            self.atualizar_lista()
        elif btn_rm is not None and clicado == btn_rm:
            self._vinculadas.pop(rid, None)
            self._customizadas = [c for c in self._customizadas if c.get("id") != rid]
            self._salvar_dados()
            self.lbl_rodape.setText(f"{nome} removida da lista.")
            self.atualizar_lista()

    def _adicionar_customizada(self) -> None:
        ok, nome = self._pedir_texto("Nova Rede Social", "Nome da rede social ou plataforma:", "")
        if not ok or not nome:
            return
        ok2, url = self._pedir_texto(
            "Link Oficial",
            f"URL oficial de {nome} (ex.: https://exemplo.com):",
            "https://",
        )
        if not ok2 or not url:
            return
        if not url.startswith(("http://", "https://")):
            url = f"https://{url}"
        slug = re.sub(r"[^a-z0-9]+", "_", nome.lower()).strip("_") or "rede"
        rid = f"custom_{slug}_{int(time.time()) % 10000}"
        sigla = "".join(p[0] for p in nome.split()[:2]).upper() or nome[:2].upper()
        item = {
            "id": rid,
            "nome": nome,
            "sigla": sigla[:2],
            "cat": "Social",
            "cor": "#00E5FF",
            "url": url,
            "tpl": "",
        }
        self._customizadas.append(item)
        self._vinculadas[rid] = {"url": url, "rotulo": "Link personalizado", "handle": url}
        self._salvar_dados()
        self.lbl_rodape.setText(f"{nome} adicionada e vinculada!")
        self.atualizar_lista()

    def atualizar_lista(self) -> None:
        from PyQt6.QtCore import Qt
        from PyQt6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QVBoxLayout

        while self._grid.count():
            item = self._grid.takeAt(0)
            w = item.widget()
            if w is not None:
                w.deleteLater()

        todos = self._todos_itens()
        qtd_vinc = sum(1 for r in todos if r["id"] in self._vinculadas)
        self.lbl_qtd.setText(f"{qtd_vinc} vinculada{'s' if qtd_vinc != 1 else ''}")

        busca = (self.input_busca.text() or "").strip().lower()
        filtrados = []
        for r in todos:
            vinc = r["id"] in self._vinculadas
            if self._categoria == "Vinculadas" and not vinc:
                continue
            if self._categoria not in ("Todas", "Vinculadas") and r.get("cat") != self._categoria:
                continue
            if busca and busca not in r["nome"].lower() and busca not in r.get("cat", "").lower():
                continue
            filtrados.append(r)

        if not filtrados:
            lbl_vazio = QLabel(
                "Nenhuma rede vinculada ainda. Clique em 'Todas' e escolha Vincular."
                if self._categoria == "Vinculadas"
                else "Nenhuma rede encontrada. Use '+ Outra' para adicionar qualquer uma!"
            )
            lbl_vazio.setWordWrap(True)
            lbl_vazio.setAlignment(Qt.AlignmentFlag.AlignCenter)
            lbl_vazio.setStyleSheet("color: #8CAEC0; font-size: 11px; padding: 24px;")
            self._grid.addWidget(lbl_vazio, 0, 0, 1, 2)
            return

        for idx, r in enumerate(filtrados):
            rid = r["id"]
            info = self._vinculadas.get(rid)
            ativo = info is not None

            box = QFrame()
            borda_cor = "rgba(0,229,255,0.42)" if ativo else "rgba(0,229,255,0.14)"
            fundo_cor = "rgba(0,229,255,0.08)" if ativo else "rgba(255,255,255,0.035)"
            box.setStyleSheet(
                f"QFrame {{ background: {fundo_cor}; border: 1px solid {borda_cor}; border-radius: 10px; }}"
            )
            h = QHBoxLayout(box)
            h.setContentsMargins(7, 5, 7, 5)
            h.setSpacing(7)

            badge = _BadgeRedeSocial(r.get("sigla", "RD"), r.get("cor", "#00E5FF"), ativo=ativo)
            h.addWidget(badge, 0, Qt.AlignmentFlag.AlignVCenter)

            col = QVBoxLayout()
            col.setContentsMargins(0, 0, 0, 0)
            col.setSpacing(1)
            lbl_n = QLabel(r["nome"])
            lbl_n.setStyleSheet("color: #F0FCFF; font-size: 10.5px; font-weight: 700; border: none; background: transparent;")
            sub_txt = f"● {info.get('rotulo', 'Vinculada')}" if ativo else f"{r.get('cat', 'Social')} · Não vinculada"
            sub_cor = "#8CF5B6" if ativo else "#7FA0B0"
            lbl_s = QLabel(sub_txt)
            lbl_s.setStyleSheet(f"color: {sub_cor}; font-size: 8.5px; border: none; background: transparent;")
            col.addWidget(lbl_n)
            col.addWidget(lbl_s)
            h.addLayout(col, 1)

            if ativo:
                btn_abrir = QPushButton("Abrir")
                btn_abrir.setCursor(Qt.CursorShape.PointingHandCursor)
                btn_abrir.setStyleSheet(
                    "QPushButton { background: rgba(0,229,255,0.24); color: #FFFFFF; "
                    "border: 1px solid #00E5FF; border-radius: 7px; font-size: 9px; "
                    "font-weight: 700; padding: 3px 8px; }"
                    "QPushButton:hover { background: rgba(0,229,255,0.40); }"
                )
                url_dest = str(info.get("url") or r.get("url") or "")
                btn_abrir.clicked.connect(lambda _c=False, u=url_dest: _abrir_url_como_app(u))
                h.addWidget(btn_abrir)

                btn_cfg = QPushButton("⚙")
                btn_cfg.setFixedSize(24, 22)
                btn_cfg.setCursor(Qt.CursorShape.PointingHandCursor)
                btn_cfg.setToolTip("Editar ou desvincular")
                btn_cfg.setStyleSheet(
                    "QPushButton { background: rgba(255,255,255,0.08); color: #CBEAF5; "
                    "border: 1px solid rgba(0,229,255,0.24); border-radius: 7px; font-size: 11px; padding: 0; }"
                    "QPushButton:hover { background: rgba(255,92,119,0.24); color: #FFFFFF; border-color: rgba(255,92,119,0.55); }"
                )
                btn_cfg.clicked.connect(lambda _c=False, rd=r: self._clicar_gerenciar(rd))
                h.addWidget(btn_cfg)
            else:
                btn_v = QPushButton("Vincular")
                btn_v.setCursor(Qt.CursorShape.PointingHandCursor)
                btn_v.setStyleSheet(
                    "QPushButton { background: rgba(255,255,255,0.07); color: #DDF6FF; "
                    "border: 1px solid rgba(0,229,255,0.28); border-radius: 7px; font-size: 9px; "
                    "font-weight: 700; padding: 3px 9px; }"
                    "QPushButton:hover { background: rgba(0,229,255,0.22); color: #FFFFFF; }"
                )
                btn_v.clicked.connect(lambda _c=False, rd=r: self._clicar_vincular(rd))
                h.addWidget(btn_v)

            self._grid.addWidget(box, idx // 2, idx % 2)



# ==========================================================
# VERIFICADOR DE ATUALIZAÇÕES (GITHUB RELEASES)
# ==========================================================
def _versao_para_tupla(v):
    """Converte 'v2.1.0' ou '2.1.0' em (2, 1, 0) para comparar corretamente."""
    limpa = (v or "").replace("\ufeff", "").strip().lstrip("vV")
    partes = []
    for p in limpa.split("."):
        digitos = "".join(ch for ch in p if ch.isdigit())
        partes.append(int(digitos) if digitos else 0)
    return tuple(partes)


class VerificadorAtualizacao(QObject):
    atualizacao_encontrada = pyqtSignal(str, str)  # (versao_nova, url_download)
    sem_atualizacao = pyqtSignal()                 # emitido quando já está na última versão

    def iniciar(self, avisar_se_atualizado=False):
        t = threading.Thread(
            target=self._checar,
            args=(avisar_se_atualizado,),
            daemon=True
        )
        t.start()

    def _checar(self, avisar_se_atualizado=False):
        try:
            self.ultimo_erro = ""
            tag, url_download, _erro_upd = _buscar_release_mais_recente(REPO_GITHUB, VERSAO_ATUAL)
            if _erro_upd:
                self.ultimo_erro = _erro_upd
                if avisar_se_atualizado:
                    self.sem_atualizacao.emit()
            elif tag and _versao_para_tupla(tag) > _versao_para_tupla(VERSAO_ATUAL):
                self.atualizacao_encontrada.emit(tag, url_download)
            elif avisar_se_atualizado:
                self.sem_atualizacao.emit()
        except Exception as _exc_upd:
            self.ultimo_erro = str(_exc_upd)
            if avisar_se_atualizado:
                self.sem_atualizacao.emit()


# ==========================================================
# CARD 6: PAINEL (RESUMO GERAL)
# ==========================================================
def _nome_sistema_autostart() -> str:
    if sys.platform == "win32":
        return "Windows"
    if sys.platform == "darwin":
        return "macOS"
    return "Linux"


def _carregar_modulo_inicializacao():
    try:
        from stark.os_integration import inicializacao as _ini
        return _ini
    except Exception:
        pass
    try:
        src_dir = str(Path(__file__).resolve().parent / "src")
        if src_dir not in sys.path and os.path.isdir(src_dir):
            sys.path.insert(0, src_dir)
        from stark.os_integration import inicializacao as _ini
        return _ini
    except Exception:
        return None


def _caminho_plist_macos() -> Path:
    return Path.home() / "Library" / "LaunchAgents" / "com.stark.assistant.plist"


def _autostart_disponivel() -> bool:
    if sys.platform in ("win32", "darwin") or sys.platform.startswith("linux"):
        return True
    mod = _carregar_modulo_inicializacao()
    return bool(mod and mod.disponivel())


def _autostart_ligado() -> bool:
    if sys.platform == "darwin":
        return _caminho_plist_macos().is_file()
    mod = _carregar_modulo_inicializacao()
    if mod is not None:
        try:
            return bool(mod.ligado())
        except Exception:
            pass
    if sys.platform == "win32":
        try:
            import winreg
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run") as chave:
                val, _ = winreg.QueryValueEx(chave, "Stark")
                return bool(val)
        except OSError:
            return False
    if sys.platform.startswith("linux"):
        base = os.environ.get("XDG_CONFIG_HOME", "").strip()
        raiz = Path(base) if base else Path.home() / ".config"
        return (raiz / "autostart" / "stark.desktop").is_file()
    return False


def _autostart_definir(ligar: bool) -> tuple[bool, str]:
    if sys.platform == "darwin":
        plist_path = _caminho_plist_macos()
        try:
            if ligar:
                import plistlib
                plist_path.parent.mkdir(parents=True, exist_ok=True)
                if getattr(sys, "frozen", False):
                    args = [sys.executable, "--bandeja"]
                else:
                    args = [sys.executable, "-m", "stark", "--bandeja"]
                dados = {
                    "Label": "com.stark.assistant",
                    "ProgramArguments": args,
                    "RunAtLoad": True,
                }
                plist_path.write_bytes(plistlib.dumps(dados))
                return True, "Inicialização automática ativada no macOS."
            plist_path.unlink(missing_ok=True)
            return True, "Inicialização automática desativada no macOS."
        except Exception as exc:
            return False, f"Não foi possível alterar no macOS: {exc}"

    mod = _carregar_modulo_inicializacao()
    if mod is not None:
        try:
            ok = bool(mod.definir(ligar))
            if ok:
                msg = (
                    f"Stark configurado para iniciar com o {_nome_sistema_autostart()}."
                    if ligar
                    else f"Stark removido da inicialização do {_nome_sistema_autostart()}."
                )
                return True, msg
            return False, f"Não foi possível salvar nas configurações do {_nome_sistema_autostart()}."
        except Exception as exc:
            return False, f"Falha ao configurar inicialização: {exc}"

    if sys.platform == "win32":
        try:
            import winreg
            chave_run = r"Software\Microsoft\Windows\CurrentVersion\Run"
            if ligar:
                if getattr(sys, "frozen", False):
                    cmd = f'"{sys.executable}" --bandeja'
                else:
                    exe_p = Path(sys.executable)
                    if exe_p.name.lower() == "python.exe":
                        exe_p = exe_p.with_name("pythonw.exe")
                    cmd = f'"{exe_p}" -m stark --bandeja'
                with winreg.CreateKey(winreg.HKEY_CURRENT_USER, chave_run) as chave:
                    winreg.SetValueEx(chave, "Stark", 0, winreg.REG_SZ, cmd)
                return True, "Stark configurado para iniciar com o Windows."
            try:
                with winreg.OpenKey(winreg.HKEY_CURRENT_USER, chave_run, 0, winreg.KEY_SET_VALUE) as chave:
                    winreg.DeleteValue(chave, "Stark")
            except FileNotFoundError:
                pass
            return True, "Stark removido da inicialização do Windows."
        except OSError as exc:
            return False, f"Não foi possível editar o Registro do Windows: {exc}"

    return False, "Inicialização automática não suportada neste sistema."


class CardPainel(QWidget):
    def __init__(self, ir_para_pagina_fn=None):
        super().__init__()
        lay = QHBoxLayout(self)
        lay.setContentsMargins(10, 8, 10, 8)
        lay.setSpacing(10)

        # Box 1: Agentes e Voz (sem MEU PC e sem FOCO)
        b_ag = QFrame()
        b_ag.setStyleSheet("QFrame { background-color: rgba(255,255,255,0.04); border-radius: 12px; border: 1px solid rgba(0,229,255,0.12); }")
        l_ag = QVBoxLayout(b_ag)
        l_ag.setContentsMargins(12, 10, 12, 10)
        l_ag.setSpacing(6)
        l_ag.addWidget(self._titulo("AGENTES & VOZ"))

        lbl_a = QLabel(f"● Stark v{VERSAO_ATUAL}")
        lbl_a.setStyleSheet("font-size: 13px; font-weight: 700; color: #2ED573; border: none; background: transparent;")
        l_ag.addWidget(lbl_a)

        row_modo = QHBoxLayout()
        row_modo.setContentsMargins(0, 0, 0, 0)
        row_modo.setSpacing(6)
        self.lbl_modo_ia = QLabel("● API")
        self.lbl_modo_ia.setStyleSheet("font-size: 11px; color: #A1A1AA; border: none; background: transparent;")
        self.btn_alternar_modo = QPushButton("⇄ Render")
        self.btn_alternar_modo.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_alternar_modo.setFixedHeight(22)
        self.btn_alternar_modo.setStyleSheet("""
            QPushButton {
                background-color: rgba(0, 212, 255, 0.14);
                color: #00D4FF;
                border-radius: 8px;
                font-size: 10px;
                font-weight: bold;
                padding: 2px 9px;
                border: 1px solid rgba(0, 212, 255, 0.30);
            }
            QPushButton:hover { background-color: rgba(0, 212, 255, 0.28); color: #FFFFFF; }
        """)
        self.btn_alternar_modo.clicked.connect(self.alternar_modo_ia)
        row_modo.addWidget(self.lbl_modo_ia)
        row_modo.addStretch()
        row_modo.addWidget(self.btn_alternar_modo)
        l_ag.addLayout(row_modo)

        self.processo_voz = None
        self.btn_voz = QPushButton("🎤 Ativar Voz")
        self.btn_voz.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_voz.setStyleSheet("""
            QPushButton {
                background-color: rgba(255, 255, 255, 0.10);
                color: #FFFFFF;
                border-radius: 10px;
                font-weight: bold;
                font-size: 11px;
                padding: 6px 10px;
                border: 1px solid rgba(255, 255, 255, 0.16);
            }
            QPushButton:hover { background-color: rgba(255, 255, 255, 0.22); }
        """)
        self.btn_voz.clicked.connect(self.alternar_voz)
        l_ag.addWidget(self.btn_voz)

        self.btn_ouvir_pc = QPushButton("🎧 PC")
        self.btn_ouvir_pc.clicked.connect(self.alternar_ouvir_pc_ao_vivo)
        self._atualizar_btn_ouvir_pc(forcar=True)
        l_ag.addWidget(self.btn_ouvir_pc)
        l_ag.addStretch()

        # Box 2: Sistema & Inicializacao com o PC
        b_sis = QFrame()
        b_sis.setStyleSheet("QFrame { background-color: rgba(255,255,255,0.04); border-radius: 12px; border: 1px solid rgba(0,229,255,0.12); }")
        l_sis = QVBoxLayout(b_sis)
        l_sis.setContentsMargins(12, 10, 12, 10)
        l_sis.setSpacing(6)
        l_sis.addWidget(self._titulo("SISTEMA & INÍCIO"))

        self.btn_autostart = QPushButton("🚀 Iniciar com o PC: ...")
        self.btn_autostart.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_autostart.clicked.connect(self.alternar_autostart)
        l_sis.addWidget(self.btn_autostart)

        self.lbl_autostart_info = QLabel("")
        self.lbl_autostart_info.setWordWrap(True)
        self.lbl_autostart_info.setStyleSheet("font-size: 9px; color: #8CAEC0; border: none; background: transparent;")
        l_sis.addWidget(self.lbl_autostart_info)

        self.btn_chave = QPushButton("⚙ Configurar IA")
        self.btn_chave.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_chave.setStyleSheet("""
            QPushButton {
                background-color: rgba(255, 255, 255, 0.08);
                color: #E4E4E7;
                border-radius: 10px;
                font-size: 10px;
                padding: 5px 10px;
                border: 1px solid rgba(255, 255, 255, 0.12);
            }
            QPushButton:hover { background-color: rgba(255, 255, 255, 0.18); }
        """)
        self.btn_chave.clicked.connect(self.configurar_chave_api)
        l_sis.addWidget(self.btn_chave)

        row_acoes = QHBoxLayout()
        row_acoes.setContentsMargins(0, 0, 0, 0)
        row_acoes.setSpacing(6)

        self.btn_checar_update = QPushButton("🔄 Atualizar")
        self.btn_checar_update.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_checar_update.setStyleSheet("""
            QPushButton {
                background-color: rgba(255, 255, 255, 0.08);
                color: #E4E4E7;
                border-radius: 10px;
                font-size: 10px;
                padding: 5px 10px;
                border: 1px solid rgba(255, 255, 255, 0.12);
            }
            QPushButton:hover { background-color: rgba(255, 255, 255, 0.18); }
        """)
        self.btn_checar_update.clicked.connect(lambda: self.window().verificar_atualizacao_manual())
        row_acoes.addWidget(self.btn_checar_update, 1)

        btn_sair = QPushButton("✕ Sair")
        btn_sair.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_sair.setStyleSheet("""
            QPushButton {
                background-color: rgba(255, 71, 87, 0.14);
                color: #FF6B81;
                border-radius: 10px;
                font-size: 10px;
                padding: 5px 10px;
                border: 1px solid rgba(255, 71, 87, 0.25);
            }
            QPushButton:hover { background-color: rgba(255, 71, 87, 0.30); color: #FFFFFF; }
        """)

        def sair_tudo():
            if self.processo_voz and self.processo_voz.poll() is None:
                self.processo_voz.terminate()
            QApplication.quit()

        btn_sair.clicked.connect(sair_tudo)
        row_acoes.addWidget(btn_sair, 1)
        l_sis.addLayout(row_acoes)

        self.btn_update = QPushButton("Atualização disponível")
        self.btn_update.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_update.setStyleSheet("""
            QPushButton {
                background-color: #00D4FF;
                color: #09090B;
                border-radius: 10px;
                font-weight: bold;
                font-size: 10px;
                padding: 5px 10px;
                border: none;
            }
            QPushButton:hover { background-color: #5BE3FF; }
        """)
        self.btn_update.hide()
        l_sis.addWidget(self.btn_update)
        l_sis.addStretch()

        lay.addWidget(b_ag, 1)
        lay.addWidget(b_sis, 1)

        self.timer = QTimer(self)
        self.timer.timeout.connect(self._atualizar)
        self.timer.start(15000)
        self._atualizar_btn_autostart()
        self._atualizar_ui_modo_ia()

    def _titulo(self, txt):
        l = QLabel(txt)
        l.setStyleSheet("font-size: 10px; font-weight: bold; color: #71717A; letter-spacing: 1px; border: none; background: transparent;")
        return l

    def _atualizar_btn_autostart(self):
        if not hasattr(self, "btn_autostart"):
            return
        if not _autostart_disponivel():
            self.btn_autostart.setEnabled(False)
            self.btn_autostart.setText("🚀 Iniciar com o PC: Indisponível")
            self.lbl_autostart_info.setText("Não suportado neste sistema operacional.")
            return
        self.btn_autostart.setEnabled(True)
        ativo = _autostart_ligado()
        so_nome = _nome_sistema_autostart()
        if ativo:
            self.btn_autostart.setText("🚀 Iniciar com o PC: ATIVO")
            self.btn_autostart.setStyleSheet("""
                QPushButton {
                    background-color: rgba(46, 213, 115, 0.18);
                    color: #8CF5B6;
                    border-radius: 10px;
                    font-size: 10px;
                    font-weight: 700;
                    padding: 6px 10px;
                    border: 1px solid rgba(46, 213, 115, 0.45);
                }
                QPushButton:hover { background-color: rgba(46, 213, 115, 0.30); color: #FFFFFF; }
            """)
            self.lbl_autostart_info.setText(f"Inicia automaticamente ao ligar o {so_nome}. Clique para alterar.")
        else:
            self.btn_autostart.setText("🚀 Iniciar com o PC: DESATIVADO")
            self.btn_autostart.setStyleSheet("""
                QPushButton {
                    background-color: rgba(255, 255, 255, 0.08);
                    color: #DDF4FF;
                    border-radius: 10px;
                    font-size: 10px;
                    font-weight: 700;
                    padding: 6px 10px;
                    border: 1px solid rgba(0, 229, 255, 0.25);
                }
                QPushButton:hover { background-color: rgba(0, 229, 255, 0.20); color: #FFFFFF; }
            """)
            self.lbl_autostart_info.setText(f"Não inicia com o {so_nome}. Clique para configurar.")

    def alternar_autostart(self):
        so_nome = _nome_sistema_autostart()
        atual = _autostart_ligado()
        msg = QMessageBox(None)
        msg.setWindowTitle("Iniciar com o PC")
        msg.setWindowFlags(
            Qt.WindowType.Dialog
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.WindowCloseButtonHint
        )
        status_txt = "ATIVADO" if atual else "DESATIVADO"
        msg.setText(
            f"Deseja que o Stark inicie automaticamente ao ligar o {so_nome}?\n\n"
            f"Status atual: {status_txt}"
        )
        msg.setStyleSheet(
            "QMessageBox { background-color: #0b1624; color: #eef8ff; }"
            "QLabel { color: #eef8ff; font-size: 12px; }"
            "QPushButton { background-color: #16293d; color: #eef8ff; border: 1px solid rgba(0,229,255,0.35); "
            "border-radius: 6px; padding: 6px 14px; font-size: 11px; font-weight: 600; }"
            "QPushButton:hover { background-color: #1f3c58; }"
        )
        btn_sim = msg.addButton("Sim, iniciar com o PC", QMessageBox.ButtonRole.AcceptRole)
        btn_nao = msg.addButton("Não iniciar", QMessageBox.ButtonRole.DestructiveRole)
        msg.addButton("Cancelar", QMessageBox.ButtonRole.RejectRole)
        msg.setDefaultButton(btn_nao if atual else btn_sim)
        msg.exec()

        clicado = msg.clickedButton()
        if clicado == btn_sim:
            desejado = True
        elif clicado == btn_nao:
            desejado = False
        else:
            return

        ok, retorno = _autostart_definir(desejado)
        self._atualizar_btn_autostart()
        self.lbl_autostart_info.setText(retorno)
        if not ok:
            aviso = QMessageBox(None)
            aviso.setWindowTitle("Iniciar com o PC")
            aviso.setWindowFlags(Qt.WindowType.Dialog | Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.WindowCloseButtonHint)
            aviso.setText(retorno)
            aviso.setStyleSheet(
                "QMessageBox { background-color: #0b1624; color: #eef8ff; }"
                "QLabel { color: #eef8ff; font-size: 12px; }"
                "QPushButton { background-color: #16293d; color: #eef8ff; padding: 6px 14px; border-radius: 6px; }"
            )
            aviso.exec()

    def _atualizar(self):
        self._atualizar_btn_autostart()

    def mostrar_atualizacao(self, versao_nova, url):
        self.btn_update.setText(f"⬇ Instalar {versao_nova}")
        try:
            self.btn_update.clicked.disconnect()
        except Exception:
            pass
        self.btn_update.clicked.connect(lambda: self._baixar_e_instalar(versao_nova, url))
        self.btn_update.show()

    def _baixar_e_instalar(self, versao_nova, url):
        if not url.lower().endswith(".exe"):
            webbrowser.open(url)
            return

        self.btn_update.setEnabled(False)
        self.btn_update.setText("Baixando...")

        def tarefa():
            try:
                destino = os.path.join(tempfile.gettempdir(), "Instalar_Stark.exe")
                with requests.get(url, stream=True, timeout=60) as resp:
                    resp.raise_for_status()
                    with open(destino, "wb") as f:
                        for chunk in resp.iter_content(chunk_size=8192):
                            if chunk:
                                f.write(chunk)

                if self.processo_voz and self.processo_voz.poll() is None:
                    self.processo_voz.terminate()

                exe_atual = sys.executable if getattr(sys, "frozen", False) else ""
                bat_path = os.path.join(tempfile.gettempdir(), "atualizar_stark.bat")
                with open(bat_path, "w", encoding="utf-8") as bat:
                    bat.write("@echo off\n")
                    bat.write("timeout /t 1 /nobreak >nul\n")
                    bat.write("taskkill /F /IM Stark.exe >nul 2>&1\n")
                    bat.write("timeout /t 1 /nobreak >nul\n")
                    bat.write(f'"{destino}" /VERYSILENT /SUPPRESSMSGBOXES /NORESTART /CLOSEAPPLICATIONS\n')
                    if exe_atual:
                        bat.write(f'start "" "{exe_atual}"\n')
                    bat.write('del "%~f0"\n')

                subprocess.Popen(
                    ["cmd", "/c", bat_path],
                    creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
                )
                QTimer.singleShot(200, QApplication.quit)
            except Exception as e:
                QTimer.singleShot(0, lambda: (
                    self.btn_update.setEnabled(True),
                    self.btn_update.setText(f"⬇ Instalar {versao_nova}"),
                    QMessageBox.warning(self, "Erro na atualização", f"Não foi possível baixar a atualização:\n{e}")
                ))

        threading.Thread(target=tarefa, daemon=True).start()

    def _caminho_env(self):
        return os.path.join(obter_pasta_dados(), ".env")

    def _ler_todas_chaves_env(self):
        chaves = {}
        for caminho in (self._caminho_env(), os.path.join(obter_pasta_base(), ".env")):
            if os.path.exists(caminho):
                try:
                    with open(caminho, "r", encoding="utf-8") as f:
                        for linha in f:
                            linha = linha.strip()
                            if linha and not linha.startswith("#") and "=" in linha:
                                k, v = linha.split("=", 1)
                                chaves[k.strip()] = v.strip()
                except Exception:
                    pass
        return chaves

    def _ler_chave_env(self, var_nome):
        return self._ler_todas_chaves_env().get(var_nome, "")

    def _ler_chave_api(self):
        return self._ler_chave_env("GEMINI_API_KEY")

    def _ler_modo_ia(self):
        modo = self._ler_chave_env("STARK_MODO_IA").strip().lower()
        return modo if modo in ("api", "render") else "api"

    def _ler_render_url(self):
        bruto = self._ler_chave_env("STARK_RENDER_URL").strip().strip("\"'").rstrip("/")
        if bruto.lower().endswith("/index.html"):
            bruto = bruto[: -len("/index.html")].rstrip("/")
        return bruto or RENDER_URL_PADRAO

    def _tem_config_ia(self):
        return (self._ler_modo_ia() == "render" and bool(self._ler_render_url())) or bool(self._ler_chave_api())

    def _env_projeto_sobrescreve(self, vars_nomes):
        if getattr(sys, "frozen", False):
            return []
        env_proj = os.path.join(obter_pasta_base(), ".env")
        if not os.path.exists(env_proj):
            return []
        if os.path.abspath(env_proj).lower() == os.path.abspath(self._caminho_env()).lower():
            return []
        alvo = set(vars_nomes)
        conflitos = set()
        try:
            with open(env_proj, "r", encoding="utf-8") as f:
                for linha in f:
                    s = linha.strip()
                    if s and not s.startswith("#") and "=" in s:
                        k = s.split("=", 1)[0].strip()
                        if k in alvo:
                            conflitos.add(k)
        except Exception:
            pass
        return sorted(conflitos)

    def _atualizar_ui_modo_ia(self):
        if not hasattr(self, "lbl_modo_ia") or not hasattr(self, "btn_alternar_modo"):
            return
        modo = self._ler_modo_ia()
        conflito = bool(self._env_projeto_sobrescreve(("STARK_MODO_IA",)))
        sufixo = "*" if conflito else ""
        if modo == "render":
            cor_txt = "#FFC048" if conflito else "#00D4FF"
            self.lbl_modo_ia.setText(f"● Render{sufixo}")
            self.lbl_modo_ia.setStyleSheet(
                f"font-size: 10px; color: {cor_txt}; border: none; background: transparent;"
            )
            self.btn_alternar_modo.setText("⇄ API")
            self.btn_alternar_modo.setStyleSheet("""
                QPushButton {
                    background-color: rgba(46, 213, 115, 0.14);
                    color: #2ED573;
                    border-radius: 8px;
                    font-size: 9px;
                    font-weight: bold;
                    padding: 1px 7px;
                    border: 1px solid rgba(46, 213, 115, 0.30);
                }
                QPushButton:hover { background-color: rgba(46, 213, 115, 0.28); color: #FFFFFF; }
            """)
            dica = f"Modo ativo: Servidor Render ({self._ler_render_url()})"
        else:
            tem_chave = bool(self._ler_chave_api())
            cor_txt = "#FFC048" if (conflito or not tem_chave) else "#2ED573"
            texto = "● API" if tem_chave else "● API (!)"
            self.lbl_modo_ia.setText(f"{texto}{sufixo}")
            self.lbl_modo_ia.setStyleSheet(
                f"font-size: 10px; color: {cor_txt}; border: none; background: transparent;"
            )
            self.btn_alternar_modo.setText("⇄ Render")
            self.btn_alternar_modo.setStyleSheet("""
                QPushButton {
                    background-color: rgba(0, 212, 255, 0.14);
                    color: #00D4FF;
                    border-radius: 8px;
                    font-size: 9px;
                    font-weight: bold;
                    padding: 1px 7px;
                    border: 1px solid rgba(0, 212, 255, 0.30);
                }
                QPushButton:hover { background-color: rgba(0, 212, 255, 0.28); color: #FFFFFF; }
            """)
            dica = (
                "Modo ativo: API direta (GEMINI_API_KEY configurada)"
                if tem_chave
                else "Modo ativo: API direta (GEMINI_API_KEY ausente)"
            )
        if conflito:
            dica += " — Atenção: .env da raiz sobrescreve STARK_MODO_IA!"
        self.lbl_modo_ia.setToolTip(dica)
        self.btn_alternar_modo.setToolTip(
            "Trocar para API direta" if modo == "render" else "Trocar para Servidor Render"
        )

    def alternar_modo_ia(self):
        atual = self._ler_modo_ia()
        novo = "api" if atual == "render" else "render"
        try:
            self._salvar_chave_env("STARK_MODO_IA", novo)
            if novo == "render" and not self._ler_chave_env("STARK_RENDER_URL"):
                self._salvar_chave_env("STARK_RENDER_URL", RENDER_URL_PADRAO)
        except Exception as e:
            QMessageBox.warning(
                self,
                "Erro ao alternar modo",
                f"Não foi possível salvar STARK_MODO_IA:\n{e}",
            )
            return

        conflitos = self._env_projeto_sobrescreve(("STARK_MODO_IA",))
        self._atualizar_ui_modo_ia()

        if conflitos:
            env_proj = os.path.join(obter_pasta_base(), ".env")
            msg = QMessageBox(self)
            msg.setIcon(QMessageBox.Icon.Warning)
            msg.setWindowTitle("Aviso de prioridade do .env")
            msg.setText(
                f"Salvei STARK_MODO_IA={novo} em %APPDATA%\\Stark\\.env,\n"
                "mas o .env da pasta do projeto também define STARK_MODO_IA\n"
                "e tem prioridade sobre o painel.\n\n"
                f"Edite ou remova a linha em:\n{env_proj}"
            )
            msg.setWindowFlags(msg.windowFlags() | Qt.WindowType.WindowStaysOnTopHint)
            msg.setStyleSheet(
                "QMessageBox { background-color: #18181B; } "
                "QLabel { color: #FFFFFF; } "
                "QPushButton { background-color: #27272A; color: #FFFFFF; padding: 5px 14px; border-radius: 6px; }"
            )
            msg.exec()
            return

        if self.processo_voz and self.processo_voz.poll() is None:
            msg = QMessageBox(self)
            msg.setIcon(QMessageBox.Icon.Information)
            msg.setWindowTitle("Modo alterado")
            nome_novo = "Servidor Render" if novo == "render" else "API direta"
            msg.setText(
                f"Modo alterado para {nome_novo}.\n\n"
                "A sessão que já está aberta continua no modo anterior "
                "até você fechá-la e iniciar novamente."
            )
            msg.setWindowFlags(msg.windowFlags() | Qt.WindowType.WindowStaysOnTopHint)
            msg.setStyleSheet(
                "QMessageBox { background-color: #18181B; } "
                "QLabel { color: #FFFFFF; } "
                "QPushButton { background-color: #27272A; color: #FFFFFF; padding: 5px 14px; border-radius: 6px; }"
            )
            msg.exec()

    def _salvar_chave_env(self, var_nome, valor):
        env_path = self._caminho_env()
        os.makedirs(os.path.dirname(env_path), exist_ok=True)
        linhas = []
        encontrou = False
        if os.path.exists(env_path):
            with open(env_path, "r", encoding="utf-8") as f:
                for linha in f:
                    if linha.strip().startswith(f"{var_nome}="):
                        linhas.append(f"{var_nome}={valor}\n")
                        encontrou = True
                    else:
                        linhas.append(linha)
        if not encontrou:
            if linhas and not linhas[-1].endswith("\n"):
                linhas.append("\n")
            linhas.append(f"{var_nome}={valor}\n")
        with open(env_path, "w", encoding="utf-8") as f:
            f.writelines(linhas)

    def configurar_chave_api(self):
        dlg = QDialog(self)
        dlg.setWindowTitle("Configurar IA (API Direta / Render)")
        dlg.setWindowFlags(dlg.windowFlags() | Qt.WindowType.WindowStaysOnTopHint)
        dlg.setFixedSize(470, 320)
        dlg.setStyleSheet("""
            QDialog { background-color: #18181B; border: 1px solid #3F3F46; }
            QLabel { color: #FFFFFF; font-size: 12px; }
            QComboBox, QLineEdit {
                background-color: #27272A;
                color: #FFFFFF;
                padding: 6px 8px;
                border-radius: 6px;
                border: 1px solid #3F3F46;
                font-size: 12px;
            }
            QComboBox QAbstractItemView {
                background-color: #27272A;
                color: #FFFFFF;
                selection-background-color: #00D4FF;
                selection-color: #09090B;
            }
            QPushButton {
                background-color: #27272A;
                color: #FFFFFF;
                padding: 6px 14px;
                border-radius: 6px;
                font-size: 12px;
                font-weight: bold;
            }
            QPushButton:hover { background-color: #3F3F46; }
        """)

        lay = QVBoxLayout(dlg)
        lay.setSpacing(10)
        lay.setContentsMargins(16, 14, 16, 14)

        lay.addWidget(QLabel("Modo de IA do Stark:"))
        combo_modo = QComboBox()
        combo_modo.addItem("API direta (Gemini / provedores)", "api")
        combo_modo.addItem("Servidor Render (central)", "render")
        combo_modo.setCurrentIndex(1 if self._ler_modo_ia() == "render" else 0)
        lay.addWidget(combo_modo)

        box_api = QWidget()
        lay_api = QVBoxLayout(box_api)
        lay_api.setContentsMargins(0, 0, 0, 0)
        lay_api.setSpacing(6)
        lay_api.addWidget(QLabel("Escolha o agente / provedor de IA:"))
        combo = QComboBox()
        combo.addItems(list(PROVEDORES_IA.keys()))
        lay_api.addWidget(combo)

        lbl_var = QLabel("")
        lbl_var.setStyleSheet("color: #A1A1AA; font-size: 11px;")
        lay_api.addWidget(lbl_var)

        campo = QLineEdit()
        campo.setPlaceholderText("Cole sua chave de API aqui...")
        lay_api.addWidget(campo)
        lay.addWidget(box_api)

        box_render = QWidget()
        lay_render = QVBoxLayout(box_render)
        lay_render.setContentsMargins(0, 0, 0, 0)
        lay_render.setSpacing(6)
        lay_render.addWidget(QLabel("URL do servidor Render (STARK_RENDER_URL):"))
        campo_url = QLineEdit()
        campo_url.setPlaceholderText(RENDER_URL_PADRAO)
        campo_url.setText(self._ler_render_url())
        lay_render.addWidget(campo_url)

        lay_render.addWidget(QLabel("Token opcional (STARK_RENDER_TOKEN):"))
        campo_token = QLineEdit()
        campo_token.setEchoMode(QLineEdit.EchoMode.Password)
        campo_token.setPlaceholderText("Deixe vazio se o servidor não exigir token")
        campo_token.setText(self._ler_chave_env("STARK_RENDER_TOKEN"))
        lay_render.addWidget(campo_token)

        lbl_nota_render = QLabel(
            "Obs.: o Render usa texto (POST /conversar). O modo voz segue na API direta."
        )
        lbl_nota_render.setWordWrap(True)
        lbl_nota_render.setStyleSheet("color: #A1A1AA; font-size: 10px;")
        lay_render.addWidget(lbl_nota_render)
        lay.addWidget(box_render)

        lay.addStretch()

        def atualizar_provedor():
            nome = combo.currentText()
            var_nome, _ = PROVEDORES_IA[nome]
            lbl_var.setText(f"Variável no .env: {var_nome}")
            campo.setText(self._ler_chave_env(var_nome))

        combo.currentIndexChanged.connect(atualizar_provedor)
        atualizar_provedor()

        botoes = QHBoxLayout()
        btn_acao = QPushButton("🌐 Pegar Chave")

        def acao_extra():
            if combo_modo.currentData() == "render":
                url = campo_url.text().strip().strip("\"'") or RENDER_URL_PADRAO
                if not url.lower().startswith(("http://", "https://")):
                    url = "https://" + url
                webbrowser.open(url)
            else:
                webbrowser.open(PROVEDORES_IA[combo.currentText()][1])

        btn_acao.clicked.connect(acao_extra)

        def atualizar_modo():
            eh_render = combo_modo.currentData() == "render"
            box_api.setVisible(not eh_render)
            box_render.setVisible(eh_render)
            btn_acao.setText("🌐 Abrir Render" if eh_render else "🌐 Pegar Chave")

        combo_modo.currentIndexChanged.connect(atualizar_modo)
        atualizar_modo()

        btn_salvar = QPushButton("Salvar")
        btn_salvar.setStyleSheet(
            "background-color: #2ED573; color: #09090B; padding: 6px 16px; "
            "border-radius: 6px; font-weight: bold;"
        )

        def _conflitos_env_projeto(vars_salvas):
            if getattr(sys, "frozen", False):
                return []
            env_proj = os.path.join(obter_pasta_base(), ".env")
            if not os.path.exists(env_proj):
                return []
            if os.path.abspath(env_proj).lower() == os.path.abspath(self._caminho_env()).lower():
                return []
            conflitos = []
            try:
                with open(env_proj, "r", encoding="utf-8") as f:
                    for linha in f:
                        s = linha.strip()
                        if s and not s.startswith("#") and "=" in s:
                            k = s.split("=", 1)[0].strip()
                            if k in vars_salvas:
                                conflitos.append(k)
            except Exception:
                pass
            return sorted(set(conflitos))

        def ao_salvar():
            modo = combo_modo.currentData()
            vars_salvas = ["STARK_MODO_IA"]
            try:
                if modo == "render":
                    url = campo_url.text().strip().strip("\"'").rstrip("/")
                    if url.lower().endswith("/index.html"):
                        url = url[: -len("/index.html")].rstrip("/")
                    if not url:
                        url = RENDER_URL_PADRAO
                    if not url.lower().startswith(("http://", "https://")):
                        QMessageBox.warning(
                            dlg,
                            "URL inválida",
                            "Informe uma URL válida começando com http:// ou https://.",
                        )
                        return
                    token = campo_token.text().strip()
                    self._salvar_chave_env("STARK_MODO_IA", "render")
                    self._salvar_chave_env("STARK_RENDER_URL", url)
                    self._salvar_chave_env("STARK_RENDER_TOKEN", token)
                    vars_salvas.extend(["STARK_RENDER_URL", "STARK_RENDER_TOKEN"])
                    texto_ok = f"Modo Servidor Render ativado!\nURL: {url}"
                else:
                    var_nome, _ = PROVEDORES_IA[combo.currentText()]
                    chave = campo.text().strip()
                    self._salvar_chave_env("STARK_MODO_IA", "api")
                    if chave:
                        self._salvar_chave_env(var_nome, chave)
                        vars_salvas.append(var_nome)
                        texto_ok = (
                            f"Modo API direta ativado!\n"
                            f"Chave de {combo.currentText()} salva em {var_nome}."
                        )
                    else:
                        texto_ok = "Modo API direta ativado (nenhuma chave alterada)."
            except Exception as e:
                QMessageBox.warning(
                    dlg, "Erro ao salvar", f"Não foi possível salvar a configuração:\n{e}"
                )
                return

            conflitos = _conflitos_env_projeto(vars_salvas)
            if conflitos:
                texto_ok += (
                    "\n\nAtenção: o arquivo .env da pasta do projeto também define "
                    + ", ".join(conflitos)
                    + " e tem prioridade sobre %APPDATA%\\Stark\\.env."
                )

            msg = QMessageBox(dlg)
            msg.setWindowTitle("Salvo")
            msg.setText(texto_ok)
            msg.setWindowFlags(msg.windowFlags() | Qt.WindowType.WindowStaysOnTopHint)
            msg.setStyleSheet(
                "QMessageBox { background-color: #18181B; } "
                "QLabel { color: #FFFFFF; } "
                "QPushButton { background-color: #27272A; color: #FFFFFF; padding: 5px 14px; border-radius: 6px; }"
            )
            msg.exec()

        btn_salvar.clicked.connect(ao_salvar)

        btn_fechar = QPushButton("Fechar")
        btn_fechar.clicked.connect(dlg.close)

        botoes.addWidget(btn_acao)
        botoes.addStretch()
        botoes.addWidget(btn_fechar)
        botoes.addWidget(btn_salvar)
        lay.addLayout(botoes)

        # Posiciona logo abaixo da Ilha Stark
        topo = self.window().geometry()
        dlg.move(topo.center().x() - dlg.width() // 2, topo.bottom() + 12)
        dlg.exec()
        self._atualizar_ui_modo_ia()

    def alternar_voz(self):
        pasta_dados = obter_pasta_dados()
        pasta_base = obter_pasta_base()
        if self.processo_voz and self.processo_voz.poll() is None:
            self.processo_voz.terminate()
            self.processo_voz = None
            self.btn_voz.setText("🎤 Ativar Voz")
            self.btn_voz.setStyleSheet("""
                QPushButton {
                    background-color: rgba(255, 255, 255, 0.10);
                    color: #FFFFFF;
                    border-radius: 10px;
                    font-weight: bold;
                    font-size: 10px;
                    padding: 4px 8px;
                    border: 1px solid rgba(255, 255, 255, 0.15);
                }
                QPushButton:hover { background-color: rgba(255, 255, 255, 0.20); }
            """)
            return

        modo_chat_render = False
        if self._ler_modo_ia() == "render":
            msg = QMessageBox(self)
            msg.setWindowTitle("Modo Render ativo")
            msg.setText(
                "O servidor Render usa a rota de texto (POST /conversar), "
                "sem áudio em tempo real (Gemini Live).\n\n"
                "Como deseja abrir agora?"
            )
            msg.setWindowFlags(msg.windowFlags() | Qt.WindowType.WindowStaysOnTopHint)
            msg.setStyleSheet(
                "QMessageBox { background-color: #18181B; } "
                "QLabel { color: #FFFFFF; } "
                "QPushButton { background-color: #27272A; color: #FFFFFF; padding: 5px 12px; border-radius: 6px; }"
            )
            btn_chat = msg.addButton("Chat Render (texto)", QMessageBox.ButtonRole.AcceptRole)
            btn_api = msg.addButton("Usar API direta (voz)", QMessageBox.ButtonRole.ActionRole)
            msg.addButton("Cancelar", QMessageBox.ButtonRole.RejectRole)
            msg.exec()
            clicado = msg.clickedButton()
            if clicado == btn_chat:
                modo_chat_render = True
            elif clicado == btn_api:
                modo_chat_render = False
            else:
                return

        if modo_chat_render:
            if getattr(sys, "frozen", False):
                QMessageBox.information(
                    self,
                    "Chat Render",
                    "O executável instalado não possui console para o chat de texto.\n"
                    "Abra um terminal na pasta do projeto e rode: python -m stark --modo texto",
                )
                return
            cmd = [sys.executable, "-m", "stark", "--modo", "texto"]
        else:
            # Chave de API opcional: apenas pergunta, sem bloquear o uso
            if not self._ler_chave_api():
                resp = QMessageBox.question(
                    self,
                    "Chave de API não configurada",
                    "Nenhuma chave de API foi configurada ainda.\n"
                    "Deseja configurar agora? (Você também pode continuar clicando em 'Não'.)",
                    QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
                )
                if resp == QMessageBox.StandardButton.Yes:
                    self.configurar_chave_api()
                    if self._ler_modo_ia() == "render":
                        return

            if getattr(sys, "frozen", False):
                cmd = [sys.executable, "--modo", "voz"]
            else:
                cmd = [sys.executable, "-m", "stark", "--modo", "voz"]

        try:
            env = os.environ.copy()
            env["STARK_SEM_UI"] = "1"
            env.update(self._ler_todas_chaves_env())
            if modo_chat_render:
                env["STARK_MODO_IA"] = "render"
                env["STARK_RENDER_URL"] = self._ler_render_url()
            else:
                env["STARK_MODO_IA"] = "api"
            if not getattr(sys, "frozen", False):
                env["PYTHONPATH"] = os.path.join(pasta_base, "src")
            if os.name == "nt":
                flags = (
                    subprocess.CREATE_NEW_CONSOLE
                    if modo_chat_render
                    else subprocess.CREATE_NO_WINDOW
                )
            else:
                flags = 0
            self.processo_voz = subprocess.Popen(
                cmd,
                cwd=pasta_dados,
                env=env,
                creationflags=flags
            )
            self.btn_voz.setText("🔴 Fechar Chat" if modo_chat_render else "🔴 Parar Voz")
            self.btn_voz.setStyleSheet("""
                QPushButton {
                    background-color: #FF4757;
                    color: #FFFFFF;
                    border-radius: 10px;
                    font-weight: bold;
                    font-size: 10px;
                    padding: 4px 8px;
                    border: none;
                }
                QPushButton:hover { background-color: #FF6B81; }
            """)
        except Exception as e:
            QMessageBox.warning(self, "Erro na Voz", f"Não foi possível iniciar o módulo de voz:\n{e}")



    def _atualizar_btn_ouvir_pc(self, forcar: bool = False):
        if not hasattr(self, "btn_ouvir_pc"):
            return
        import time as _time
        agora = _time.monotonic()
        if not forcar and (agora - getattr(self, "_ouvir_pc_ui_ts", 0.0)) < 1.0:
            return
        self._ouvir_pc_ui_ts = agora
        est = _ler_estado_ouvir_pc_ao_vivo()
        ativo = bool(est.get("ativo", False))
        pct = int(round(float(est.get("volume_pc", 0.5)) * 100))
        chave = (ativo, pct)
        if not forcar and getattr(self, "_ouvir_pc_ui_estado", None) == chave:
            return
        self._ouvir_pc_ui_estado = chave
        if ativo:
            self.btn_ouvir_pc.setText("🎧 PC ON")
            self.btn_ouvir_pc.setToolTip(f"Ouvir PC ao vivo: LIGADO ({pct}%) - clique para desligar")
            self.btn_ouvir_pc.setStyleSheet("""
                QPushButton {
                    background-color: #00B894;
                    color: #FFFFFF;
                    border-radius: 10px;
                    font-weight: bold;
                    font-size: 10px;
                    padding: 4px 8px;
                    border: none;
                }
                QPushButton:hover { background-color: #00D2A8; }
            """)
        else:
            self.btn_ouvir_pc.setText("🎧 PC")
            self.btn_ouvir_pc.setToolTip("Ouvir PC ao vivo: DESLIGADO - clique para ligar (com anti-eco)")
            self.btn_ouvir_pc.setStyleSheet("""
                QPushButton {
                    background-color: rgba(255, 255, 255, 0.10);
                    color: #FFFFFF;
                    border-radius: 10px;
                    font-weight: bold;
                    font-size: 10px;
                    padding: 4px 8px;
                    border: 1px solid rgba(255, 255, 255, 0.15);
                }
                QPushButton:hover { background-color: rgba(255, 255, 255, 0.20); }
            """)

    def alternar_ouvir_pc_ao_vivo(self):
        est = _ler_estado_ouvir_pc_ao_vivo()
        _definir_estado_ouvir_pc_ao_vivo(not est.get("ativo", False), volume_pc=est.get("volume_pc", 0.5))
        self._atualizar_btn_ouvir_pc(forcar=True)


# Helpers compartilhados entre botao do painel e menu de contexto (ouvir PC ao vivo)
def _caminho_estado_ouvir_pc():
    return PASTA_DADOS_STARK / "ouvir_pc_ao_vivo.json"


def _ler_estado_ouvir_pc_ao_vivo():
    try:
        from stark import pc_audio
        return pc_audio._ler_estado_disco()
    except Exception:
        try:
            import json as _json
            arq = _caminho_estado_ouvir_pc()
            if arq.is_file():
                dados = _json.loads(arq.read_text(encoding="utf-8"))
                if isinstance(dados, dict):
                    vol = float(dados.get("volume_pc", 0.5))
                    if vol > 1.0:
                        vol /= 100.0
                    return {"ativo": bool(dados.get("ativo", False)), "volume_pc": round(max(0.1, min(1.0, vol)), 2)}
        except Exception:
            pass
        return {"ativo": False, "volume_pc": 0.5}


def _definir_estado_ouvir_pc_ao_vivo(ativo: bool, volume_pc=None):
    try:
        from stark import pc_audio
        return pc_audio.definir_estado(bool(ativo), volume_pc=volume_pc)
    except Exception:
        import json as _json
        import os as _os
        import time as _time
        atual = _ler_estado_ouvir_pc_ao_vivo()
        vol = atual.get("volume_pc", 0.5) if volume_pc is None else volume_pc
        try:
            vol = float(vol)
            if vol > 1.0:
                vol /= 100.0
            vol = round(max(0.1, min(1.0, vol)), 2)
        except (TypeError, ValueError):
            vol = 0.5
        novo = {"ativo": bool(ativo), "volume_pc": vol, "atualizado_em": _time.time()}
        arq = _caminho_estado_ouvir_pc()
        arq.parent.mkdir(parents=True, exist_ok=True)
        tmp = arq.with_suffix(".tmp")
        tmp.write_text(_json.dumps(novo, ensure_ascii=False, indent=2), encoding="utf-8")
        _os.replace(tmp, arq)
        return {"ativo": novo["ativo"], "volume_pc": novo["volume_pc"]}


def _alternar_ouvir_pc_ao_vivo_ui(janela=None):
    atual = _ler_estado_ouvir_pc_ao_vivo()
    novo = _definir_estado_ouvir_pc_ao_vivo(
        not atual.get("ativo", False),
        volume_pc=atual.get("volume_pc", 0.5),
    )
    painel = getattr(janela, "card_painel", None) if janela is not None else None
    if painel is not None and hasattr(painel, "_atualizar_btn_ouvir_pc"):
        painel._atualizar_btn_ouvir_pc(forcar=True)
    return novo


# ==========================================================
# JANELA PRINCIPAL DA ILHA
# ==========================================================
class PainelVidroHolo(QWidget):
    """Container translucido com borda neon e cantos chanfrados estilo stark-v3."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._cor = QColor(0, 229, 255)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)

    def definir_cor(self, r: int, g: int, b: int):
        self._cor = QColor(r, g, b)
        self.update()

    def paintEvent(self, event):
        from PyQt6.QtCore import QRectF
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(1.0, 1.0, self.width() - 2.0, self.height() - 2.0)

        p.setBrush(QBrush(QColor(5, 18, 30, 234)))
        p.setPen(QPen(QColor(self._cor.red(), self._cor.green(), self._cor.blue(), 145), 1.2))
        p.drawRoundedRect(rect, 16.0, 16.0)

        c = 12.0
        x1, y1, x2, y2 = rect.left() + 6, rect.top() + 6, rect.right() - 6, rect.bottom() - 6
        p.setPen(QPen(QColor(self._cor.red(), self._cor.green(), self._cor.blue(), 225), 2.0))
        p.drawLine(QPointF(x1, y1 + c), QPointF(x1, y1))
        p.drawLine(QPointF(x1, y1), QPointF(x1 + c, y1))
        p.drawLine(QPointF(x2 - c, y1), QPointF(x2, y1))
        p.drawLine(QPointF(x2, y1), QPointF(x2, y1 + c))
        p.drawLine(QPointF(x1, y2 - c), QPointF(x1, y2))
        p.drawLine(QPointF(x1, y2), QPointF(x1 + c, y2))
        p.drawLine(QPointF(x2 - c, y2), QPointF(x2, y2))
        p.drawLine(QPointF(x2, y2), QPointF(x2, y2 - c))


class PainelInfoHolograma(PainelVidroHolo):
    """Janela independente de informacao/resposta projetada abaixo do holograma fixo."""

    fechar_pedido = pyqtSignal()

    def __init__(self):
        super().__init__(None)
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setStyleSheet("QLabel { color: #FFFFFF; font-family: 'Segoe UI', sans-serif; }")

        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 12, 16, 12)
        lay.setSpacing(5)

        topo = QHBoxLayout()
        topo.setContentsMargins(0, 0, 0, 0)
        self.lbl_estado = QLabel("● INFO")
        self.lbl_estado.setStyleSheet(
            "color: #00E5FF; font-size: 10px; font-weight: 700; letter-spacing: 1px; background: transparent;"
        )
        self.lbl_titulo = QLabel("")
        self.lbl_titulo.setStyleSheet(
            "color: #B6E7F5; font-size: 11px; font-weight: 600; background: transparent;"
        )
        btn_x = QPushButton("×")
        btn_x.setFixedSize(20, 20)
        btn_x.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_x.setStyleSheet(
            "QPushButton { background: transparent; color: rgba(200,240,255,0.65); border: none; font-size: 14px; font-weight: bold; }"
            "QPushButton:hover { color: #FFFFFF; }"
        )
        btn_x.clicked.connect(self.fechar_pedido.emit)
        topo.addWidget(self.lbl_estado)
        topo.addSpacing(8)
        topo.addWidget(self.lbl_titulo, 1)
        topo.addWidget(btn_x)
        lay.addLayout(topo)

        self.lbl_pergunta = QLabel("")
        self.lbl_pergunta.setWordWrap(True)
        self.lbl_pergunta.setStyleSheet(
            "color: rgba(200, 236, 250, 0.80); font-size: 11px; font-style: italic; background: transparent;"
        )
        self.lbl_pergunta.hide()
        lay.addWidget(self.lbl_pergunta)

        self.lbl_corpo = QLabel("")
        self.lbl_corpo.setWordWrap(True)
        self.lbl_corpo.setStyleSheet(
            "color: #F2FCFF; font-size: 13px; font-weight: 500; background: transparent;"
        )
        self.lbl_corpo.hide()
        lay.addWidget(self.lbl_corpo)

    def atualizar_conteudo(self, estado: str, titulo: str = "", pergunta: str = "", corpo: str = ""):
        mapa = {
            "ocioso": ("● INFO", (0, 229, 255), "#00E5FF"),
            "ouvindo": ("● OUVINDO...", (0, 245, 255), "#00F5FF"),
            "pensando": ("● PENSANDO...", (124, 107, 255), "#A69BFF"),
            "falando": ("● RESPONDENDO", (143, 235, 255), "#8FEBFF"),
        }
        rot, rgb, hex_cor = mapa.get(estado, mapa["ocioso"])
        self.definir_cor(*rgb)
        self.lbl_estado.setText(rot)
        self.lbl_estado.setStyleSheet(
            f"color: {hex_cor}; font-size: 10px; font-weight: 700; letter-spacing: 1px; background: transparent;"
        )
        self.lbl_titulo.setText(titulo.strip())
        if pergunta.strip():
            self.lbl_pergunta.setText(f"Voce: {pergunta.strip()}")
            self.lbl_pergunta.show()
        else:
            self.lbl_pergunta.hide()
        if corpo.strip():
            self.lbl_corpo.setText(corpo.strip())
            self.lbl_corpo.show()
        else:
            self.lbl_corpo.hide()

    def altura_para_largura(self, largura: int) -> int:
        self.setFixedWidth(largura)
        lay = self.layout()
        if lay is not None:
            lay.activate()
            if lay.hasHeightForWidth():
                return max(66, min(280, lay.heightForWidth(largura) + 6))
        return max(74, min(260, self.sizeHint().height() + 6))


CATALOGO_APPS_OFICIAIS = [
    # Streaming (Web Apps oficiais sempre atualizados + Loja MS Store quando aplicavel)
    {"id": "netflix", "nome": "Netflix", "sigla": "NF", "cat": "Streaming", "cor": "#E50914", "url": "https://www.netflix.com/", "web": True, "essencial": True, "msstore": "Netflix", "dominio": "netflix.com"},
    {"id": "disney", "nome": "Disney+", "sigla": "D+", "cat": "Streaming", "cor": "#0063E5", "url": "https://www.disneyplus.com/", "web": True, "essencial": True, "msstore": "Disney+", "dominio": "disneyplus.com"},
    {"id": "primevideo", "nome": "Prime Video", "sigla": "PV", "cat": "Streaming", "cor": "#00A8E1", "url": "https://www.primevideo.com/", "web": True, "essencial": True, "msstore": "Prime Video", "dominio": "primevideo.com"},
    {"id": "max", "nome": "Max", "sigla": "MX", "cat": "Streaming", "cor": "#4A23E3", "url": "https://play.max.com/", "web": True, "essencial": True, "msstore": "Max", "dominio": "play.max.com"},
    {"id": "globoplay", "nome": "Globoplay", "sigla": "GP", "cat": "Streaming", "cor": "#FF1E3C", "url": "https://globoplay.globo.com/", "web": True, "essencial": True, "dominio": "globoplay.globo.com"},
    {"id": "crunchyroll", "nome": "Crunchyroll", "sigla": "CR", "cat": "Streaming", "cor": "#F47521", "url": "https://www.crunchyroll.com/", "web": True, "essencial": True, "dominio": "crunchyroll.com"},
    {"id": "paramount", "nome": "Paramount+", "sigla": "P+", "cat": "Streaming", "cor": "#0064FF", "url": "https://www.paramountplus.com/", "web": True, "dominio": "paramountplus.com"},
    {"id": "appletv", "nome": "Apple TV+", "sigla": "TV", "cat": "Streaming", "cor": "#CBD5E1", "url": "https://tv.apple.com/", "web": True, "dominio": "tv.apple.com"},
    {"id": "pluto", "nome": "Pluto TV", "sigla": "PL", "cat": "Streaming", "cor": "#FFE600", "url": "https://pluto.tv/", "web": True, "dominio": "pluto.tv"},
    # Lojas & Games
    {"id": "gplay", "nome": "Google Play", "sigla": "GP", "cat": "Lojas & Games", "cor": "#34A853", "url": "https://play.google.com/store", "web": True, "essencial": True, "dominio": "play.google.com"},
    {"id": "gplay_games", "nome": "Google Play Games", "sigla": "PG", "cat": "Lojas & Games", "cor": "#00C853", "url": "https://play.google.com/googleplaygames", "web": False, "winget": ["Google.PlayGames", "Google.PlayGames.Beta"], "dominio": "play.google.com"},
    {"id": "steam", "nome": "Steam", "sigla": "ST", "cat": "Lojas & Games", "cor": "#66C0F4", "url": "https://store.steampowered.com/", "web": True, "winget": ["Valve.Steam"], "flatpak": "com.valvesoftware.Steam", "brew": "steam", "dominio": "steampowered.com"},
    {"id": "epic", "nome": "Epic Games", "sigla": "EG", "cat": "Lojas & Games", "cor": "#CBD5E1", "url": "https://store.epicgames.com/", "web": True, "winget": ["EpicGames.EpicGamesLauncher"], "brew": "epic-games", "dominio": "epicgames.com"},
    {"id": "xbox_cloud", "nome": "Xbox Cloud", "sigla": "XB", "cat": "Lojas & Games", "cor": "#107C10", "url": "https://www.xbox.com/play", "web": True, "dominio": "xbox.com/play"},
    {"id": "geforce_now", "nome": "GeForce NOW", "sigla": "GN", "cat": "Lojas & Games", "cor": "#76B900", "url": "https://play.geforcenow.com/", "web": True, "dominio": "play.geforcenow.com"},
    # Musica & Video
    {"id": "youtube", "nome": "YouTube", "sigla": "YT", "cat": "Música & Vídeo", "cor": "#FF0033", "url": "https://www.youtube.com/", "web": True, "essencial": True, "dominio": "youtube.com"},
    {"id": "ytmusic", "nome": "YouTube Music", "sigla": "YM", "cat": "Música & Vídeo", "cor": "#FF4E45", "url": "https://music.youtube.com/", "web": True, "dominio": "music.youtube.com"},
    {"id": "spotify", "nome": "Spotify", "sigla": "SP", "cat": "Música & Vídeo", "cor": "#1DB954", "url": "https://open.spotify.com/", "web": True, "essencial": True, "winget": ["Spotify.Spotify"], "flatpak": "com.spotify.Client", "brew": "spotify", "dominio": "spotify.com"},
    {"id": "deezer", "nome": "Deezer", "sigla": "DZ", "cat": "Música & Vídeo", "cor": "#A238FF", "url": "https://www.deezer.com/", "web": True, "dominio": "deezer.com"},
    {"id": "twitch", "nome": "Twitch", "sigla": "TW", "cat": "Música & Vídeo", "cor": "#9146FF", "url": "https://www.twitch.tv/", "web": True, "dominio": "twitch.tv"},
    {"id": "vlc", "nome": "VLC Player", "sigla": "VL", "cat": "Música & Vídeo", "cor": "#FF8800", "url": "https://www.videolan.org/vlc/", "web": False, "winget": ["VideoLAN.VLC"], "flatpak": "org.videolan.VLC", "brew": "vlc", "dominio": "videolan.org"},
    # Produtividade
    {"id": "canva", "nome": "Canva", "sigla": "CV", "cat": "Produtividade", "cor": "#00C4CC", "url": "https://www.canva.com/", "web": True, "dominio": "canva.com"},
    {"id": "figma", "nome": "Figma", "sigla": "FG", "cat": "Produtividade", "cor": "#F24E1E", "url": "https://www.figma.com/", "web": True, "winget": ["Figma.Figma"], "dominio": "figma.com"},
    {"id": "notion", "nome": "Notion", "sigla": "NT", "cat": "Produtividade", "cor": "#E2E8F0", "url": "https://www.notion.so/", "web": True, "winget": ["Notion.Notion"], "dominio": "notion.so"},
    {"id": "gdrive", "nome": "Google Drive", "sigla": "GD", "cat": "Produtividade", "cor": "#4285F4", "url": "https://drive.google.com/", "web": True, "dominio": "drive.google.com"},
    {"id": "vscode", "nome": "VS Code", "sigla": "VS", "cat": "Produtividade", "cor": "#007ACC", "url": "https://code.visualstudio.com/", "web": False, "winget": ["Microsoft.VisualStudioCode"], "flatpak": "com.visualstudio.code", "brew": "visual-studio-code", "dominio": "code.visualstudio.com"},
    # Utilidades
    {"id": "discord", "nome": "Discord", "sigla": "DC", "cat": "Utilidades", "cor": "#5865F2", "url": "https://discord.com/app", "web": True, "winget": ["Discord.Discord"], "flatpak": "com.discordapp.Discord", "brew": "discord", "dominio": "discord.com"},
    {"id": "telegram", "nome": "Telegram", "sigla": "TG", "cat": "Utilidades", "cor": "#2AABEE", "url": "https://web.telegram.org/", "web": True, "winget": ["Telegram.TelegramDesktop"], "flatpak": "org.telegram.desktop", "brew": "telegram", "dominio": "telegram.org"},
    {"id": "whatsapp", "nome": "WhatsApp Web", "sigla": "WA", "cat": "Utilidades", "cor": "#25D366", "url": "https://web.whatsapp.com/", "web": True, "dominio": "web.whatsapp.com"},
    {"id": "obs", "nome": "OBS Studio", "sigla": "OB", "cat": "Utilidades", "cor": "#CBD5E1", "url": "https://obsproject.com/", "web": False, "winget": ["OBSProject.OBSStudio"], "flatpak": "com.obsproject.Studio", "brew": "obs", "dominio": "obsproject.com"},
]


def _apps_abrir_url_oficial(url: str) -> None:
    import webbrowser as _wb

    alvo = (url or "").strip()
    if not alvo.startswith(("http://", "https://")):
        return
    fn_global = globals().get("_abrir_url_como_app")
    if callable(fn_global):
        fn_global(alvo)
        return
    candidatos = []
    if sys.platform == "win32":
        prog = os.environ.get("ProgramFiles", r"C:\Program Files")
        prog86 = os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")
        local = os.environ.get("LOCALAPPDATA", "")
        candidatos = [
            os.path.join(prog, r"Google\Chrome\Application\chrome.exe"),
            os.path.join(prog86, r"Google\Chrome\Application\chrome.exe"),
            os.path.join(local, r"Vivaldi\Application\vivaldi.exe"),
            os.path.join(prog86, r"Microsoft\Edge\Application\msedge.exe"),
            os.path.join(prog, r"Microsoft\Edge\Application\msedge.exe"),
        ]
    elif sys.platform == "darwin":
        candidatos = [
            "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
            "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
        ]
    else:
        for nm in ("vivaldi", "google-chrome", "brave-browser", "chromium", "microsoft-edge"):
            ach = shutil.which(nm)
            if ach:
                candidatos = [ach]
                break
    for nav in candidatos:
        if nav and os.path.isfile(nav):
            try:
                kw = {}
                if os.name == "nt":
                    kw["creationflags"] = (
                        getattr(subprocess, "DETACHED_PROCESS", 0x00000008)
                        | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0x00000200)
                    )
                else:
                    kw["start_new_session"] = True
                subprocess.Popen([nav, f"--app={alvo}"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **kw)
                return
            except Exception:
                pass
    _wb.open(alvo)


def _apps_abrir_site(url: str) -> None:
    import webbrowser as _wb

    if url:
        _wb.open(url)


def _apps_tem_gerenciador_nativo(app: dict) -> bool:
    if sys.platform == "win32":
        return bool(app.get("winget")) and bool(shutil.which("winget"))
    if sys.platform == "darwin":
        return bool(app.get("brew")) and bool(shutil.which("brew"))
    return bool(app.get("flatpak")) and bool(shutil.which("flatpak"))


def _apps_executar_instalador_oficial(app: dict) -> tuple[bool, str]:
    nome = str(app.get("nome", "App"))
    url = str(app.get("url", ""))
    if sys.platform == "win32" and app.get("winget") and shutil.which("winget"):
        ids_ps = ", ".join("'" + str(x).replace("'", "''") + "'" for x in app["winget"])
        nome_ps = nome.replace("'", "''")
        url_ps = url.replace("'", "''")
        ps = (
            f"$ErrorActionPreference = 'Continue'; "
            f"Write-Host '=== STARK // INSTALADOR OFICIAL ({nome_ps}) ===' -ForegroundColor Cyan; "
            f"$ids = @({ids_ps}); $achou = $false; "
            f"foreach ($id in $ids) {{ "
            f"  Write-Host \"Consultando repositorio oficial: $id ...\" -ForegroundColor Gray; "
            f"  winget show --id $id -e --accept-source-agreements *> $null; "
            f"  if ($LASTEXITCODE -eq 0) {{ "
            f"    $achou = $true; "
            f"    Write-Host \"Instalando / atualizando $id via winget...\" -ForegroundColor Cyan; "
            f"    winget install --id $id -e --accept-package-agreements --accept-source-agreements; "
            f"    if ($LASTEXITCODE -ne 0) {{ "
            f"      Write-Host \"Verificando atualizacao de $id...\" -ForegroundColor Yellow; "
            f"      winget upgrade --id $id -e --accept-package-agreements --accept-source-agreements; "
            f"    }} "
            f"    break; "
            f"  }} "
            f"}}; "
            f"if (-not $achou) {{ "
            f"  Write-Host 'Pacote nao encontrado no winget. Abrindo site oficial...' -ForegroundColor Yellow; "
            f"  Start-Process '{url_ps}'; "
            f"}}; "
            f"Write-Host ''; Read-Host 'Concluido. Pressione Enter para fechar'"
        )
        try:
            subprocess.Popen(
                ["powershell", "-NoExit", "-ExecutionPolicy", "Bypass", "-Command", ps],
                creationflags=getattr(subprocess, "CREATE_NEW_CONSOLE", 0x00000010),
            )
            return True, f"Instalando/atualizando {nome} pela fonte oficial (winget)..."
        except Exception as exc:
            _apps_abrir_site(url)
            return False, f"Falha ao abrir PowerShell ({exc}); abrindo site oficial."

    if sys.platform.startswith("linux") and app.get("flatpak") and shutil.which("flatpak"):
        fp = app["flatpak"]
        cmd = f"flatpak install -y flathub {fp} || flatpak update -y {fp}; read -p 'Pressione Enter para fechar...'"
        for term in (["x-terminal-emulator", "-e", "bash", "-c", cmd], ["gnome-terminal", "--", "bash", "-c", cmd]):
            if shutil.which(term[0]):
                subprocess.Popen(term, start_new_session=True)
                return True, f"Instalando/atualizando {nome} via Flathub..."
    if sys.platform == "darwin" and app.get("brew") and shutil.which("brew"):
        cask = app["brew"]
        script = f'tell application "Terminal" to do script "brew install --cask {cask} || brew upgrade --cask {cask}"'
        subprocess.Popen(["osascript", "-e", script])
        return True, f"Instalando/atualizando {nome} via Homebrew..."

    _apps_abrir_site(url)
    return True, f"Abrindo pagina oficial de {nome}."


def _apps_atualizar_pc() -> tuple[bool, str]:
    if sys.platform == "win32" and shutil.which("winget"):
        ps = (
            "Write-Host '=== STARK // ATUALIZACOES OFICIAIS (WINGET) ===' -ForegroundColor Cyan; "
            "winget upgrade --include-unknown --accept-source-agreements; "
            "Write-Host ''; "
            "$resp = Read-Host 'Deseja atualizar todos os apps listados agora? (S/N)'; "
            "if ($resp -match '^[sS]') { winget upgrade --all --accept-package-agreements --accept-source-agreements; }; "
            "Write-Host ''; Read-Host 'Concluido. Pressione Enter para fechar'"
        )
        subprocess.Popen(
            ["powershell", "-NoExit", "-ExecutionPolicy", "Bypass", "-Command", ps],
            creationflags=getattr(subprocess, "CREATE_NEW_CONSOLE", 0x00000010),
        )
        return True, "Abrindo verificação de atualizações oficiais (winget)..."
    if sys.platform.startswith("linux") and shutil.which("flatpak"):
        for term in (
            ["x-terminal-emulator", "-e", "bash", "-c", "flatpak update; read -p 'Enter...'"],
            ["gnome-terminal", "--", "bash", "-c", "flatpak update; read -p 'Enter...'"],
        ):
            if shutil.which(term[0]):
                subprocess.Popen(term, start_new_session=True)
                return True, "Abrindo atualização oficial (Flatpak)..."
    if sys.platform == "darwin" and shutil.which("brew"):
        subprocess.Popen(["osascript", "-e", 'tell application "Terminal" to do script "brew update && brew upgrade"'])
        return True, "Abrindo atualização oficial (Homebrew)..."
    return False, "Nenhum gerenciador de pacotes oficial encontrado neste sistema."


class _BadgeAppOficial(QWidget):
    """Icone oficial em cache local com fallback para emblema vetorial colorido."""

    def __init__(self, sigla: str, cor_hex: str, ativo: bool = False, icone_path: str = "", parent=None):
        super().__init__(parent)
        self._sigla = (sigla or "AP")[:2].upper()
        self._cor_hex = cor_hex or "#00E5FF"
        self._ativo = bool(ativo)
        self._pixmap = None
        self.setFixedSize(34, 34)
        if icone_path:
            self.definir_icone(icone_path)

    def definir_icone(self, caminho: str):
        from PyQt6.QtGui import QPixmap

        if caminho and os.path.isfile(caminho):
            pix = QPixmap(caminho)
            if not pix.isNull():
                self._pixmap = pix.scaled(
                    24,
                    24,
                    Qt.AspectRatioMode.KeepAspectRatio,
                    Qt.TransformationMode.SmoothTransformation,
                )
                self.update()

    def paintEvent(self, event):
        from PyQt6.QtCore import QRectF
        from PyQt6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen

        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)

        cor = QColor(self._cor_hex)
        if not cor.isValid():
            cor = QColor("#00E5FF")
        fundo = QColor(cor)
        fundo.setAlpha(48 if self._ativo else 24)
        borda = QColor(cor)
        borda.setAlpha(215 if self._ativo else 115)

        p.setBrush(fundo)
        p.setPen(QPen(borda, 1.4 if self._ativo else 1.0))
        p.drawRoundedRect(QRectF(1.0, 1.0, 32.0, 32.0), 9.0, 9.0)

        if self._pixmap is not None and not self._pixmap.isNull():
            clip = QPainterPath()
            clip.addRoundedRect(QRectF(4.0, 4.0, 26.0, 26.0), 6.0, 6.0)
            p.save()
            p.setClipPath(clip)
            pw, ph = self._pixmap.width(), self._pixmap.height()
            p.drawPixmap(int((34 - pw) / 2), int((34 - ph) / 2), self._pixmap)
            p.restore()
        else:
            p.setPen(QColor("#FFFFFF") if self._ativo else cor.lighter(130))
            p.setFont(QFont("Segoe UI", 9, QFont.Weight.Bold))
            p.drawText(QRectF(0.0, 0.0, 34.0, 34.0), Qt.AlignmentFlag.AlignCenter, self._sigla)
        p.end()



class CardApps(QWidget):
    """Gerenciador de apps: instalados + manuais + Catalogo Oficial sempre atualizado."""

    sinal_apps_prontos = pyqtSignal(list)
    sinal_icone_pronto = pyqtSignal(str, str)
    _CATS = ["Todos", "Streaming", "Lojas & Games", "Música & Vídeo", "Produtividade", "Utilidades"]

    def __init__(self):
        super().__init__()
        from PyQt6.QtWidgets import QListWidget, QScrollArea, QStackedWidget

        self._arq_manuais = Path(obter_pasta_dados()) / "apps_stark.json"
        self._apps_todos = []
        self._escaneando = False
        self._rescan_pendente = False
        self._aba_atual = 0
        self._cat_atual = "Todos"
        self._pasta_icones = Path(obter_pasta_dados()) / "icones_apps"
        self._badges_cat = {}
        self._cache_qicon = {}
        self._baixando_icones = set()
        self._fila_icones_lote = []
        self._token_icones = 0
        self._icon_provider = None
        self.sinal_icone_pronto.connect(self._ao_icone_pronto)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(8, 6, 8, 6)
        lay.setSpacing(6)

        # Barra superior: segmented tabs + busca unificada
        topo = QHBoxLayout()
        topo.setSpacing(6)

        self.btn_tab_meus = QPushButton("Meus Apps")
        self.btn_tab_meus.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_tab_meus.clicked.connect(lambda: self._trocar_aba(0))
        topo.addWidget(self.btn_tab_meus)

        self.btn_tab_cat = QPushButton("Catálogo Oficial")
        self.btn_tab_cat.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_tab_cat.clicked.connect(lambda: self._trocar_aba(1))
        topo.addWidget(self.btn_tab_cat)

        self.txt_busca = QLineEdit()
        self.txt_busca.setClearButtonEnabled(True)
        self.txt_busca.setPlaceholderText("Filtrar apps ou catálogo...")
        self.txt_busca.setStyleSheet(
            "QLineEdit { background: rgba(255,255,255,0.07); color: #E8FCFF; "
            "border: 1px solid rgba(0,229,255,0.28); border-radius: 8px; padding: 4px 10px; font-size: 11px; }"
            "QLineEdit:focus { border: 1px solid #00E5FF; }"
        )
        self.txt_busca.textChanged.connect(self._ao_buscar)
        topo.addWidget(self.txt_busca, 1)
        lay.addLayout(topo)

        self._btn_estilo = (
            "QPushButton { background: rgba(0,229,255,0.16); color: #E8FCFF; "
            "border: 1px solid rgba(0,229,255,0.35); border-radius: 8px; padding: 4px 9px; "
            "font-size: 10.5px; font-weight: 600; }"
            "QPushButton:hover { background: rgba(0,229,255,0.28); color: #FFFFFF; }"
        )

        self.stack_apps = QStackedWidget()
        self.stack_apps.setStyleSheet("QStackedWidget { background: transparent; border: none; }")

        # --- PAGINA 0: MEUS APPS ---
        pg_meus = QWidget()
        l_meus = QVBoxLayout(pg_meus)
        l_meus.setContentsMargins(0, 0, 0, 0)
        l_meus.setSpacing(6)

        self.lista = QListWidget()
        self.lista.setStyleSheet(
            "QListWidget { background: rgba(3, 12, 20, 175); color: #E4F8FF; "
            "border: 1px solid rgba(0,229,255,0.22); border-radius: 10px; font-size: 11.5px; padding: 4px; }"
            "QListWidget::item { padding: 5px 8px; border-radius: 6px; }"
            "QListWidget::item:selected { background: rgba(0,229,255,0.24); color: #FFFFFF; }"
            "QListWidget::item:hover { background: rgba(0,229,255,0.12); }"
        )
        from PyQt6.QtCore import QSize
        self.lista.setIconSize(QSize(22, 22))
        self.lista.itemDoubleClicked.connect(lambda _it: self._abrir_selecionado())
        l_meus.addWidget(self.lista, 1)

        rod_meus = QHBoxLayout()
        rod_meus.setSpacing(5)
        self.lbl_status = QLabel("Carregando aplicativos...")
        self.lbl_status.setStyleSheet("color: rgba(185,230,245,0.82); font-size: 10px;")
        rod_meus.addWidget(self.lbl_status, 1)

        btn_add = QPushButton("+ App")
        btn_add.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_add.setStyleSheet(self._btn_estilo)
        btn_add.clicked.connect(self._adicionar_manual)
        rod_meus.addWidget(btn_add)

        btn_scan = QPushButton("Reescanear")
        btn_scan.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_scan.setStyleSheet(self._btn_estilo)
        btn_scan.clicked.connect(self.reescanear)
        rod_meus.addWidget(btn_scan)

        btn_rem = QPushButton("Remover")
        btn_rem.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_rem.setStyleSheet(
            "QPushButton { background: rgba(255,92,119,0.16); color: #FFD0D8; "
            "border: 1px solid rgba(255,92,119,0.40); border-radius: 8px; padding: 4px 9px; font-size: 10.5px; }"
            "QPushButton:hover { background: rgba(255,92,119,0.32); }"
        )
        btn_rem.clicked.connect(self._remover_manual)
        rod_meus.addWidget(btn_rem)

        btn_abrir = QPushButton("Abrir")
        btn_abrir.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_abrir.setStyleSheet(self._btn_estilo)
        btn_abrir.clicked.connect(self._abrir_selecionado)
        rod_meus.addWidget(btn_abrir)
        l_meus.addLayout(rod_meus)
        self.stack_apps.addWidget(pg_meus)

        # --- PAGINA 1: CATALOGO OFICIAL ---
        pg_cat = QWidget()
        l_cat = QVBoxLayout(pg_cat)
        l_cat.setContentsMargins(0, 0, 0, 0)
        l_cat.setSpacing(5)

        linha_cats = QHBoxLayout()
        linha_cats.setSpacing(4)
        self._btns_cat = {}
        for cat in self._CATS:
            bc = QPushButton(cat)
            bc.setCursor(Qt.CursorShape.PointingHandCursor)
            bc.clicked.connect(lambda _c=False, c=cat: self._selecionar_categoria(c))
            linha_cats.addWidget(bc)
            self._btns_cat[cat] = bc
        linha_cats.addStretch(1)
        l_cat.addLayout(linha_cats)

        self.scroll_cat = QScrollArea()
        self.scroll_cat.setWidgetResizable(True)
        self.scroll_cat.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll_cat.setStyleSheet(
            "QScrollArea { background: rgba(3, 12, 20, 150); border: 1px solid rgba(0,229,255,0.20); border-radius: 10px; }"
            "QScrollBar:vertical { width: 6px; background: transparent; }"
            "QScrollBar::handle:vertical { background: rgba(0,229,255,0.34); border-radius: 3px; }"
        )
        self._cat_box = QWidget()
        self._cat_box.setStyleSheet("background: transparent;")
        self._cat_lay = QVBoxLayout(self._cat_box)
        self._cat_lay.setContentsMargins(6, 6, 6, 6)
        self._cat_lay.setSpacing(5)
        self.scroll_cat.setWidget(self._cat_box)
        l_cat.addWidget(self.scroll_cat, 1)

        rod_cat = QHBoxLayout()
        rod_cat.setSpacing(5)
        self.lbl_cat_status = QLabel("Apps Web puxam sempre a versão mais recente do site oficial.")
        self.lbl_cat_status.setStyleSheet("color: #7FA3B3; font-size: 9.5px;")
        rod_cat.addWidget(self.lbl_cat_status, 1)

        btn_essenciais = QPushButton("★ Instalar essenciais")
        btn_essenciais.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_essenciais.setStyleSheet(
            "QPushButton { background: rgba(0,229,255,0.22); color: #FFFFFF; "
            "border: 1px solid rgba(0,229,255,0.52); border-radius: 8px; padding: 4px 9px; "
            "font-size: 10px; font-weight: 700; }"
            "QPushButton:hover { background: rgba(0,229,255,0.38); }"
        )
        btn_essenciais.clicked.connect(self._instalar_essenciais)
        rod_cat.addWidget(btn_essenciais)

        btn_upd_pc = QPushButton("↻ Atualizar PC")
        btn_upd_pc.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_upd_pc.setStyleSheet(self._btn_estilo)
        btn_upd_pc.clicked.connect(self._atualizar_pc_oficial)
        rod_cat.addWidget(btn_upd_pc)
        l_cat.addLayout(rod_cat)
        self.stack_apps.addWidget(pg_cat)

        lay.addWidget(self.stack_apps, 1)

        self._estilizar_abas_internas()
        self._estilizar_cats()
        self._renderizar_catalogo()

        self.sinal_apps_prontos.connect(self._ao_carregar_apps)
        QTimer.singleShot(250, self.reescanear)

    def _estilizar_abas_internas(self):
        ativo_css = (
            "QPushButton { background: rgba(0,229,255,0.26); color: #FFFFFF; "
            "border: 1px solid #00E5FF; border-radius: 8px; padding: 4px 12px; font-size: 10.5px; font-weight: 700; }"
        )
        inativo_css = (
            "QPushButton { background: rgba(255,255,255,0.05); color: #9EC7DA; "
            "border: 1px solid rgba(0,229,255,0.18); border-radius: 8px; padding: 4px 12px; font-size: 10.5px; font-weight: 600; }"
            "QPushButton:hover { background: rgba(0,229,255,0.14); color: #FFFFFF; }"
        )
        self.btn_tab_meus.setStyleSheet(ativo_css if self._aba_atual == 0 else inativo_css)
        self.btn_tab_cat.setStyleSheet(ativo_css if self._aba_atual == 1 else inativo_css)

    def _trocar_aba(self, indice: int):
        self._aba_atual = int(indice)
        self.stack_apps.setCurrentIndex(self._aba_atual)
        self._estilizar_abas_internas()
        if self._aba_atual == 1:
            self._renderizar_catalogo()

    def _estilizar_cats(self):
        for cat, btn in self._btns_cat.items():
            if cat == self._cat_atual:
                btn.setStyleSheet(
                    "QPushButton { background: rgba(0,229,255,0.26); color: #FFFFFF; "
                    "border: 1px solid #00E5FF; border-radius: 7px; font-size: 9px; font-weight: 700; padding: 2px 7px; }"
                )
            else:
                btn.setStyleSheet(
                    "QPushButton { background: rgba(255,255,255,0.05); color: #9EC7DA; "
                    "border: 1px solid rgba(0,229,255,0.16); border-radius: 7px; font-size: 9px; font-weight: 600; padding: 2px 7px; }"
                    "QPushButton:hover { background: rgba(0,229,255,0.14); color: #FFFFFF; }"
                )

    def _selecionar_categoria(self, cat: str):
        self._cat_atual = cat
        self._estilizar_cats()
        self._renderizar_catalogo()

    def _ao_buscar(self, texto: str):
        if self._aba_atual == 0:
            self._filtrar_lista(texto)
        else:
            self._renderizar_catalogo()

    def _carregar_manuais(self) -> list[dict]:
        if not self._arq_manuais.exists():
            return []
        try:
            dados = json.loads(self._arq_manuais.read_text(encoding="utf-8-sig"))
            if isinstance(dados, list):
                return [x for x in dados if isinstance(x, dict) and x.get("nome") and x.get("caminho")]
        except Exception:
            pass
        return []

    def _salvar_manuais(self, itens: list[dict]):
        self._arq_manuais.parent.mkdir(parents=True, exist_ok=True)
        self._arq_manuais.write_text(json.dumps(itens, ensure_ascii=False, indent=2), encoding="utf-8")

    def _ids_catalogo_instalados(self) -> set[str]:
        instalados = set()
        for m in self._carregar_manuais():
            cid = str(m.get("id_catalogo") or "").strip().lower()
            if cid:
                instalados.add(cid)
            url_m = str(m.get("caminho") or "").strip().lower().rstrip("/")
            if url_m.startswith(("http://", "https://")):
                for app in CATALOGO_APPS_OFICIAIS:
                    if app["url"].strip().lower().rstrip("/") == url_m:
                        instalados.add(app["id"])
        return instalados

    def _instalar_webapp_stark(self, app: dict):
        manuais = self._carregar_manuais()
        cid = app["id"]
        ja = any(
            str(m.get("id_catalogo") or "").lower() == cid
            or str(m.get("caminho") or "").strip().lower().rstrip("/") == app["url"].strip().lower().rstrip("/")
            for m in manuais
        )
        if not ja:
            manuais.append({
                "nome": app["nome"],
                "caminho": app["url"],
                "tipo": "webapp",
                "id_catalogo": cid,
                "cat": app.get("cat", "Oficial"),
                "sigla": app.get("sigla", "AP"),
                "cor": app.get("cor", "#00E5FF"),
            })
            self._salvar_manuais(manuais)
        self.lbl_cat_status.setText(f"{app['nome']} instalado no Stark! Sempre atualizado via {app.get('dominio', 'site oficial')}.")
        self._renderizar_catalogo()
        self.reescanear()

    def _remover_webapp_stark(self, app: dict):
        cid = app["id"]
        url_alvo = app["url"].strip().lower().rstrip("/")
        manuais = [
            m for m in self._carregar_manuais()
            if not (
                str(m.get("id_catalogo") or "").lower() == cid
                or str(m.get("caminho") or "").strip().lower().rstrip("/") == url_alvo
            )
        ]
        self._salvar_manuais(manuais)
        self.lbl_cat_status.setText(f"{app['nome']} removido do Stark.")
        self._renderizar_catalogo()
        self.reescanear()

    def _instalar_essenciais(self):
        from PyQt6.QtWidgets import QMessageBox

        essenciais = [a for a in CATALOGO_APPS_OFICIAIS if a.get("essencial") and a.get("web")]
        nomes = ", ".join(a["nome"] for a in essenciais)
        msg = QMessageBox(None)
        msg.setWindowTitle("Instalar apps essenciais no Stark")
        msg.setWindowFlags(
            Qt.WindowType.Dialog
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.WindowCloseButtonHint
        )
        msg.setText(
            f"Adicionar os apps oficiais essenciais ao Stark?\n\n"
            f"{nomes}\n\n"
            "Eles abrem em janela própria e puxam sempre a versão mais recente diretamente dos sites oficiais."
        )
        msg.setStyleSheet(
            "QMessageBox { background-color: #0b1624; color: #eef8ff; }"
            "QLabel { color: #eef8ff; font-size: 11.5px; }"
            "QPushButton { background-color: #16293d; color: #eef8ff; border: 1px solid rgba(0,229,255,0.35); "
            "border-radius: 6px; padding: 6px 14px; font-size: 11px; font-weight: 600; }"
            "QPushButton:hover { background-color: #1f3c58; }"
        )
        btn_sim = msg.addButton("Sim, instalar", QMessageBox.ButtonRole.AcceptRole)
        msg.addButton("Cancelar", QMessageBox.ButtonRole.RejectRole)
        msg.setDefaultButton(btn_sim)
        msg.exec()
        if msg.clickedButton() != btn_sim:
            return

        manuais = self._carregar_manuais()
        adicionados = 0
        for app in essenciais:
            cid = app["id"]
            url_a = app["url"].strip().lower().rstrip("/")
            if not any(
                str(m.get("id_catalogo") or "").lower() == cid
                or str(m.get("caminho") or "").strip().lower().rstrip("/") == url_a
                for m in manuais
            ):
                manuais.append({
                    "nome": app["nome"],
                    "caminho": app["url"],
                    "tipo": "webapp",
                    "id_catalogo": cid,
                    "cat": app.get("cat", "Oficial"),
                    "sigla": app.get("sigla", "AP"),
                    "cor": app.get("cor", "#00E5FF"),
                })
                adicionados += 1
        self._salvar_manuais(manuais)
        self.lbl_cat_status.setText(
            f"{adicionados} novo(s) app(s) essencial(is) instalado(s) no Stark!"
            if adicionados
            else "Todos os apps essenciais já estavam instalados no Stark."
        )
        self._renderizar_catalogo()
        self.reescanear()

    def _instalar_pc_app(self, app: dict):
        _ok, msg = _apps_executar_instalador_oficial(app)
        self.lbl_cat_status.setText(msg)

    def _atualizar_pc_oficial(self):
        _ok, msg = _apps_atualizar_pc()
        self.lbl_cat_status.setText(msg)

    def _abrir_msstore(self, termo: str):
        import urllib.parse as _up

        try:
            uri = f"ms-windows-store://search/?query={_up.quote(termo)}"
            os.startfile(uri)
            self.lbl_cat_status.setText(f"Abrindo Microsoft Store para {termo}...")
        except Exception as exc:
            self.lbl_cat_status.setText(f"Não foi possível abrir a Microsoft Store: {exc}")

    def _renderizar_catalogo(self):
        self._badges_cat = {}
        while self._cat_lay.count():
            it = self._cat_lay.takeAt(0)
            w = it.widget()
            if w is not None:
                w.deleteLater()

        busca = (self.txt_busca.text() or "").strip().lower()
        instalados = self._ids_catalogo_instalados()
        filtrados = []
        for app in CATALOGO_APPS_OFICIAIS:
            if self._cat_atual != "Todos" and app.get("cat") != self._cat_atual:
                continue
            if busca and busca not in app["nome"].lower() and busca not in app.get("cat", "").lower():
                continue
            filtrados.append(app)

        if not filtrados:
            vazio = QLabel("Nenhum aplicativo oficial encontrado para esse filtro.")
            vazio.setAlignment(Qt.AlignmentFlag.AlignCenter)
            vazio.setStyleSheet("color: #8CAEC0; font-size: 11px; padding: 24px;")
            self._cat_lay.addWidget(vazio)
            self._cat_lay.addStretch(1)
            return

        for app in filtrados:
            no_stark = app["id"] in instalados
            box = QFrame()
            borda = "rgba(0,229,255,0.44)" if no_stark else "rgba(0,229,255,0.14)"
            fundo = "rgba(0,229,255,0.08)" if no_stark else "rgba(255,255,255,0.035)"
            box.setStyleSheet(f"QFrame {{ background: {fundo}; border: 1px solid {borda}; border-radius: 10px; }}")
            h = QHBoxLayout(box)
            h.setContentsMargins(8, 5, 8, 5)
            h.setSpacing(8)

            ic_path = self._caminho_icone_cache(app["id"])
            badge = _BadgeAppOficial(app.get("sigla", "AP"), app.get("cor", "#00E5FF"), ativo=no_stark, icone_path=ic_path)
            self._badges_cat[app["id"]] = badge
            if not ic_path:
                self._baixar_icone_async(app["id"], app.get("dominio", ""))
            h.addWidget(badge, 0, Qt.AlignmentFlag.AlignVCenter)

            col = QVBoxLayout()
            col.setContentsMargins(0, 0, 0, 0)
            col.setSpacing(1)
            lbl_n = QLabel(app["nome"])
            lbl_n.setStyleSheet("color: #F0FCFF; font-size: 11px; font-weight: 700; border: none; background: transparent;")
            dominio = app.get("dominio", "site oficial")
            if no_stark:
                sub_txt = f"● Instalado no Stark · atualizado via {dominio}"
                sub_cor = "#8CF5B6"
            elif app.get("web"):
                sub_txt = f"{app.get('cat')} · Sempre atualizado via {dominio}"
                sub_cor = "#8AAEC0"
            else:
                sub_txt = f"{app.get('cat')} · Instalador oficial ({dominio})"
                sub_cor = "#8AAEC0"
            lbl_s = QLabel(sub_txt)
            lbl_s.setStyleSheet(f"color: {sub_cor}; font-size: 9px; border: none; background: transparent;")
            col.addWidget(lbl_n)
            col.addWidget(lbl_s)
            h.addLayout(col, 1)

            if app.get("web"):
                if no_stark:
                    b_ab = QPushButton("Abrir")
                    b_ab.setCursor(Qt.CursorShape.PointingHandCursor)
                    b_ab.setStyleSheet(
                        "QPushButton { background: rgba(0,229,255,0.24); color: #FFFFFF; "
                        "border: 1px solid #00E5FF; border-radius: 7px; font-size: 9.5px; font-weight: 700; padding: 3px 9px; }"
                        "QPushButton:hover { background: rgba(0,229,255,0.40); }"
                    )
                    b_ab.clicked.connect(lambda _c=False, u=app["url"]: _apps_abrir_url_oficial(u))
                    h.addWidget(b_ab)

                    b_rm = QPushButton("×")
                    b_rm.setFixedSize(24, 22)
                    b_rm.setCursor(Qt.CursorShape.PointingHandCursor)
                    b_rm.setToolTip("Remover do Stark")
                    b_rm.setStyleSheet(
                        "QPushButton { background: rgba(255,92,119,0.14); color: #FFD0D8; "
                        "border: 1px solid rgba(255,92,119,0.38); border-radius: 7px; font-size: 11px; padding: 0; }"
                        "QPushButton:hover { background: rgba(255,92,119,0.32); color: #FFFFFF; }"
                    )
                    b_rm.clicked.connect(lambda _c=False, a=app: self._remover_webapp_stark(a))
                    h.addWidget(b_rm)
                else:
                    b_in = QPushButton("+ Instalar")
                    b_in.setCursor(Qt.CursorShape.PointingHandCursor)
                    b_in.setStyleSheet(
                        "QPushButton { background: rgba(255,255,255,0.07); color: #DDF6FF; "
                        "border: 1px solid rgba(0,229,255,0.30); border-radius: 7px; font-size: 9.5px; font-weight: 700; padding: 3px 9px; }"
                        "QPushButton:hover { background: rgba(0,229,255,0.22); color: #FFFFFF; }"
                    )
                    b_in.clicked.connect(lambda _c=False, a=app: self._instalar_webapp_stark(a))
                    h.addWidget(b_in)

            if _apps_tem_gerenciador_nativo(app):
                b_pc = QPushButton("↓ PC")
                b_pc.setCursor(Qt.CursorShape.PointingHandCursor)
                b_pc.setToolTip(f"Baixar / atualizar {app['nome']} pela fonte oficial")
                b_pc.setStyleSheet(
                    "QPushButton { background: rgba(46,213,115,0.14); color: #9CF5BE; "
                    "border: 1px solid rgba(46,213,115,0.38); border-radius: 7px; font-size: 9px; font-weight: 700; padding: 3px 8px; }"
                    "QPushButton:hover { background: rgba(46,213,115,0.30); color: #FFFFFF; }"
                )
                b_pc.clicked.connect(lambda _c=False, a=app: self._instalar_pc_app(a))
                h.addWidget(b_pc)
            elif sys.platform == "win32" and app.get("msstore"):
                b_st = QPushButton("Loja")
                b_st.setCursor(Qt.CursorShape.PointingHandCursor)
                b_st.setToolTip(f"Abrir {app['nome']} na Microsoft Store")
                b_st.setStyleSheet(
                    "QPushButton { background: rgba(255,255,255,0.06); color: #B8DFEE; "
                    "border: 1px solid rgba(0,229,255,0.22); border-radius: 7px; font-size: 9px; font-weight: 600; padding: 3px 8px; }"
                    "QPushButton:hover { background: rgba(0,229,255,0.20); color: #FFFFFF; }"
                )
                b_st.clicked.connect(lambda _c=False, q=app["msstore"]: self._abrir_msstore(q))
                h.addWidget(b_st)
            elif not app.get("web"):
                b_site = QPushButton("Site Oficial")
                b_site.setCursor(Qt.CursorShape.PointingHandCursor)
                b_site.setStyleSheet(
                    "QPushButton { background: rgba(255,255,255,0.06); color: #B8DFEE; "
                    "border: 1px solid rgba(0,229,255,0.22); border-radius: 7px; font-size: 9px; font-weight: 600; padding: 3px 8px; }"
                    "QPushButton:hover { background: rgba(0,229,255,0.20); color: #FFFFFF; }"
                )
                b_site.clicked.connect(lambda _c=False, u=app["url"]: _apps_abrir_site(u))
                h.addWidget(b_site)

            self._cat_lay.addWidget(box)

        self._cat_lay.addStretch(1)

    def reescanear(self):
        if self._escaneando:
            self._rescan_pendente = True
            return
        self._escaneando = True
        self.lbl_status.setText("Escaneando aplicativos...")

        def _worker():
            encontrados = []
            vistos = set()
            for m in self._carregar_manuais():
                chave = (m["nome"].strip().lower(), m["caminho"].strip().lower())
                if chave not in vistos:
                    vistos.add(chave)
                    tipo = "webapp" if (m.get("tipo") == "webapp" or str(m["caminho"]).startswith(("http://", "https://"))) else "manual"
                    encontrados.append({
                        "nome": m["nome"].strip(),
                        "caminho": m["caminho"].strip(),
                        "manual": True,
                        "tipo": tipo,
                        "id_catalogo": m.get("id_catalogo", ""),
                    })

            if sys.platform == "win32":
                pastas = [
                    Path(os.environ.get("ProgramData", r"C:\ProgramData")) / "Microsoft" / "Windows" / "Start Menu" / "Programs",
                    Path(os.environ.get("APPDATA", "")) / "Microsoft" / "Windows" / "Start Menu" / "Programs",
                ]
                ignorar = ("uninstall", "desinstalar", "readme", "leiame", "manual", "help", "ajuda")
                for pasta in pastas:
                    if not pasta.exists():
                        continue
                    try:
                        for lnk in pasta.rglob("*.lnk"):
                            nome = lnk.stem.strip()
                            baixo = nome.lower()
                            if not nome or any(t in baixo for t in ignorar):
                                continue
                            caminho = str(lnk)
                            chave = (baixo, caminho.lower())
                            if chave not in vistos:
                                vistos.add(chave)
                                encontrados.append({"nome": nome, "caminho": caminho, "manual": False, "tipo": "sistema"})
                    except Exception:
                        pass
            elif sys.platform == "darwin":
                for pasta in (Path("/Applications"), Path.home() / "Applications"):
                    if not pasta.exists():
                        continue
                    for app_p in pasta.glob("*.app"):
                        nome = app_p.stem.strip()
                        chave = (nome.lower(), str(app_p).lower())
                        if nome and chave not in vistos:
                            vistos.add(chave)
                            encontrados.append({"nome": nome, "caminho": str(app_p), "manual": False, "tipo": "sistema"})
            else:
                for pasta in (Path("/usr/share/applications"), Path.home() / ".local" / "share" / "applications"):
                    if not pasta.exists():
                        continue
                    for desk in pasta.glob("*.desktop"):
                        nome = desk.stem.strip()
                        chave = (nome.lower(), str(desk).lower())
                        if nome and chave not in vistos:
                            vistos.add(chave)
                            encontrados.append({"nome": nome, "caminho": str(desk), "manual": False, "tipo": "sistema"})

            ordem_tipo = {"webapp": 0, "manual": 1, "sistema": 2}
            encontrados.sort(key=lambda x: (ordem_tipo.get(x.get("tipo", "sistema"), 2), x["nome"].lower()))
            self._escaneando = False
            self.sinal_apps_prontos.emit(encontrados)

        threading.Thread(target=_worker, daemon=True, name="StarkScanApps").start()

    def _ao_carregar_apps(self, lista_apps: list):
        self._apps_todos = lista_apps
        self._filtrar_lista(self.txt_busca.text())
        if self._rescan_pendente:
            self._rescan_pendente = False
            QTimer.singleShot(60, self.reescanear)

    def _caminho_icone_cache(self, app_id: str) -> str:
        if not app_id:
            return ""
        p = self._pasta_icones / f"{app_id}.png"
        return str(p) if p.is_file() and p.stat().st_size > 100 else ""

    def _baixar_icone_async(self, app_id: str, dominio: str):
        if not app_id or not dominio or app_id in self._baixando_icones:
            return
        self._baixando_icones.add(app_id)

        def _worker():
            import urllib.request
            try:
                self._pasta_icones.mkdir(parents=True, exist_ok=True)
                dest = self._pasta_icones / f"{app_id}.png"
                url = f"https://www.google.com/s2/favicons?domain={dominio}&sz=64"
                req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
                with urllib.request.urlopen(req, timeout=5) as resp:
                    dados = resp.read()
                if dados and len(dados) > 100:
                    dest.write_bytes(dados)
                    self.sinal_icone_pronto.emit(app_id, str(dest))
            except Exception:
                pass
            finally:
                self._baixando_icones.discard(app_id)

        threading.Thread(target=_worker, daemon=True, name=f"StarkIcon-{app_id}").start()

    def _ao_icone_pronto(self, app_id: str, caminho: str):
        from PyQt6.QtGui import QIcon

        badge = self._badges_cat.get(app_id)
        if badge is not None:
            try:
                badge.definir_icone(caminho)
            except RuntimeError:
                pass
        if os.path.isfile(caminho):
            ico = QIcon(caminho)
            if not ico.isNull():
                self._cache_qicon[f"cat:{app_id}"] = ico
                for i in range(self.lista.count()):
                    wi = self.lista.item(i)
                    if wi is None:
                        continue
                    dados = wi.data(Qt.ItemDataRole.UserRole) or {}
                    if str(dados.get("id_catalogo") or "") == app_id:
                        wi.setIcon(ico)

    def _icone_sistema(self, caminho: str):
        from PyQt6.QtCore import QFileInfo
        from PyQt6.QtGui import QIcon
        from PyQt6.QtWidgets import QFileIconProvider

        if caminho in self._cache_qicon:
            return self._cache_qicon[caminho]
        if self._icon_provider is None:
            self._icon_provider = QFileIconProvider()
        try:
            ico = self._icon_provider.icon(QFileInfo(caminho))
        except Exception:
            ico = QIcon()
        self._cache_qicon[caminho] = ico
        return ico

    def _processar_lote_icones(self, token: int):
        if token != self._token_icones or not self._fila_icones_lote:
            return
        lote = self._fila_icones_lote[:12]
        self._fila_icones_lote = self._fila_icones_lote[12:]
        for row, caminho in lote:
            wi = self.lista.item(row)
            if wi is None:
                continue
            dados = wi.data(Qt.ItemDataRole.UserRole) or {}
            if dados.get("caminho") == caminho:
                ico = self._icone_sistema(caminho)
                if ico and not ico.isNull():
                    wi.setIcon(ico)
        if self._fila_icones_lote:
            QTimer.singleShot(15, lambda t=token: self._processar_lote_icones(t))

    def _filtrar_lista(self, filtro: str = ""):
        from PyQt6.QtGui import QColor, QIcon
        from PyQt6.QtWidgets import QListWidgetItem

        self._token_icones += 1
        token = self._token_icones
        self._fila_icones_lote = []

        termo = (filtro or "").strip().lower()
        self.lista.clear()
        qtd = 0
        for item in self._apps_todos:
            if termo and termo not in item["nome"].lower():
                continue
            tipo = item.get("tipo", "sistema")
            if tipo == "webapp":
                rotulo = f"{item['nome']}  · Oficial"
            elif item.get("manual"):
                rotulo = f"★ {item['nome']}"
            else:
                rotulo = item["nome"]
            wi = QListWidgetItem(rotulo)
            wi.setData(Qt.ItemDataRole.UserRole, item)
            wi.setToolTip(item["caminho"])

            cid = str(item.get("id_catalogo") or "")
            if tipo == "webapp" and cid:
                chave = f"cat:{cid}"
                if chave in self._cache_qicon:
                    wi.setIcon(self._cache_qicon[chave])
                else:
                    ic_p = self._caminho_icone_cache(cid)
                    if ic_p:
                        ico = QIcon(ic_p)
                        if not ico.isNull():
                            self._cache_qicon[chave] = ico
                            wi.setIcon(ico)
                    else:
                        dom = next((a.get("dominio", "") for a in CATALOGO_APPS_OFICIAIS if a["id"] == cid), "")
                        if dom:
                            self._baixar_icone_async(cid, dom)
                wi.setForeground(QColor("#8FEBFF"))
            else:
                cam = str(item.get("caminho") or "")
                if cam in self._cache_qicon:
                    wi.setIcon(self._cache_qicon[cam])
                elif cam:
                    self._fila_icones_lote.append((qtd, cam))

            self.lista.addItem(wi)
            qtd += 1

        self.lbl_status.setText(f"{qtd} app(s) exibido(s)")
        if self._fila_icones_lote:
            QTimer.singleShot(15, lambda t=token: self._processar_lote_icones(t))


    def _abrir_selecionado(self):
        wi = self.lista.currentItem()
        if wi is None:
            self.lbl_status.setText("Selecione um aplicativo na lista.")
            return
        dados = wi.data(Qt.ItemDataRole.UserRole) or {}
        caminho = str(dados.get("caminho", ""))
        nome = str(dados.get("nome", "App"))
        if not caminho:
            return
        if dados.get("tipo") == "webapp" or caminho.startswith(("http://", "https://")):
            _apps_abrir_url_oficial(caminho)
            self.lbl_status.setText(f"Abrindo app oficial: {nome}")
            return
        try:
            if sys.platform == "win32":
                os.startfile(caminho)
            elif sys.platform == "darwin":
                subprocess.Popen(["open", caminho])
            else:
                subprocess.Popen(["xdg-open", caminho])
            self.lbl_status.setText(f"Abrindo: {nome}")
        except Exception as exc:
            try:
                subprocess.Popen([caminho])
                self.lbl_status.setText(f"Abrindo: {nome}")
            except Exception:
                self.lbl_status.setText(f"Erro ao abrir {nome}: {exc}")

    def _adicionar_manual(self):
        from PyQt6.QtWidgets import QFileDialog

        arq, _ = QFileDialog.getOpenFileName(
            self,
            "Selecionar aplicativo ou atalho",
            str(Path.home()),
            "Executaveis e atalhos (*.exe *.lnk *.bat *.cmd *.url *.app *.desktop);;Todos (*.*)",
        )
        if not arq:
            return
        sugestao = Path(arq).stem
        nome, ok = QInputDialog.getText(self, "Nome do aplicativo", "Nome para exibir no Stark:", text=sugestao)
        if not ok or not nome.strip():
            return
        manuais = self._carregar_manuais()
        manuais.append({"nome": nome.strip(), "caminho": arq, "tipo": "manual"})
        self._salvar_manuais(manuais)
        self.reescanear()

    def _remover_manual(self):
        wi = self.lista.currentItem()
        if wi is None:
            return
        dados = wi.data(Qt.ItemDataRole.UserRole) or {}
        if not dados.get("manual"):
            self.lbl_status.setText("Apenas apps manuais (★) ou oficiais do Stark (◆) podem ser removidos.")
            return
        manuais = [
            m for m in self._carregar_manuais()
            if not (m["nome"] == dados.get("nome") and m["caminho"] == dados.get("caminho"))
        ]
        self._salvar_manuais(manuais)
        self.reescanear()
        self._renderizar_catalogo()



class CardCasa(QWidget):
    """Controlador de Casa / Hub: conexao configuravel e botoes de webhook/dispositivos."""

    sinal_status = pyqtSignal(bool, str)

    def __init__(self):
        super().__init__()
        self._arq = Path(obter_pasta_dados()) / "casa_stark.json"
        self._cfg = self._carregar()

        lay = QVBoxLayout(self)
        lay.setContentsMargins(10, 6, 10, 6)
        lay.setSpacing(6)

        linha_hub = QHBoxLayout()
        linha_hub.setSpacing(6)
        estilo_in = (
            "QLineEdit { background: rgba(255,255,255,0.07); color: #E8FCFF; "
            "border: 1px solid rgba(0,229,255,0.28); border-radius: 8px; padding: 4px 8px; font-size: 11px; }"
        )
        self.txt_url = QLineEdit(self._cfg.get("hub_url", ""))
        self.txt_url.setPlaceholderText("URL do Hub Casa / TV Box (ex.: http://192.168.1.100:8080)")
        self.txt_url.setStyleSheet(estilo_in)
        linha_hub.addWidget(self.txt_url, 2)

        self.txt_token = QLineEdit(self._cfg.get("hub_token", ""))
        self.txt_token.setEchoMode(QLineEdit.EchoMode.Password)
        self.txt_token.setPlaceholderText("Token (opcional)")
        self.txt_token.setStyleSheet(estilo_in)
        linha_hub.addWidget(self.txt_token, 1)

        btn_estilo = (
            "QPushButton { background: rgba(0,229,255,0.16); color: #E8FCFF; "
            "border: 1px solid rgba(0,229,255,0.35); border-radius: 8px; padding: 4px 9px; "
            "font-size: 11px; font-weight: 600; }"
            "QPushButton:hover { background: rgba(0,229,255,0.28); }"
        )
        btn_salvar = QPushButton("Salvar")
        btn_salvar.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_salvar.setStyleSheet(btn_estilo)
        btn_salvar.clicked.connect(self._salvar_hub)
        linha_hub.addWidget(btn_salvar)

        btn_testar = QPushButton("Testar")
        btn_testar.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_testar.setStyleSheet(btn_estilo)
        btn_testar.clicked.connect(self._testar_hub)
        linha_hub.addWidget(btn_testar)
        lay.addLayout(linha_hub)

        area = QScrollArea()
        area.setWidgetResizable(True)
        area.setStyleSheet(
            "QScrollArea { background: rgba(3,12,20,155); border: 1px solid rgba(0,229,255,0.20); border-radius: 10px; }"
            "QWidget { background: transparent; }"
        )
        self.wrap = QWidget()
        self.grid = QGridLayout(self.wrap)
        self.grid.setContentsMargins(8, 8, 8, 8)
        self.grid.setSpacing(6)
        area.setWidget(self.wrap)
        lay.addWidget(area, 1)

        rodape = QHBoxLayout()
        self.lbl_status = QLabel("Configure seu Hub ou adicione dispositivos/webhooks (Home Assistant, Voice Monkey, etc.).")
        self.lbl_status.setStyleSheet("color: rgba(185,230,245,0.85); font-size: 11px;")
        rodape.addWidget(self.lbl_status, 1)

        btn_add = QPushButton("+ Dispositivo")
        btn_add.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_add.setStyleSheet(btn_estilo)
        btn_add.clicked.connect(self._adicionar_rotina)
        rodape.addWidget(btn_add)
        lay.addLayout(rodape)

        self.sinal_status.connect(self._ao_status)
        self._renderizar_rotinas()

    def _carregar(self) -> dict:
        if self._arq.exists():
            try:
                d = json.loads(self._arq.read_text(encoding="utf-8"))
                if isinstance(d, dict):
                    d.setdefault("hub_url", "")
                    d.setdefault("hub_token", "")
                    d.setdefault("rotinas", [])
                    return d
            except Exception:
                pass
        return {"hub_url": "", "hub_token": "", "rotinas": []}

    def _salvar_arquivo(self):
        self._arq.parent.mkdir(parents=True, exist_ok=True)
        self._arq.write_text(json.dumps(self._cfg, ensure_ascii=False, indent=2), encoding="utf-8")

    def _salvar_hub(self):
        self._cfg["hub_url"] = self.txt_url.text().strip()
        self._cfg["hub_token"] = self.txt_token.text().strip()
        self._salvar_arquivo()
        self.lbl_status.setText("Configuracao do Hub salva em %APPDATA%\\Stark\\casa_stark.json.")

    def _ao_status(self, ok: bool, msg: str):
        cor = "#67F7B5" if ok else "#FF8FA3"
        self.lbl_status.setStyleSheet(f"color: {cor}; font-size: 11px; font-weight: 600;")
        self.lbl_status.setText(msg)

    def _headers_hub(self) -> dict:
        tok = self._cfg.get("hub_token", "").strip()
        return {"Authorization": f"Bearer {tok}"} if tok else {}

    def _testar_hub(self):
        self._salvar_hub()
        url = self._cfg["hub_url"]
        if not url.startswith(("http://", "https://")):
            self._ao_status(False, "Informe uma URL valida com http:// ou https://")
            return
        self.lbl_status.setStyleSheet("color: #8FEBFF; font-size: 11px;")
        self.lbl_status.setText("Testando conexao com o Hub...")

        def _worker():
            try:
                r = requests.get(url, headers=self._headers_hub(), timeout=4)
                ok = r.status_code < 500
                self.sinal_status.emit(ok, f"Hub respondeu HTTP {r.status_code}." if ok else f"Hub retornou erro HTTP {r.status_code}.")
            except Exception as exc:
                self.sinal_status.emit(False, f"Sem resposta do Hub: {exc}")

        threading.Thread(target=_worker, daemon=True, name="StarkTestHub").start()

    def _renderizar_rotinas(self):
        while self.grid.count():
            it = self.grid.takeAt(0)
            w = it.widget()
            if w is not None:
                w.deleteLater()

        rotinas = self._cfg.get("rotinas", [])
        if not rotinas:
            vazio = QLabel("Nenhum dispositivo adicionado ainda.\nClique em '+ Dispositivo' para criar atalhos de luzes, TV, Alexa/Voice Monkey ou Home Assistant.")
            vazio.setWordWrap(True)
            vazio.setAlignment(Qt.AlignmentFlag.AlignCenter)
            vazio.setStyleSheet("color: rgba(185,230,245,0.68); font-size: 11px; padding: 14px;")
            self.grid.addWidget(vazio, 0, 0, 1, 2)
            return

        for idx, r in enumerate(rotinas):
            cel = QWidget()
            cl = QHBoxLayout(cel)
            cl.setContentsMargins(0, 0, 0, 0)
            cl.setSpacing(3)

            btn = QPushButton(f"⌂  {r.get('nome', 'Dispositivo')}")
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setStyleSheet(
                "QPushButton { background: rgba(0,229,255,0.14); color: #EAFBFF; "
                "border: 1px solid rgba(0,229,255,0.34); border-radius: 9px; padding: 8px 10px; "
                "font-size: 12px; font-weight: 600; text-align: left; }"
                "QPushButton:hover { background: rgba(0,229,255,0.28); }"
            )
            btn.clicked.connect(lambda _c=False, item=r: self._disparar_rotina(item))
            cl.addWidget(btn, 1)

            bx = QPushButton("×")
            bx.setFixedSize(22, 32)
            bx.setCursor(Qt.CursorShape.PointingHandCursor)
            bx.setStyleSheet(
                "QPushButton { background: rgba(255,92,119,0.12); color: #FFB3C0; border: 1px solid rgba(255,92,119,0.28); border-radius: 8px; }"
                "QPushButton:hover { background: rgba(255,92,119,0.32); color: #FFFFFF; }"
            )
            bx.clicked.connect(lambda _c=False, i=idx: self._remover_rotina(i))
            cl.addWidget(bx)

            self.grid.addWidget(cel, idx // 2, idx % 2)

    def _adicionar_rotina(self):
        nome, ok = QInputDialog.getText(self, "Novo Dispositivo / Rotina", "Nome do botao (ex.: Luz da Sala):")
        if not ok or not nome.strip():
            return
        url, ok = QInputDialog.getText(self, "Endpoint / Webhook", "URL completa (http:// ou https://):")
        if not ok or not url.strip().startswith(("http://", "https://")):
            self._ao_status(False, "URL invalida (precisa comecar com http:// ou https://).")
            return
        metodo, ok = QInputDialog.getItem(self, "Metodo HTTP", "Escolha o metodo:", ["GET", "POST"], 0, False)
        if not ok:
            return
        body = ""
        if metodo == "POST":
            body, _ = QInputDialog.getText(self, "Corpo JSON (opcional)", "JSON para enviar (deixe vazio se nao precisar):")
        self._cfg.setdefault("rotinas", []).append(
            {"nome": nome.strip(), "url": url.strip(), "metodo": metodo, "body": (body or "").strip()}
        )
        self._salvar_arquivo()
        self._renderizar_rotinas()
        self._ao_status(True, f"Dispositivo '{nome.strip()}' adicionado.")

    def _remover_rotina(self, idx: int):
        rotinas = self._cfg.get("rotinas", [])
        if 0 <= idx < len(rotinas):
            rotinas.pop(idx)
            self._salvar_arquivo()
            self._renderizar_rotinas()

    def _disparar_rotina(self, item: dict):
        url = str(item.get("url", "")).strip()
        metodo = str(item.get("metodo", "GET")).upper()
        nome = str(item.get("nome", "Dispositivo"))
        body = str(item.get("body", "")).strip()
        if not url.startswith(("http://", "https://")):
            self._ao_status(False, f"URL invalida para '{nome}'.")
            return
        self.lbl_status.setStyleSheet("color: #8FEBFF; font-size: 11px;")
        self.lbl_status.setText(f"Acionando '{nome}'...")

        def _worker():
            try:
                hdrs = self._headers_hub()
                if metodo == "POST":
                    payload = json.loads(body) if body else None
                    r = requests.post(url, json=payload, headers=hdrs, timeout=5)
                else:
                    r = requests.get(url, headers=hdrs, timeout=5)
                ok = 200 <= r.status_code < 400
                self.sinal_status.emit(ok, f"'{nome}' executado (HTTP {r.status_code})." if ok else f"'{nome}' retornou HTTP {r.status_code}.")
            except Exception as exc:
                self.sinal_status.emit(False, f"Erro em '{nome}': {exc}")

        threading.Thread(target=_worker, daemon=True, name="StarkCasaCmd").start()


_MAPA_TILE_CACHE: dict = {}
_MAPA_CACHE_LOCK = threading.Lock()


def _obter_localizacao_sistema():
    """Tenta localizacao nativa do SO (Windows, Linux ou macOS).

    Retorna (lat, lon, precisao_m, origem, nota_aviso).
    """
    # --- WINDOWS ---
    if sys.platform == "win32":
        nota_win = "Localização do Windows desativada ou indisponível."
        try:
            import asyncio as _asyncio
            from winsdk.windows.devices.geolocation import Geolocator, GeolocationAccessStatus

            async def _ler_win():
                status = await Geolocator.request_access_async()
                if status != GeolocationAccessStatus.ALLOWED:
                    return None
                loc = Geolocator()
                loc.desired_accuracy_in_meters = 25
                pos = await _asyncio.wait_for(loc.get_geoposition_async(), timeout=6.0)
                c = pos.coordinate
                return (
                    float(c.point.position.latitude),
                    float(c.point.position.longitude),
                    float(c.accuracy) if c.accuracy is not None else None,
                )

            res = _asyncio.run(_ler_win())
            if res:
                return res[0], res[1], res[2], "Sistema (Windows)", ""
            nota_win = "Localização do Windows desativada — usando IP."
        except Exception:
            # Fallback nativo sem dependencias via GeoCoordinateWatcher (.NET Framework)
            try:
                ps_cmd = (
                    "Add-Type -AssemblyName System.Device; "
                    "$w = New-Object System.Device.Location.GeoCoordinateWatcher('High'); "
                    "$w.Start(); "
                    "for ($i=0; $i -lt 35; $i++) { "
                    "  if ($w.Status -eq 'Ready' -or $w.Permission -eq 'Denied') { break }; "
                    "  Start-Sleep -Milliseconds 150 "
                    "}; "
                    "if ($w.Permission -eq 'Denied') { Write-Output 'DENIED' } "
                    "elseif ($w.Status -eq 'Ready' -and -not $w.Position.Location.IsUnknown) { "
                    "  $c = $w.Position.Location; "
                    "  Write-Output ($c.Latitude.ToString([cultureinfo]::InvariantCulture) + ',' + "
                    "                $c.Longitude.ToString([cultureinfo]::InvariantCulture) + ',' + "
                    "                $c.HorizontalAccuracy.ToString([cultureinfo]::InvariantCulture)) "
                    "} else { Write-Output 'UNAVAILABLE' }; "
                    "$w.Stop()"
                )
                proc = subprocess.run(
                    ["powershell", "-NoProfile", "-Command", ps_cmd],
                    capture_output=True,
                    text=True,
                    timeout=8,
                    creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
                )
                saida = (proc.stdout or "").strip()
                if saida == "DENIED":
                    nota_win = "Localização do Windows desativada — usando IP."
                elif "," in saida:
                    partes = saida.splitlines()[-1].split(",")
                    if len(partes) >= 2:
                        lat = float(partes[0])
                        lon = float(partes[1])
                        prec = float(partes[2]) if len(partes) >= 3 else None
                        return lat, lon, prec, "Sistema (Windows)", ""
            except Exception:
                pass
        return None, None, None, "", nota_win

    # --- macOS ---
    if sys.platform == "darwin":
        nota_mac = "Ative Serviços de Localização no macOS para GPS exato."
        for cli in ("CoreLocationCLI", "whereami"):
            exe = shutil.which(cli)
            if not exe:
                continue
            try:
                args = [exe, "-once"] if cli == "CoreLocationCLI" else [exe]
                proc = subprocess.run(args, capture_output=True, text=True, timeout=7)
                saida = proc.stdout or ""
                m_lat = re.search(r"Latitude:\s*([+-]?\d+(?:\.\d+)?)", saida, re.I)
                m_lon = re.search(r"Longitude:\s*([+-]?\d+(?:\.\d+)?)", saida, re.I)
                m_acc = re.search(r"Accuracy:\s*([+-]?\d+(?:\.\d+)?)", saida, re.I)
                if m_lat and m_lon:
                    return (
                        float(m_lat.group(1)),
                        float(m_lon.group(1)),
                        float(m_acc.group(1)) if m_acc else None,
                        "Sistema (macOS)",
                        "",
                    )
                nums = re.findall(r"[+-]?\d+\.\d+", saida)
                if len(nums) >= 2:
                    return float(nums[0]), float(nums[1]), None, "Sistema (macOS)", ""
            except Exception:
                pass
        try:
            from CoreLocation import CLLocationManager  # type: ignore
            if CLLocationManager.locationServicesEnabled():
                mgr = CLLocationManager.alloc().init()
                mgr.startUpdatingLocation()
                loc = None
                for _ in range(12):
                    loc = mgr.location()
                    if loc is not None:
                        break
                    time.sleep(0.25)
                mgr.stopUpdatingLocation()
                if loc is not None:
                    coord = loc.coordinate()
                    prec = float(loc.horizontalAccuracy())
                    return (
                        float(coord.latitude),
                        float(coord.longitude),
                        prec if prec >= 0 else None,
                        "Sistema (macOS)",
                        "",
                    )
        except Exception:
            pass
        return None, None, None, "", nota_mac

    # --- LINUX ---
    nota_lin = "Instale/ative GeoClue2 para GPS exato no Linux — usando IP."
    for cand in (
        shutil.which("where-am-i"),
        "/usr/libexec/geoclue-2.0/demos/where-am-i",
        "/usr/lib/geoclue-2.0/demos/where-am-i",
    ):
        if not cand or not os.path.exists(cand):
            continue
        try:
            proc = subprocess.run([cand, "-t", "5"], capture_output=True, text=True, timeout=7)
            saida = proc.stdout or ""
            m_lat = re.search(r"Latitude:\s*([+-]?\d+(?:\.\d+)?)", saida, re.I)
            m_lon = re.search(r"Longitude:\s*([+-]?\d+(?:\.\d+)?)", saida, re.I)
            m_acc = re.search(r"Accuracy:\s*([+-]?\d+(?:\.\d+)?)", saida, re.I)
            if m_lat and m_lon:
                return (
                    float(m_lat.group(1)),
                    float(m_lon.group(1)),
                    float(m_acc.group(1)) if m_acc else None,
                    "Sistema (Linux)",
                    "",
                )
        except Exception:
            pass
    return None, None, None, "", nota_lin


def _reverso_geocoding(lat: float, lon: float) -> str:
    try:
        r = requests.get(
            f"https://nominatim.openstreetmap.org/reverse?format=jsonv2&lat={lat:.6f}&lon={lon:.6f}&accept-language=pt-BR",
            headers={"User-Agent": "StarkDesktopAssistant/2.0 (+https://github.com/isaqueleonez/assistente-stark)"},
            timeout=6,
        )
        if r.status_code == 200:
            d = r.json()
            addr = d.get("address") or {}
            rua = addr.get("road") or addr.get("pedestrian") or ""
            num = addr.get("house_number") or ""
            bairro = addr.get("suburb") or addr.get("neighbourhood") or addr.get("quarter") or ""
            cidade = addr.get("city") or addr.get("town") or addr.get("municipality") or addr.get("village") or ""
            estado = addr.get("state") or ""
            l1 = ", ".join(p for p in (f"{rua} {num}".strip(), bairro) if p)
            l2 = ", ".join(p for p in (cidade, estado) if p)
            texto = "\n".join(p for p in (l1, l2) if p)
            if texto:
                return texto
            disp = str(d.get("display_name", "")).strip()
            if disp:
                return disp[:120]
    except Exception:
        pass
    return ""


def _baixar_tile_mapa(zoom: int, tx: int, ty: int, provedor: str = "osm") -> bytes:
    chave = ("osm", zoom, tx, ty)
    with _MAPA_CACHE_LOCK:
        hit = _MAPA_TILE_CACHE.get(chave)
        if hit is not None:
            return hit

    url = f"https://tile.openstreetmap.org/{zoom}/{tx}/{ty}.png"
    r = requests.get(
        url,
        headers={"User-Agent": "StarkDesktopAssistant/2.0 (+https://github.com/isaqueleonez/assistente-stark)"},
        timeout=7,
    )
    ct = (r.headers.get("Content-Type") or "").lower()
    if r.status_code == 200 and ct.startswith("image/") and len(r.content) > 100:
        data = r.content
        with _MAPA_CACHE_LOCK:
            if len(_MAPA_TILE_CACHE) >= 80:
                _MAPA_TILE_CACHE.pop(next(iter(_MAPA_TILE_CACHE)))
            _MAPA_TILE_CACHE[chave] = data
        return data
    raise RuntimeError(f"tile OSM HTTP {r.status_code}")


def _montar_imagem_mapa(lat: float, lon: float, zoom: int, largura: int, altura: int) -> bytes:
    import io as _io
    from PIL import Image, ImageOps

    zoom = max(3, min(18, int(zoom)))
    w = max(240, min(900, int(largura)))
    h = max(160, min(500, int(altura)))

    n = 2 ** zoom
    lat_c = max(-85.0511, min(85.0511, float(lat)))
    lat_rad = math.radians(lat_c)
    xtile_f = (float(lon) + 180.0) / 360.0 * n
    ytile_f = (1.0 - math.log(math.tan(lat_rad) + 1.0 / math.cos(lat_rad)) / math.pi) / 2.0 * n

    cx_px = xtile_f * 256.0
    cy_px = ytile_f * 256.0
    left = int(round(cx_px - w / 2.0))
    top = int(round(cy_px - h / 2.0))

    tx_min = math.floor(left / 256.0)
    tx_max = math.floor((left + w - 1) / 256.0)
    ty_min = math.floor(top / 256.0)
    ty_max = math.floor((top + h - 1) / 256.0)

    canvas = Image.new("RGB", (w, h), (4, 15, 26))
    tint = Image.new("RGB", (256, 256), (4, 20, 34))
    tiles_ok = 0

    for tx in range(tx_min, tx_max + 1):
        for ty in range(ty_min, ty_max + 1):
            if ty < 0 or ty >= n:
                continue
            tx_wrap = tx % n
            try:
                raw_tile = _baixar_tile_mapa(zoom, tx_wrap, ty)
                im = Image.open(_io.BytesIO(raw_tile)).convert("RGB")
                # Tema escuro estilo Stark sem depender de API key
                inv = ImageOps.invert(im)
                hsv = inv.convert("HSV")
                ch_h, ch_s, ch_v = hsv.split()
                ch_h = ch_h.point(lambda x: (x + 128) % 256)
                ch_s = ch_s.point(lambda x: int(x * 0.72))
                ch_v = ch_v.point(lambda x: int(x * 0.88))
                escuro = Image.merge("HSV", (ch_h, ch_s, ch_v)).convert("RGB")
                escuro = Image.blend(escuro, tint, 0.22)
                canvas.paste(escuro, (tx * 256 - left, ty * 256 - top))
                tiles_ok += 1
            except Exception:
                continue

    if tiles_ok == 0:
        raise RuntimeError("Não foi possível baixar os blocos do mapa OpenStreetMap.")

    buf = _io.BytesIO()
    canvas.save(buf, format="PNG")
    return buf.getvalue()


class MapaLocalizacaoWidget(QWidget):
    """Canvas que renderiza o mapa recortado com pino ciano Stark central."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._pixmap = None
        self._mensagem = "Aguardando localização..."
        self._precisao_lbl = ""
        self.setMinimumSize(280, 175)

    def definir_mapa(self, pixmap, precisao_lbl: str = ""):
        self._pixmap = pixmap
        self._precisao_lbl = precisao_lbl
        self._mensagem = ""
        self.update()

    def definir_status(self, mensagem: str):
        self._mensagem = mensagem
        self.update()

    def paintEvent(self, event):
        from PyQt6.QtCore import QPointF, QRectF, Qt
        from PyQt6.QtGui import QBrush, QColor, QFont, QPainter, QPainterPath, QPen, QRadialGradient

        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w = float(self.width())
        h = float(self.height())

        clip = QPainterPath()
        clip.addRoundedRect(QRectF(0, 0, w, h), 12.0, 12.0)
        p.setClipPath(clip)
        p.fillRect(self.rect(), QColor(4, 15, 26))

        if self._pixmap is not None and not self._pixmap.isNull():
            dx = (w - self._pixmap.width()) / 2.0
            dy = (h - self._pixmap.height()) / 2.0
            p.drawPixmap(int(round(dx)), int(round(dy)), self._pixmap)

            # Pino/radar central exato
            cx, cy = w / 2.0, h / 2.0
            halo = QRadialGradient(cx, cy, 30.0)
            halo.setColorAt(0.0, QColor(0, 229, 255, 110))
            halo.setColorAt(1.0, QColor(0, 229, 255, 0))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QBrush(halo))
            p.drawEllipse(QPointF(cx, cy), 30.0, 30.0)

            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(QColor(0, 229, 255, 170), 1.4))
            p.drawEllipse(QPointF(cx, cy), 14.0, 14.0)

            p.setBrush(QColor("#00E5FF"))
            p.setPen(QPen(QColor("#FFFFFF"), 1.8))
            p.drawEllipse(QPointF(cx, cy), 5.0, 5.0)

            # Mira discreta
            p.setPen(QPen(QColor(0, 229, 255, 130), 1.0))
            p.drawLine(QPointF(cx - 22, cy), QPointF(cx - 10, cy))
            p.drawLine(QPointF(cx + 10, cy), QPointF(cx + 22, cy))
            p.drawLine(QPointF(cx, cy - 22), QPointF(cx, cy - 10))
            p.drawLine(QPointF(cx, cy + 10), QPointF(cx, cy + 22))

            # Atribuicao obrigatoria OSM/CARTO
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(2, 10, 18, 175))
            p.drawRoundedRect(QRectF(w - 118, h - 18, 112, 14), 4.0, 4.0)
            p.setPen(QColor(190, 232, 245, 210))
            p.setFont(QFont("Segoe UI", 7))
            p.drawText(QRectF(w - 118, h - 18, 112, 14), Qt.AlignmentFlag.AlignCenter, "© OpenStreetMap")
        else:
            # Grade futurista de placeholder
            p.setPen(QPen(QColor(0, 229, 255, 20), 1.0))
            for gx in range(0, int(w), 28):
                p.drawLine(gx, 0, gx, int(h))
            for gy in range(0, int(h), 28):
                p.drawLine(0, gy, int(w), gy)

        if self._mensagem:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(2, 12, 22, 180))
            p.drawRoundedRect(QRectF(w * 0.14, h * 0.40, w * 0.72, 34), 8.0, 8.0)
            p.setPen(QColor("#C8F2FF"))
            p.setFont(QFont("Segoe UI", 9, QFont.Weight.DemiBold))
            p.drawText(QRectF(w * 0.14, h * 0.40, w * 0.72, 34), Qt.AlignmentFlag.AlignCenter, self._mensagem)

        p.setClipping(False)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(QColor(0, 229, 255, 70), 1.2))
        p.drawRoundedRect(QRectF(0.6, 0.6, w - 1.2, h - 1.2), 12.0, 12.0)
        p.end()


class CardLocalizacaoExata(QWidget):
    """Card de localizacao exata (Windows/Linux/macOS + fallback IP) com mapa ao vivo."""

    _mapa_pronto = pyqtSignal(bytes, int, int, float, float, int, int, str)

    def __init__(self, pedir_loc_fn):
        super().__init__()
        self._pedir_loc_fn = pedir_loc_fn
        self._coords = None
        self._zoom = 12
        self._zoom_manual = False
        self._mapa_seq = 0
        self._carregou_uma_vez = False
        self._precisao_lbl = ""
        self._mapa_pronto.connect(self._ao_mapa_pronto)

        lay = QHBoxLayout(self)
        lay.setContentsMargins(8, 6, 8, 6)
        lay.setSpacing(10)

        # Painel esquerdo: detalhes + controles
        col_esq = QVBoxLayout()
        col_esq.setContentsMargins(2, 2, 0, 2)
        col_esq.setSpacing(5)

        lbl_tit = QLabel("LOCALIZAÇÃO EXATA")
        lbl_tit.setStyleSheet("color: #00E5FF; font-size: 11px; font-weight: 700; letter-spacing: 1px;")
        col_esq.addWidget(lbl_tit)

        self.lbl_origem = QLabel("Aguardando consulta")
        self.lbl_origem.setStyleSheet(
            "color: #8FEBFF; font-size: 9px; font-weight: 700; "
            "background: rgba(0,229,255,0.12); border: 1px solid rgba(0,229,255,0.28); "
            "border-radius: 6px; padding: 2px 7px;"
        )
        col_esq.addWidget(self.lbl_origem, 0, Qt.AlignmentFlag.AlignLeft)

        self.lbl_loc = QLabel("Clique em 'Atualizar' para exibir sua localização e o mapa.")
        self.lbl_loc.setWordWrap(True)
        self.lbl_loc.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.lbl_loc.setStyleSheet("color: #E8FCFF; font-size: 11px; font-weight: 600;")
        col_esq.addWidget(self.lbl_loc)

        self.lbl_coords = QLabel("")
        self.lbl_coords.setWordWrap(True)
        self.lbl_coords.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.lbl_coords.setStyleSheet("color: #8CAEC0; font-size: 9px;")
        col_esq.addWidget(self.lbl_coords)

        self.lbl_nota = QLabel("")
        self.lbl_nota.setWordWrap(True)
        self.lbl_nota.setStyleSheet("color: #FCD34D; font-size: 9px;")
        self.lbl_nota.hide()
        col_esq.addWidget(self.lbl_nota)

        col_esq.addStretch(1)

        estilo_pri = (
            "QPushButton { background: rgba(0,229,255,0.24); color: #FFFFFF; "
            "border: 1px solid #00E5FF; border-radius: 8px; padding: 5px 10px; "
            "font-size: 10px; font-weight: 700; }"
            "QPushButton:hover { background: rgba(0,229,255,0.40); }"
        )
        estilo_sec = (
            "QPushButton { background: rgba(255,255,255,0.08); color: #DDF6FF; "
            "border: 1px solid rgba(0,229,255,0.28); border-radius: 8px; padding: 5px 8px; "
            "font-size: 10px; font-weight: 700; }"
            "QPushButton:hover { background: rgba(0,229,255,0.18); }"
        )

        linha_b1 = QHBoxLayout()
        linha_b1.setSpacing(5)
        btn_atualizar = QPushButton("↻ Atualizar")
        btn_atualizar.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_atualizar.setStyleSheet(estilo_pri)
        btn_atualizar.clicked.connect(self.atualizar_agora)
        linha_b1.addWidget(btn_atualizar)

        btn_mapa = QPushButton("Abrir Mapa")
        btn_mapa.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_mapa.setStyleSheet(estilo_sec)
        btn_mapa.clicked.connect(self._abrir_mapa)
        linha_b1.addWidget(btn_mapa)
        col_esq.addLayout(linha_b1)

        linha_z = QHBoxLayout()
        linha_z.setSpacing(5)
        lbl_z = QLabel("Zoom:")
        lbl_z.setStyleSheet("color: #8CA6B5; font-size: 9px;")
        btn_zm = QPushButton("−")
        btn_zm.setFixedSize(26, 22)
        btn_zm.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_zm.setStyleSheet(estilo_sec)
        btn_zm.clicked.connect(lambda: self._mudar_zoom(-1))
        btn_zp = QPushButton("+")
        btn_zp.setFixedSize(26, 22)
        btn_zp.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_zp.setStyleSheet(estilo_sec)
        btn_zp.clicked.connect(lambda: self._mudar_zoom(1))
        self.lbl_zoom = QLabel(f"{self._zoom}x")
        self.lbl_zoom.setStyleSheet("color: #A8E9F5; font-size: 9px; font-weight: 700;")
        linha_z.addWidget(lbl_z)
        linha_z.addWidget(btn_zm)
        linha_z.addWidget(btn_zp)
        linha_z.addWidget(self.lbl_zoom)
        linha_z.addStretch(1)
        col_esq.addLayout(linha_z)

        w_esq = QWidget()
        w_esq.setFixedWidth(205)
        w_esq.setLayout(col_esq)
        lay.addWidget(w_esq)

        # Painel direito: mapa em tempo real
        self.mapa_widget = MapaLocalizacaoWidget()
        lay.addWidget(self.mapa_widget, 1)

    def garantir_carregado(self):
        if not self._carregou_uma_vez:
            self.atualizar_agora()

    def atualizar_agora(self):
        self._carregou_uma_vez = True
        self.lbl_origem.setText("Localizando...")
        self.mapa_widget.definir_status("Buscando posição e mapa...")
        self._pedir_loc_fn()

    def _mudar_zoom(self, delta: int):
        if not self._coords:
            return
        novo = max(3, min(18, self._zoom + delta))
        if novo == self._zoom:
            return
        self._zoom = novo
        self._zoom_manual = True
        self.lbl_zoom.setText(f"{self._zoom}x")
        self._carregar_mapa_async(self._coords[0], self._coords[1], self._zoom)

    def _abrir_mapa(self):
        if self._coords:
            lat, lon = self._coords
            webbrowser.open(f"https://www.google.com/maps?q={lat:.6f},{lon:.6f}")
        else:
            webbrowser.open("https://www.google.com/maps")

    def atualizar_localizacao_texto(self, texto: str, coords=None, detalhe=None):
        self._carregou_uma_vez = True
        det = detalhe if isinstance(detalhe, dict) else {}

        if det:
            origem = det.get("origem") or "Localização"
            prec = det.get("precisao_m")
            if prec is not None:
                origem = f"{origem} (±{int(round(prec))} m)"
            self.lbl_origem.setText(origem)
            endereco = det.get("endereco") or texto
            self.lbl_loc.setText(endereco)

            c_partes = []
            if coords:
                c_partes.append(f"{coords[0]:.6f}, {coords[1]:.6f}")
            if det.get("ip"):
                c_partes.append(f"IP: {det['ip']}")
            self.lbl_coords.setText("  ·  ".join(c_partes))

            nota = str(det.get("nota") or "").strip()
            if nota:
                self.lbl_nota.setText(nota)
                self.lbl_nota.show()
            else:
                self.lbl_nota.hide()

            if not self._zoom_manual:
                self._zoom = 16 if det.get("precisa_gps") else 12
                self.lbl_zoom.setText(f"{self._zoom}x")
        else:
            self.lbl_origem.setText("IP aproximado" if coords else "Indisponível")
            self.lbl_loc.setText(texto)
            self.lbl_coords.setText(f"{coords[0]:.6f}, {coords[1]:.6f}" if coords else "")
            self.lbl_nota.hide()

        if coords:
            self._coords = (float(coords[0]), float(coords[1]))
            self._carregar_mapa_async(self._coords[0], self._coords[1], self._zoom)
        else:
            self.mapa_widget.definir_status("Sem coordenadas para gerar o mapa.")

    def _carregar_mapa_async(self, lat: float, lon: float, zoom: int):
        self._mapa_seq += 1
        seq = self._mapa_seq
        w = max(320, self.mapa_widget.width() or 365)
        h = max(185, self.mapa_widget.height() or 210)
        self.mapa_widget.definir_status("Carregando mapa...")

        def _worker():
            try:
                png = _montar_imagem_mapa(lat, lon, zoom, w, h)
                self._mapa_pronto.emit(png, w, h, lat, lon, zoom, seq, "")
            except Exception as exc:
                self._mapa_pronto.emit(b"", w, h, lat, lon, zoom, seq, str(exc))

        threading.Thread(target=_worker, daemon=True, name="StarkMapa").start()

    def _ao_mapa_pronto(self, png_bytes: bytes, w: int, h: int, lat: float, lon: float, zoom: int, seq: int, erro: str):
        if seq != self._mapa_seq:
            return
        if not png_bytes:
            self.mapa_widget.definir_status("Mapa indisponível agora.")
            if erro:
                self.lbl_nota.setText(f"Mapa: {erro[:80]}")
                self.lbl_nota.show()
            return
        from PyQt6.QtGui import QImage, QPixmap
        img = QImage.fromData(png_bytes, "PNG")
        if img.isNull():
            self.mapa_widget.definir_status("Erro ao renderizar mapa.")
            return
        self.mapa_widget.definir_mapa(QPixmap.fromImage(img), self._precisao_lbl)



def _caminho_bloqueio_json() -> Path:
    return Path(obter_pasta_dados()) / "bloqueio_stark.json"


def _hash_senha_bloqueio(senha: str, salt_hex: str) -> str:
    import hashlib
    return hashlib.pbkdf2_hmac(
        "sha256",
        senha.encode("utf-8"),
        bytes.fromhex(salt_hex),
        120000,
    ).hex()


def _tem_senha_bloqueio() -> bool:
    arq = _caminho_bloqueio_json()
    if not arq.exists():
        return False
    try:
        d = json.loads(arq.read_text(encoding="utf-8"))
        return bool(d.get("salt") and d.get("hash"))
    except Exception:
        return False




def _validar_senha_bloqueio(senha: str) -> bool:
    import hmac
    arq = _caminho_bloqueio_json()
    if not arq.exists():
        return False
    try:
        d = json.loads(arq.read_text(encoding="utf-8"))
        salt = str(d.get("salt", ""))
        esperado = str(d.get("hash", ""))
        if not salt or not esperado:
            return False
        atual = _hash_senha_bloqueio(senha, salt)
        return hmac.compare_digest(atual, esperado)
    except Exception:
        return False


def _ler_config_bloqueio() -> dict:
    arq = _caminho_bloqueio_json()
    if not arq.exists():
        return {}
    try:
        dados = json.loads(arq.read_text(encoding="utf-8-sig"))
        return dados if isinstance(dados, dict) else {}
    except Exception:
        return {}


def _gravar_config_bloqueio(dados: dict) -> None:
    arq = _caminho_bloqueio_json()
    arq.parent.mkdir(parents=True, exist_ok=True)
    arq.write_text(json.dumps(dados, ensure_ascii=False, indent=2), encoding="utf-8")


def _salvar_senha_bloqueio(senha: str) -> None:
    import secrets
    dados = _ler_config_bloqueio()
    salt = secrets.token_hex(16)
    h = _hash_senha_bloqueio(senha, salt)
    dados["salt"] = salt
    dados["hash"] = h
    _gravar_config_bloqueio(dados)


def _remover_senha_bloqueio() -> None:
    dados = _ler_config_bloqueio()
    dados.pop("salt", None)
    dados.pop("hash", None)
    dados["bloquear_ao_iniciar"] = False
    _gravar_config_bloqueio(dados)


def _bloquear_ao_iniciar() -> bool:
    return bool(_ler_config_bloqueio().get("bloquear_ao_iniciar", False))


def _definir_bloquear_ao_iniciar(ativo: bool) -> None:
    dados = _ler_config_bloqueio()
    dados["bloquear_ao_iniciar"] = bool(ativo)
    _gravar_config_bloqueio(dados)


def _bloquear_windows_junto() -> bool:
    return bool(_ler_config_bloqueio().get("bloquear_windows_junto", False))


def _definir_bloquear_windows_junto(ativo: bool) -> None:
    dados = _ler_config_bloqueio()
    dados["bloquear_windows_junto"] = bool(ativo)
    _gravar_config_bloqueio(dados)


def _bloquear_workstation_so() -> tuple[bool, str]:
    try:
        if sys.platform == "win32":
            ok = bool(ctypes.windll.user32.LockWorkStation())
            return (True, "Sessão do Windows bloqueada.") if ok else (False, "O Windows recusou o bloqueio da sessão.")
        if sys.platform == "darwin":
            subprocess.Popen(["pmset", "displaysleepnow"])
            return True, "Tela do macOS bloqueada."
        if shutil.which("loginctl"):
            subprocess.Popen(["loginctl", "lock-session"])
            return True, "Sessão Linux bloqueada."
    except Exception as exc:
        return False, f"Erro ao acionar bloqueio do sistema: {exc}"
    return False, "Bloqueio nativo não disponível neste sistema."


class _EscudoMonitorSecundario(QWidget):
    """Cobre monitores secundarios enquanto a Trava Stark esta ativa."""

    def __init__(self, geo):
        super().__init__(None)
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setGeometry(geo)
        self.setStyleSheet("background-color: #020810;")


class _EscudoHoloBloqueio(QWidget):
    """Emblema Arc Reactor + cadeado vetorial animado para o CardBloqueio."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(92, 92)
        self._angulo = 0.0
        self._modo = "sem_senha"  # sem_senha | armado | bloqueado
        self._timer = QTimer(self)
        self._timer.setInterval(45)
        self._timer.timeout.connect(self._tick)
        self._timer.start()

    def definir_modo(self, modo: str):
        self._modo = modo
        self.update()

    def _tick(self):
        if not self.isVisible():
            return
        vel = 2.6 if self._modo == "bloqueado" else (1.4 if self._modo == "armado" else 0.5)
        self._angulo = (self._angulo + vel) % 360.0
        self.update()

    def paintEvent(self, event):
        from PyQt6.QtCore import QPointF, QRectF
        from PyQt6.QtGui import QColor, QPainter, QPen, QRadialGradient

        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        cx, cy = self.width() / 2.0, self.height() / 2.0

        if self._modo == "bloqueado":
            cor = QColor("#FF5C77")
        elif self._modo == "armado":
            cor = QColor("#00E5FF")
        else:
            cor = QColor("#64748B")

        halo = QRadialGradient(QPointF(cx, cy), 45.0)
        halo.setColorAt(0.0, QColor(cor.red(), cor.green(), cor.blue(), 68))
        halo.setColorAt(0.65, QColor(cor.red(), cor.green(), cor.blue(), 22))
        halo.setColorAt(1.0, QColor(cor.red(), cor.green(), cor.blue(), 0))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(halo)
        p.drawEllipse(QPointF(cx, cy), 45.0, 45.0)

        p.setBrush(Qt.BrushStyle.NoBrush)
        pen_ext = QPen(QColor(cor.red(), cor.green(), cor.blue(), 220), 2.0)
        pen_ext.setCapStyle(Qt.PenCapStyle.RoundCap)
        p.setPen(pen_ext)
        for off in (0.0, 120.0, 240.0):
            p.drawArc(QRectF(cx - 40, cy - 40, 80, 80), int((self._angulo + off) * 16), int(76 * 16))

        p.setPen(QPen(QColor(cor.red(), cor.green(), cor.blue(), 110), 1.1))
        for off in (45.0, 225.0):
            p.drawArc(QRectF(cx - 32, cy - 32, 64, 64), int((-self._angulo * 1.6 + off) * 16), int(95 * 16))

        # Nucleo escuro + cadeado vetorial
        p.setBrush(QColor(4, 18, 30, 235))
        p.setPen(QPen(QColor(cor.red(), cor.green(), cor.blue(), 170), 1.3))
        p.drawEllipse(QPointF(cx, cy), 25.0, 25.0)

        # Arco do cadeado (aberto se sem senha, fechado se armado/bloqueado)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(QColor("#E8FCFF"), 2.3))
        if self._modo == "sem_senha":
            p.drawArc(QRectF(cx - 7.5, cy - 17.5, 15.0, 15.0), 25 * 16, 155 * 16)
        else:
            p.drawArc(QRectF(cx - 7.5, cy - 16.5, 15.0, 15.0), 0, 180 * 16)

        p.setBrush(QColor(8, 32, 48, 240))
        p.setPen(QPen(cor, 1.6))
        p.drawRoundedRect(QRectF(cx - 11.0, cy - 7.0, 22.0, 17.0), 4.0, 4.0)
        p.setBrush(cor)
        p.setPen(Qt.PenStyle.NoPen)
        p.drawEllipse(QPointF(cx, cy + 1.0), 2.3, 2.3)
        p.drawRect(QRectF(cx - 1.0, cy + 1.5, 2.0, 4.2))
        p.end()


class TelaBloqueioHolografica(QWidget):
    """Overlay fullscreen de bloqueio holografico estilo Tony Stark (multi-monitor)."""

    desbloqueado = pyqtSignal()

    def __init__(self):
        super().__init__(None)
        self._fase = 0.0
        self._forcar_fechar = False
        self._tentativas_erro = 0
        self._escudos_extras = []
        self.setWindowTitle("Stark — Sistema Bloqueado")
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)

        lay = QVBoxLayout(self)
        lay.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.setSpacing(10)

        lbl_proto = QLabel("STARK // PROTOCOLO DE SEGURANÇA")
        lbl_proto.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lbl_proto.setStyleSheet(
            "color: #00E5FF; font-size: 11px; font-weight: 700; letter-spacing: 3.5px; background: transparent;"
        )
        lay.addWidget(lbl_proto)

        self.lbl_relogio = QLabel("00:00:00")
        self.lbl_relogio.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_relogio.setStyleSheet(
            "color: #F0FCFF; font-size: 56px; font-weight: 700; letter-spacing: 2px; background: transparent;"
        )
        lay.addWidget(self.lbl_relogio)

        self.lbl_data = QLabel("")
        self.lbl_data.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_data.setStyleSheet(
            "color: #8FEBFF; font-size: 13px; font-weight: 600; letter-spacing: 1px; background: transparent;"
        )
        lay.addWidget(self.lbl_data)

        lay.addSpacing(176)  # area central para o Arc Reactor

        linha = QHBoxLayout()
        linha.setAlignment(Qt.AlignmentFlag.AlignCenter)
        linha.setSpacing(8)
        self.edit_senha = QLineEdit()
        self.edit_senha.setEchoMode(QLineEdit.EchoMode.Password)
        self.edit_senha.setPlaceholderText("Credencial de acesso...")
        self.edit_senha.setFixedWidth(260)
        self.edit_senha.setStyleSheet(
            "QLineEdit { background: rgba(4, 20, 34, 232); color: #FFFFFF; "
            "border: 1px solid #00E5FF; border-radius: 10px; padding: 10px 14px; font-size: 13px; }"
            "QLineEdit:focus { border: 1.5px solid #8FEBFF; }"
        )
        self.edit_senha.returnPressed.connect(self._tentar_desbloquear)
        linha.addWidget(self.edit_senha)

        btn = QPushButton("Desbloquear")
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        btn.setStyleSheet(
            "QPushButton { background: rgba(0,229,255,0.28); color: #FFFFFF; "
            "border: 1px solid #00E5FF; border-radius: 10px; padding: 10px 18px; font-size: 13px; font-weight: 700; }"
            "QPushButton:hover { background: rgba(0,229,255,0.46); }"
        )
        btn.clicked.connect(self._tentar_desbloquear)
        linha.addWidget(btn)
        lay.addLayout(linha)

        self.lbl_msg = QLabel("")
        self.lbl_msg.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_msg.setStyleSheet("color: #FF7B93; font-size: 12px; font-weight: 600; background: transparent;")
        lay.addWidget(self.lbl_msg)

        if sys.platform == "win32":
            btn_win = QPushButton("Bloquear também no Windows (Win+L)")
            btn_win.setCursor(Qt.CursorShape.PointingHandCursor)
            btn_win.setStyleSheet(
                "QPushButton { background: rgba(255,255,255,0.05); color: #8AC4D6; "
                "border: 1px solid rgba(0,229,255,0.22); border-radius: 8px; padding: 5px 12px; font-size: 10.5px; }"
                "QPushButton:hover { background: rgba(0,229,255,0.16); color: #FFFFFF; }"
            )
            btn_win.clicked.connect(lambda: _bloquear_workstation_so())
            lay.addWidget(btn_win, 0, Qt.AlignmentFlag.AlignCenter)

        self._timer = QTimer(self)
        self._timer.setInterval(40)
        self._timer.timeout.connect(self._tick)

    def _atualizar_relogio(self):
        agora = datetime.datetime.now()
        self.lbl_relogio.setText(agora.strftime("%H:%M:%S"))
        dias = ("Segunda", "Terça", "Quarta", "Quinta", "Sexta", "Sábado", "Domingo")
        meses = (
            "Janeiro", "Fevereiro", "Março", "Abril", "Maio", "Junho",
            "Julho", "Agosto", "Setembro", "Outubro", "Novembro", "Dezembro",
        )
        self.lbl_data.setText(f"{dias[agora.weekday()]}, {agora.day} de {meses[agora.month - 1]} de {agora.year}")

    def _fechar_escudos_extras(self):
        for w in self._escudos_extras:
            try:
                w.close()
                w.deleteLater()
            except Exception:
                pass
        self._escudos_extras = []

    def ativar(self):
        self._forcar_fechar = False
        self._tentativas_erro = 0
        self.edit_senha.clear()
        self.lbl_msg.clear()
        self._atualizar_relogio()
        self._fechar_escudos_extras()

        sc_prim = QApplication.primaryScreen()
        if sc_prim is not None:
            self.setGeometry(sc_prim.geometry())
        for sc in QApplication.screens():
            if sc is not sc_prim:
                esc = _EscudoMonitorSecundario(sc.geometry())
                esc.showFullScreen()
                esc.raise_()
                self._escudos_extras.append(esc)

        self.showFullScreen()
        self.raise_()
        self.activateWindow()
        self.edit_senha.setFocus()
        self._timer.start()

    def desbloquear_remoto(self):
        self._forcar_fechar = True
        self._timer.stop()
        self._fechar_escudos_extras()
        self.hide()
        self.desbloqueado.emit()

    def encerrar_forca(self):
        self._forcar_fechar = True
        self._timer.stop()
        self._fechar_escudos_extras()
        self.close()

    def _tentar_desbloquear(self):
        if _validar_senha_bloqueio(self.edit_senha.text()):
            self.desbloquear_remoto()
        else:
            self._tentativas_erro += 1
            self.lbl_msg.setText(f"Acesso negado · Tentativa incorreta ({self._tentativas_erro})")
            self.edit_senha.clear()
            self.edit_senha.setFocus()

    def _tick(self):
        self._fase += 0.045
        self._atualizar_relogio()
        self.update()

    def closeEvent(self, event):
        if not self._forcar_fechar and self.isVisible():
            event.ignore()
            return
        super().closeEvent(event)

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key.Key_Escape, Qt.Key.Key_F4):
            event.ignore()
            return
        super().keyPressEvent(event)

    def paintEvent(self, event):
        import math
        from PyQt6.QtCore import QRectF
        from PyQt6.QtGui import QLinearGradient

        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = float(self.width()), float(self.height())

        # Fundo radial holografico escuro
        bg = QRadialGradient(w / 2.0, h / 2.0, max(w, h) * 0.72)
        bg.setColorAt(0.0, QColor(4, 24, 40, 248))
        bg.setColorAt(0.55, QColor(2, 11, 20, 250))
        bg.setColorAt(1.0, QColor(1, 5, 11, 252))
        p.fillRect(self.rect(), bg)

        # Grade sutil HUD
        p.setPen(QPen(QColor(0, 229, 255, 10), 1.0))
        step = 48.0
        xx = 0.0
        while xx < w:
            p.drawLine(QPointF(xx, 0.0), QPointF(xx, h))
            xx += step
        yy = 0.0
        while yy < h:
            p.drawLine(QPointF(0.0, yy), QPointF(w, yy))
            yy += step

        # Cantoneiras nas extremidades do monitor
        pen_c = QPen(QColor(0, 229, 255, 185), 2.5)
        pen_c.setCapStyle(Qt.PenCapStyle.RoundCap)
        p.setPen(pen_c)
        m, L = 28.0, 44.0
        for (ox, oy, sx, sy) in ((m, m, 1, 1), (w - m, m, -1, 1), (m, h - m, 1, -1), (w - m, h - m, -1, -1)):
            p.drawLine(QPointF(ox, oy), QPointF(ox + L * sx, oy))
            p.drawLine(QPointF(ox, oy), QPointF(ox, oy + L * sy))

        # Arc Reactor central
        cx, cy = w / 2.0, h / 2.0 + 18.0
        pulso = 0.5 + 0.5 * math.sin(self._fase * 1.8)
        cor_m = QColor("#FF5C77") if self._tentativas_erro > 0 else QColor("#00E5FF")

        halo = QRadialGradient(cx, cy, 220.0)
        halo.setColorAt(0.0, QColor(cor_m.red(), cor_m.green(), cor_m.blue(), int(55 + 28 * pulso)))
        halo.setColorAt(0.55, QColor(cor_m.red(), cor_m.green(), cor_m.blue(), 18))
        halo.setColorAt(1.0, QColor(cor_m.red(), cor_m.green(), cor_m.blue(), 0))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(halo))
        p.drawEllipse(QPointF(cx, cy), 220.0, 220.0)

        p.setBrush(Qt.BrushStyle.NoBrush)
        ang = (self._fase * 38.0) % 360.0

        # Ticks externos
        p.setPen(QPen(QColor(cor_m.red(), cor_m.green(), cor_m.blue(), 75), 1.3))
        for deg in range(0, 360, 10):
            rad = math.radians(deg + ang * 0.25)
            r1 = 76.0
            r2 = 69.0 if deg % 30 == 0 else 73.0
            p.drawLine(QPointF(cx + math.cos(rad) * r1, cy + math.sin(rad) * r1), QPointF(cx + math.cos(rad) * r2, cy + math.sin(rad) * r2))

        # Aneis segmentados contra-rotativos
        pen_a1 = QPen(QColor(cor_m.red(), cor_m.green(), cor_m.blue(), 220), 2.8)
        pen_a1.setCapStyle(Qt.PenCapStyle.RoundCap)
        p.setPen(pen_a1)
        for off in (0.0, 120.0, 240.0):
            p.drawArc(QRectF(cx - 64, cy - 64, 128, 128), int((ang + off) * 16), 80 * 16)

        pen_a2 = QPen(QColor(180, 248, 255, 165), 1.6)
        pen_a2.setCapStyle(Qt.PenCapStyle.RoundCap)
        p.setPen(pen_a2)
        for off in (30.0, 210.0):
            p.drawArc(QRectF(cx - 52, cy - 52, 104, 104), int((-ang * 1.55 + off) * 16), 110 * 16)

        # Nucleo + cadeado
        p.setBrush(QBrush(QColor(5, 22, 36, 238)))
        p.setPen(QPen(QColor(cor_m.red(), cor_m.green(), cor_m.blue(), 190), 1.6))
        p.drawEllipse(QPointF(cx, cy), 40.0, 40.0)

        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(QColor(230, 252, 255, 245), 2.6))
        p.drawArc(QRectF(cx - 11, cy - 22, 22, 22), 0, 180 * 16)
        p.setBrush(QBrush(QColor(7, 30, 46, 240)))
        p.setPen(QPen(cor_m, 1.8))
        p.drawRoundedRect(QRectF(cx - 16, cy - 9, 32, 25), 5.0, 5.0)
        p.setBrush(QBrush(cor_m))
        p.setPen(Qt.PenStyle.NoPen)
        p.drawEllipse(QPointF(cx, cy + 2), 3.0, 3.0)
        p.drawRect(QRectF(cx - 1.2, cy + 2.5, 2.4, 6.0))
        p.end()


class CardBloqueio(QWidget):
    """Painel holografico Tony Stark: bloquear, desbloquear/desativar, senha e inicio bloqueado."""

    def __init__(self, ativar_trava_fn, desbloquear_trava_fn=None, esta_bloqueado_fn=None):
        super().__init__()
        from PyQt6.QtWidgets import QCheckBox, QSizePolicy

        self._ativar_trava_fn = ativar_trava_fn
        self._desbloquear_trava_fn = desbloquear_trava_fn
        self._esta_bloqueado_fn = esta_bloqueado_fn

        raiz = QVBoxLayout(self)
        raiz.setContentsMargins(6, 4, 6, 4)
        raiz.setSpacing(0)

        self.moldura = _MolduraHUD(self)
        raiz.addWidget(self.moldura)

        outer = QHBoxLayout(self.moldura)
        outer.setContentsMargins(14, 10, 14, 10)
        outer.setSpacing(14)

        # Coluna esquerda: escudo Arc Reactor
        esq = QVBoxLayout()
        esq.setAlignment(Qt.AlignmentFlag.AlignCenter)
        esq.setSpacing(6)
        self._escudo = _EscudoHoloBloqueio(self.moldura)
        esq.addWidget(self._escudo, 0, Qt.AlignmentFlag.AlignCenter)
        self.lbl_badge = QLabel("● SEM SENHA")
        self.lbl_badge.setFixedHeight(20)
        self.lbl_badge.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self.lbl_badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        esq.addWidget(self.lbl_badge, 0, Qt.AlignmentFlag.AlignCenter)
        outer.addLayout(esq)

        # Coluna direita: status, acoes, toggles e senha
        dir_l = QVBoxLayout()
        dir_l.setContentsMargins(0, 0, 0, 0)
        dir_l.setSpacing(6)

        lbl_tit = QLabel("PROTOCOLO DE BLOQUEIO // STARK")
        lbl_tit.setStyleSheet("color: #00E5FF; font-size: 10px; font-weight: 700; letter-spacing: 1px; background: transparent; border: none;")
        dir_l.addWidget(lbl_tit)

        self.lbl_estado = QLabel("")
        self.lbl_estado.setWordWrap(True)
        self.lbl_estado.setStyleSheet("color: #E6FBFF; font-size: 11px; background: transparent; border: none;")
        dir_l.addWidget(self.lbl_estado)

        # Botoes de acao: Bloquear / Desbloquear ou Desativar / Win+L
        linha_btns = QHBoxLayout()
        linha_btns.setSpacing(6)

        self.btn_travar = QPushButton("🔒 Bloquear Agora")
        self.btn_travar.setFixedHeight(32)
        self.btn_travar.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_travar.setStyleSheet(
            "QPushButton { background: rgba(0,229,255,0.26); color: #FFFFFF; "
            "border: 1px solid #00E5FF; border-radius: 9px; padding: 0 12px; font-size: 11px; font-weight: 700; }"
            "QPushButton:hover { background: rgba(0,229,255,0.44); }"
        )
        self.btn_travar.clicked.connect(self._acionar_bloqueio)
        linha_btns.addWidget(self.btn_travar, 1)

        self.btn_desbloq = QPushButton("🔓 Desativar Trava")
        self.btn_desbloq.setFixedHeight(32)
        self.btn_desbloq.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_desbloq.setStyleSheet(
            "QPushButton { background: rgba(255,92,119,0.16); color: #FFD2DA; "
            "border: 1px solid rgba(255,92,119,0.48); border-radius: 9px; padding: 0 11px; font-size: 10.5px; font-weight: 700; }"
            "QPushButton:hover { background: rgba(255,92,119,0.34); color: #FFFFFF; }"
            "QPushButton:disabled { background: rgba(255,255,255,0.04); color: #64748B; border-color: rgba(255,255,255,0.10); }"
        )
        self.btn_desbloq.clicked.connect(self._acionar_desbloqueio_ou_desativar)
        linha_btns.addWidget(self.btn_desbloq, 1)

        if sys.platform == "win32":
            self.btn_winl = QPushButton("Win+L")
            self.btn_winl.setFixedHeight(32)
            self.btn_winl.setCursor(Qt.CursorShape.PointingHandCursor)
            self.btn_winl.setToolTip("Bloquear a sessão nativa do Windows agora (LockWorkStation).")
            self.btn_winl.setStyleSheet(
                "QPushButton { background: rgba(255,255,255,0.06); color: #CBEAF5; "
                "border: 1px solid rgba(0,229,255,0.26); border-radius: 9px; padding: 0 10px; font-size: 10px; font-weight: 700; }"
                "QPushButton:hover { background: rgba(0,229,255,0.20); color: #FFFFFF; }"
            )
            self.btn_winl.clicked.connect(self._bloquear_pc_nativo)
            linha_btns.addWidget(self.btn_winl)
        dir_l.addLayout(linha_btns)

        # Opcoes integradas ao sistema
        css_chk = (
            "QCheckBox { color: #CBEAF5; font-size: 10px; spacing: 6px; background: transparent; }"
            "QCheckBox::indicator { width: 14px; height: 14px; border-radius: 4px; "
            "border: 1px solid rgba(0,229,255,0.45); background: rgba(4,20,34,190); }"
            "QCheckBox::indicator:checked { background: #00E5FF; border-color: #8FEBFF; }"
        )
        self.chk_boot = QCheckBox("Iniciar PC já bloqueado com a Trava Stark")
        self.chk_boot.setStyleSheet(css_chk)
        self.chk_boot.toggled.connect(self._ao_alternar_boot)
        dir_l.addWidget(self.chk_boot)

        self.chk_win = QCheckBox("Acionar bloqueio do Windows (Win+L) junto ao travar")
        self.chk_win.setStyleSheet(css_chk)
        self.chk_win.toggled.connect(self._ao_alternar_winl)
        if sys.platform != "win32":
            self.chk_win.hide()
        dir_l.addWidget(self.chk_win)

        # Linha de senha
        linha_senha = QHBoxLayout()
        linha_senha.setSpacing(5)
        estilo_in = (
            "QLineEdit { background: rgba(255,255,255,0.06); color: #FFFFFF; "
            "border: 1px solid rgba(0,229,255,0.28); border-radius: 8px; padding: 5px 8px; font-size: 10.5px; }"
            "QLineEdit:focus { border: 1px solid #00E5FF; }"
        )
        self.txt_senha = QLineEdit()
        self.txt_senha.setEchoMode(QLineEdit.EchoMode.Password)
        self.txt_senha.setPlaceholderText("Nova senha (mín. 4)")
        self.txt_senha.setStyleSheet(estilo_in)
        linha_senha.addWidget(self.txt_senha, 1)

        self.txt_conf = QLineEdit()
        self.txt_conf.setEchoMode(QLineEdit.EchoMode.Password)
        self.txt_conf.setPlaceholderText("Confirmar senha")
        self.txt_conf.setStyleSheet(estilo_in)
        linha_senha.addWidget(self.txt_conf, 1)

        self.btn_salvar = QPushButton("Salvar")
        self.btn_salvar.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_salvar.setStyleSheet(
            "QPushButton { background: rgba(0,229,255,0.18); color: #E8FCFF; "
            "border: 1px solid rgba(0,229,255,0.42); border-radius: 8px; padding: 5px 11px; font-size: 10.5px; font-weight: 700; }"
            "QPushButton:hover { background: rgba(0,229,255,0.34); color: #FFFFFF; }"
        )
        self.btn_salvar.clicked.connect(self._salvar_senha)
        linha_senha.addWidget(self.btn_salvar)
        dir_l.addLayout(linha_senha)

        dica = QLabel("Hash PBKDF2-SHA256 local · Não substitui o logon nativo do Windows.")
        dica.setStyleSheet("color: #7FA3B3; font-size: 8.5px; background: transparent; border: none;")
        dir_l.addWidget(dica)

        outer.addLayout(dir_l, 1)
        self.atualizar_status()

    def _estilo_dialogo(self) -> str:
        return (
            "QWidget { background-color: #0b1624; color: #eef8ff; font-family: 'Segoe UI', sans-serif; }"
            "QLabel { color: #eef8ff; font-size: 12px; }"
            "QLineEdit { background-color: #132539; color: #ffffff; border: 1px solid rgba(0,229,255,0.42); "
            "border-radius: 6px; padding: 6px 8px; font-size: 12px; }"
            "QPushButton { background-color: #16293d; color: #eef8ff; border: 1px solid rgba(0,229,255,0.35); "
            "border-radius: 6px; padding: 6px 14px; font-size: 11px; font-weight: 600; }"
            "QPushButton:hover { background-color: #1f3c58; }"
        )

    def _pedir_senha_modal(self, titulo: str, label: str) -> tuple[bool, str]:
        from PyQt6.QtWidgets import QInputDialog
        dlg = QInputDialog(None)
        dlg.setWindowTitle(titulo)
        dlg.setLabelText(label)
        dlg.setTextEchoMode(QLineEdit.EchoMode.Password)
        dlg.setWindowFlags(
            Qt.WindowType.Dialog | Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.WindowCloseButtonHint
        )
        dlg.setStyleSheet(self._estilo_dialogo())
        ok = bool(dlg.exec())
        return ok, dlg.textValue()

    def atualizar_status(self):
        tem_senha = _tem_senha_bloqueio()
        travado = bool(self._esta_bloqueado_fn()) if callable(self._esta_bloqueado_fn) else False

        self.chk_boot.blockSignals(True)
        self.chk_boot.setChecked(tem_senha and _bloquear_ao_iniciar())
        self.chk_boot.blockSignals(False)

        self.chk_win.blockSignals(True)
        self.chk_win.setChecked(_bloquear_windows_junto())
        self.chk_win.blockSignals(False)

        if travado:
            self._escudo.definir_modo("bloqueado")
            self.moldura.definir_acento("#FF5C77")
            self.lbl_badge.setText("● BLOQUEADO")
            self.lbl_badge.setStyleSheet(
                "color: #FFD2DA; font-size: 8.5px; font-weight: 700; padding: 0 8px; "
                "background: rgba(255,92,119,0.22); border: 1px solid rgba(255,92,119,0.60); border-radius: 7px;"
            )
            self.btn_desbloq.setEnabled(True)
            self.btn_desbloq.setText("🔓 Desbloquear")
            self.lbl_estado.setText("Sistema travado pela proteção Stark. Digite a senha para desbloquear.")
        elif tem_senha:
            self._escudo.definir_modo("armado")
            self.moldura.definir_acento("#00E5FF")
            self.lbl_badge.setText("● ARMADO")
            self.lbl_badge.setStyleSheet(
                "color: #8CF5B6; font-size: 8.5px; font-weight: 700; padding: 0 8px; "
                "background: rgba(46,213,115,0.16); border: 1px solid rgba(46,213,115,0.48); border-radius: 7px;"
            )
            self.btn_desbloq.setEnabled(True)
            self.btn_desbloq.setText("🔓 Desativar Trava")
            self.btn_salvar.setText("Alterar")
            self.lbl_estado.setText(
                "Proteção armada e pronta." + (" Inicia travado ao ligar o PC." if _bloquear_ao_iniciar() else "")
            )
        else:
            self._escudo.definir_modo("sem_senha")
            self.moldura.definir_acento("#00E5FF")
            self.lbl_badge.setText("● SEM SENHA")
            self.lbl_badge.setStyleSheet(
                "color: #94A3B8; font-size: 8.5px; font-weight: 700; padding: 0 8px; "
                "background: rgba(255,255,255,0.06); border: 1px solid rgba(148,163,184,0.35); border-radius: 7px;"
            )
            self.btn_desbloq.setEnabled(False)
            self.btn_desbloq.setText("🔓 Desativar Trava")
            self.btn_salvar.setText("Salvar")
            self.lbl_estado.setText("Defina uma senha (mín. 4 caracteres) para armar o bloqueio.")

    def _acionar_bloqueio(self):
        if not _tem_senha_bloqueio():
            self.lbl_estado.setText("Crie uma senha abaixo antes de ativar o bloqueio.")
            return
        self._ativar_trava_fn()
        self.atualizar_status()

    def _acionar_desbloqueio_ou_desativar(self):
        from PyQt6.QtWidgets import QMessageBox

        travado = bool(self._esta_bloqueado_fn()) if callable(self._esta_bloqueado_fn) else False
        if travado:
            ok, senha = self._pedir_senha_modal("Desbloquear Stark", "Digite a senha para desbloquear:")
            if not ok:
                return
            if _validar_senha_bloqueio(senha):
                if callable(self._desbloquear_trava_fn):
                    self._desbloquear_trava_fn()
                self.lbl_estado.setText("Sistema desbloqueado com sucesso.")
                self.atualizar_status()
            else:
                self.lbl_estado.setText("Senha incorreta. O bloqueio permanece ativo.")
            return

        if not _tem_senha_bloqueio():
            return
        msg = QMessageBox(None)
        msg.setWindowTitle("Desativar Trava Stark")
        msg.setWindowFlags(
            Qt.WindowType.Dialog | Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.WindowCloseButtonHint
        )
        msg.setText(
            "Deseja desativar a Trava Stark e remover a senha salva?\n"
            "(O bloqueio automático ao iniciar o PC também será desligado.)"
        )
        msg.setStyleSheet(self._estilo_dialogo())
        btn_sim = msg.addButton("Sim, desativar", QMessageBox.ButtonRole.DestructiveRole)
        msg.addButton("Cancelar", QMessageBox.ButtonRole.RejectRole)
        msg.exec()
        if msg.clickedButton() != btn_sim:
            return
        ok, senha = self._pedir_senha_modal("Confirmar identidade", "Digite a senha atual para desativar:")
        if not ok:
            return
        if not _validar_senha_bloqueio(senha):
            self.lbl_estado.setText("Senha atual incorreta. A trava continua armada.")
            return
        _remover_senha_bloqueio()
        self.atualizar_status()
        self.lbl_estado.setText("Trava desativada e senha removida.")

    def _bloquear_pc_nativo(self):
        ok, msg = _bloquear_workstation_so()
        self.lbl_estado.setText(msg)
        if not ok:
            return

    def _ao_alternar_boot(self, checked: bool):
        from PyQt6.QtWidgets import QMessageBox

        if checked and not _tem_senha_bloqueio():
            self.chk_boot.blockSignals(True)
            self.chk_boot.setChecked(False)
            self.chk_boot.blockSignals(False)
            self.lbl_estado.setText("Defina uma senha primeiro para iniciar o PC já bloqueado.")
            return

        _definir_bloquear_ao_iniciar(checked)
        if checked and "_autostart_ligado" in globals() and "_autostart_disponivel" in globals():
            if _autostart_disponivel() and not _autostart_ligado():
                msg = QMessageBox(None)
                msg.setWindowTitle("Iniciar com o PC")
                msg.setWindowFlags(
                    Qt.WindowType.Dialog | Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.WindowCloseButtonHint
                )
                msg.setText(
                    "Para o PC já abrir bloqueado ao ligar, o Stark precisa iniciar com o sistema.\n"
                    "Deseja ativar 'Iniciar com o PC' agora?"
                )
                msg.setStyleSheet(self._estilo_dialogo())
                btn_sim = msg.addButton("Sim, ativar", QMessageBox.ButtonRole.AcceptRole)
                msg.addButton("Agora não", QMessageBox.ButtonRole.RejectRole)
                msg.exec()
                if msg.clickedButton() == btn_sim and "_autostart_definir" in globals():
                    _ok_as, ret = _autostart_definir(True)
                    self.lbl_estado.setText(ret)
                    return
        self.atualizar_status()

    def _ao_alternar_winl(self, checked: bool):
        _definir_bloquear_windows_junto(checked)
        self.lbl_estado.setText(
            "Win+L será acionado junto ao bloquear." if checked else "Somente a Trava Stark será exibida."
        )

    def _salvar_senha(self):
        s1 = self.txt_senha.text()
        s2 = self.txt_conf.text()
        if len(s1) < 4:
            self.lbl_estado.setText("A senha precisa ter pelo menos 4 caracteres.")
            return
        if s1 != s2:
            self.lbl_estado.setText("As senhas não coincidem.")
            return
        if _tem_senha_bloqueio():
            ok, atual = self._pedir_senha_modal("Alterar senha", "Digite a senha atual para confirmar:")
            if not ok:
                return
            if not _validar_senha_bloqueio(atual):
                self.lbl_estado.setText("Senha atual incorreta. Nada foi alterado.")
                return
        _salvar_senha_bloqueio(s1)
        self.txt_senha.clear()
        self.txt_conf.clear()
        self.atualizar_status()
        self.lbl_estado.setText("Senha salva! Trava Stark pronta para uso.")



class CardCalendario(QWidget):
    """Calendario mensal compacto (sem relogio)."""

    _DIAS_SEM = ("Seg", "Ter", "Qua", "Qui", "Sex", "Sáb", "Dom")

    def __init__(self):
        super().__init__()
        from PyQt6.QtCore import QDate, QLocale, Qt
        from PyQt6.QtWidgets import QCalendarWidget, QHBoxLayout, QLabel, QPushButton, QVBoxLayout

        self._hoje_destacado = QDate.currentDate()

        lay = QVBoxLayout(self)
        lay.setContentsMargins(8, 5, 8, 5)
        lay.setSpacing(6)

        topo = QHBoxLayout()
        topo.setContentsMargins(2, 0, 2, 0)
        lbl_tit = QLabel("CALENDÁRIO")
        lbl_tit.setStyleSheet("color: #00E5FF; font-size: 11px; font-weight: 700; letter-spacing: 1px;")
        self.lbl_sel = QLabel("")
        self.lbl_sel.setStyleSheet("color: #A8E9F5; font-size: 10px; font-weight: 600;")

        btn_hoje = QPushButton("Ir para hoje")
        btn_hoje.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_hoje.setStyleSheet(
            "QPushButton { background: rgba(0,229,255,0.14); color: #DDF8FF; "
            "border: 1px solid rgba(0,229,255,0.40); border-radius: 8px; "
            "font-size: 10px; font-weight: 700; padding: 3px 10px; }"
            "QPushButton:hover { background: rgba(0,229,255,0.28); color: #FFFFFF; }"
        )
        btn_hoje.clicked.connect(self.ir_para_hoje)

        topo.addWidget(lbl_tit)
        topo.addSpacing(8)
        topo.addWidget(self.lbl_sel)
        topo.addStretch(1)
        topo.addWidget(btn_hoje)
        lay.addLayout(topo)

        self.cal = QCalendarWidget()
        self.cal.setLocale(QLocale(QLocale.Language.Portuguese, QLocale.Country.Brazil))
        self.cal.setGridVisible(False)
        self.cal.setVerticalHeaderFormat(QCalendarWidget.VerticalHeaderFormat.NoVerticalHeader)
        self.cal.setHorizontalHeaderFormat(QCalendarWidget.HorizontalHeaderFormat.SingleLetterDayNames)
        self.cal.setStyleSheet(
            "QCalendarWidget QWidget { background-color: #061826; color: #E6FBFF; alternate-background-color: #082032; }"
            "QCalendarWidget QWidget#qt_calendar_navigationbar { background-color: #041320; border-bottom: 1px solid rgba(0,229,255,0.28); }"
            "QCalendarWidget QToolButton { color: #8FEBFF; background: transparent; border: none; font-size: 11px; font-weight: 700; padding: 3px 8px; }"
            "QCalendarWidget QToolButton:hover { background: rgba(0,229,255,0.18); border-radius: 5px; }"
            "QCalendarWidget QToolButton::menu-indicator { image: none; width: 0px; }"
            "QCalendarWidget QMenu { background-color: #061826; color: #E6FBFF; border: 1px solid rgba(0,229,255,0.35); }"
            "QCalendarWidget QSpinBox { background-color: #061826; color: #00E5FF; border: 1px solid rgba(0,229,255,0.30); border-radius: 4px; font-size: 11px; }"
            "QCalendarWidget QAbstractItemView:enabled { background-color: #051624; color: #DDF8FF; font-size: 11px; selection-background-color: #00B8D4; selection-color: #021018; outline: 0; }"
            "QCalendarWidget QAbstractItemView:disabled { color: #3B5F70; }"
        )
        self.cal.selectionChanged.connect(self._atualizar_selecao)
        self._destacar_hoje(self._hoje_destacado)
        self._atualizar_selecao()
        lay.addWidget(self.cal, 1)

    def _destacar_hoje(self, hoje) -> None:
        from PyQt6.QtGui import QColor, QFont, QTextCharFormat

        if self._hoje_destacado is not None:
            self.cal.setDateTextFormat(self._hoje_destacado, QTextCharFormat())
        fmt = QTextCharFormat()
        fmt.setBackground(QColor(0, 110, 140))
        fmt.setForeground(QColor(255, 255, 255))
        f = QFont()
        f.setBold(True)
        fmt.setFont(f)
        self.cal.setDateTextFormat(hoje, fmt)
        self._hoje_destacado = hoje

    def _atualizar_selecao(self) -> None:
        d = self.cal.selectedDate()
        dia_s = self._DIAS_SEM[d.dayOfWeek() - 1]
        self.lbl_sel.setText(f"Selecionado: {dia_s}, {d.day():02d}/{d.month():02d}/{d.year()}")

    def ir_para_hoje(self) -> None:
        from PyQt6.QtCore import QDate

        hoje = QDate.currentDate()
        if hoje != self._hoje_destacado:
            self._destacar_hoje(hoje)
        self.cal.setSelectedDate(hoje)
        self.cal.showToday()
        self._atualizar_selecao()


class RelogioAnalogicoStark(QWidget):
    """Mostrador analogico minimalista em ciano holografico."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(128, 128)
        self._agora = datetime.datetime.now()

    def atualizar_hora(self, agora: datetime.datetime):
        self._agora = agora
        self.update()

    def paintEvent(self, event):
        from PyQt6.QtCore import QPointF, QRectF, Qt
        from PyQt6.QtGui import QBrush, QColor, QPainter, QPen, QRadialGradient

        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = float(self.width()), float(self.height())
        cx, cy = w / 2.0, h / 2.0
        raio = min(w, h) / 2.0 - 6.0

        halo = QRadialGradient(cx, cy, raio + 4.0)
        halo.setColorAt(0.0, QColor(0, 229, 255, 42))
        halo.setColorAt(0.85, QColor(4, 20, 34, 210))
        halo.setColorAt(1.0, QColor(0, 229, 255, 110))
        p.setPen(QPen(QColor(0, 229, 255, 140), 1.8))
        p.setBrush(QBrush(halo))
        p.drawEllipse(QPointF(cx, cy), raio, raio)

        # Marcadores de 12 horas
        for i in range(12):
            ang = math.radians(i * 30.0 - 90.0)
            r_in = raio - (10.0 if i % 3 == 0 else 6.0)
            r_out = raio - 2.0
            p.setPen(QPen(QColor(0, 229, 255, 220 if i % 3 == 0 else 110), 2.0 if i % 3 == 0 else 1.2))
            p.drawLine(
                QPointF(cx + math.cos(ang) * r_in, cy + math.sin(ang) * r_in),
                QPointF(cx + math.cos(ang) * r_out, cy + math.sin(ang) * r_out),
            )

        ag = self._agora
        # Arco de progresso dos segundos
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(QColor(0, 229, 255, 180), 2.4))
        p.drawArc(
            QRectF(cx - raio + 4, cy - raio + 4, (raio - 4) * 2, (raio - 4) * 2),
            90 * 16,
            -int(ag.second * 6 * 16),
        )

        # Ponteiros
        ang_h = math.radians(((ag.hour % 12) + ag.minute / 60.0) * 30.0 - 90.0)
        ang_m = math.radians((ag.minute + ag.second / 60.0) * 6.0 - 90.0)
        ang_s = math.radians(ag.second * 6.0 - 90.0)

        p.setPen(QPen(QColor("#FFFFFF"), 3.2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.drawLine(QPointF(cx, cy), QPointF(cx + math.cos(ang_h) * (raio * 0.48), cy + math.sin(ang_h) * (raio * 0.48)))

        p.setPen(QPen(QColor("#8FEBFF"), 2.2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.drawLine(QPointF(cx, cy), QPointF(cx + math.cos(ang_m) * (raio * 0.70), cy + math.sin(ang_m) * (raio * 0.70)))

        p.setPen(QPen(QColor("#00E5FF"), 1.3, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.drawLine(QPointF(cx, cy), QPointF(cx + math.cos(ang_s) * (raio * 0.78), cy + math.sin(ang_s) * (raio * 0.78)))

        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("#00E5FF"))
        p.drawEllipse(QPointF(cx, cy), 3.6, 3.6)
        p.end()


class CardHora(QWidget):
    """Card exclusivo para relogio digital + analogico e fusos rapidos."""

    _DIAS_SEM = (
        "Segunda-feira", "Terça-feira", "Quarta-feira",
        "Quinta-feira", "Sexta-feira", "Sábado", "Domingo",
    )
    _MESES = (
        "janeiro", "fevereiro", "março", "abril", "maio", "junho",
        "julho", "agosto", "setembro", "outubro", "novembro", "dezembro",
    )

    def __init__(self):
        super().__init__()
        lay = QHBoxLayout(self)
        lay.setContentsMargins(16, 10, 16, 10)
        lay.setSpacing(18)

        self.analogico = RelogioAnalogicoStark()
        lay.addWidget(self.analogico, 0, Qt.AlignmentFlag.AlignVCenter)

        col = QVBoxLayout()
        col.setSpacing(4)
        col.addStretch(1)

        lbl_tit = QLabel("HORÁRIO LOCAL")
        lbl_tit.setStyleSheet("color: #8FEBFF; font-size: 10px; font-weight: 700; letter-spacing: 1.5px;")
        col.addWidget(lbl_tit)

        self.lbl_hora = QLabel("00:00:00")
        self.lbl_hora.setStyleSheet(
            "color: #00E5FF; font-size: 40px; font-weight: 700; "
            "font-family: 'Consolas', 'SF Mono', 'DejaVu Sans Mono', monospace;"
        )
        col.addWidget(self.lbl_hora)

        self.lbl_data = QLabel("")
        self.lbl_data.setStyleSheet("color: #FFFFFF; font-size: 13px; font-weight: 600;")
        col.addWidget(self.lbl_data)

        self.lbl_meta = QLabel("")
        self.lbl_meta.setStyleSheet("color: #8CAEC0; font-size: 10px;")
        col.addWidget(self.lbl_meta)

        col.addSpacing(6)
        self.lbl_mundial = QLabel("")
        self.lbl_mundial.setWordWrap(True)
        self.lbl_mundial.setStyleSheet(
            "color: #B6E9F5; font-size: 10px; font-weight: 600; "
            "background: rgba(0,229,255,0.08); border: 1px solid rgba(0,229,255,0.20); "
            "border-radius: 8px; padding: 5px 10px;"
        )
        col.addWidget(self.lbl_mundial, 0, Qt.AlignmentFlag.AlignLeft)
        col.addStretch(1)

        lay.addLayout(col, 1)

        self._timer = QTimer(self)
        self._timer.setInterval(1000)
        self._timer.timeout.connect(self._atualizar)
        self._timer.start()
        self._atualizar()

    def _atualizar(self):
        agora_local = datetime.datetime.now().astimezone()
        self.analogico.atualizar_hora(agora_local)
        self.lbl_hora.setText(agora_local.strftime("%H:%M:%S"))
        self.lbl_data.setText(
            f"{self._DIAS_SEM[agora_local.weekday()]}, {agora_local.day} de {self._MESES[agora_local.month - 1]} de {agora_local.year}"
        )
        offset = agora_local.strftime("%z")
        offset_fmt = f"UTC{offset[:3]}:{offset[3:]}" if len(offset) == 5 else "UTC"
        semana = agora_local.isocalendar()[1]
        self.lbl_meta.setText(f"Fuso {offset_fmt}  ·  Semana {semana} do ano")

        utc_now = agora_local.astimezone(datetime.timezone.utc)
        fusos = [f"UTC {utc_now.strftime('%H:%M')}"]
        try:
            from zoneinfo import ZoneInfo
            for nome, zid in (("Lisboa", "Europe/Lisbon"), ("Nova York", "America/New_York")):
                fusos.append(f"{nome} {utc_now.astimezone(ZoneInfo(zid)).strftime('%H:%M')}")
        except Exception:
            pass
        self.lbl_mundial.setText("   ·   ".join(fusos))



class _BarraTempoSolo(QWidget):
    """Barra fina de contagem regressiva no rodape do card individual."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._frac = 1.0
        self._pausada = False
        self.setFixedHeight(3)

    def definir_progresso(self, frac: float, pausada: bool = False):
        self._frac = max(0.0, min(1.0, float(frac)))
        self._pausada = bool(pausada)
        self.update()

    def paintEvent(self, event):
        from PyQt6.QtCore import QRectF
        from PyQt6.QtGui import QColor, QPainter

        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w = float(self.width())
        h = float(self.height())
        p.fillRect(QRectF(0, 0, w, h), QColor(0, 229, 255, 28))
        cor = QColor(252, 211, 77, 210) if self._pausada else QColor(0, 229, 255, 230)
        p.fillRect(QRectF(0, 0, w * self._frac, h), cor)
        p.end()


class JanelaCardIndividual(QWidget):
    """Exibe um unico card por pergunta de voz com duracao propria e pausa ao passar o mouse."""

    fechar_pedido = pyqtSignal()
    expandir_pedido = pyqtSignal()
    tempo_esgotado = pyqtSignal()

    def __init__(self, dono):
        super().__init__(None)
        self._dono = dono
        self._indice = -1
        self._card_atual = None
        self._duracao_total = 12.0
        self._restante = 12.0
        self._ultimo_tick = 0.0
        self._esteve_pausado = False
        self._largura_base = 520
        self._altura_base = 260

        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setStyleSheet("QLabel { color: #FFFFFF; font-family: 'Segoe UI', sans-serif; }")

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)

        self.moldura = PainelVidroHolo(self)
        outer.addWidget(self.moldura)

        raiz = QVBoxLayout(self.moldura)
        raiz.setContentsMargins(14, 10, 14, 10)
        raiz.setSpacing(6)

        topo = QHBoxLayout()
        topo.setContentsMargins(0, 0, 0, 0)
        topo.setSpacing(6)
        self.lbl_cab = QLabel("● STARK // MODULO")
        self.lbl_cab.setStyleSheet("color: #00E5FF; font-size: 10px; font-weight: 700; letter-spacing: 1px;")
        topo.addWidget(self.lbl_cab)
        topo.addStretch(1)

        btn_todos = QPushButton("☰ Todos")
        btn_todos.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_todos.setStyleSheet(
            "QPushButton { background: rgba(0,229,255,0.12); color: #C8F3FF; "
            "border: 1px solid rgba(0,229,255,0.32); border-radius: 9px; "
            "font-size: 10px; font-weight: 700; padding: 2px 9px; }"
            "QPushButton:hover { background: rgba(0,229,255,0.28); color: #FFFFFF; }"
        )
        btn_todos.clicked.connect(self.expandir_pedido.emit)
        topo.addWidget(btn_todos)

        btn_fechar = QPushButton("× Fechar")
        btn_fechar.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_fechar.setStyleSheet(
            "QPushButton { background: rgba(255,92,119,0.12); color: #FFD0D8; "
            "border: 1px solid rgba(255,92,119,0.35); border-radius: 9px; "
            "font-size: 10px; font-weight: 700; padding: 2px 9px; }"
            "QPushButton:hover { background: rgba(255,92,119,0.30); color: #FFFFFF; }"
        )
        btn_fechar.clicked.connect(self.fechar_pedido.emit)
        topo.addWidget(btn_fechar)
        raiz.addLayout(topo)

        self.lbl_contexto = QLabel("")
        self.lbl_contexto.setWordWrap(True)
        self.lbl_contexto.setStyleSheet(
            "color: #8FEBFF; font-size: 11px; font-weight: 600; "
            "background: rgba(0, 229, 255, 0.10); border: 1px solid rgba(0, 229, 255, 0.25); "
            "border-radius: 8px; padding: 4px 10px;"
        )
        self.lbl_contexto.hide()
        raiz.addWidget(self.lbl_contexto)

        self._area_card = QWidget()
        self._area_card.setStyleSheet("background: transparent; border: none;")
        self._lay_card = QVBoxLayout(self._area_card)
        self._lay_card.setContentsMargins(0, 0, 0, 0)
        self._lay_card.setSpacing(0)
        raiz.addWidget(self._area_card, 1)

        self._barra_tempo = _BarraTempoSolo(self.moldura)
        raiz.addWidget(self._barra_tempo)

        self._timer_tempo = QTimer(self)
        self._timer_tempo.setInterval(100)
        self._timer_tempo.timeout.connect(self._tick_tempo)

    def _aplicar_dimensoes(self):
        extra = 38 if self.lbl_contexto.isVisible() else 0
        self.setFixedSize(self._largura_base, self._altura_base + extra)

    def definir_contexto(self, texto: str = ""):
        t = (texto or "").strip()
        if t:
            self.lbl_contexto.setText(t[:220])
            if not self.lbl_contexto.isVisible():
                self.lbl_contexto.show()
                self._aplicar_dimensoes()
        elif self.lbl_contexto.isVisible():
            self.lbl_contexto.hide()
            self._aplicar_dimensoes()

    def definir_card(self, indice: int, rotulo: str, card: QWidget, duracao: float, largura: int, altura_corpo: int):
        self._indice = int(indice)
        self._card_atual = card
        self._duracao_total = max(4.0, float(duracao))
        self._restante = self._duracao_total
        self._ultimo_tick = time.monotonic()
        self._esteve_pausado = False
        self._largura_base = int(largura)
        self._altura_base = int(altura_corpo) + 46
        self.lbl_cab.setText(f"● STARK // {rotulo.upper()}")
        self._lay_card.addWidget(card)
        card.show()
        self._barra_tempo.definir_progresso(1.0, False)
        self._aplicar_dimensoes()
        self._timer_tempo.start()

    def renovar_duracao(self, duracao: float):
        self._duracao_total = max(4.0, float(duracao))
        self._restante = self._duracao_total
        self._ultimo_tick = time.monotonic()
        self._barra_tempo.definir_progresso(1.0, False)
        if not self._timer_tempo.isActive():
            self._timer_tempo.start()

    def soltar_card(self):
        self._timer_tempo.stop()
        self.lbl_contexto.hide()
        idx = self._indice
        card = self._card_atual
        if card is not None:
            self._lay_card.removeWidget(card)
        self._indice = -1
        self._card_atual = None
        return idx, card

    def _tick_tempo(self):
        if not self.isVisible() or self._card_atual is None:
            self._timer_tempo.stop()
            return
        agora = time.monotonic()
        dt = max(0.0, min(0.5, agora - self._ultimo_tick))
        self._ultimo_tick = agora

        pausado = (
            self.underMouse()
            or QApplication.activeModalWidget() is not None
            or QApplication.activePopupWidget() is not None
        )
        if pausado:
            self._esteve_pausado = True
            self._barra_tempo.definir_progresso(self._restante / max(1.0, self._duracao_total), True)
            return
        if self._esteve_pausado:
            self._esteve_pausado = False
            self._restante = max(self._restante, 3.0)

        self._restante -= dt
        self._barra_tempo.definir_progresso(self._restante / max(1.0, self._duracao_total), False)
        if self._restante <= 0.0:
            self._timer_tempo.stop()
            self.tempo_esgotado.emit()

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Escape:
            self.fechar_pedido.emit()
            event.accept()
            return
        super().keyPressEvent(event)


class JanelaPopupMenu(QWidget):
    """Janela independente do menu holografico (12 abas em grade 6x2 sem aperto)."""

    def __init__(self, dono, largura: int, altura_corpo: int):
        super().__init__(None)
        self._dono = dono
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setStyleSheet("QLabel { color: #FFFFFF; font-family: 'Segoe UI', sans-serif; }")

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)

        self.moldura = PainelVidroHolo(self)
        outer.addWidget(self.moldura)

        menu_lay = QVBoxLayout(self.moldura)
        menu_lay.setContentsMargins(14, 10, 14, 12)
        menu_lay.setSpacing(7)

        btn_fechar = QPushButton("× Fechar")
        btn_fechar.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_fechar.setStyleSheet(
            "QPushButton { background: rgba(255,92,119,0.12); color: #FFD0D8; "
            "border: 1px solid rgba(255,92,119,0.35); border-radius: 10px; "
            "font-size: 10px; font-weight: 700; padding: 2px 10px; }"
            "QPushButton:hover { background: rgba(255,92,119,0.30); color: #FFFFFF; }"
        )
        btn_fechar.clicked.connect(self._dono.alternar_expansao)

        barra_topo = QHBoxLayout()
        barra_topo.setContentsMargins(0, 0, 0, 0)
        barra_topo.setSpacing(6)
        lbl_cab = QLabel("STARK // MODULOS")
        lbl_cab.setStyleSheet("color: rgba(143,235,255,0.65); font-size: 10px; font-weight: 700; letter-spacing: 1px;")
        barra_topo.addWidget(lbl_cab)
        barra_topo.addStretch(1)
        barra_topo.addWidget(btn_fechar)
        menu_lay.addLayout(barra_topo)

        self.lbl_contexto = QLabel("")
        self.lbl_contexto.setWordWrap(True)
        self.lbl_contexto.setStyleSheet(
            "color: #8FEBFF; font-size: 11px; font-weight: 600; "
            "background: rgba(0, 229, 255, 0.10); border: 1px solid rgba(0, 229, 255, 0.25); "
            "border-radius: 8px; padding: 4px 10px;"
        )
        self.lbl_contexto.hide()
        menu_lay.addWidget(self.lbl_contexto)

        grade_abas = QGridLayout()
        grade_abas.setContentsMargins(0, 0, 0, 0)
        grade_abas.setHorizontalSpacing(5)
        grade_abas.setVerticalSpacing(5)

        self.botoes_aba = []
        for i, rotulo in enumerate(PAGINAS):
            btn = QPushButton(rotulo)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.clicked.connect(lambda _c=False, idx=i: self._dono.ir_para_pagina(idx))
            linha = i // 6
            coluna = i % 6
            grade_abas.addWidget(btn, linha, coluna)
            self.botoes_aba.append(btn)
        menu_lay.addLayout(grade_abas)

        self.card_midia = CardMidia()
        self.card_clima = CardClima()
        self.card_noticias = CardNoticias()
        self.card_pc = CardMeuPC()
        self.card_redes = CardRedes()
        self.card_apps = CardApps()
        self.card_casa = CardCasa()
        self.card_localizacao = CardLocalizacaoExata(self._dono._buscar_localizacao_async)
        self.card_bloqueio = CardBloqueio(
            self._dono.ativar_bloqueio,
            self._dono.desbloquear_bloqueio,
            lambda: bool(self._dono.tela_bloqueio.isVisible()) if getattr(self._dono, "tela_bloqueio", None) is not None else False,
        )
        self.card_painel = CardPainel(self._dono.ir_para_pagina)
        self.card_calendario = CardCalendario()
        self.card_hora = CardHora()

        self.stack = QStackedWidget()
        self.stack.setStyleSheet("QStackedWidget { background: transparent; border: none; }")
        self._cards_lista = [
            self.card_midia,        # 0
            self.card_clima,        # 1
            self.card_noticias,     # 2
            self.card_pc,           # 3
            self.card_redes,        # 4
            self.card_apps,         # 5
            self.card_casa,         # 6
            self.card_localizacao,  # 7
            self.card_bloqueio,     # 8
            self.card_painel,       # 9
            self.card_calendario,   # 10
            self.card_hora,         # 11
        ]
        self._slots_card = []
        for card in self._cards_lista:
            slot = QWidget()
            slot.setStyleSheet("background: transparent; border: none;")
            s_lay = QVBoxLayout(slot)
            s_lay.setContentsMargins(0, 0, 0, 0)
            s_lay.setSpacing(0)
            s_lay.addWidget(card)
            self.stack.addWidget(slot)
            self._slots_card.append(slot)
        menu_lay.addWidget(self.stack, 1)

        self.setFixedWidth(largura)
        self._altura_base = altura_corpo + 140
        self.setFixedHeight(self._altura_base)

    def extrair_card(self, indice: int):
        if not (0 <= indice < len(self._cards_lista)):
            return None
        card = self._cards_lista[indice]
        slot_lay = self._slots_card[indice].layout()
        if slot_lay is not None:
            slot_lay.removeWidget(card)
        return card

    def devolver_card(self, indice: int, card) -> None:
        if card is None or not (0 <= indice < len(self._slots_card)):
            return
        slot_lay = self._slots_card[indice].layout()
        if slot_lay is not None and card.parentWidget() is not self._slots_card[indice]:
            slot_lay.addWidget(card)
            card.show()

    def definir_contexto(self, texto: str = ""):
        t = (texto or "").strip()
        if t:
            self.lbl_contexto.setText(t[:200])
            self.lbl_contexto.show()
            self.setFixedHeight(self._altura_base + 40)
        else:
            self.lbl_contexto.hide()
            self.setFixedHeight(self._altura_base)

    def atualizar_abas(self, indice_atual: int):
        for i, btn in enumerate(self.botoes_aba):
            if i == indice_atual:
                btn.setStyleSheet(
                    "QPushButton { background: rgba(0,229,255,0.26); color: #FFFFFF; border: 1px solid #00E5FF; "
                    "border-radius: 9px; font-size: 10px; font-weight: 700; padding: 4px 4px; }"
                )
            else:
                btn.setStyleSheet(
                    "QPushButton { background: rgba(255,255,255,0.05); color: rgba(205,236,248,0.82); "
                    "border: 1px solid rgba(0,229,255,0.20); border-radius: 9px; font-size: 10px; font-weight: 600; padding: 4px 4px; }"
                    "QPushButton:hover { background: rgba(0,229,255,0.14); color: #FFFFFF; }"
                )

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Escape:
            self._dono._fechar_menu()
            event.accept()
            return
        super().keyPressEvent(event)

    def verificar_atualizacao_manual(self):
        return self._dono.verificar_atualizacao_manual()

    def alternar_expansao(self):
        return self._dono.alternar_expansao()

    def ir_para_pagina(self, indice):
        return self._dono.ir_para_pagina(indice)

    def mudar_pagina(self, delta):
        return self._dono.mudar_pagina(delta)



class IlhaStarkV2(QWidget):
    """Holograma fixo no topo + janelas independentes + Clima, Noticias, Localizacao, Calendario e Hora."""

    _localizacao_pronta = pyqtSignal(str, str, object)

    def __init__(self):
        super().__init__()
        self.expandida = False
        self.indice_atual = 0
        self._info_visivel = False
        self._posicao_fixa = True

        self._largura_holo = 112
        self._altura_holo = 108
        self._largura_info = 420
        self._largura_menu = 680
        self._altura_menu_corpo = 260

        _pasta_holo = PASTA_DADOS_STARK
        self._estado_arquivo = _pasta_holo / "estado_holo.json"
        self._ultimo_stat_holo = (0, -1)
        self._ultimo_ts_leitura_holo = 0.0
        self._holo_inicializado = False
        self._ultimo_mtime_ns = 0
        self._ultimo_seq = -1
        self._ultimo_rota_seq = -1
        self._ultimo_bloqueio_seq = -1
        self._ultimo_ts_externo = 0.0
        self._info_expira_em = 0.0
        self._estado_demo_ate = 0.0
        self._estava_falando_mic = False
        self._pensando_ate_mic = 0.0
        self._painel_dinamico = ""
        self._buscando_loc = False
        self._solo_visivel = False
        self._solo_indice = -1
        self._ultimo_solo_ts = 0.0
        self._estado_externo_atual = "ocioso"
        self._chat_ultimo_fala_ts = 0.0
        self._contexto_menu_eh_fala = False
        self._contexto_solo_eh_fala = False

        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setFixedSize(self._largura_holo, self._altura_holo)

        layout_raiz = QVBoxLayout(self)
        layout_raiz.setContentsMargins(0, 0, 0, 0)
        layout_raiz.setSpacing(0)
        layout_raiz.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self.holograma = HologramaStark(tamanho=96)
        self.olhos = self.holograma
        self.holograma.clicado.connect(self.alternar_expansao)
        self.holograma.arrastado.connect(self._ao_arrastar_holograma)
        layout_raiz.addWidget(self.holograma, 0, Qt.AlignmentFlag.AlignCenter)

        self._centralizar_no_topo()

        self.janela_info = PainelInfoHolograma()
        self.janela_info.fechar_pedido.connect(self._esconder_info)
        self.janela_info.hide()

        self.janela_menu = JanelaPopupMenu(self, self._largura_menu, self._altura_menu_corpo)
        self.janela_card_solo = JanelaCardIndividual(self)
        self.janela_card_solo.fechar_pedido.connect(self._fechar_card_solo)
        self.janela_card_solo.expandir_pedido.connect(self._expandir_do_solo)
        self.janela_card_solo.tempo_esgotado.connect(self._fechar_card_solo)
        self.janela_menu.hide()

        self.tela_bloqueio = TelaBloqueioHolografica()
        self.tela_bloqueio.desbloqueado.connect(self._ao_desbloquear_trava)
        self.tela_bloqueio.desbloqueado.connect(lambda: self.holograma.definir_bloqueado(False))

        self.stack = self.janela_menu.stack
        self.card_painel = self.janela_menu.card_painel

        self._anim_menu = QPropertyAnimation(self.janela_menu, b"windowOpacity")
        self._anim_menu.setDuration(140)
        self._anim_menu.setEasingCurve(QEasingCurve.Type.OutCubic)

        self._anim_info = QPropertyAnimation(self.janela_info, b"windowOpacity")
        self._anim_info.setDuration(140)
        self._anim_info.setEasingCurve(QEasingCurve.Type.OutCubic)

        self._localizacao_pronta.connect(self._ao_receber_localizacao)
        self.janela_menu.atualizar_abas(self.indice_atual)

        self.timer_estado_voz = QTimer(self)
        self.timer_estado_voz.timeout.connect(self._sincronizar_estado_holograma)
        self.timer_estado_voz.start(110)

        self.timer_info_viva = QTimer(self)
        self.timer_info_viva.timeout.connect(self._atualizar_info_dinamica)
        self.timer_info_viva.start(1000)

        _app_inst = QApplication.instance()
        if _app_inst is not None:
            _app_inst.aboutToQuit.connect(self._encerrar_janelas)

        self.verificador = VerificadorAtualizacao()
        self.verificador.atualizacao_encontrada.connect(self._ao_encontrar_atualizacao)
        self.verificador.sem_atualizacao.connect(self._ao_estar_atualizado)
        QTimer.singleShot(3000, self.verificador.iniciar)

    def _encerrar_janelas(self):
        self._fechar_card_solo()
        self.holograma.parar()
        self.janela_info.close()
        self.janela_menu.close()
        self.tela_bloqueio.encerrar_forca()

    def closeEvent(self, event):
        self._encerrar_janelas()
        super().closeEvent(event)

    def ativar_bloqueio(self):
        if self.tela_bloqueio.isVisible():
            self.tela_bloqueio.raise_()
            return
        if not _tem_senha_bloqueio():
            self._abrir_aba_direta(8, "Defina uma senha de pelo menos 4 caracteres antes de ativar a trava.")
            return
        self._fechar_menu()
        self._fechar_card_solo()
        self._esconder_info()
        self.holograma.definir_bloqueado(True)
        self.tela_bloqueio.ativar()
        if hasattr(self.janela_menu, "card_bloqueio"):
            self.janela_menu.card_bloqueio.atualizar_status()
        if _bloquear_windows_junto() and sys.platform == "win32":
            QTimer.singleShot(250, _bloquear_workstation_so)

    def desbloquear_bloqueio(self):
        if self.tela_bloqueio.isVisible():
            self.tela_bloqueio.desbloquear_remoto()
        else:
            self._ao_desbloquear_trava()

    def _ao_desbloquear_trava(self):
        self.holograma.definir_bloqueado(False)
        if hasattr(self.janela_menu, "card_bloqueio"):
            self.janela_menu.card_bloqueio.atualizar_status()


    def _centralizar_no_topo(self):
        tela_geo = QApplication.primaryScreen().availableGeometry()
        x = tela_geo.center().x() - self._largura_holo // 2
        y = tela_geo.top() + 8
        self.move(x, y)

    def _posicionar_abaixo_do_holo(self, janela: QWidget, largura: int, altura: int):
        tela_geo = QApplication.primaryScreen().availableGeometry()
        holo_geo = self.geometry()
        cx = holo_geo.center().x()
        x = max(tela_geo.left() + 8, min(cx - largura // 2, tela_geo.right() - largura - 8))
        y = min(holo_geo.bottom() + 6, tela_geo.bottom() - altura - 8)
        janela.setGeometry(x, y, largura, altura)

    def _mostrar_com_fade(self, janela: QWidget, anim: QPropertyAnimation):
        if janela.isVisible():
            janela.setWindowOpacity(1.0)
            janela.raise_()
            return
        anim.stop()
        janela.setWindowOpacity(0.0)
        janela.show()
        janela.raise_()
        anim.setStartValue(0.0)
        anim.setEndValue(1.0)
        anim.start()

    def _normalizar_texto(self, texto: str) -> str:
        import unicodedata
        base = unicodedata.normalize("NFKD", str(texto or ""))
        return "".join(ch for ch in base if not unicodedata.combining(ch)).lower().strip()

    @staticmethod
    def _tem_padrao(texto: str, padroes: tuple[str, ...]) -> bool:
        for pat in padroes:
            if re.search(pat, texto):
                return True
        return False

    def _detectar_categoria_noticia(self, texto: str) -> str:
        t = self._normalizar_texto(texto)
        if self._tem_padrao(t, (
            r"\btech\b", r"\btecnologia\b", r"\binteligencia artificial\b", r"\bia\b",
            r"\bsoftware\b", r"\bprogramacao\b", r"\bcelular(?:es)?\b", r"\bhardware\b",
            r"\bciencia\b", r"\bgadgets?\b", r"\bapple\b", r"\bgoogle\b", r"\bmicrosoft\b",
            r"\bstartup(?:s)?\b", r"\binformatica\b",
        )):
            return "tech"
        if self._tem_padrao(t, (
            r"\besportes?\b", r"\bfutebol\b", r"\bflamengo\b", r"\bchampions\b",
            r"\bbrasileirao\b", r"\bselecao\b", r"\bcopa\b", r"\bnba\b", r"\bufc\b",
            r"\bformula\s*1\b", r"\bf1\b", r"\btenis\b", r"\bvolei\b", r"\bbasquete\b",
            r"\bgol(?:s)?\b", r"\bjogo(?:s)?\b",
        )):
            return "esportes"
        return "geral"

    def _rotear_intencao(self, pergunta: str = "", ferramenta: str = "", painel: str = "", aba: str = ""):
        aba_n = self._normalizar_texto(aba)
        painel_n = self._normalizar_texto(painel)
        ferr_n = self._normalizar_texto(ferramenta)
        texto = self._normalizar_texto(f"{ferramenta} {pergunta}")

        mapa_abas = {
            "midia": 0, "media": 0, "musica": 0, "som": 0, "audio": 0, "spotify": 0, "player": 0,
            "clima": 1, "tempo": 1, "previsao": 1, "temperatura": 1,
            "noticia": 2, "noticias": 2, "manchete": 2, "manchetes": 2, "jornal": 2, "novidades": 2,
            "pc": 3, "meu pc": 3, "meu_pc": 3, "computador": 3, "otimizacao": 3, "diagnostico": 3, "hardware": 3, "cpu": 3, "ram": 3,
            "redes": 4, "rede": 4, "rede social": 4, "redes sociais": 4, "social": 4,
            "instagram": 4, "insta": 4, "tiktok": 4, "whatsapp": 4, "zap": 4, "youtube": 4,
            "twitter": 4, "x": 4, "facebook": 4, "discord": 4, "telegram": 4, "linkedin": 4,
            "twitch": 4, "reddit": 4, "threads": 4, "pinterest": 4,
            "app": 5, "apps": 5, "aplicativo": 5, "aplicativos": 5, "programa": 5, "programas": 5,
            "netflix": 5, "disney": 5, "disney+": 5, "prime video": 5, "globoplay": 5,
            "crunchyroll": 5, "paramount": 5, "hbo": 5, "max": 5, "google play": 5, "play store": 5, "catalogo": 5,
            "casa": 6, "hub": 6, "alexa": 6, "smart home": 6, "dispositivos": 6, "aparelhos": 6,
            "localizacao": 7, "local": 7, "mapa": 7, "gps": 7, "ip": 7, "onde estou": 7, "olho_3d": 7,
            "bloqueio": 8, "trava": 8, "lock": 8, "seguranca": 8, "senha": 8,
            "sistema": 9, "config": 9, "configuracao": 9, "configuracoes": 9, "atualizacao": 9, "update": 9, "api": 9, "voz": 9,
            "calendario": 10, "agenda": 10, "data": 10, "feriados": 10,
            "hora": 11, "horas": 11, "horario": 11, "relogio": 11, "fuso": 11,
        }
        if aba_n in ("localizacao", "local", "gps", "ip", "mapa", "olho_3d"):
            return ("acao", "localizacao")
        if aba_n in mapa_abas:
            return ("aba", mapa_abas[aba_n])

        if painel_n in ("hora", "horas", "horario", "relogio", "fuso"):
            return ("aba", 11)
        if painel_n in ("calendario", "agenda", "data", "feriados"):
            return ("aba", 10)
        if painel_n in ("localizacao", "local", "gps", "ip", "mapa", "olho_3d"):
            return ("acao", "localizacao")
        if painel_n in mapa_abas:
            return ("aba", mapa_abas[painel_n])

        if ferr_n:
            if any(k in ferr_n for k in ("bloquear", "travar", "lock_workstation", "lock_screen", "lock_pc")):
                return ("acao", "bloquear")
            if any(k in ferr_n for k in ("localiza", "endereco_ip", "gps", "olho", "globo", "buscar_cep", "onde_estou")):
                return ("acao", "localizacao")
            if any(k in ferr_n for k in ("otimizar", "diagnosticar", "limpar_temporarios", "saude_do_pc", "uso_de_disco", "processos_pesados", "info_do_sistema")):
                return ("aba", 3)
            if any(k in ferr_n for k in ("clima", "previsao", "chuva", "tempo_", "qualidade_do_ar", "nascer_do_sol")):
                return ("aba", 1)
            if any(k in ferr_n for k in ("noticia", "manchete", "rss", "news")):
                return ("aba", 2)
            if any(k in ferr_n for k in ("horario_em_outra_cidade", "current_time", "hora", "horario", "relog")):
                return ("aba", 11)
            if any(k in ferr_n for k in ("calend", "dia_da_semana", "dias_ate", "agenda", "data_atual", "feriado", "lembrete")):
                return ("aba", 10)
            if any(k in ferr_n for k in ("musica", "volume", "spotify", "midia", "mutar", "tocar_")):
                return ("aba", 0)
            if any(k in ferr_n for k in ("open_app", "close_app", "list_open_apps", "programa", "aplicativo")):
                return ("aba", 5)
            if any(k in ferr_n for k in ("alexa", "aparelho", "casa", "hub", "smart_home")):
                return ("aba", 6)
            if any(k in ferr_n for k in ("atualiza", "config", "api", "voz", "ouvir_pc")):
                return ("aba", 9)

        if not texto:
            return (None, None)

        # 0) Saudacao (bom dia / boa tarde / boa noite) -> sequencia Hora -> Clima -> Noticias
        if ferr_n in ("bom_dia", "rotina_bom_dia", "rotina_boa_noite", "rotina_boa_tarde") or self._tem_padrao(texto, (
            r"\bbom dia\b", r"\bboa tarde\b", r"\bboa noite\b",
        )):
            return ("acao", "briefing")

        # 1) Localizacao (prioridade quando ha GPS/IP/endereco/onde estou)
        if self._tem_padrao(texto, (
            r"\blocalizacao\b", r"\bonde (?:eu )?(?:estou|to)\b", r"\bminha cidade\b",
            r"\bmeu bairro\b", r"\bmeu endereco\b", r"\b(?:qual (?:e o |o )?)?meu ip\b",
            r"\bendereco ip\b", r"\bcoordenadas?\b", r"\blatitude\b", r"\blongitude\b",
            r"\bgps\b", r"\bem que (?:cidade|bairro|estado|pais)\b", r"\bmeu local\b",
            r"\babrir mapa\b", r"\bmeu mapa\b", r"\bolho de deus\b", r"\bolho 3d\b",
            r"\bsatelite\b", r"\bglobo\b", r"\biss\b", r"\bmapa\b",
        )):
            return ("acao", "localizacao")

        # 2) Regras ordenadas para evitar conflitos ("pc travando" -> Meu PC, "temperatura do pc" -> Meu PC, "pausa youtube" -> Midia)
        regras = (
            # 3: Meu PC
            ((
                r"\botimiz\w*", r"\bdiagnost\w*", r"\bdesempenho\b", r"\bmeu pc\b",
                r"\bcomputador\b", r"\bnotebook\b", r"\bmaquina\b", r"\bcpu\b",
                r"\bprocessador\b", r"\bmemoria ram\b", r"\buso de ram\b", r"\bram\b",
                r"\bmemoria do pc\b", r"\bdisco\b", r"\bssd\b", r"\bhd\b", r"\bespaco livre\b",
                r"\barmazenamento\b", r"\btemperatura do pc\b", r"\btemperatura da cpu\b",
                r"\bpc (?:esta |ta )?(?:quente|lento|travando)\b", r"\b(?:esta |ta )?travando\b",
                r"\besquentando\b", r"\blento\b", r"\bgpu\b", r"\bplaca de video\b",
                r"\bprocessos pesados\b", r"\bgerenciador de tarefas\b", r"\blimpar temporarios\b",
                r"\blimpar (?:o )?pc\b", r"\bsaude do pc\b", r"\bbateria\b", r"\bpc\b",
            ), ("aba", 3)),
            # 8: Bloqueio (card/configuracao/senha)
            ((
                r"\btrava de bloqueio\b", r"\btela de bloqueio\b", r"\bmenu de bloqueio\b",
                r"\bcard (?:de )?bloqueio\b", r"\btrava stark\b", r"\bsenha de bloqueio\b",
                r"\bdesativar trava\b", r"\biniciar (?:o pc )?(?:ja )?bloqueado\b",
                r"\bbloquear (?:a )?tela\b", r"\bbloquear o pc\b", r"\bbloqueio\b",
                r"\bdesbloquear\b", r"\bwin\s*\+\s*l\b", r"\balterar senha\b", r"\btrocar senha\b",
                r"\bdefinir senha\b", r"\bcadeado\b", r"\block\b",
            ), ("aba", 8)),
            # 6: Casa inteligente
            ((
                r"\bcontrolador de casa\b", r"\bcasa inteligente\b", r"\bsmart home\b",
                r"\balexa\b", r"\becho\b", r"\bluz(?:es)?\b", r"\blampadas?\b", r"\babajur\b",
                r"\btomadas?\b", r"\binterruptor\w*", r"\bar condicionado\b", r"\bventilador\b",
                r"\baparelhos?\b", r"\bdispositivos?\b", r"\bhub casa\b", r"\bautomacao\b",
                r"\bquarto\b", r"\bsala\b", r"\bcozinha\b", r"\btv\b", r"\btelevisao\b",
                r"\bcasa\b",
            ), ("aba", 6)),
            # 2: Noticias
            ((
                r"\bnoticias?\b", r"\bmanchetes?\b", r"\bjornal\b", r"\bg1\b",
                r"\bultimas noticias\b", r"\bprincipais noticias\b", r"\bnovidades de hoje\b",
                r"\bnovidades do dia\b", r"\bnovidades\b", r"\bo que aconteceu hoje\b",
                r"\bo que (?:ta|esta) acontecendo\b", r"\bo que (?:ta|esta) rolando\b",
                r"\bresumo (?:de|das) noticias\b", r"\bresumo do dia\b", r"\bdestaques do dia\b",
                r"\bfatos do dia\b", r"\btech news\b", r"\bfeed\b",
            ), ("aba", 2)),
            # 0: Midia (comandos de reproducao e volume antes de Redes para "pausar youtube" cair aqui)
            ((
                r"\bmusicas?\b", r"\bmidia\b", r"\bmedia\b", r"\bspotify\b", r"\bdeezer\b",
                r"\bsoundcloud\b", r"\byoutube music\b", r"\bvlc\b", r"\btocando\b",
                r"\bpaus(?:e|ar|a)\b", r"\bdespaus(?:ar|a)\b", r"\bplay\b", r"\bretomar\b",
                r"\breproduzir\b", r"\bproxima (?:musica|faixa)\b", r"\b(?:musica|faixa) anterior\b",
                r"\bpular (?:a )?(?:musica|faixa)\b", r"\bvoltar (?:a )?(?:musica|faixa)\b",
                r"\b(?:aumentar?|abaixar?|diminuir?|subir|baixar?) (?:o )?volume\b",
                r"\bvolume\b", r"\bmutar?\b", r"\bdesmutar?\b", r"\bmudo\b", r"\bsilenciar\b",
                r"\bsom\b", r"\baudio\b", r"\bplaylist\b", r"\bfaixa\b", r"\balbum\b", r"\bartista\b",
            ), ("aba", 0)),
            # 5: Apps / Catalogo / Streaming
            ((
                r"\bmeus apps\b", r"\blista de apps\b", r"\babrir app\b", r"\babrir programa\b",
                r"\bgerenciar apps\b", r"\baplicativos?\b", r"\bprogramas?\b", r"\bapps?\b",
                r"\bcatalogo(?: de apps)?\b", r"\binstalar app\b", r"\bnetflix\b", r"\bdisney\b",
                r"\bprime video\b", r"\bgloboplay\b", r"\bcrunchyroll\b", r"\bparamount\b",
                r"\bhbo\b", r"\bgoogle play\b", r"\bplay store\b", r"\bsteam\b", r"\bepic games\b",
                r"\bvs ?code\b", r"\bobsidian\b", r"\bfigma\b", r"\bcanva\b", r"\bchrome\b",
                r"\bvivaldi\b", r"\bedge\b",
            ), ("aba", 5)),
            # 4: Redes Sociais
            ((
                r"\bredes? socia(?:l|is)\b", r"\bminhas redes\b", r"\bvincular rede\b",
                r"\binstagram\b", r"\binsta\b", r"\btiktok\b", r"\bwhatsapp\b", r"\bzap\b",
                r"\byoutube\b", r"\btwitter\b", r"\bfacebook\b", r"\bdiscord\b", r"\btelegram\b",
                r"\blinkedin\b", r"\btwitch\b", r"\breddit\b", r"\bthreads\b", r"\bpinterest\b",
                r"\bredes?\b",
            ), ("aba", 4)),
            # 1: Clima
            ((
                r"\bclima\b", r"\bprevisao(?: do tempo)?\b", r"\bmeteorologia\b",
                r"\bvai chover\b", r"\b(?:ta|esta) chovendo\b", r"\bchuva\b", r"\btempestade\b",
                r"\btemperatura\b", r"\bumidade\b", r"\bsensacao termica\b", r"\bcalor\b",
                r"\bfrio\b", r"\bvento\b", r"\bnublado\b", r"\bsol\b", r"\bguarda[- ]chuva\b",
                r"\bquantos graus\b", r"\bgraus\b", r"\btempo (?:hoje|agora|amanha)\b",
                r"\bcomo (?:ta|esta) o tempo\b", r"\bqual o tempo\b",
            ), ("aba", 1)),
            # 11: Hora
            ((
                r"\bque horas?\b", r"\bqual (?:e )?a hora\b", r"\bqual hora\b",
                r"\bme (?:diz|diga|fala|informe) as horas\b", r"\bhora certa\b", r"\bhora atual\b",
                r"\bhora agora\b", r"\bhoras?\b", r"\bhorario(?:s| atual| em)?\b", r"\brelogio\b",
                r"\bfuso(?: horario)?\b", r"\bagora sao\b", r"\btime\b",
            ), ("aba", 11)),
            # 10: Calendario
            ((
                r"\bque dia\b", r"\bdia e hoje\b", r"\bdia de hoje\b", r"\bqual (?:e )?o dia\b",
                r"\bqual (?:e )?a data\b", r"\bdata de hoje\b", r"\bdata atual\b",
                r"\bdia da semana\b", r"\bque mes\b", r"\bque ano\b", r"\bcalendario\b",
                r"\bagenda\b", r"\bferiados?\b", r"\bcompromissos?\b", r"\blembretes?\b",
                r"\beventos?\b", r"\bquantos dias\b", r"\bdias ate\b", r"\bsemana do ano\b",
                r"\bdata\b",
            ), ("aba", 10)),
            # 9: Sistema / Configuracoes / Voz / Atualizacoes
            ((
                r"\batualiz\w*", r"\bupdate\b", r"\bnova versao\b", r"\bqual versao\b",
                r"\bchave (?:de )?api\b", r"\bconfigurar api\b", r"\bconfiguracoes?\b",
                r"\bconfig\b", r"\bajustes?\b", r"\bpreferencias?\b", r"\bativar voz\b",
                r"\bparar voz\b", r"\bmutar microfone\b", r"\bouvir(?: o)? pc\b",
                r"\biniciar com o pc\b", r"\bautostart\b", r"\binicializacao\b",
                r"\bprovedor\b", r"\bgemini\b", r"\bollama\b", r"\belevenlabs\b",
                r"\bsistema\b", r"\bvoz\b",
            ), ("aba", 9)),
        )
        for padroes, destino in regras:
            if self._tem_padrao(texto, padroes):
                return destino

        return (None, None)


    _CONFIG_CARDS_SOLO = {
        0: (560, 282, 16.0),   # Midia
        1: (600, 265, 14.0),   # Clima
        2: (560, 285, 32.0),   # Noticias
        3: (580, 260, 15.0),   # Meu PC
        4: (620, 290, 20.0),   # Redes
        5: (630, 320, 22.0),   # Apps
        6: (540, 270, 18.0),   # Casa
        7: (600, 270, 20.0),   # Localizacao
        8: (560, 285, 15.0),   # Bloqueio
        9: (580, 265, 16.0),   # Sistema
        10: (460, 275, 16.0),  # Calendario
        11: (490, 215, 12.0),   # Hora
    }

    def _refrescar_card_aba(self, indice: int):
        try:
            if indice == 1 and hasattr(self.janela_menu.card_clima, "atualizar_clima"):
                self.janela_menu.card_clima.atualizar_clima()
            elif indice == 2 and hasattr(self.janela_menu, "card_noticias"):
                self.janela_menu.card_noticias.garantir_atualizado()
            elif indice == 3 and hasattr(self.janela_menu.card_pc, "atualizar"):
                self.janela_menu.card_pc.atualizar()
            elif indice == 4 and hasattr(self.janela_menu, "card_redes"):
                self.janela_menu.card_redes.atualizar_lista()
            elif indice == 7 and hasattr(self.janela_menu, "card_localizacao"):
                self.janela_menu.card_localizacao.garantir_carregado()
            elif indice == 8:
                self.janela_menu.card_bloqueio.atualizar_status()
            elif indice == 9 and hasattr(self.janela_menu.card_painel, "_atualizar_btn_autostart"):
                self.janela_menu.card_painel._atualizar_btn_autostart()
            elif indice == 10 and hasattr(self.janela_menu, "card_calendario"):
                self.janela_menu.card_calendario.ir_para_hoje()
        except Exception:
            pass

    def _ocultar_chats_fala(self):
        if self._info_visivel:
            self._esconder_info()
        if getattr(self, "_contexto_menu_eh_fala", False) and hasattr(self, "janela_menu"):
            self._contexto_menu_eh_fala = False
            self.janela_menu.definir_contexto("")
        if getattr(self, "_contexto_solo_eh_fala", False) and hasattr(self, "janela_card_solo"):
            self._contexto_solo_eh_fala = False
            self.janela_card_solo.definir_contexto("")

    def _marcar_solo_por_voz(self, esta_falando: bool, mesmo_card: bool = False):
        agora_mono = time.monotonic()
        self._solo_aberto_por_voz = True
        if not mesmo_card:
            self._solo_viu_fala = bool(esta_falando)
        elif esta_falando:
            self._solo_viu_fala = True
        self._solo_fechar_em = 0.0
        self._solo_aberto_ts = agora_mono
        self._solo_ultima_renovacao = agora_mono

    def _fechar_card_solo(self, preservar_briefing: bool = False):
        if not hasattr(self, "janela_card_solo"):
            return
        idx, card = self.janela_card_solo.soltar_card()
        self._solo_visivel = False
        self._solo_indice = -1
        self._contexto_solo_eh_fala = False
        self._solo_aberto_por_voz = False
        self._solo_viu_fala = False
        self._solo_fechar_em = 0.0
        self._solo_aberto_ts = 0.0
        self._solo_ultima_renovacao = 0.0
        if not preservar_briefing:
            self._finalizar_briefing_volume()
        self.janela_card_solo.hide()
        if card is not None and idx >= 0:
            self.janela_menu.devolver_card(idx, card)

    def _abrir_card_individual(self, indice: int, contexto_fala: str = "", duracao_override: float | None = None, preservar_briefing: bool = False):
        indice = max(0, min(int(indice), len(PAGINAS) - 1))
        largura, altura_corpo, dur_padrao = self._CONFIG_CARDS_SOLO.get(indice, (520, 240, 12.0))
        duracao = float(duracao_override) if duracao_override else dur_padrao

        self._fechar_menu()
        self._esconder_info()

        # Mesmo card ja aberto? Renova o tempo sem piscar
        if self._solo_visivel and self._solo_indice == indice:
            self.janela_card_solo.renovar_duracao(duracao)
            if contexto_fala.strip():
                self._contexto_solo_eh_fala = True
                self.janela_card_solo.definir_contexto(contexto_fala.strip())
            self._posicionar_abaixo_do_holo(
                self.janela_card_solo,
                self.janela_card_solo.width(),
                self.janela_card_solo.height(),
            )
            return

        self._fechar_card_solo(preservar_briefing=preservar_briefing)
        card = self.janela_menu.extrair_card(indice)
        if card is None:
            self._abrir_aba_direta(indice, contexto_fala)
            return

        self._solo_visivel = True
        self._solo_indice = indice
        self._ultimo_solo_ts = time.monotonic()
        self.janela_card_solo.definir_card(indice, PAGINAS[indice], card, duracao, largura, altura_corpo)
        if contexto_fala.strip():
            self._contexto_solo_eh_fala = True
            self.janela_card_solo.definir_contexto(contexto_fala.strip())
        else:
            self._contexto_solo_eh_fala = False
            self.janela_card_solo.definir_contexto("")

        self._posicionar_abaixo_do_holo(
            self.janela_card_solo,
            self.janela_card_solo.width(),
            self.janela_card_solo.height(),
        )
        self.janela_card_solo.show()
        self.janela_card_solo.raise_()
        if indice != 7:
            QTimer.singleShot(80, lambda idx=indice: self._refrescar_card_aba(idx))

    def _expandir_do_solo(self):
        idx = self._solo_indice if self._solo_indice >= 0 else self.indice_atual
        self._fechar_card_solo()
        self._abrir_aba_direta(idx, "")

    def _abrir_aba_direta(self, indice: int, contexto: str = ""):
        self._fechar_card_solo()
        self._info_visivel = False
        self._painel_dinamico = ""
        self._info_expira_em = 0.0
        self.janela_info.hide()

        self.indice_atual = max(0, min(int(indice), len(PAGINAS) - 1))
        self.stack.setCurrentIndex(self.indice_atual)
        self.janela_menu.atualizar_abas(self.indice_atual)
        self._contexto_menu_eh_fala = False
        self.janela_menu.definir_contexto(contexto)
        self._refrescar_card_aba(self.indice_atual)
        if self.indice_atual == 10 and hasattr(self.janela_menu, "card_calendario"):
            self.janela_menu.card_calendario.ir_para_hoje()

        self.expandida = True
        self._posicionar_abaixo_do_holo(
            self.janela_menu,
            self.janela_menu.width(),
            self.janela_menu.height(),
        )
        self._mostrar_com_fade(self.janela_menu, self._anim_menu)


    def _fechar_menu(self):
        self.expandida = False
        self._anim_menu.stop()
        self.janela_menu.hide()

    def _buscar_localizacao_async(self):
        if self._buscando_loc:
            return
        self._buscando_loc = True

        def _worker():
            texto = "Não foi possível consultar a localização agora."
            coords = None
            detalhe = {
                "origem": "Indisponível",
                "precisao_m": None,
                "endereco": texto,
                "ip": "",
                "nota": "",
                "precisa_gps": False,
            }
            try:
                lat_os, lon_os, prec_os, origem_os, nota_os = _obter_localizacao_sistema()
                if lat_os is not None and lon_os is not None:
                    coords = (lat_os, lon_os)
                    endereco = _reverso_geocoding(lat_os, lon_os) or "Coordenadas obtidas pelo sistema"
                    ip_pub = ""
                    try:
                        rip = requests.get("https://api.ipify.org?format=json", timeout=3)
                        if rip.status_code == 200:
                            ip_pub = str(rip.json().get("ip", "")).strip()
                    except Exception:
                        pass
                    linha_extra = f"{lat_os:.6f}, {lon_os:.6f}"
                    if ip_pub:
                        linha_extra = f"IP: {ip_pub}  |  {linha_extra}"
                    texto = f"{endereco}\n{linha_extra}".strip()
                    detalhe = {
                        "origem": origem_os,
                        "precisao_m": prec_os,
                        "endereco": endereco,
                        "ip": ip_pub,
                        "nota": "",
                        "precisa_gps": True,
                    }
                else:
                    # Fallback universal por IP (Windows/Linux/macOS)
                    for url_ip, modo in (
                        ("https://ipapi.co/json/", "ipapi"),
                        ("http://ip-api.com/json/?lang=pt-BR", "ip-api"),
                        ("https://ipwho.is/", "ipwho"),
                    ):
                        try:
                            r = requests.get(url_ip, headers={"User-Agent": "StarkAssistant/2.0"}, timeout=5)
                            if r.status_code != 200:
                                continue
                            d = r.json()
                            if modo == "ipapi":
                                partes = [d.get("city", ""), d.get("region", ""), d.get("country_name", "")]
                                ip_pub = d.get("ip", "")
                                lat, lon = d.get("latitude"), d.get("longitude")
                            elif modo == "ip-api":
                                partes = [d.get("city", ""), d.get("regionName", ""), d.get("country", "")]
                                ip_pub = d.get("query", "")
                                lat, lon = d.get("lat"), d.get("lon")
                            else:
                                if not d.get("success", True):
                                    continue
                                partes = [d.get("city", ""), d.get("region", ""), d.get("country", "")]
                                ip_pub = d.get("ip", "")
                                lat, lon = d.get("latitude"), d.get("longitude")
                            local = ", ".join(p for p in partes if p) or "Local desconhecido"
                            if lat is not None and lon is not None:
                                coords = (float(lat), float(lon))
                                linha2 = f"IP: {ip_pub}  |  {coords[0]:.5f}, {coords[1]:.5f}" if ip_pub else f"{coords[0]:.5f}, {coords[1]:.5f}"
                                texto = f"{local}\n{linha2}".strip()
                                detalhe = {
                                    "origem": "IP aproximado",
                                    "precisao_m": None,
                                    "endereco": local,
                                    "ip": str(ip_pub),
                                    "nota": nota_os,
                                    "precisa_gps": False,
                                }
                                break
                        except Exception:
                            continue
            finally:
                self._buscando_loc = False
                self._ultimo_detalhe_loc = detalhe
            self._localizacao_pronta.emit("Localização", texto, coords)

        threading.Thread(target=_worker, daemon=True, name="StarkGeo").start()


    def _ao_receber_localizacao(self, titulo: str, texto: str, coords):
        self.janela_menu.card_localizacao.atualizar_localizacao_texto(texto, coords, getattr(self, "_ultimo_detalhe_loc", None))
        if self._painel_dinamico == "localizacao" and self._info_visivel:
            self.janela_info.atualizar_conteudo(self.holograma.estado_atual(), titulo, "", texto)
            h_card = self.janela_info.altura_para_largura(self._largura_info)
            self._posicionar_abaixo_do_holo(self.janela_info, self._largura_info, h_card)

    def contextMenuEvent(self, event):
        from PyQt6.QtWidgets import QMenu
        menu = QMenu(self)
        menu.setStyleSheet(
            "QMenu { background-color: #071624; color: #E4F8FF; border: 1px solid rgba(0,229,255,0.45); padding: 4px; }"
            "QMenu::item { padding: 6px 14px; border-radius: 6px; }"
            "QMenu::item:selected { background-color: rgba(0,229,255,0.22); }"
        )
        proc = getattr(self.card_painel, "processo_voz", None)
        voz_ligada = bool(proc is not None and proc.poll() is None)
        a_voz = menu.addAction("Parar Voz" if voz_ligada else "Ativar Voz")

        a_fixa = menu.addAction("Travar holograma no topo")
        a_fixa.setCheckable(True)
        a_fixa.setChecked(self._posicao_fixa)
        a_cent = menu.addAction("Centralizar no topo")

        menu.addSeparator()
        a_sair = menu.addAction("Fechar Stark")

        acao = menu.exec(event.globalPos())
        if acao == a_voz:
            self.card_painel.alternar_voz()
        elif acao == a_fixa:
            self._posicao_fixa = a_fixa.isChecked()
            if self._posicao_fixa:
                self._centralizar_no_topo()
                if self.expandida:
                    self._posicionar_abaixo_do_holo(self.janela_menu, self.janela_menu.width(), self.janela_menu.height())
                elif self._solo_visivel:
                    self._posicionar_abaixo_do_holo(self.janela_card_solo, self.janela_card_solo.width(), self.janela_card_solo.height())
                elif self._info_visivel:
                    self._posicionar_abaixo_do_holo(self.janela_info, self._largura_info, self.janela_info.height())
        elif acao == a_cent:
            self._posicao_fixa = True
            self._centralizar_no_topo()
            if self.expandida:
                self._posicionar_abaixo_do_holo(self.janela_menu, self.janela_menu.width(), self.janela_menu.height())
            elif self._solo_visivel:
                self._posicionar_abaixo_do_holo(self.janela_card_solo, self.janela_card_solo.width(), self.janela_card_solo.height())
            elif self._info_visivel:
                self._posicionar_abaixo_do_holo(self.janela_info, self._largura_info, self.janela_info.height())
        elif acao == a_sair:
            self._encerrar_janelas()
            QApplication.quit()

    def _executar_demo_animacoes(self):
        import time
        self._fechar_menu()
        self._estado_demo_ate = time.monotonic() + 7.5
        self._mostrar_info("ouvindo", "Microfone", "Que horas sao?", "Capturando sua voz...", ttl=2.6, forcar=True)
        QTimer.singleShot(
            2400,
            lambda: self._mostrar_info("pensando", "Stark", "Que horas sao?", "Consultando o sistema...", ttl=2.6, forcar=True),
        )
        QTimer.singleShot(
            4800,
            lambda: self._mostrar_info(
                "falando",
                "Stark",
                "Que horas sao?",
                f"Agora sao {datetime.datetime.now().strftime('%H:%M')}!",
                ttl=3.2,
            ),
        )

    def _ao_arrastar_holograma(self, novo_x: int, novo_y: int):
        if self._posicao_fixa:
            return
        tela_geo = QApplication.primaryScreen().availableGeometry()
        x = max(tela_geo.left() + 4, min(novo_x, tela_geo.right() - self._largura_holo - 4))
        y = max(tela_geo.top() + 4, min(novo_y, tela_geo.bottom() - self._altura_holo - 4))
        self.move(x, y)
        if self.expandida:
            self._posicionar_abaixo_do_holo(self.janela_menu, self.janela_menu.width(), self.janela_menu.height())
        elif self._info_visivel:
            self._posicionar_abaixo_do_holo(self.janela_info, self._largura_info, self.janela_info.height())

    def _mostrar_info(self, estado: str, titulo: str = "", pergunta: str = "", corpo: str = "", ttl: float = 6.0, painel: str = "", forcar: bool = False):
        est_n = str(estado or "").strip().lower()
        # Regra estrita: barra de chat so aparece enquanto o Stark esta falando
        if not forcar and est_n not in ("falando", "respondendo"):
            self._esconder_info()
            return
        if forcar:
            self._fechar_menu()
            self._fechar_card_solo()
        elif self.expandida or self._solo_visivel:
            return

        self.holograma.definir_estado(est_n or "falando")
        self._painel_dinamico = painel

        if painel == "hora" and not corpo:
            agora = datetime.datetime.now()
            corpo = agora.strftime("%H:%M:%S  |  %d/%m/%Y")
        elif painel == "pc" and not corpo:
            corpo = self._resumo_pc()
        elif painel == "localizacao" and not corpo:
            corpo = "Consultando localizacao aproximada..."
            self._buscar_localizacao_async()

        self.janela_info.atualizar_conteudo(self.holograma.estado_atual(), titulo, pergunta, corpo)
        h_card = self.janela_info.altura_para_largura(self._largura_info)
        self._posicionar_abaixo_do_holo(self.janela_info, self._largura_info, h_card)

        self._info_visivel = True
        self._info_expira_em = time.monotonic() + max(2.0, min(12.0, ttl)) if ttl > 0 else time.monotonic() + 6.0
        self._mostrar_com_fade(self.janela_info, self._anim_info)


    def _resumo_pc(self) -> str:
        try:
            cpu = psutil.cpu_percent(interval=None)
            ram = psutil.virtual_memory().percent
            return f"CPU: {cpu:.0f}%   |   Memoria RAM: {ram:.0f}%"
        except Exception:
            return "Monitoramento indisponivel no momento."

    def _atualizar_info_dinamica(self):
        if not self._info_visivel or self.expandida or not self._painel_dinamico:
            return
        if self._painel_dinamico == "hora":
            agora = datetime.datetime.now()
            self.janela_info.atualizar_conteudo("ocioso", "Horario", "", agora.strftime("%H:%M:%S  |  %d/%m/%Y"))
        elif self._painel_dinamico == "pc":
            self.janela_info.atualizar_conteudo("ocioso", "Meu PC", "", self._resumo_pc())

    def _esconder_info(self):
        self._info_visivel = False
        self._painel_dinamico = ""
        self._info_expira_em = 0.0
        self._anim_info.stop()
        self.janela_info.hide()

    def _ler_estado_externo(self):
        import time
        from PyQt6.QtCore import QTimer

        if not self._estado_arquivo.exists():
            return
        try:
            st = self._estado_arquivo.stat()
            chave_stat = (st.st_mtime_ns, st.st_size)
            agora_leitura = time.monotonic()
            if chave_stat == getattr(self, "_ultimo_stat_holo", (0, -1)) and (agora_leitura - getattr(self, "_ultimo_ts_leitura_holo", 0.0)) < 0.35:
                return
            self._ultimo_mtime_ns = st.st_mtime_ns
            self._ultimo_stat_holo = chave_stat
            self._ultimo_ts_leitura_holo = agora_leitura
            dados = json.loads(self._estado_arquivo.read_text(encoding="utf-8-sig"))
            if not isinstance(dados, dict):
                return
        except Exception:
            return

        seq = dados.get("seq")
        if seq is not None:
            seq_int = int(seq)
            if seq_int == self._ultimo_seq:
                return
            # Novo processo de voz iniciou (seq reiniciou): limpa cursores antigos
            if self._ultimo_seq >= 0 and seq_int < self._ultimo_seq:
                self._ultimo_rota_seq = -1
                self._ultimo_bloqueio_seq = -1
                self._ultimo_briefing_seq = -1
                self._ultima_chave_rota = ""
                self._ultima_ts_rota = 0.0
            self._ultimo_seq = seq_int
        # Na primeira leitura apos abrir a ilha, ignora rota/bloqueio velho (>10s)
        if not getattr(self, "_holo_inicializado", True):
            self._holo_inicializado = True
            _ts_boot = float(dados.get("ts", 0) or 0)
            if _ts_boot and (time.time() - _ts_boot) > 10.0:
                if dados.get("rota_seq") is not None:
                    self._ultimo_rota_seq = dados.get("rota_seq")
                if dados.get("bloqueio_seq") is not None:
                    self._ultimo_bloqueio_seq = dados.get("bloqueio_seq")
                if dados.get("briefing_seq") is not None:
                    self._ultimo_briefing_seq = int(dados.get("briefing_seq"))
                return

        self._ultimo_ts_externo = time.monotonic()

        # Controle explicito de bloqueio remoto (somente trava Stark)
        bloq_seq = dados.get("bloqueio_seq")
        idade_evt = (time.time() - float(dados.get("ts", 0) or 0)) if dados.get("ts") else 0.0
        if bloq_seq is not None:
            if bloq_seq != self._ultimo_bloqueio_seq:
                self._ultimo_bloqueio_seq = bloq_seq
                if idade_evt < 15.0:
                    if dados.get("bloqueio") is True:
                        self.ativar_bloqueio()
                        return
                    if dados.get("bloqueio") is False:
                        self.tela_bloqueio.desbloquear_remoto()
                        return
        elif idade_evt < 15.0 and dados.get("bloqueio") is True:
            self.ativar_bloqueio()
            return
        elif idade_evt < 15.0 and dados.get("bloqueio") is False:
            self.tela_bloqueio.desbloquear_remoto()
            return

        estado = str(dados.get("estado", "ocioso")).strip().lower()
        titulo = str(dados.get("titulo", "Stark"))
        pergunta = str(dados.get("pergunta", ""))
        resposta = str(dados.get("resposta", dados.get("conteudo", "")))
        painel = str(dados.get("painel", ""))
        aba = str(dados.get("aba", ""))
        ferramenta = str(dados.get("ferramenta", dados.get("tool", "")))
        ttl_raw = float(dados.get("ttl", 0.0) or 0.0)

        self._estado_externo_atual = estado

        if "nivel" in dados:
            try:
                self.holograma.definir_nivel_audio(float(dados["nivel"]))
            except Exception:
                pass

        self.holograma.definir_estado(estado)
        esta_falando = estado in ("falando", "respondendo")

        briefing_seq = dados.get("briefing_seq")
        briefing_card = str(dados.get("briefing_card", "") or "").strip().lower()
        if briefing_seq is not None:
            try:
                bseq_int = int(briefing_seq)
            except Exception:
                bseq_int = -1
            if bseq_int != getattr(self, "_ultimo_briefing_seq", -1):
                self._ultimo_briefing_seq = bseq_int
                if idade_evt < 15.0 and briefing_card in ("hora", "clima", "noticias"):
                    self._aplicar_etapa_briefing_voz(
                        {"hora": 11, "clima": 1, "noticias": 2}[briefing_card],
                        resposta.strip() if esta_falando else "",
                        esta_falando,
                    )

        rota_seq = dados.get("rota_seq")
        chave_rota = f"{self._normalizar_texto(pergunta)}|{self._normalizar_texto(ferramenta)}|{self._normalizar_texto(painel)}|{self._normalizar_texto(aba)}"
        agora_mono = time.monotonic()
        if rota_seq is not None:
            nova_rota = rota_seq != self._ultimo_rota_seq
            if nova_rota:
                self._ultimo_rota_seq = rota_seq
        else:
            ultima_chave = getattr(self, "_ultima_chave_rota", "")
            ultimo_ts = getattr(self, "_ultima_ts_rota", 0.0)
            repetido = (chave_rota == ultima_chave) and ((agora_mono - ultimo_ts) < 12.0) and (self.expandida or self._solo_visivel)
            nova_rota = bool(chave_rota.strip("|")) and not repetido

        if nova_rota:
            tipo, alvo = self._rotear_intencao(pergunta, ferramenta, painel, aba)
            if tipo is not None:
                self._ultima_chave_rota = chave_rota
                self._ultima_ts_rota = agora_mono
            if tipo == "acao" and alvo == "briefing":
                self._iniciar_sequencia_briefing(resposta.strip() if esta_falando else "")
                return
            if tipo == "acao" and alvo == "bloquear":
                self.ativar_bloqueio()
                return
            if tipo == "acao" and alvo in ("olho_3d", "localizacao"):
                ctx_fala = resposta.strip() if esta_falando else ""
                if self.expandida:
                    self._abrir_aba_direta(7, ctx_fala)
                    if ctx_fala:
                        self._contexto_menu_eh_fala = True
                else:
                    mesmo = bool(self._solo_visivel and self._solo_indice == 7)
                    self._abrir_card_individual(7, ctx_fala)
                    self._marcar_solo_por_voz(esta_falando, mesmo_card=mesmo)
                QTimer.singleShot(160, self.janela_menu.card_localizacao.atualizar_agora)
                return
            if tipo == "aba":
                ctx_fala = resposta.strip() if esta_falando else ""
                if alvo == 2 and hasattr(self.janela_menu, "card_noticias"):
                    cat_not = self._detectar_categoria_noticia(f"{ferramenta} {pergunta}")
                    try:
                        self.janela_menu.card_noticias.selecionar_categoria(cat_not)
                    except Exception:
                        pass
                if self.expandida:
                    self._abrir_aba_direta(alvo, ctx_fala)
                    if ctx_fala:
                        self._contexto_menu_eh_fala = True
                else:
                    mesmo = bool(self._solo_visivel and self._solo_indice == alvo)
                    self._abrir_card_individual(alvo, ctx_fala)
                    self._marcar_solo_por_voz(esta_falando, mesmo_card=mesmo)
                return
            if tipo == "info" and esta_falando:
                self._mostrar_info(estado, titulo or alvo.title(), "", resposta, ttl=max(4.0, ttl_raw or 6.0), painel=alvo)
                return

        # Barra de chat / legenda aparece SOMENTE enquanto o Stark esta falando
        if esta_falando:
            texto_fala = resposta.strip() or "Respondendo..."
            self._chat_ultimo_fala_ts = agora_mono
            if self._solo_visivel:
                if getattr(self, "_solo_aberto_por_voz", False):
                    self._solo_viu_fala = True
                    self._solo_fechar_em = 0.0
                self._contexto_solo_eh_fala = True
                self.janela_card_solo.definir_contexto(texto_fala)
                self._esconder_info()
            elif self.expandida:
                self._contexto_menu_eh_fala = True
                self.janela_menu.definir_contexto(texto_fala)
                self._esconder_info()
            else:
                self._mostrar_info(estado, titulo or "Stark", "", texto_fala, ttl=max(4.0, min(10.0, ttl_raw or 6.0)))
        else:
            self._ocultar_chats_fala()
            if (
                self._solo_visivel
                and getattr(self, "_solo_aberto_por_voz", False)
                and getattr(self, "_solo_viu_fala", False)
                and estado not in ("falando", "respondendo", "pensando")
                and getattr(self, "_solo_fechar_em", 0.0) <= 0.0
            ):
                self._solo_fechar_em = agora_mono + 1.5

    def _sincronizar_estado_holograma(self):
        _painel_pc = getattr(self, "card_painel", None)
        if _painel_pc is not None and hasattr(_painel_pc, "_atualizar_btn_ouvir_pc"):
            _painel_pc._atualizar_btn_ouvir_pc()
        agora = time.monotonic()
        proc = getattr(self.card_painel, "processo_voz", None)
        ativa = bool(proc is not None and proc.poll() is None)
        self.holograma.definir_voz_ativa(ativa)

        if agora < self._estado_demo_ate:
            return

        self._ler_estado_externo()

        if not ativa and (agora - self._ultimo_ts_externo) >= 1.2:
            self._estado_externo_atual = "ocioso"
            self._ocultar_chats_fala()
        elif self._estado_externo_atual not in ("falando", "respondendo"):
            self._ocultar_chats_fala()

        # Gerencia fechamento automatico de card solo aberto por pergunta de voz:
        # mantem aberto enquanto pensa/fala e fecha ~1,5s apos encerrar a fala.
        if getattr(self, "_solo_visivel", False) and getattr(self, "_solo_aberto_por_voz", False):
            if self._estado_externo_atual in ("falando", "respondendo"):
                self._solo_viu_fala = True
                self._solo_fechar_em = 0.0
                if (agora - getattr(self, "_solo_ultima_renovacao", 0.0)) >= 4.0:
                    self._solo_ultima_renovacao = agora
                    self.janela_card_solo.renovar_duracao(16.0)
            elif self._estado_externo_atual == "pensando":
                self._solo_fechar_em = 0.0
                if (agora - getattr(self, "_solo_aberto_ts", agora)) < 25.0 and (agora - getattr(self, "_solo_ultima_renovacao", 0.0)) >= 4.0:
                    self._solo_ultima_renovacao = agora
                    self.janela_card_solo.renovar_duracao(12.0)
            elif getattr(self, "_solo_viu_fala", False):
                if getattr(self, "_solo_fechar_em", 0.0) <= 0.0:
                    self._solo_fechar_em = agora + 1.5
                elif agora >= self._solo_fechar_em:
                    if (
                        getattr(self, "_briefing_ativo", False)
                        and getattr(self, "_briefing_indice_atual", -1) != 2
                        and (agora - getattr(self, "_briefing_inicio_ts", 0.0)) < 9.5
                    ):
                        self._solo_fechar_em = agora + 1.0
                    else:
                        self._fechar_card_solo()

        if (agora - self._ultimo_ts_externo) >= 4.0:
            if ativa:
                falando_agora = (agora - self.holograma.ultima_fala_ts()) < 0.85
                if falando_agora:
                    self._estava_falando_mic = True
                    self._pensando_ate_mic = agora + 2.6
                    self.holograma.definir_estado("ouvindo")
                elif self._estava_falando_mic and agora < self._pensando_ate_mic:
                    self.holograma.definir_estado("pensando")
                else:
                    self._estava_falando_mic = False
                    self.holograma.definir_estado("ouvindo")
            else:
                self._estava_falando_mic = False
                if not self._info_visivel:
                    self.holograma.definir_estado("ocioso")

        if self._info_visivel and self._info_expira_em > 0.0 and agora >= self._info_expira_em:
            self._esconder_info()

    def verificar_atualizacao_manual(self):
        self.card_painel.btn_checar_update.setEnabled(False)
        self.card_painel.btn_checar_update.setText("Verificando...")
        self.verificador.iniciar(avisar_se_atualizado=True)

    def _ao_estar_atualizado(self):
        self.card_painel.btn_checar_update.setEnabled(True)
        self.card_painel.btn_checar_update.setText("🔄 Atualizar")

        msg = QMessageBox(None)
        _erro_upd = getattr(getattr(self, "verificador", None), "ultimo_erro", "")
        if _erro_upd:
            msg.setWindowTitle("Falha ao verificar atualizacao")
            msg.setText(
                "Nao foi possivel consultar o GitHub agora.\n\n"
                f"Motivo: {_erro_upd}\n"
                f"Versao local atual: v{VERSAO_ATUAL}."
            )
            msg.setIcon(QMessageBox.Icon.Warning)
        else:
            msg.setWindowTitle("Stark Atualizado")
            msg.setText(f"Voce ja esta usando a versao mais recente (v{VERSAO_ATUAL}).")
            msg.setIcon(QMessageBox.Icon.Information)
        msg.setStandardButtons(QMessageBox.StandardButton.Ok)
        msg.setWindowFlags(msg.windowFlags() | Qt.WindowType.WindowStaysOnTopHint)
        msg.setStyleSheet("""
            QMessageBox { background-color: #0B1926; border: 1px solid #00E5FF; }
            QLabel { color: #FFFFFF; font-size: 12px; }
            QPushButton { background-color: #163247; color: #FFFFFF; padding: 6px 16px; border-radius: 6px; font-weight: bold; }
            QPushButton:hover { background-color: #1F4A68; }
        """)
        msg.exec()

    def _ao_encontrar_atualizacao(self, versao_nova, url):
        self.card_painel.btn_checar_update.setEnabled(True)
        self.card_painel.btn_checar_update.setText("🔄 Atualizar")
        self.card_painel.mostrar_atualizacao(versao_nova, url)

        msg = QMessageBox(None)
        msg.setWindowTitle("Atualizacao do Stark")
        msg.setText(
            f"Nova versao disponivel: {versao_nova}\n"
            f"Voce esta usando a v{VERSAO_ATUAL}.\n\n"
            "Deseja baixar e instalar agora?"
        )
        msg.setIcon(QMessageBox.Icon.Information)
        msg.setStandardButtons(QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
        msg.setDefaultButton(QMessageBox.StandardButton.Yes)
        msg.setWindowFlags(msg.windowFlags() | Qt.WindowType.WindowStaysOnTopHint)
        msg.setStyleSheet("""
            QMessageBox { background-color: #0B1926; border: 1px solid #00E5FF; }
            QLabel { color: #FFFFFF; font-size: 12px; }
            QPushButton { background-color: #163247; color: #FFFFFF; padding: 6px 16px; border-radius: 6px; font-weight: bold; }
            QPushButton:hover { background-color: #1F4A68; }
        """)
        resp = msg.exec()
        if resp == QMessageBox.StandardButton.Yes:
            self.card_painel._baixar_e_instalar(versao_nova, url)

    def mudar_pagina(self, delta):
        self.ir_para_pagina((self.indice_atual + delta) % len(PAGINAS))

    def ir_para_pagina(self, indice):
        self.indice_atual = max(0, min(indice, len(PAGINAS) - 1))
        self.stack.setCurrentIndex(self.indice_atual)
        self.janela_menu.atualizar_abas(self.indice_atual)
        self._refrescar_card_aba(self.indice_atual)

    def alternar_expansao(self):
        if self.expandida:
            self._fechar_menu()
        else:
            self._abrir_aba_direta(self.indice_atual, "")

    def _aplicar_etapa_briefing_voz(self, idx_alvo: int, ctx_fala: str = "", esta_falando: bool = True):
        """Troca imediatamente o card do briefing (Hora=11, Clima=1, Noticias=2) guiado pela voz."""
        if self.expandida:
            return
        agora_mono = time.monotonic()
        if (not getattr(self, "_briefing_ativo", False)) or idx_alvo == 11:
            self._briefing_ativo = True
            self._briefing_volume_reduzido = False
            self._briefing_inicio_ts = agora_mono
            if not getattr(self, "_briefing_token", 0):
                self._briefing_token = 1
        self._briefing_indice_atual = idx_alvo
        self._briefing_ate = agora_mono + 85.0

        # Se o card certo ja esta aberto, apenas renova duracao (sem piscar)
        if getattr(self, "_solo_visivel", False) and getattr(self, "_solo_indice", -1) == idx_alvo:
            self._marcar_solo_por_voz(esta_falando, mesmo_card=True)
            if hasattr(self, "janela_card_solo"):
                self.janela_card_solo.renovar_duracao(24.0)
                if ctx_fala and esta_falando:
                    self._contexto_solo_eh_fala = True
                    self.janela_card_solo.definir_contexto(ctx_fala)
            return

        if idx_alvo == 2 and hasattr(self.janela_menu, "card_noticias"):
            try:
                self.janela_menu.card_noticias.selecionar_categoria("geral")
                self.janela_menu.card_noticias.garantir_atualizado()
            except Exception:
                pass
        self._abrir_card_individual(idx_alvo, ctx_fala, duracao_override=26.0, preservar_briefing=True)
        self._marcar_solo_por_voz(esta_falando, mesmo_card=False)
        if hasattr(self, "janela_card_solo"):
            self.janela_card_solo.show()
            self.janela_card_solo.raise_()

    def _iniciar_sequencia_briefing(self, ctx_fala: str = ""):
        """Pre-aquece Noticias e aguarda briefing_card (Hora->Clima->Noticias) apos a musica iniciar."""
        agora_mono = time.monotonic()
        if getattr(self, "_briefing_ativo", False) and (agora_mono - getattr(self, "_briefing_inicio_ts", 0.0)) < 18.0:
            self._briefing_ate = agora_mono + 85.0
            return

        self._briefing_ativo = True
        self._briefing_volume_reduzido = False
        self._briefing_indice_atual = -1
        self._briefing_inicio_ts = agora_mono
        self._briefing_ate = agora_mono + 85.0
        self._briefing_token = getattr(self, "_briefing_token", 0) + 1

        # Pre-aquece o cache de noticias em segundo plano enquanto o Spotify inicia
        if hasattr(self.janela_menu, "card_noticias"):
            try:
                QTimer.singleShot(10, self.janela_menu.card_noticias.garantir_atualizado)
            except Exception:
                pass



    def _finalizar_briefing_volume(self):
        if not getattr(self, "_briefing_ativo", False):
            return
        self._briefing_ativo = False
        self._briefing_token = getattr(self, "_briefing_token", 0) + 1
        if getattr(self, "_briefing_volume_reduzido", False):
            self._briefing_volume_reduzido = False
            try:
                from stark import musica_preferida as _mp
                passos = int(_mp.carregar_preferida().get("volume_baixo_passos") or 25)
                threading.Thread(
                    target=_mp.ajustar_volume_relativo,
                    args=(passos,),
                    daemon=True,
                ).start()
            except Exception:
                pass


if __name__ == "__main__":
    _base_init = (
        getattr(sys, "_MEIPASS", os.path.dirname(sys.executable))
        if getattr(sys, "frozen", False)
        else os.path.dirname(os.path.abspath(__file__))
    )
    _src_init = os.path.join(_base_init, "src")
    if os.path.isdir(_src_init) and _src_init not in sys.path:
        sys.path.insert(0, _src_init)
    try:
        from stark.ui.preferencias import garantir_permissoes_iniciais as _garantir_perm_ini

        _garantir_perm_ini()
    except Exception:  # noqa: BLE001 - falha aqui nao pode impedir o Stark de abrir
        pass
    if "--modo" in sys.argv and "voz" in sys.argv:
        if getattr(sys, "frozen", False):
            _base = getattr(sys, "_MEIPASS", os.path.dirname(sys.executable))
        else:
            _base = os.path.dirname(os.path.abspath(__file__))

        for _p in (_base, os.path.join(_base, "src")):
            if os.path.isdir(_p) and _p not in sys.path:
                sys.path.insert(0, _p)

        sys.argv = ["stark", "--modo", "voz"]
        if sys.stdout is None:
            sys.stdout = open(os.devnull, "w", encoding="utf-8")
        if sys.stderr is None:
            sys.stderr = open(os.devnull, "w", encoding="utf-8")
        if sys.stdin is None:
            sys.stdin = open(os.devnull, "r", encoding="utf-8")
        runpy.run_module("stark", run_name="__main__")
        sys.exit(0)

    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)
    janela = IlhaStarkV2()
    janela.show()
    if _tem_senha_bloqueio() and _bloquear_ao_iniciar():
        QTimer.singleShot(350, janela.ativar_bloqueio)
    sys.exit(app.exec())