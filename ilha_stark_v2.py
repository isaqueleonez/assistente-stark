import logging
import os
import shutil
import sys
from pathlib import Path
from dotenv import load_dotenv

PASTA_DADOS_STARK = Path(os.environ.get("APPDATA", Path.home())) / "Stark"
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
        pasta = os.path.join(os.environ.get("APPDATA", os.path.expanduser("~")), "Stark")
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


VERSAO_ATUAL = "2.0.26"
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
                if nome == "instalar_stark.exe" or nome.endswith(".exe"):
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
            url_exe = f"https://github.com/{repo_github}/releases/download/{tag}/Instalar_Stark.exe"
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

LARGURA_EXPANDIDA = 520
ALTURA_EXPANDIDA = 195

PAGINAS = [
    "Midia",
    "Clima",
    "Foco",
    "Tarefas",
    "Meu PC",
    "Brilho",
    "Apps",
    "Casa",
    "Olho de Deus",
    "Bloqueio",
    "Sistema",
    "Agenda",
]

# Códigos de tecla de mídia do Windows (fallback se winsdk não estiver instalado)
VK_MEDIA_NEXT_TRACK = 0xB0
VK_MEDIA_PREV_TRACK = 0xB1
VK_MEDIA_PLAY_PAUSE = 0xB3


def enviar_tecla_midia(vk_code):
    ctypes.windll.user32.keybd_event(vk_code, 0, 0, 0)
    ctypes.windll.user32.keybd_event(vk_code, 0, 2, 0)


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
class CardMidia(QWidget):
    def __init__(self):
        super().__init__()
        lay = QHBoxLayout(self)
        lay.setContentsMargins(16, 10, 16, 10)
        lay.setSpacing(14)

        # Ícone / Capa estilizada
        capa = QLabel("♫")
        capa.setFixedSize(64, 64)
        capa.setAlignment(Qt.AlignmentFlag.AlignCenter)
        capa.setStyleSheet("""
            background-color: rgba(46, 213, 115, 0.18);
            color: #2ED573;
            border-radius: 14px;
            font-size: 28px;
            border: 1px solid rgba(46, 213, 115, 0.35);
        """)

        # Info
        info = QVBoxLayout()
        info.setSpacing(3)
        self.lbl_app = QLabel("● Mídia")
        self.lbl_app.setStyleSheet("font-size: 11px; color: #2ED573; font-weight: 600;")

        self.lbl_titulo = QLabel("Nada tocando")
        self.lbl_titulo.setStyleSheet("font-size: 15px; font-weight: bold; color: #FFFFFF;")

        self.lbl_sub = QLabel("Abra uma música para ver aqui")
        self.lbl_sub.setStyleSheet("font-size: 11px; color: #A1A1AA;")

        info.addStretch()
        info.addWidget(self.lbl_app)
        info.addWidget(self.lbl_titulo)
        info.addWidget(self.lbl_sub)
        info.addStretch()

        # Botões de controle
        ctrls = QHBoxLayout()
        ctrls.setSpacing(8)
        estilo_btn = """
            QPushButton {
                background-color: rgba(255, 255, 255, 0.1);
                color: #FFFFFF;
                border-radius: 18px;
                font-size: 14px;
                border: none;
            }
            QPushButton:hover { background-color: rgba(255, 255, 255, 0.22); }
        """
        btn_prev = QPushButton("⏮")
        btn_prev.setFixedSize(36, 36)
        btn_prev.setStyleSheet(estilo_btn)
        btn_prev.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_prev.clicked.connect(lambda: self._comando_midia("prev"))

        btn_play = QPushButton("⏯")
        btn_play.setFixedSize(44, 44)
        btn_play.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_play.setStyleSheet("""
            QPushButton {
                background-color: #FFFFFF;
                color: #09090B;
                border-radius: 22px;
                font-size: 16px;
                font-weight: bold;
                border: none;
            }
            QPushButton:hover { background-color: #E4E4E7; }
        """)
        btn_play.clicked.connect(lambda: self._comando_midia("play_pause"))

        btn_next = QPushButton("⏭")
        btn_next.setFixedSize(36, 36)
        btn_next.setStyleSheet(estilo_btn)
        btn_next.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_next.clicked.connect(lambda: self._comando_midia("next"))

        ctrls.addWidget(btn_prev)
        ctrls.addWidget(btn_play)
        ctrls.addWidget(btn_next)

        lay.addWidget(capa)
        lay.addLayout(info, 1)
        lay.addLayout(ctrls)

        # Atualiza a música atual a cada 1.5s
        self._atualizando = False
        self.timer_midia = QTimer(self)
        self.timer_midia.timeout.connect(self._disparar_atualizacao)
        self.timer_midia.start(1500)
        QTimer.singleShot(300, self._disparar_atualizacao)

    def _truncar(self, texto, limite=28):
        texto = (texto or "").strip()
        return texto if len(texto) <= limite else texto[:limite - 1] + "…"

    def _disparar_atualizacao(self):
        if getattr(self, "_atualizar_midia_pendente", False):
            self._atualizar_midia_pendente = False
            self._aplicar_midia(getattr(self, "_midia_resultado", None))
        if not TEM_WINSDK or self._atualizando:
            return
        self._atualizando = True
        threading.Thread(target=self._ler_midia_thread, daemon=True).start()

    def _ler_midia_thread(self):
        try:
            async def buscar():
                sessions = await MediaManager.request_async()
                atual = sessions.get_current_session()
                todas = list(sessions.get_sessions())

                candidata = atual
                for s in todas:
                    try:
                        info = s.get_playback_info()
                        if info and int(info.playback_status) == 4:  # 4 = Playing
                            candidata = s
                            break
                    except Exception:
                        pass

                if not candidata and todas:
                    candidata = todas[0]

                if not candidata:
                    return None

                props = await candidata.try_get_media_properties_async()
                app_id = candidata.source_app_user_model_id or "Mídia"
                tocando = False
                try:
                    info_c = candidata.get_playback_info()
                    tocando = bool(info_c and int(info_c.playback_status) == 4)
                except Exception:
                    pass
                return props.title, props.artist, app_id, tocando

            resultado = asyncio.run(buscar())
        except Exception:
            resultado = None

        self._midia_resultado = resultado
        self._atualizar_midia_pendente = True

    def _nome_app_midia(self, app_id):
        aid = (app_id or "").lower()
        if "spotify" in aid:
            return "Spotify"
        if "chrome" in aid:
            return "Chrome"
        if "vivaldi" in aid:
            return "Vivaldi"
        if "msedge" in aid or "edge" in aid:
            return "Edge"
        if "firefox" in aid:
            return "Firefox"
        if "brave" in aid:
            return "Brave"
        if "opera" in aid:
            return "Opera"
        if "vlc" in aid:
            return "VLC"
        if "netflix" in aid:
            return "Netflix"
        if "whatsapp" in aid:
            return "WhatsApp"
        if "telegram" in aid:
            return "Telegram"
        nome = os.path.basename(app_id or "Mídia").replace(".exe", "")
        if "!" in nome:
            nome = nome.split("!")[-1]
        return nome.capitalize() if nome else "Mídia"

    def _aplicar_midia(self, resultado):
        self._atualizando = False
        if not resultado or (not resultado[0] and not resultado[1]):
            self.lbl_app.setText("● Mídia")
            self.lbl_titulo.setText("Nada tocando")
            self.lbl_sub.setText("Abra uma música para ver aqui")
            return

        titulo, artista, app_id, tocando = (resultado if len(resultado) == 4 else (*resultado, False))
        nome_app = self._nome_app_midia(app_id)
        self.lbl_app.setText(f"● {nome_app}")
        self.lbl_titulo.setText(self._truncar(titulo or "Sem título", 26))
        self.lbl_sub.setText(self._truncar(artista or "Artista desconhecido", 32))

    def _comando_midia(self, acao):
        if not TEM_WINSDK:
            mapa = {
                "prev": VK_MEDIA_PREV_TRACK,
                "play_pause": VK_MEDIA_PLAY_PAUSE,
                "next": VK_MEDIA_NEXT_TRACK,
            }
            enviar_tecla_midia(mapa[acao])
            return

        def executar():
            try:
                async def cmd():
                    sessions = await MediaManager.request_async()
                    atual = sessions.get_current_session()
                    if not atual:
                        return
                    if acao == "prev":
                        await atual.try_skip_previous_async()
                    elif acao == "play_pause":
                        await atual.try_toggle_play_pause_async()
                    elif acao == "next":
                        await atual.try_skip_next_async()
                asyncio.run(cmd())
            except Exception:
                pass
            QTimer.singleShot(400, self._disparar_atualizacao)

        threading.Thread(target=executar, daemon=True).start()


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


class CardClima(QWidget):
    def __init__(self):
        super().__init__()
        self.cidade = CIDADE_PADRAO
        lay = QHBoxLayout(self)
        lay.setContentsMargins(10, 6, 10, 6)
        lay.setSpacing(10)

        # Cartão esquerdo: Data + Clima
        self.box_clima = QFrame()
        self.box_clima.setCursor(Qt.CursorShape.PointingHandCursor)
        self.box_clima.setStyleSheet("""
            QFrame {
                background-color: rgba(255, 255, 255, 0.06);
                border-radius: 14px;
                border: 1px solid rgba(255, 255, 255, 0.08);
            }
        """)
        self.box_clima.mousePressEvent = self._trocar_cidade
        c_lay = QVBoxLayout(self.box_clima)
        c_lay.setContentsMargins(12, 10, 12, 10)

        hoje = datetime.date.today()
        meses = ["jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov", "dez"]
        dias_semana = ["Segunda-feira", "Terça-feira", "Quarta-feira", "Quinta-feira", "Sexta-feira", "Sábado", "Domingo"]

        lbl_data = QLabel(f"{hoje.day} de {meses[hoje.month - 1]}")
        lbl_data.setStyleSheet("font-size: 18px; font-weight: bold; color: #FFFFFF; border: none; background: transparent;")
        self.lbl_temp = QLabel(f"{self.cidade} · ...")
        self.lbl_temp.setStyleSheet("font-size: 12px; color: #2ED573; font-weight: 600; border: none; background: transparent;")
        lbl_dia = QLabel(dias_semana[hoje.weekday()])
        lbl_dia.setStyleSheet("font-size: 11px; color: #A1A1AA; border: none; background: transparent;")
        lbl_dica = QLabel("Clique para mudar a cidade")
        lbl_dica.setStyleSheet("font-size: 10px; color: #71717A; border: none; background: transparent;")

        c_lay.addWidget(lbl_data)
        c_lay.addWidget(self.lbl_temp)
        self.anim_clima = AnimacaoClima()
        c_lay.addStretch()
        c_lay.addWidget(self.anim_clima)
        c_lay.addStretch()
        c_lay.addWidget(lbl_dia)
        c_lay.addWidget(lbl_dica)

        # Cartão direito: Esta Semana
        box_sem = QFrame()
        box_sem.setStyleSheet("""
            QFrame {
                background-color: rgba(255, 255, 255, 0.04);
                border-radius: 14px;
                border: 1px solid rgba(255, 255, 255, 0.06);
            }
        """)
        s_lay = QVBoxLayout(box_sem)
        s_lay.setContentsMargins(12, 10, 12, 10)
        MESES_PT = [
            "", "JANEIRO", "FEVEREIRO", "MAR?O", "ABRIL", "MAIO", "JUNHO",
            "JULHO", "AGOSTO", "SETEMBRO", "OUTUBRO", "NOVEMBRO", "DEZEMBRO"
        ]
        hoje_cal = datetime.date.today()
        lbl_titulo_mes = QLabel(f"{MESES_PT[hoje_cal.month]} {hoje_cal.year}")
        lbl_titulo_mes.setStyleSheet(
            "color: #A1A1AA; font-size: 11px; font-weight: bold; "
            "letter-spacing: 1px; border: none; background: transparent;"
        )
        s_lay.addWidget(lbl_titulo_mes)

        grid_mes = QGridLayout()
        grid_mes.setHorizontalSpacing(4)
        grid_mes.setVerticalSpacing(2)

        for col, letra in enumerate(["S", "T", "Q", "Q", "S", "S", "D"]):
            lbl_d = QLabel(letra)
            lbl_d.setAlignment(Qt.AlignmentFlag.AlignCenter)
            lbl_d.setStyleSheet(
                "color: #71717A; font-size: 10px; font-weight: bold; "
                "border: none; background: transparent;"
            )
            grid_mes.addWidget(lbl_d, 0, col)

        cal_mes = calendar.Calendar(firstweekday=0).monthdayscalendar(hoje_cal.year, hoje_cal.month)
        for lin, semana in enumerate(cal_mes, start=1):
            for col, dia_num in enumerate(semana):
                lbl_num = QLabel("" if dia_num == 0 else str(dia_num))
                lbl_num.setAlignment(Qt.AlignmentFlag.AlignCenter)
                lbl_num.setFixedSize(22, 22)
                if dia_num == hoje_cal.day:
                    lbl_num.setStyleSheet(
                        "background-color: #2ECC71; color: #000000; "
                        "border-radius: 11px; border: none; font-size: 11px; font-weight: bold;"
                    )
                else:
                    lbl_num.setStyleSheet(
                        "color: #E4E4E7; font-size: 11px; border: none; background: transparent;"
                    )
                grid_mes.addWidget(lbl_num, lin, col)

        s_lay.addLayout(grid_mes)
        s_lay.addStretch()

        lay.addWidget(self.box_clima, 1)
        lay.addWidget(box_sem, 1)

        QTimer.singleShot(500, self.atualizar_clima)

    def _trocar_cidade(self, event):
        dlg = QInputDialog(None)
        dlg.setWindowTitle("Cidade")
        dlg.setLabelText("Digite o nome da cidade:")
        dlg.setTextValue(self.cidade)
        dlg.setWindowFlags(Qt.WindowType.Dialog | Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.WindowCloseButtonHint)
        dlg.setStyleSheet("QWidget { background: #1e1e2e; color: #ffffff; font-size: 13px; } QLineEdit { background: #2b2b3d; color: #ffffff; padding: 6px; border: 1px solid #45475a; border-radius: 6px; } QPushButton { background: #2b2b3d; color: #ffffff; padding: 6px 14px; border-radius: 6px; } QPushButton:hover { background: #3e405b; }")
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
            self.atualizar_clima()

    def atualizar_clima(self):
        try:
            r = requests.get(f"https://wttr.in/{self.cidade}?format=%t+%C&lang=pt", timeout=4)
            if r.status_code == 200:
                self.lbl_temp.setText(f"{self.cidade} · {r.text.strip()}")
            else:
                self.lbl_temp.setText(f"{self.cidade} · indisponível")
        except Exception:
            self.lbl_temp.setText(f"{self.cidade} · sem ligação")


# ==========================================================
# CARD 2: FOCO (POMODORO)
# ==========================================================
class CardFoco(QWidget):
    def __init__(self):
        super().__init__()
        self.minutos_base = 25
        self.segundos_restantes = self.minutos_base * 60
        self.rodando = False

        self.timer = QTimer(self)
        self.timer.timeout.connect(self._tick)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(14, 8, 14, 8)

        esq = QVBoxLayout()
        esq.setSpacing(6)
        linha_tempo = QHBoxLayout()
        self.lbl_tempo = QLabel("25:00")
        self.lbl_tempo.setStyleSheet("font-size: 36px; font-weight: 300; color: #FFFFFF;")
        self.lbl_desc = QLabel("Trabalho 25' · Descanso 5'")
        self.lbl_desc.setStyleSheet("font-size: 11px; color: #A1A1AA;")
        linha_tempo.addWidget(self.lbl_tempo)
        linha_tempo.addSpacing(8)
        linha_tempo.addWidget(self.lbl_desc, alignment=Qt.AlignmentFlag.AlignBottom)
        linha_tempo.addStretch()

        linha_presets = QHBoxLayout()
        linha_presets.setSpacing(6)
        self.btns_preset = {}
        for m in (15, 25, 45, 60):
            b = QPushButton(f"{m}'")
            b.setFixedSize(44, 26)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.clicked.connect(lambda checked, min_val=m: self.definir_tempo(min_val))
            linha_presets.addWidget(b)
            self.btns_preset[m] = b
        linha_presets.addStretch()

        esq.addStretch()
        esq.addLayout(linha_tempo)
        esq.addLayout(linha_presets)
        esq.addStretch()

        dir_lay = QVBoxLayout()
        dir_lay.setSpacing(6)
        dir_lay.addStretch()

        self.btn_acao = QPushButton("Começar")
        self.btn_acao.setFixedSize(110, 34)
        self.btn_acao.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_acao.setStyleSheet("""
            QPushButton { background-color: #FFFFFF; color: #09090B; border-radius: 17px; font-size: 12px; font-weight: bold; border: none; }
            QPushButton:hover { background-color: #E4E4E7; }
        """)
        self.btn_acao.clicked.connect(self.alternar)

        self.btn_reset = QPushButton("Reiniciar")
        self.btn_reset.setFixedSize(110, 24)
        self.btn_reset.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_reset.setStyleSheet("""
            QPushButton { background-color: rgba(255,255,255,0.08); color: #A1A1AA; border-radius: 12px; font-size: 11px; border: none; }
            QPushButton:hover { background-color: rgba(255,255,255,0.16); color: #FFFFFF; }
        """)
        self.btn_reset.clicked.connect(self.reiniciar)

        dir_lay.addWidget(self.btn_acao)
        dir_lay.addWidget(self.btn_reset)
        dir_lay.addStretch()

        layout.addLayout(esq, 1)
        layout.addLayout(dir_lay)

        self._atualizar_presets()
        self._atualizar_display()

    def _atualizar_presets(self):
        for m, b in self.btns_preset.items():
            if m == self.minutos_base:
                b.setStyleSheet("background-color: #FFFFFF; color: #09090B; border-radius: 13px; font-weight: bold; font-size: 11px; border: none;")
            else:
                b.setStyleSheet("background-color: rgba(255,255,255,0.08); color: #A1A1AA; border-radius: 13px; font-size: 11px; border: none;")

    def _atualizar_display(self):
        mins, segs = divmod(self.segundos_restantes, 60)
        self.lbl_tempo.setText(f"{mins:02d}:{segs:02d}")

    def definir_tempo(self, minutos):
        self.rodando = False
        self.timer.stop()
        self.minutos_base = minutos
        self.segundos_restantes = minutos * 60
        self.btn_acao.setText("Começar")
        self.lbl_desc.setText(f"Trabalho {minutos}' · Descanso 5'")
        self._atualizar_presets()
        self._atualizar_display()

    def alternar(self):
        if self.rodando:
            self.rodando = False
            self.timer.stop()
            self.btn_acao.setText("Retomar")
        else:
            self.rodando = True
            self.timer.start(1000)
            self.btn_acao.setText("Pausar")

    def reiniciar(self):
        self.definir_tempo(self.minutos_base)

    def _tick(self):
        if self.segundos_restantes > 0:
            self.segundos_restantes -= 1
            self._atualizar_display()
        else:
            self.rodando = False
            self.timer.stop()
            self.btn_acao.setText("Concluído!")


# ==========================================================
# CARD 3: TAREFAS (SALVAS EM JSON)
# ==========================================================
class CardTarefas(QWidget):
    def __init__(self):
        super().__init__()
        self.tarefas = self._carregar()

        lay = QHBoxLayout(self)
        lay.setContentsMargins(10, 6, 10, 6)
        lay.setSpacing(10)

        # Esquerda: contador + botões
        esq = QVBoxLayout()
        esq.setSpacing(4)
        self.lbl_cont = QLabel("0/0")
        self.lbl_cont.setStyleSheet("font-size: 26px; font-weight: bold; color: #FFFFFF;")
        lbl_sub = QLabel("feitas hoje")
        lbl_sub.setStyleSheet("font-size: 10px; color: #A1A1AA;")

        btn_add = QPushButton("Adicionar")
        btn_add.setFixedHeight(26)
        btn_add.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_add.setStyleSheet("background-color: #2ED573; color: #09090B; border-radius: 13px; font-weight: bold; font-size: 11px; border: none;")
        btn_add.clicked.connect(self.adicionar)

        btn_limpar = QPushButton("Limpar feitas")
        btn_limpar.setFixedHeight(22)
        btn_limpar.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_limpar.setStyleSheet("background-color: rgba(255,255,255,0.08); color: #A1A1AA; border-radius: 11px; font-size: 10px; border: none;")
        btn_limpar.clicked.connect(self.limpar_feitas)

        esq.addWidget(self.lbl_cont)
        esq.addWidget(lbl_sub)
        esq.addStretch()
        esq.addWidget(btn_add)
        esq.addWidget(btn_limpar)

        # Direita: lista com scroll
        self.area = QScrollArea()
        self.area.setWidgetResizable(True)
        self.area.setStyleSheet("QScrollArea { background: rgba(255,255,255,0.04); border-radius: 12px; border: none; }")
        self.lista_widget = QWidget()
        self.lista_widget.setStyleSheet("background: transparent;")
        self.lista_lay = QVBoxLayout(self.lista_widget)
        self.lista_lay.setContentsMargins(10, 8, 10, 8)
        self.lista_lay.setSpacing(4)
        self.area.setWidget(self.lista_widget)

        lay.addLayout(esq, 0)
        lay.addWidget(self.area, 1)

        self._renderizar()

    def _carregar(self):
        if os.path.exists(ARQUIVO_TAREFAS):
            try:
                with open(ARQUIVO_TAREFAS, "r", encoding="utf-8") as f:
                    return json.load(f)
            except Exception:
                return []
        return []

    def _salvar(self):
        try:
            with open(ARQUIVO_TAREFAS, "w", encoding="utf-8") as f:
                json.dump(self.tarefas, f, ensure_ascii=False, indent=2)
        except Exception as e:
            QMessageBox.warning(self, "Erro ao salvar tarefas", str(e))

    def _renderizar(self):
        while self.lista_lay.count():
            item = self.lista_lay.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

        feitas = sum(1 for t in self.tarefas if t["feita"])
        self.lbl_cont.setText(f"{feitas}/{len(self.tarefas)}")

        if not self.tarefas:
            vazio = QLabel("Nenhuma tarefa hoje.")
            vazio.setStyleSheet("color: #71717A; font-size: 11px;")
            self.lista_lay.addWidget(vazio)
        else:
            for idx, t in enumerate(self.tarefas):
                cb = QCheckBox(t["texto"])
                cb.setChecked(t["feita"])
                cb.setStyleSheet("QCheckBox { color: #E4E4E7; font-size: 12px; } QCheckBox::indicator { width: 14px; height: 14px; }")
                cb.stateChanged.connect(lambda estado, i=idx: self._alternar(i, estado))
                self.lista_lay.addWidget(cb)
        self.lista_lay.addStretch()

    def _alternar(self, idx, estado):
        self.tarefas[idx]["feita"] = bool(estado)
        self._salvar()
        self._renderizar()

    def adicionar(self):
        dlg = QInputDialog(None)
        dlg.setWindowTitle("Nova Tarefa")
        dlg.setLabelText("O que precisas fazer hoje?")
        dlg.setWindowFlags(Qt.WindowType.Dialog | Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.WindowCloseButtonHint)
        dlg.setStyleSheet("QWidget { background: #1e1e2e; color: #ffffff; font-size: 13px; } QLineEdit { background: #2b2b3d; color: #ffffff; padding: 6px; border: 1px solid #45475a; border-radius: 6px; } QPushButton { background: #2b2b3d; color: #ffffff; padding: 6px 14px; border-radius: 6px; } QPushButton:hover { background: #3e405b; }")
        janela = self.window()
        if janela:
            geo = janela.frameGeometry()
            dlg.adjustSize()
            dlg.move(geo.center().x() - dlg.width() // 2, geo.bottom() + 8)
        dlg.show()
        dlg.raise_()
        dlg.activateWindow()
        ok = bool(dlg.exec())
        texto = dlg.textValue()
        if ok and texto.strip():
            self.tarefas.append({"texto": texto.strip(), "feita": False})
            self._salvar()
            self._renderizar()

    def limpar_feitas(self):
        self.tarefas = [t for t in self.tarefas if not t["feita"]]
        self._salvar()
        self._renderizar()


# ==========================================================
# CARD 4: MEU PC
# ==========================================================
from PyQt6.QtCore import pyqtSignal as _PcPyqtSignal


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

        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 6, 10, 6)
        layout.setSpacing(6)

        grid = QGridLayout()
        grid.setSpacing(8)
        self.box_cpu, self.lbl_cpu, self.bar_cpu = self._criar_metrica("Processador")
        self.box_ram, self.lbl_ram, self.bar_ram = self._criar_metrica("Memória")
        self.box_disco, self.lbl_disco, self.bar_disco = self._criar_metrica("Disco C:")

        grid.addWidget(self.box_cpu, 0, 0)
        grid.addWidget(self.box_ram, 0, 1)
        grid.addWidget(self.box_disco, 1, 0)

        acoes_frame = QFrame()
        acoes_frame.setStyleSheet("QFrame { background: transparent; border: none; }")
        acoes_lay = QHBoxLayout(acoes_frame)
        acoes_lay.setContentsMargins(0, 0, 0, 0)
        acoes_lay.setSpacing(6)

        self.btn_otimizar = QPushButton("Otimizar PC")
        self.btn_otimizar.setFixedHeight(34)
        self.btn_otimizar.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_otimizar.setToolTip("Executa o optimizerDuck com ponto de restauração (o Windows pode pedir permissão).")
        self.btn_otimizar.setStyleSheet("""
            QPushButton {
                background-color: rgba(0, 229, 255, 0.16);
                color: #DDF8FF;
                border-radius: 10px;
                font-size: 11px;
                font-weight: bold;
                padding: 0 8px;
                border: 1px solid rgba(0, 229, 255, 0.42);
            }
            QPushButton:hover { background-color: rgba(0, 229, 255, 0.30); color: #FFFFFF; }
            QPushButton:disabled { background-color: rgba(255, 255, 255, 0.05); color: #71717A; border-color: rgba(255,255,255,0.08); }
        """)
        self.btn_otimizar.clicked.connect(self.executar_otimizacao)

        self.btn_diag = QPushButton("Diagnosticar")
        self.btn_diag.setFixedHeight(34)
        self.btn_diag.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_diag.setToolTip("Roda o diagnóstico geral do PC (StarkDiagnosticar) em segundo plano.")
        self.btn_diag.setStyleSheet("""
            QPushButton {
                background-color: rgba(46, 213, 115, 0.14);
                color: #D7FFE6;
                border-radius: 10px;
                font-size: 11px;
                font-weight: bold;
                padding: 0 8px;
                border: 1px solid rgba(46, 213, 115, 0.38);
            }
            QPushButton:hover { background-color: rgba(46, 213, 115, 0.28); color: #FFFFFF; }
            QPushButton:disabled { background-color: rgba(255, 255, 255, 0.05); color: #71717A; border-color: rgba(255,255,255,0.08); }
        """)
        self.btn_diag.clicked.connect(self.executar_diagnostico)

        acoes_lay.addWidget(self.btn_otimizar)
        acoes_lay.addWidget(self.btn_diag)
        grid.addWidget(acoes_frame, 1, 1)

        layout.addLayout(grid)

        rodape = QHBoxLayout()
        rodape.setContentsMargins(0, 0, 0, 0)
        rodape.setSpacing(6)

        self.lbl_info = QLabel("")
        self.lbl_info.setStyleSheet("font-size: 10px; color: #94A3B8;")
        rodape.addWidget(self.lbl_info, 1)

        self.btn_ver_diag = QPushButton("Último diag.")
        self.btn_ver_diag.setFixedHeight(26)
        self.btn_ver_diag.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_ver_diag.setToolTip("Abre o último diagnostico.json salvo em C:\\ProgramData\\StarkOtimizar.")
        self.btn_ver_diag.setStyleSheet("""
            QPushButton { background-color: rgba(255,255,255,0.06); color: #CBD5E1; border-radius: 8px; font-size: 10px; padding: 0 8px; border: 1px solid rgba(255,255,255,0.10); }
            QPushButton:hover { background-color: rgba(0,229,255,0.18); color: #FFFFFF; border-color: rgba(0,229,255,0.35); }
        """)
        self.btn_ver_diag.clicked.connect(self.abrir_ultimo_diagnostico)
        rodape.addWidget(self.btn_ver_diag)

        btn_taskmgr = QPushButton("Gerenciador ↗")
        btn_taskmgr.setFixedHeight(26)
        btn_taskmgr.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_taskmgr.setStyleSheet("""
            QPushButton { background-color: rgba(255,255,255,0.08); color: #E4E4E7; border-radius: 8px; font-size: 10px; padding: 0 9px; border: 1px solid rgba(255,255,255,0.10); }
            QPushButton:hover { background-color: rgba(255,255,255,0.16); color: #FFFFFF; }
        """)
        btn_taskmgr.clicked.connect(self._abrir_gerenciador)
        rodape.addWidget(btn_taskmgr)

        layout.addLayout(rodape)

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
            os.startfile("taskmgr.exe")
        except Exception as e:
            QMessageBox.warning(self, "Erro", f"Não foi possível abrir o Gerenciador de Tarefas:\n{e}")

    def _criar_metrica(self, titulo):
        frame = QFrame()
        frame.setStyleSheet("QFrame { background-color: rgba(255,255,255,0.04); border-radius: 10px; border: 1px solid rgba(255,255,255,0.06); }")
        lay = QVBoxLayout(frame)
        lay.setContentsMargins(10, 6, 10, 6)
        lay.setSpacing(4)
        topo = QHBoxLayout()
        t = QLabel(titulo)
        t.setStyleSheet("font-size: 11px; color: #A1A1AA; border: none; background: transparent;")
        val = QLabel("...")
        val.setStyleSheet("font-size: 11px; font-weight: bold; color: #FFFFFF; border: none; background: transparent;")
        topo.addWidget(t)
        topo.addStretch()
        topo.addWidget(val)
        bar = QProgressBar()
        bar.setRange(0, 100)
        bar.setTextVisible(False)
        bar.setFixedHeight(5)
        bar.setStyleSheet("QProgressBar { background-color: rgba(255,255,255,0.1); border-radius: 2px; border: none; } QProgressBar::chunk { background-color: #2ED573; border-radius: 2px; }")
        lay.addLayout(topo)
        lay.addWidget(bar)
        return frame, val, bar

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
class CardBrilho(QWidget):
    def __init__(self):
        super().__init__()
        layout = QHBoxLayout(self)
        layout.setContentsMargins(20, 6, 20, 4)
        layout.setSpacing(24)
        layout.addStretch()

        if TEM_SBC:
            try:
                monitores = sbc.list_monitors()
                brilhos = sbc.get_brightness()
            except Exception:
                monitores, brilhos = [], []
        else:
            monitores, brilhos = [], []

        if not monitores:
            lbl = QLabel("Nenhum monitor controlável detetado.")
            lbl.setStyleSheet("color: #71717A; font-size: 12px;")
            layout.addWidget(lbl)
        else:
            for idx, _ in enumerate(monitores[:2]):
                val_inicial = brilhos[idx] if idx < len(brilhos) and isinstance(brilhos[idx], int) else 80
                col = QVBoxLayout()
                col.setSpacing(4)
                col.setAlignment(Qt.AlignmentFlag.AlignCenter)
                lbl_pct = QLabel(f"{val_inicial}%")
                lbl_pct.setAlignment(Qt.AlignmentFlag.AlignCenter)
                lbl_pct.setStyleSheet("font-size: 11px; font-weight: bold; color: #FFFFFF;")
                slider = QSlider(Qt.Orientation.Vertical)
                slider.setRange(10, 100)
                slider.setValue(val_inicial)
                slider.setFixedSize(44, 72)
                slider.setStyleSheet("""
                    QSlider::groove:vertical { background: rgba(255,255,255,0.12); width: 40px; border-radius: 16px; }
                    QSlider::sub-page:vertical { background: transparent; border-radius: 16px; }
                    QSlider::add-page:vertical { background: #FFFFFF; border-radius: 16px; }
                    QSlider::handle:vertical { height: 0px; background: transparent; }
                """)

                def ao_mudar(v, disp=idx, label=lbl_pct):
                    label.setText(f"{v}%")
                    try:
                        sbc.set_brightness(v, display=disp)
                    except Exception:
                        pass

                slider.valueChanged.connect(ao_mudar)
                lbl_nome = QLabel("Tela 1" if idx == 0 else f"Tela {idx + 1}")
                lbl_nome.setAlignment(Qt.AlignmentFlag.AlignCenter)
                lbl_nome.setStyleSheet("font-size: 10px; color: #A1A1AA;")
                col.addWidget(lbl_pct)
                col.addWidget(slider, alignment=Qt.AlignmentFlag.AlignCenter)
                col.addWidget(lbl_nome)
                layout.addLayout(col)
        layout.addStretch()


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
class CardPainel(QWidget):
    def __init__(self, ir_para_pagina_fn):
        super().__init__()
        lay = QHBoxLayout(self)
        lay.setContentsMargins(10, 8, 10, 8)
        lay.setSpacing(8)

        # Box 1: CPU/RAM
        b1 = QFrame()
        b1.setStyleSheet("QFrame { background-color: rgba(255,255,255,0.04); border-radius: 12px; border: 1px solid rgba(255,255,255,0.06); }")
        l1 = QVBoxLayout(b1)
        l1.addWidget(self._titulo("MEU PC"))
        self.lbl_cpu = QLabel("CPU: --%")
        self.lbl_ram = QLabel("RAM: --%")
        self.lbl_cpu.setStyleSheet("font-size: 12px; color: #FFFFFF; border: none; background: transparent;")
        self.lbl_ram.setStyleSheet("font-size: 12px; color: #E4E4E7; border: none; background: transparent;")
        l1.addWidget(self.lbl_cpu)
        l1.addWidget(self.lbl_ram)
        l1.addStretch()

        # Box 2: Foco
        b2 = QFrame()
        b2.setStyleSheet("QFrame { background-color: rgba(255,255,255,0.04); border-radius: 12px; border: 1px solid rgba(255,255,255,0.06); }")
        l2 = QVBoxLayout(b2)
        l2.addWidget(self._titulo("FOCO"))
        lbl_f = QLabel("25:00")
        lbl_f.setStyleSheet("font-size: 22px; font-weight: 300; color: #FFFFFF; border: none; background: transparent;")
        btn_f = QPushButton("▶ Abrir")
        btn_f.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_f.setStyleSheet("background-color: #FFFFFF; color: #09090B; border-radius: 12px; font-weight: bold; font-size: 11px; padding: 4px 10px; border: none;")
        btn_f.clicked.connect(lambda: ir_para_pagina_fn(2))
        l2.addWidget(lbl_f)
        l2.addStretch()
        l2.addWidget(btn_f)

        # Box 3: Agentes
        b3 = QFrame()
        b3.setStyleSheet("QFrame { background-color: rgba(255,255,255,0.04); border-radius: 12px; border: 1px solid rgba(255,255,255,0.06); }")
        l3 = QVBoxLayout(b3)
        l3.addWidget(self._titulo("AGENTES"))
        lbl_a = QLabel(f"● Stark v{VERSAO_ATUAL}")
        lbl_a.setStyleSheet("font-size: 12px; color: #2ED573; border: none; background: transparent;")
        row_modo = QHBoxLayout()
        row_modo.setContentsMargins(0, 0, 0, 0)
        row_modo.setSpacing(4)
        self.lbl_modo_ia = QLabel("● API")
        self.lbl_modo_ia.setStyleSheet("font-size: 10px; color: #A1A1AA; border: none; background: transparent;")
        self.btn_alternar_modo = QPushButton("⇄ Render")
        self.btn_alternar_modo.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_alternar_modo.setFixedHeight(19)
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
        self.btn_alternar_modo.clicked.connect(self.alternar_modo_ia)
        row_modo.addWidget(self.lbl_modo_ia)
        row_modo.addStretch()
        row_modo.addWidget(self.btn_alternar_modo)
        l3.addWidget(lbl_a)
        l3.addLayout(row_modo)

        self.processo_voz = None
        self.btn_voz = QPushButton("🎤 Ativar Voz")
        self.btn_voz.setCursor(Qt.CursorShape.PointingHandCursor)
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
        self.btn_voz.clicked.connect(self.alternar_voz)
        l3.addWidget(self.btn_voz)

        self.btn_ouvir_pc = QPushButton("🎧 PC")
        self.btn_ouvir_pc.clicked.connect(self.alternar_ouvir_pc_ao_vivo)
        self._atualizar_btn_ouvir_pc(forcar=True)
        l3.addWidget(self.btn_ouvir_pc)
        self.btn_chave = QPushButton("⚙ Configurar IA")
        self.btn_chave.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_chave.setStyleSheet("""
            QPushButton {
                background-color: rgba(255, 255, 255, 0.08);
                color: #E4E4E7;
                border-radius: 10px;
                font-size: 10px;
                padding: 4px 8px;
                border: 1px solid rgba(255, 255, 255, 0.12);
            }
            QPushButton:hover { background-color: rgba(255, 255, 255, 0.18); }
        """)
        self.btn_chave.clicked.connect(self.configurar_chave_api)
        l3.addWidget(self.btn_chave)

        self.btn_checar_update = QPushButton("🔄 Atualizar")
        self.btn_checar_update.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_checar_update.setStyleSheet("""
            QPushButton {
                background-color: rgba(255, 255, 255, 0.08);
                color: #E4E4E7;
                border-radius: 10px;
                font-size: 10px;
                padding: 4px 8px;
                border: 1px solid rgba(255, 255, 255, 0.12);
            }
            QPushButton:hover { background-color: rgba(255, 255, 255, 0.18); }
        """)
        self.btn_checar_update.clicked.connect(lambda: self.window().verificar_atualizacao_manual())
        l3.addWidget(self.btn_checar_update)

        self.btn_update = QPushButton("Atualização disponível")
        self.btn_update.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_update.setStyleSheet("""
            QPushButton {
                background-color: #00D4FF;
                color: #09090B;
                border-radius: 10px;
                font-weight: bold;
                font-size: 10px;
                padding: 4px 8px;
                border: none;
            }
            QPushButton:hover { background-color: #5BE3FF; }
        """)
        self.btn_update.hide()
        l3.addWidget(self.btn_update)

        btn_sair = QPushButton("✕ Sair")
        btn_sair.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_sair.setStyleSheet("""
            QPushButton {
                background-color: rgba(255, 71, 87, 0.14);
                color: #FF6B81;
                border-radius: 10px;
                font-size: 10px;
                padding: 4px 8px;
                border: 1px solid rgba(255, 71, 87, 0.25);
            }
            QPushButton:hover { background-color: rgba(255, 71, 87, 0.30); color: #FFFFFF; }
        """)

        def sair_tudo():
            if self.processo_voz and self.processo_voz.poll() is None:
                self.processo_voz.terminate()
            QApplication.quit()

        btn_sair.clicked.connect(sair_tudo)
        l3.addWidget(btn_sair)
        l3.addStretch()

        lay.addWidget(b1, 1)
        lay.addWidget(b2, 1)
        lay.addWidget(b3, 1)

        self.timer = QTimer(self)
        self.timer.timeout.connect(self._atualizar)
        self.timer.start(2500)
        self._atualizar()
        self._atualizar_ui_modo_ia()

    def _titulo(self, txt):
        l = QLabel(txt)
        l.setStyleSheet("font-size: 10px; font-weight: bold; color: #71717A; letter-spacing: 1px; border: none; background: transparent;")
        return l

    def _atualizar(self):
        self.lbl_cpu.setText(f"CPU: {int(psutil.cpu_percent())}%")
        self.lbl_ram.setText(f"RAM: {int(psutil.virtual_memory().percent)}%")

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
    import os as _os
    from pathlib import Path as _Path
    if _os.name == "nt":
        base = _Path(_os.environ.get("APPDATA") or (_Path.home() / "AppData" / "Roaming"))
        return base / "Stark" / "ouvir_pc_ao_vivo.json"
    return _Path.home() / ".stark" / "ouvir_pc_ao_vivo.json"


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


class CardApps(QWidget):
    """Gerenciador de apps: escaneia Menu Iniciar do Windows + atalhos manuais."""

    sinal_apps_prontos = pyqtSignal(list)

    def __init__(self):
        super().__init__()
        from PyQt6.QtWidgets import QListWidget
        self._arq_manuais = Path(obter_pasta_dados()) / "apps_stark.json"
        self._apps_todos = []
        self._escaneando = False

        lay = QVBoxLayout(self)
        lay.setContentsMargins(10, 6, 10, 6)
        lay.setSpacing(6)

        barra = QHBoxLayout()
        barra.setSpacing(6)
        self.txt_busca = QLineEdit()
        self.txt_busca.setPlaceholderText("Filtrar apps instalados ou manuais...")
        self.txt_busca.setStyleSheet(
            "QLineEdit { background: rgba(255,255,255,0.07); color: #E8FCFF; "
            "border: 1px solid rgba(0,229,255,0.28); border-radius: 8px; padding: 5px 10px; font-size: 12px; }"
        )
        self.txt_busca.textChanged.connect(self._filtrar_lista)
        barra.addWidget(self.txt_busca, 1)

        btn_estilo = (
            "QPushButton { background: rgba(0,229,255,0.16); color: #E8FCFF; "
            "border: 1px solid rgba(0,229,255,0.35); border-radius: 8px; padding: 5px 10px; "
            "font-size: 11px; font-weight: 600; }"
            "QPushButton:hover { background: rgba(0,229,255,0.28); }"
        )
        btn_add = QPushButton("+ App")
        btn_add.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_add.setStyleSheet(btn_estilo)
        btn_add.clicked.connect(self._adicionar_manual)
        barra.addWidget(btn_add)

        btn_scan = QPushButton("Reescanear")
        btn_scan.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_scan.setStyleSheet(btn_estilo)
        btn_scan.clicked.connect(self.reescanear)
        barra.addWidget(btn_scan)
        lay.addLayout(barra)

        self.lista = QListWidget()
        self.lista.setStyleSheet(
            "QListWidget { background: rgba(3, 12, 20, 175); color: #E4F8FF; "
            "border: 1px solid rgba(0,229,255,0.22); border-radius: 10px; font-size: 12px; padding: 4px; }"
            "QListWidget::item { padding: 5px 8px; border-radius: 6px; }"
            "QListWidget::item:selected { background: rgba(0,229,255,0.24); color: #FFFFFF; }"
            "QListWidget::item:hover { background: rgba(0,229,255,0.12); }"
        )
        self.lista.itemDoubleClicked.connect(lambda _it: self._abrir_selecionado())
        lay.addWidget(self.lista, 1)

        rodape = QHBoxLayout()
        self.lbl_status = QLabel("Carregando aplicativos...")
        self.lbl_status.setStyleSheet("color: rgba(185,230,245,0.8); font-size: 11px;")
        rodape.addWidget(self.lbl_status, 1)

        btn_rem = QPushButton("Remover")
        btn_rem.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_rem.setStyleSheet(
            "QPushButton { background: rgba(255,92,119,0.16); color: #FFD0D8; "
            "border: 1px solid rgba(255,92,119,0.40); border-radius: 8px; padding: 4px 10px; font-size: 11px; }"
            "QPushButton:hover { background: rgba(255,92,119,0.32); }"
        )
        btn_rem.clicked.connect(self._remover_manual)
        rodape.addWidget(btn_rem)

        btn_abrir = QPushButton("Abrir")
        btn_abrir.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_abrir.setStyleSheet(btn_estilo)
        btn_abrir.clicked.connect(self._abrir_selecionado)
        rodape.addWidget(btn_abrir)
        lay.addLayout(rodape)

        self.sinal_apps_prontos.connect(self._ao_carregar_apps)
        QTimer.singleShot(250, self.reescanear)

    def _carregar_manuais(self) -> list[dict]:
        if not self._arq_manuais.exists():
            return []
        try:
            dados = json.loads(self._arq_manuais.read_text(encoding="utf-8"))
            if isinstance(dados, list):
                return [x for x in dados if isinstance(x, dict) and x.get("nome") and x.get("caminho")]
        except Exception:
            pass
        return []

    def _salvar_manuais(self, itens: list[dict]):
        self._arq_manuais.parent.mkdir(parents=True, exist_ok=True)
        self._arq_manuais.write_text(json.dumps(itens, ensure_ascii=False, indent=2), encoding="utf-8")

    def reescanear(self):
        if self._escaneando:
            return
        self._escaneando = True
        self.lbl_status.setText("Escaneando Menu Iniciar...")

        def _worker():
            encontrados = []
            vistos = set()
            for m in self._carregar_manuais():
                chave = (m["nome"].strip().lower(), m["caminho"].strip().lower())
                if chave not in vistos:
                    vistos.add(chave)
                    encontrados.append({"nome": m["nome"].strip(), "caminho": m["caminho"].strip(), "manual": True})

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
                            encontrados.append({"nome": nome, "caminho": caminho, "manual": False})
                except Exception:
                    pass

            encontrados.sort(key=lambda x: (0 if x["manual"] else 1, x["nome"].lower()))
            self._escaneando = False
            self.sinal_apps_prontos.emit(encontrados)

        threading.Thread(target=_worker, daemon=True, name="StarkScanApps").start()

    def _ao_carregar_apps(self, lista_apps: list):
        self._apps_todos = lista_apps
        self._filtrar_lista(self.txt_busca.text())

    def _filtrar_lista(self, filtro: str = ""):
        from PyQt6.QtWidgets import QListWidgetItem
        termo = (filtro or "").strip().lower()
        self.lista.clear()
        qtd = 0
        for item in self._apps_todos:
            if termo and termo not in item["nome"].lower():
                continue
            prefixo = "★ " if item.get("manual") else "• "
            wi = QListWidgetItem(prefixo + item["nome"])
            wi.setData(Qt.ItemDataRole.UserRole, item)
            wi.setToolTip(item["caminho"])
            self.lista.addItem(wi)
            qtd += 1
        self.lbl_status.setText(f"{qtd} app(s) exibido(s)")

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
        try:
            os.startfile(caminho)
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
            "Executaveis e atalhos (*.exe *.lnk *.bat *.cmd *.url);;Todos (*.*)",
        )
        if not arq:
            return
        sugestao = Path(arq).stem
        nome, ok = QInputDialog.getText(self, "Nome do aplicativo", "Nome para exibir no Stark:", text=sugestao)
        if not ok or not nome.strip():
            return
        manuais = self._carregar_manuais()
        manuais.append({"nome": nome.strip(), "caminho": arq})
        self._salvar_manuais(manuais)
        self.reescanear()

    def _remover_manual(self):
        wi = self.lista.currentItem()
        if wi is None:
            return
        dados = wi.data(Qt.ItemDataRole.UserRole) or {}
        if not dados.get("manual"):
            self.lbl_status.setText("Apenas apps adicionados manualmente (★) podem ser removidos.")
            return
        manuais = [
            m for m in self._carregar_manuais()
            if not (m["nome"] == dados.get("nome") and m["caminho"] == dados.get("caminho"))
        ]
        self._salvar_manuais(manuais)
        self.reescanear()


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


class CardOlhoDeDeus(QWidget):
    """Lancador isolado do Olho de Deus 3D (stark-v3) + leitura rapida de localizacao."""

    def __init__(self, pedir_loc_fn):
        super().__init__()
        self._pedir_loc_fn = pedir_loc_fn
        self._proc_olho = None
        self._coords = None
        self._v3_dir = Path.home() / "Documents" / "stark-v3"
        self._log_olho = Path(obter_pasta_dados()) / "olho_de_deus.log"

        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 12, 14, 12)
        lay.setSpacing(10)

        titulo = QLabel("OLHO DE DEUS  —  MUNDO AO VIVO (STARK-V3)")
        titulo.setStyleSheet("color: #00E5FF; font-size: 12px; font-weight: 700; letter-spacing: 1px;")
        lay.addWidget(titulo)

        self.lbl_loc = QLabel("Clique em 'Atualizar Localizacao' para consultar cidade, IP e coordenadas.")
        self.lbl_loc.setWordWrap(True)
        self.lbl_loc.setStyleSheet(
            "background: rgba(3,12,20,175); color: #E8FCFF; border: 1px solid rgba(0,229,255,0.22); "
            "border-radius: 10px; padding: 10px; font-size: 12px;"
        )
        lay.addWidget(self.lbl_loc)

        botoes = QHBoxLayout()
        botoes.setSpacing(8)
        estilo_pri = (
            "QPushButton { background: rgba(0,229,255,0.26); color: #FFFFFF; "
            "border: 1px solid #00E5FF; border-radius: 10px; padding: 9px 14px; "
            "font-size: 12px; font-weight: 700; }"
            "QPushButton:hover { background: rgba(0,229,255,0.40); }"
        )
        estilo_sec = (
            "QPushButton { background: rgba(255,255,255,0.08); color: #DDF6FF; "
            "border: 1px solid rgba(0,229,255,0.30); border-radius: 10px; padding: 9px 12px; "
            "font-size: 11px; font-weight: 600; }"
            "QPushButton:hover { background: rgba(0,229,255,0.18); }"
        )

        btn_abrir = QPushButton("Abrir Olho de Deus 3D")
        btn_abrir.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_abrir.setStyleSheet(estilo_pri)
        btn_abrir.clicked.connect(self.abrir_olho)
        botoes.addWidget(btn_abrir)

        btn_fechar = QPushButton("Fechar 3D")
        btn_fechar.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_fechar.setStyleSheet(estilo_sec)
        btn_fechar.clicked.connect(self.fechar_olho)
        botoes.addWidget(btn_fechar)

        btn_loc = QPushButton("Atualizar Local")
        btn_loc.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_loc.setStyleSheet(estilo_sec)
        btn_loc.clicked.connect(self._pedir_loc_fn)
        botoes.addWidget(btn_loc)

        btn_mapa = QPushButton("Abrir Mapa")
        btn_mapa.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_mapa.setStyleSheet(estilo_sec)
        btn_mapa.clicked.connect(self._abrir_mapa)
        botoes.addWidget(btn_mapa)
        lay.addLayout(botoes)

        self.lbl_status = QLabel("Executado em processo isolado para manter o holograma leve e sem conflito de modulos.")
        self.lbl_status.setWordWrap(True)
        self.lbl_status.setStyleSheet("color: rgba(185,230,245,0.75); font-size: 11px;")
        lay.addWidget(self.lbl_status)
        lay.addStretch()

    def atualizar_localizacao_texto(self, texto: str, coords=None):
        self.lbl_loc.setText(texto)
        if coords:
            self._coords = coords

    def _abrir_mapa(self):
        if self._coords:
            lat, lon = self._coords
            webbrowser.open(f"https://www.google.com/maps?q={lat},{lon}")
        else:
            webbrowser.open("https://www.google.com/maps")

    def abrir_olho(self):
        if self._proc_olho is not None and self._proc_olho.poll() is None:
            self.lbl_status.setText("Olho de Deus 3D ja esta aberto.")
            return
        v3_src = self._v3_dir / "src"
        arq_ui = v3_src / "stark" / "olho_de_deus_ui.py"
        if not arq_ui.exists():
            self.lbl_status.setText(f"Nao encontrei {arq_ui}.")
            return
        py_exec = sys.executable
        if getattr(sys, "frozen", False):
            py_exec = shutil.which("python") or shutil.which("py") or ""
            if not py_exec:
                self.lbl_status.setText("Python nao encontrado no PATH para abrir o Olho de Deus do stark-v3.")
                return
        script = (
            "import sys\n"
            "from PyQt6.QtCore import Qt, QTimer\n"
            "from PyQt6.QtGui import QColor, QLinearGradient, QPainter\n"
            "from PyQt6.QtWidgets import QApplication\n"
            "from stark.olho_de_deus_ui import JanelaOlhoDeDeus\n"
            "\n"
            "class OlhoDeDeusCheio(JanelaOlhoDeDeus):\n"
            "    def __init__(self, *args, **kwargs):\n"
            "        super().__init__(*args, **kwargs)\n"
            "        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, False)\n"
            "        self.setAutoFillBackground(True)\n"
            "        self.setWindowOpacity(1.0)\n"
            "        pal = self.palette()\n"
            "        pal.setColor(self.backgroundRole(), QColor(2, 10, 24))\n"
            "        self.setPalette(pal)\n"
            "\n"
            "    def setAttribute(self, attr, on=True):\n"
            "        if attr == Qt.WidgetAttribute.WA_TranslucentBackground:\n"
            "            on = False\n"
            "        return super().setAttribute(attr, on)\n"
            "\n"
            "    def setWindowOpacity(self, level):\n"
            "        return super().setWindowOpacity(1.0)\n"
            "\n"
            "    def paintEvent(self, event):\n"
            "        p = QPainter(self)\n"
            "        grad = QLinearGradient(0, 0, self.width(), self.height())\n"
            "        grad.setColorAt(0.0, QColor(1, 5, 14))\n"
            "        grad.setColorAt(0.5, QColor(3, 13, 30))\n"
            "        grad.setColorAt(1.0, QColor(1, 6, 16))\n"
            "        p.fillRect(self.rect(), grad)\n"
            "        p.end()\n"
            "        super().paintEvent(event)\n"
            "\n"
            "app = QApplication(sys.argv)\n"
            "w = OlhoDeDeusCheio(tema='stark', modo='universo')\n"
            "geo = app.primaryScreen().geometry()\n"
            "w.setGeometry(geo)\n"
            "w.showFullScreen()\n"
            "w.raise_()\n"
            "w.activateWindow()\n"
            "QTimer.singleShot(120, lambda: (w.setGeometry(app.primaryScreen().geometry()), w.showFullScreen(), w.raise_(), w.activateWindow()))\n"
            "sys.exit(app.exec())\n"
        )
        # Fecha o menu holografico para nao ficar por cima do globo
        try:
            win = self.window()
            if hasattr(win, "_dono") and hasattr(win._dono, "_fechar_menu"):
                win._dono._fechar_menu()
            elif hasattr(win, "hide"):
                win.hide()
        except Exception:
            pass
        try:
            env = os.environ.copy()
            env["PYTHONPATH"] = str(v3_src)
            self._log_olho.parent.mkdir(parents=True, exist_ok=True)
            log_fh = open(self._log_olho, "w", encoding="utf-8")
            self._proc_olho = subprocess.Popen(
                [py_exec, "-c", script],
                cwd=str(self._v3_dir),
                env=env,
                stdout=log_fh,
                stderr=log_fh,
                creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
            )
            self.lbl_status.setText("Olho de Deus 3D aberto em tela cheia.")
        except Exception as exc:
            self.lbl_status.setText(f"Erro ao iniciar Olho de Deus: {exc}")

    def fechar_olho(self):
        if self._proc_olho is not None and self._proc_olho.poll() is None:
            self._proc_olho.terminate()
            self._proc_olho = None
            self.lbl_status.setText("Olho de Deus 3D fechado.")
        else:
            self.lbl_status.setText("Nenhuma janela do Olho de Deus aberta.")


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


def _salvar_senha_bloqueio(senha: str) -> None:
    import secrets
    salt = secrets.token_hex(16)
    h = _hash_senha_bloqueio(senha, salt)
    arq = _caminho_bloqueio_json()
    arq.parent.mkdir(parents=True, exist_ok=True)
    arq.write_text(json.dumps({"salt": salt, "hash": h}, indent=2), encoding="utf-8")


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


class TelaBloqueioHolografica(QWidget):
    """Overlay fullscreen de bloqueio holografico estilo stark-v3."""

    desbloqueado = pyqtSignal()

    def __init__(self):
        super().__init__(None)
        self._fase = 0.0
        self._forcar_fechar = False
        self.setWindowTitle("Stark — Sistema Bloqueado")
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)

        lay = QVBoxLayout(self)
        lay.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.setSpacing(12)

        self.lbl_relogio = QLabel("00:00")
        self.lbl_relogio.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_relogio.setStyleSheet("color: #E6FBFF; font-size: 46px; font-weight: 700; background: transparent;")
        lay.addWidget(self.lbl_relogio)

        self.lbl_titulo = QLabel("STARK  —  ACESSO BLOQUEADO")
        self.lbl_titulo.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_titulo.setStyleSheet("color: #00E5FF; font-size: 14px; font-weight: 700; letter-spacing: 3px; background: transparent;")
        lay.addWidget(self.lbl_titulo)

        lay.addSpacing(120)  # espaco para o anel orbital central

        linha = QHBoxLayout()
        linha.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.edit_senha = QLineEdit()
        self.edit_senha.setEchoMode(QLineEdit.EchoMode.Password)
        self.edit_senha.setPlaceholderText("Digite a senha da trava...")
        self.edit_senha.setFixedWidth(260)
        self.edit_senha.setStyleSheet(
            "QLineEdit { background: rgba(5, 22, 36, 230); color: #FFFFFF; "
            "border: 1px solid #00E5FF; border-radius: 10px; padding: 9px 14px; font-size: 13px; }"
        )
        self.edit_senha.returnPressed.connect(self._tentar_desbloquear)
        linha.addWidget(self.edit_senha)

        btn = QPushButton("Desbloquear")
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        btn.setStyleSheet(
            "QPushButton { background: rgba(0,229,255,0.28); color: #FFFFFF; "
            "border: 1px solid #00E5FF; border-radius: 10px; padding: 9px 16px; font-size: 13px; font-weight: 700; }"
            "QPushButton:hover { background: rgba(0,229,255,0.45); }"
        )
        btn.clicked.connect(self._tentar_desbloquear)
        linha.addWidget(btn)
        lay.addLayout(linha)

        self.lbl_msg = QLabel("")
        self.lbl_msg.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_msg.setStyleSheet("color: #FF8FA3; font-size: 12px; font-weight: 600; background: transparent;")
        lay.addWidget(self.lbl_msg)

        self._timer = QTimer(self)
        self._timer.setInterval(40)
        self._timer.timeout.connect(self._tick)

    def ativar(self):
        self._forcar_fechar = False
        self.edit_senha.clear()
        self.lbl_msg.clear()
        self.lbl_relogio.setText(datetime.datetime.now().strftime("%H:%M"))
        geo = QApplication.primaryScreen().geometry()
        self.setGeometry(geo)
        self.showFullScreen()
        self.raise_()
        self.activateWindow()
        self.edit_senha.setFocus()
        self._timer.start()

    def desbloquear_remoto(self):
        self._forcar_fechar = True
        self._timer.stop()
        self.hide()
        self.desbloqueado.emit()

    def encerrar_forca(self):
        self._forcar_fechar = True
        self._timer.stop()
        self.close()

    def _tentar_desbloquear(self):
        if _validar_senha_bloqueio(self.edit_senha.text()):
            self.desbloquear_remoto()
        else:
            self.lbl_msg.setText("Senha incorreta.")
            self.edit_senha.clear()
            self.edit_senha.setFocus()

    def _tick(self):
        self._fase += 0.05
        self.lbl_relogio.setText(datetime.datetime.now().strftime("%H:%M"))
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
        from PyQt6.QtCore import QRectF
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = float(self.width()), float(self.height())
        p.fillRect(self.rect(), QColor(3, 10, 18, 245))

        cx, cy = w / 2.0, h / 2.0 - 10.0
        halo = QRadialGradient(cx, cy, 240.0)
        halo.setColorAt(0.0, QColor(0, 229, 255, 65))
        halo.setColorAt(1.0, QColor(0, 229, 255, 0))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(halo))
        p.drawEllipse(QPointF(cx, cy), 240.0, 240.0)

        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(QColor(0, 229, 255, 190), 2.5))
        ang = int((self._fase * 42.0) % 360)
        p.drawArc(QRectF(cx - 56, cy - 56, 112, 112), ang * 16, 110 * 16)
        p.drawArc(QRectF(cx - 56, cy - 56, 112, 112), (ang + 180) * 16, 110 * 16)
        p.setPen(QPen(QColor(143, 235, 255, 110), 1.4))
        p.drawEllipse(QPointF(cx, cy), 42.0, 42.0)

        # Cadeado central
        p.setPen(QPen(QColor(225, 250, 255, 240), 2.4))
        p.drawArc(QRectF(cx - 12, cy - 22, 24, 24), 0, 180 * 16)
        p.setBrush(QBrush(QColor(6, 28, 44, 230)))
        p.drawRoundedRect(QRectF(cx - 17, cy - 10, 34, 26), 5.0, 5.0)
        p.setBrush(QBrush(QColor(0, 229, 255, 255)))
        p.setPen(Qt.PenStyle.NoPen)
        p.drawEllipse(QPointF(cx, cy + 3), 3.0, 3.0)


class CardBloqueio(QWidget):
    """Configuracao da trava holografica e bloqueio rapido do Windows."""

    def __init__(self, ativar_trava_fn):
        super().__init__()
        self._ativar_trava_fn = ativar_trava_fn

        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 12, 14, 12)
        lay.setSpacing(10)

        titulo = QLabel("TRAVA DE BLOQUEIO STARK")
        titulo.setStyleSheet("color: #00E5FF; font-size: 12px; font-weight: 700; letter-spacing: 1px;")
        lay.addWidget(titulo)

        self.lbl_estado = QLabel("")
        self.lbl_estado.setStyleSheet("color: #E8FCFF; font-size: 12px;")
        lay.addWidget(self.lbl_estado)

        linha_senha = QHBoxLayout()
        linha_senha.setSpacing(6)
        estilo_in = (
            "QLineEdit { background: rgba(255,255,255,0.07); color: #FFFFFF; "
            "border: 1px solid rgba(0,229,255,0.30); border-radius: 8px; padding: 6px 10px; font-size: 12px; }"
        )
        self.txt_senha = QLineEdit()
        self.txt_senha.setEchoMode(QLineEdit.EchoMode.Password)
        self.txt_senha.setPlaceholderText("Nova senha (min. 4 caracteres)")
        self.txt_senha.setStyleSheet(estilo_in)
        linha_senha.addWidget(self.txt_senha, 1)

        self.txt_conf = QLineEdit()
        self.txt_conf.setEchoMode(QLineEdit.EchoMode.Password)
        self.txt_conf.setPlaceholderText("Confirmar senha")
        self.txt_conf.setStyleSheet(estilo_in)
        linha_senha.addWidget(self.txt_conf, 1)

        btn_salvar = QPushButton("Salvar Senha")
        btn_salvar.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_salvar.setStyleSheet(
            "QPushButton { background: rgba(0,229,255,0.18); color: #E8FCFF; "
            "border: 1px solid rgba(0,229,255,0.40); border-radius: 8px; padding: 6px 12px; font-size: 11px; font-weight: 600; }"
            "QPushButton:hover { background: rgba(0,229,255,0.32); }"
        )
        btn_salvar.clicked.connect(self._salvar_senha)
        linha_senha.addWidget(btn_salvar)
        lay.addLayout(linha_senha)

        botoes = QHBoxLayout()
        botoes.setSpacing(8)
        btn_travar = QPushButton("Ativar Trava Stark Agora")
        btn_travar.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_travar.setStyleSheet(
            "QPushButton { background: rgba(0,229,255,0.26); color: #FFFFFF; "
            "border: 1px solid #00E5FF; border-radius: 10px; padding: 9px 14px; font-size: 12px; font-weight: 700; }"
            "QPushButton:hover { background: rgba(0,229,255,0.42); }"
        )
        btn_travar.clicked.connect(self._ativar_trava_fn)
        botoes.addWidget(btn_travar)

        lay.addLayout(botoes)

        dica = QLabel("A senha e salva apenas como hash PBKDF2-SHA256 em %APPDATA%\\Stark\\bloqueio_stark.json.")
        dica.setWordWrap(True)
        dica.setStyleSheet("color: rgba(185,230,245,0.68); font-size: 10px;")
        lay.addWidget(dica)
        lay.addStretch()
        self.atualizar_status()

    def atualizar_status(self):
        if _tem_senha_bloqueio():
            self.lbl_estado.setText("Status: senha configurada e pronta para uso.")
        else:
            self.lbl_estado.setText("Status: nenhuma senha configurada ainda. Defina uma abaixo antes de travar.")

    def _salvar_senha(self):
        s1 = self.txt_senha.text()
        s2 = self.txt_conf.text()
        if len(s1) < 4:
            self.lbl_estado.setText("A senha precisa ter pelo menos 4 caracteres.")
            return
        if s1 != s2:
            self.lbl_estado.setText("As senhas nao coincidem.")
            return
        _salvar_senha_bloqueio(s1)
        self.txt_senha.clear()
        self.txt_conf.clear()
        self.lbl_estado.setText("Senha salva com sucesso! Clique em 'Ativar Trava Stark Agora' quando quiser.")


class CardAgenda(QWidget):
    """Relogio digital ao vivo + calendario mensal destacando hoje."""

    _DIAS_SEM = (
        "Segunda-feira", "Terca-feira", "Quarta-feira",
        "Quinta-feira", "Sexta-feira", "Sabado", "Domingo",
    )
    _MESES = (
        "janeiro", "fevereiro", "marco", "abril", "maio", "junho",
        "julho", "agosto", "setembro", "outubro", "novembro", "dezembro",
    )

    def __init__(self):
        super().__init__()
        from PyQt6.QtCore import QDate, QLocale, Qt, QTimer
        from PyQt6.QtWidgets import QCalendarWidget, QHBoxLayout, QLabel, QPushButton, QVBoxLayout

        self._hoje_destacado = QDate.currentDate()

        lay = QHBoxLayout(self)
        lay.setContentsMargins(6, 4, 6, 4)
        lay.setSpacing(10)

        # Coluna esquerda: relogio + data por extenso + botao Hoje
        col_esq = QVBoxLayout()
        col_esq.setContentsMargins(0, 4, 0, 4)
        col_esq.setSpacing(4)

        lbl_tit = QLabel("HORARIO & DATA")
        lbl_tit.setStyleSheet("color: #8FEBFF; font-size: 10px; font-weight: 700; letter-spacing: 1px;")
        col_esq.addWidget(lbl_tit)

        self.lbl_hora = QLabel("00:00:00")
        self.lbl_hora.setStyleSheet("color: #00E5FF; font-size: 26px; font-weight: 700;")
        col_esq.addWidget(self.lbl_hora)

        self.lbl_dia_sem = QLabel("")
        self.lbl_dia_sem.setStyleSheet("color: #FFFFFF; font-size: 13px; font-weight: 700;")
        col_esq.addWidget(self.lbl_dia_sem)

        self.lbl_data = QLabel("")
        self.lbl_data.setWordWrap(True)
        self.lbl_data.setStyleSheet("color: #A8E9F5; font-size: 11px;")
        col_esq.addWidget(self.lbl_data)

        col_esq.addStretch(1)

        btn_hoje = QPushButton("Ir para hoje")
        btn_hoje.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_hoje.setStyleSheet(
            "QPushButton { background: rgba(0,229,255,0.14); color: #DDF8FF; "
            "border: 1px solid rgba(0,229,255,0.40); border-radius: 8px; "
            "font-size: 10px; font-weight: 700; padding: 4px 10px; }"
            "QPushButton:hover { background: rgba(0,229,255,0.28); color: #FFFFFF; }"
        )
        btn_hoje.clicked.connect(self.ir_para_hoje)
        col_esq.addWidget(btn_hoje, 0, Qt.AlignmentFlag.AlignLeft)

        w_esq = QWidget()
        w_esq.setFixedWidth(164)
        w_esq.setLayout(col_esq)
        lay.addWidget(w_esq)

        # Coluna direita: calendario compacto
        self.cal = QCalendarWidget()
        self.cal.setLocale(QLocale(QLocale.Language.Portuguese, QLocale.Country.Brazil))
        self.cal.setGridVisible(False)
        self.cal.setVerticalHeaderFormat(QCalendarWidget.VerticalHeaderFormat.NoVerticalHeader)
        self.cal.setHorizontalHeaderFormat(QCalendarWidget.HorizontalHeaderFormat.SingleLetterDayNames)
        self.cal.setStyleSheet(
            "QCalendarWidget QWidget { background-color: #061826; color: #E6FBFF; alternate-background-color: #082032; }"
            "QCalendarWidget QWidget#qt_calendar_navigationbar { background-color: #041320; border-bottom: 1px solid rgba(0,229,255,0.28); }"
            "QCalendarWidget QToolButton { color: #8FEBFF; background: transparent; border: none; font-size: 11px; font-weight: 700; padding: 2px 6px; }"
            "QCalendarWidget QToolButton:hover { background: rgba(0,229,255,0.18); border-radius: 5px; }"
            "QCalendarWidget QToolButton::menu-indicator { image: none; width: 0px; }"
            "QCalendarWidget QMenu { background-color: #061826; color: #E6FBFF; border: 1px solid rgba(0,229,255,0.35); }"
            "QCalendarWidget QSpinBox { background-color: #061826; color: #00E5FF; border: 1px solid rgba(0,229,255,0.30); border-radius: 4px; font-size: 11px; }"
            "QCalendarWidget QAbstractItemView:enabled { background-color: #051624; color: #DDF8FF; font-size: 10px; selection-background-color: #00B8D4; selection-color: #021018; outline: 0; }"
            "QCalendarWidget QAbstractItemView:disabled { color: #3B5F70; }"
        )
        self._destacar_hoje(self._hoje_destacado)
        lay.addWidget(self.cal, 1)

        self._timer_relogio = QTimer(self)
        self._timer_relogio.setInterval(1000)
        self._timer_relogio.timeout.connect(self._atualizar_relogio)
        self._timer_relogio.start()
        self._atualizar_relogio()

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

    def _atualizar_relogio(self) -> None:
        from PyQt6.QtCore import QDate

        agora = datetime.datetime.now()
        self.lbl_hora.setText(agora.strftime("%H:%M:%S"))
        self.lbl_dia_sem.setText(self._DIAS_SEM[agora.weekday()])
        self.lbl_data.setText(f"{agora.day} de {self._MESES[agora.month - 1]} de {agora.year}")
        hoje = QDate.currentDate()
        if hoje != self._hoje_destacado:
            self._destacar_hoje(hoje)

    def ir_para_hoje(self) -> None:
        from PyQt6.QtCore import QDate

        hoje = QDate.currentDate()
        if hoje != self._hoje_destacado:
            self._destacar_hoje(hoje)
        self.cal.setSelectedDate(hoje)
        self.cal.showToday()
        self._atualizar_relogio()


class JanelaPopupMenu(QWidget):
    """Janela independente do menu holografico (2 linhas de abas sem aperto)."""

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
        self.card_foco = CardFoco()
        self.card_tarefas = CardTarefas()
        self.card_pc = CardMeuPC()
        self.card_brilho = CardBrilho()
        self.card_apps = CardApps()
        self.card_casa = CardCasa()
        self.card_olho = CardOlhoDeDeus(self._dono._buscar_localizacao_async)
        self.card_bloqueio = CardBloqueio(self._dono.ativar_bloqueio)
        self.card_painel = CardPainel(self._dono.ir_para_pagina)
        self.card_agenda = CardAgenda()

        self.stack = QStackedWidget()
        self.stack.setStyleSheet("QStackedWidget { background: transparent; border: none; }")
        self.stack.addWidget(self.card_midia)     # 0
        self.stack.addWidget(self.card_clima)     # 1
        self.stack.addWidget(self.card_foco)      # 2
        self.stack.addWidget(self.card_tarefas)   # 3
        self.stack.addWidget(self.card_pc)        # 4
        self.stack.addWidget(self.card_brilho)    # 5
        self.stack.addWidget(self.card_apps)      # 6
        self.stack.addWidget(self.card_casa)      # 7
        self.stack.addWidget(self.card_olho)      # 8
        self.stack.addWidget(self.card_bloqueio)  # 9
        self.stack.addWidget(self.card_painel)    # 10
        self.stack.addWidget(self.card_agenda)    # 11
        menu_lay.addWidget(self.stack, 1)

        self.setFixedWidth(largura)
        self._altura_base = altura_corpo + 132
        self.setFixedHeight(self._altura_base)

    def definir_contexto(self, texto: str = ""):
        t = texto.strip()
        if t:
            self.lbl_contexto.setText(t[:180])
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
                    "border-radius: 10px; font-size: 11px; font-weight: 700; padding: 4px 8px; }"
                )
            else:
                btn.setStyleSheet(
                    "QPushButton { background: rgba(255,255,255,0.05); color: rgba(205,236,248,0.82); "
                    "border: 1px solid rgba(0,229,255,0.20); border-radius: 10px; font-size: 11px; font-weight: 600; padding: 4px 8px; }"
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
    """Holograma fixo no topo + janelas independentes + Apps, Casa, Olho de Deus e Bloqueio."""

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

        self._estado_arquivo = Path(obter_pasta_dados()) / "estado_holo.json"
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
        self.janela_menu.hide()

        self.tela_bloqueio = TelaBloqueioHolografica()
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
            self._abrir_aba_direta(9, "Defina uma senha de pelo menos 4 caracteres antes de ativar a trava.")
            return
        self._fechar_menu()
        self._esconder_info()
        self.holograma.definir_bloqueado(True)
        self.tela_bloqueio.ativar()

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

    def _rotear_intencao(self, pergunta: str = "", ferramenta: str = "", painel: str = "", aba: str = ""):
        import re

        aba_n = self._normalizar_texto(aba)
        painel_n = self._normalizar_texto(painel)
        ferr_n = self._normalizar_texto(ferramenta)
        texto = self._normalizar_texto(f"{ferramenta} {pergunta}")

        mapa_abas = {
            "midia": 0, "musica": 0, "spotify": 0,
            "clima": 1, "tempo": 1,
            "foco": 2, "pomodoro": 2, "timer": 2,
            "tarefa": 3, "tarefas": 3, "lembretes": 3,
            "pc": 4, "meu pc": 4, "meu_pc": 4, "otimizacao": 4, "diagnostico": 4,
            "brilho": 5, "tela": 5,
            "app": 6, "apps": 6, "aplicativos": 6, "programas": 6,
            "casa": 7, "hub": 7, "alexa": 7, "dispositivos": 7,
            "olho": 8, "olho de deus": 8, "olho_de_deus": 8, "globo": 8,
            "bloqueio": 9, "trava": 9, "lock": 9,
            "sistema": 10, "config": 10, "atualizacao": 10, "api": 10, "voz": 10,
            "agenda": 11, "calendario": 11, "relogio": 11, "hora": 11, "horario": 11, "data": 11,
        }
        if aba_n == "olho_3d":
            return ("acao", "olho_3d")
        if aba_n in ("localizacao", "local", "gps", "ip", "mapa"):
            return ("acao", "localizacao")
        if aba_n in mapa_abas:
            return ("aba", mapa_abas[aba_n])

        if painel_n in ("hora", "horario", "data", "calendario", "agenda", "relogio"):
            return ("aba", 11)
        if painel_n in ("localizacao", "local", "gps", "ip", "mapa"):
            return ("acao", "localizacao")
        if painel_n == "olho_3d":
            return ("acao", "olho_3d")
        if painel_n in mapa_abas:
            return ("aba", mapa_abas[painel_n])

        if ferr_n:
            if any(k in ferr_n for k in ("bloquear", "travar", "lock_workstation", "lock_screen", "lock_pc")):
                return ("acao", "bloquear")
            if "olho" in ferr_n or "globo" in ferr_n:
                return ("acao", "olho_3d")
            if any(k in ferr_n for k in ("localiza", "endereco_ip", "gps")):
                return ("acao", "localizacao")
            if any(k in ferr_n for k in ("otimizar", "diagnosticar", "limpar_temporarios")):
                return ("aba", 4)
            if any(k in ferr_n for k in ("clima", "previsao", "chuva", "tempo_")):
                return ("aba", 1)
            if any(k in ferr_n for k in ("current_time", "hora", "horario", "data", "dia_da_semana", "dias_ate", "calend", "relog")):
                return ("aba", 11)
            if any(k in ferr_n for k in ("musica", "volume", "spotify", "midia")):
                return ("aba", 0)
            if any(k in ferr_n for k in ("app", "programa")):
                return ("aba", 6)
            if any(k in ferr_n for k in ("alexa", "aparelho", "casa", "hub")):
                return ("aba", 7)
            if any(k in ferr_n for k in ("tarefa", "lembrete", "agenda")):
                return ("aba", 3)

        if not texto:
            return (None, None)

        if (
            any(k in texto for k in ("olho de deus", "mundo ao vivo", "globo 3d", "abre o globo", "abrir globo", "mostra o globo", "satelite", "estacao espacial"))
            or re.search(r"iss", texto)
        ):
            return ("acao", "olho_3d")

        if any(k in texto for k in ("localizacao", "onde estou", "onde eu estou", "minha cidade", "meu bairro", "meu endereco", "meu ip", "coordenada", "gps", "em que cidade", "em que bairro", "meu local")):
            return ("acao", "localizacao")

        regras = [
            (("otimiz", "diagnost", "desempenho", "meu pc", "computador", "cpu", "processador", "memoria ram", "uso de ram", "disco", "ssd", "temperatura do pc", "temperatura da cpu", "lento", "travando", "gerenciador de tarefas", "limpar temporarios"), ("aba", 4)),
            (("trava de bloqueio", "tela de bloqueio", "bloquear tela", "bloquear o pc", "menu de bloqueio", "trava stark"), ("aba", 9)),
            (("controlador de casa", "smart home", "alexa", "luz da ", "lampada", "tomada", "ar condicionado", "aparelho", "hub casa"), ("aba", 7)),
            (("meus apps", "lista de apps", "abrir app", "abrir programa", "gerenciar apps", "aplicativos"), ("aba", 6)),
            (("foco", "pomodoro", "timer", "cronometro", "temporizador", "tempo de foco", "concentrar", "contagem"), ("aba", 2)),
            (("brilho", "claridade", "escurecer tela", "clarear tela", "luz da tela"), ("aba", 5)),
            (("tarefa", "lembrete", "afazer", "pendencia", "pendente", "o que tenho pra fazer"), ("aba", 3)),
            (("musica", "midia", "spotify", "tocando", "pausar", "proxima musica", "musica anterior", "play", "pause"), ("aba", 0)),
            (("clima", "previsao", "vai chover", "chuva", "temperatura", "umidade", "calor", "frio", "quantos graus", "tempo hoje", "tempo agora"), ("aba", 1)),
            (("que hora", "qual a hora", "qual hora", "hora certa", "horario", "que dia", "dia e hoje", "dia de hoje", "qual o dia", "qual a data", "data de hoje", "dia da semana", "calendario", "relogio", "agenda"), ("aba", 11)),
            (("atualiza", "nova versao", "chave api", "configuracao", "configurar api", "ativar voz", "parar voz"), ("aba", 10)),
        ]
        for chaves, destino in regras:
            if any(k in texto for k in chaves):
                return destino

        if re.search(r"horas?", texto):
            return ("aba", 11)

        return (None, None)

    def _refrescar_card_aba(self, indice: int):
        try:
            if indice == 1 and hasattr(self.janela_menu.card_clima, "atualizar_clima"):
                self.janela_menu.card_clima.atualizar_clima()
            elif indice == 3 and hasattr(self.janela_menu.card_tarefas, "_renderizar"):
                self.janela_menu.card_tarefas._renderizar()
            elif indice == 4 and hasattr(self.janela_menu.card_pc, "atualizar"):
                self.janela_menu.card_pc.atualizar()
            elif indice == 8:
                self._buscar_localizacao_async()
            elif indice == 9:
                self.janela_menu.card_bloqueio.atualizar_status()
        except Exception:
            pass

    def _abrir_aba_direta(self, indice: int, contexto: str = ""):
        self._info_visivel = False
        self._painel_dinamico = ""
        self._info_expira_em = 0.0
        self.janela_info.hide()

        self.indice_atual = max(0, min(int(indice), len(PAGINAS) - 1))
        self.stack.setCurrentIndex(self.indice_atual)
        self.janela_menu.atualizar_abas(self.indice_atual)
        self.janela_menu.definir_contexto(contexto)
        self._refrescar_card_aba(self.indice_atual)
        if self.indice_atual == 11 and hasattr(self.janela_menu, 'card_agenda'):
            self.janela_menu.card_agenda.ir_para_hoje()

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
            texto = "Nao foi possivel consultar a localizacao agora."
            coords = None
            try:
                r = requests.get("https://ipapi.co/json/", timeout=5)
                if r.status_code == 200:
                    d = r.json()
                    partes = [p for p in (d.get("city", ""), d.get("region", ""), d.get("country_name", "")) if p]
                    local = ", ".join(partes) if partes else "Local desconhecido"
                    ip = d.get("ip", "")
                    lat = d.get("latitude")
                    lon = d.get("longitude")
                    if lat is not None and lon is not None:
                        coords = (lat, lon)
                    linha2 = f"IP: {ip}" if ip else ""
                    if coords:
                        linha2 = f"{linha2}  |  {lat}, {lon}" if linha2 else f"{lat}, {lon}"
                    texto = f"{local}\n{linha2}".strip()
                else:
                    raise RuntimeError("fallback")
            except Exception:
                try:
                    r2 = requests.get("http://ip-api.com/json/?lang=pt-BR", timeout=5)
                    if r2.status_code == 200:
                        d2 = r2.json()
                        partes = [p for p in (d2.get("city", ""), d2.get("regionName", ""), d2.get("country", "")) if p]
                        local = ", ".join(partes) if partes else "Local desconhecido"
                        ip = d2.get("query", "")
                        lat = d2.get("lat")
                        lon = d2.get("lon")
                        if lat is not None and lon is not None:
                            coords = (lat, lon)
                        texto = f"{local}\nIP: {ip}  |  {lat}, {lon}".strip()
                except Exception:
                    pass
            finally:
                self._buscando_loc = False
            self._localizacao_pronta.emit("Localizacao", texto, coords)

        threading.Thread(target=_worker, daemon=True, name="StarkGeoIP").start()

    def _ao_receber_localizacao(self, titulo: str, texto: str, coords):
        self.janela_menu.card_olho.atualizar_localizacao_texto(texto, coords)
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
                elif self._info_visivel:
                    self._posicionar_abaixo_do_holo(self.janela_info, self._largura_info, self.janela_info.height())
        elif acao == a_cent:
            self._posicao_fixa = True
            self._centralizar_no_topo()
            if self.expandida:
                self._posicionar_abaixo_do_holo(self.janela_menu, self.janela_menu.width(), self.janela_menu.height())
            elif self._info_visivel:
                self._posicionar_abaixo_do_holo(self.janela_info, self._largura_info, self.janela_info.height())
        elif acao == a_sair:
            self._encerrar_janelas()
            QApplication.quit()

    def _executar_demo_animacoes(self):
        import time
        self._fechar_menu()
        self._estado_demo_ate = time.monotonic() + 7.5
        self._mostrar_info("ouvindo", "Microfone", "Que horas sao?", "Capturando sua voz...", ttl=2.6)
        QTimer.singleShot(
            2400,
            lambda: self._mostrar_info("pensando", "Stark", "Que horas sao?", "Consultando o sistema...", ttl=2.6),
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

    def _mostrar_info(self, estado: str, titulo: str = "", pergunta: str = "", corpo: str = "", ttl: float = 8.0, painel: str = ""):
        import time
        self._fechar_menu()
        self.holograma.definir_estado(estado)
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
        self._info_expira_em = time.monotonic() + max(2.0, ttl) if ttl > 0 else 0.0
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
            if st.st_mtime_ns == self._ultimo_mtime_ns:
                return
            self._ultimo_mtime_ns = st.st_mtime_ns
            dados = json.loads(self._estado_arquivo.read_text(encoding="utf-8-sig"))
            if not isinstance(dados, dict):
                return
        except Exception:
            return

        seq = dados.get("seq")
        if seq is not None and seq == self._ultimo_seq:
            return
        if seq is not None:
            self._ultimo_seq = seq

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

        estado = str(dados.get("estado", "ocioso"))
        titulo = str(dados.get("titulo", "Stark"))
        pergunta = str(dados.get("pergunta", ""))
        resposta = str(dados.get("resposta", dados.get("conteudo", "")))
        painel = str(dados.get("painel", ""))
        aba = str(dados.get("aba", ""))
        ferramenta = str(dados.get("ferramenta", dados.get("tool", "")))
        ttl = float(dados.get("ttl", 9.0) or 9.0)

        if "nivel" in dados:
            try:
                self.holograma.definir_nivel_audio(float(dados["nivel"]))
            except Exception:
                pass

        self.holograma.definir_estado(estado)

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
            proc_olho = getattr(self.janela_menu.card_olho, "_proc_olho", None)
            olho_rodando = proc_olho is not None and proc_olho.poll() is None
            repetido = (chave_rota == ultima_chave) and ((agora_mono - ultimo_ts) < 12.0) and (self.expandida or olho_rodando)
            nova_rota = bool(chave_rota.strip("|")) and not repetido

        if nova_rota:
            tipo, alvo = self._rotear_intencao(pergunta, ferramenta, painel, aba)
            if tipo is not None:
                self._ultima_chave_rota = chave_rota
                self._ultima_ts_rota = agora_mono
            if tipo == "acao" and alvo == "bloquear":
                self.ativar_bloqueio()
                return
            if tipo == "acao" and alvo == "olho_3d":
                ctx = f"Voce: {pergunta.strip()}" if pergunta.strip() else "Abrindo Olho de Deus 3D..."
                if resposta.strip():
                    ctx += f"  —  {resposta.strip()}"
                self._abrir_aba_direta(8, ctx)
                QTimer.singleShot(140, self.janela_menu.card_olho.abrir_olho)
                return
            if tipo == "acao" and alvo == "localizacao":
                ctx = f"Voce: {pergunta.strip()}" if pergunta.strip() else "Consultando localizacao..."
                if resposta.strip():
                    ctx += f"  —  {resposta.strip()}"
                self._abrir_aba_direta(8, ctx)
                self._buscar_localizacao_async()
                return
            if tipo == "aba":
                ctx = f"Voce: {pergunta.strip()}" if pergunta.strip() else f"Modulo: {PAGINAS[alvo]}"
                if resposta.strip():
                    ctx += f"  —  {resposta.strip()}"
                self._abrir_aba_direta(alvo, ctx)
                return
            if tipo == "info":
                self._mostrar_info(estado, titulo or alvo.title(), pergunta, resposta, ttl=ttl, painel=alvo)
                return

        if self.expandida:
            if resposta.strip() and pergunta.strip():
                self.janela_menu.definir_contexto(f"Voce: {pergunta.strip()}  —  {resposta.strip()}")
            elif resposta.strip():
                self.janela_menu.definir_contexto(resposta.strip())
            return

        if pergunta or resposta:
            self._mostrar_info(estado, titulo, pergunta, resposta, ttl=ttl)
        elif estado in ("pensando", "falando", "respondendo"):
            self._mostrar_info(estado, titulo, "", "", ttl=ttl)
        elif estado in ("ocioso", "idle") and self._info_visivel:
            self._info_expira_em = min(self._info_expira_em, time.monotonic() + 2.5)

    def _sincronizar_estado_holograma(self):
        _painel_pc = getattr(self, "card_painel", None)
        if _painel_pc is not None and hasattr(_painel_pc, "_atualizar_btn_ouvir_pc"):
            _painel_pc._atualizar_btn_ouvir_pc()
        import time
        agora = time.monotonic()
        proc = getattr(self.card_painel, "processo_voz", None)
        ativa = bool(proc is not None and proc.poll() is None)
        self.holograma.definir_voz_ativa(ativa)

        if agora < self._estado_demo_ate:
            return

        self._ler_estado_externo()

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


if __name__ == "__main__":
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
    sys.exit(app.exec())