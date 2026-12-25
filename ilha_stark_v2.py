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


VERSAO_ATUAL = "2.0.17"
REPO_GITHUB = "isaqueleonez/assistente-stark"
URL_RELEASES_API = f"https://api.github.com/repos/{REPO_GITHUB}/releases/latest"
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

LARGURA_COMPACTA = 165
ALTURA_COMPACTA = 44

LARGURA_EXPANDIDA = 520
ALTURA_EXPANDIDA = 195

PAGINAS = [
    "Mídia",
    "Clima",
    "Foco",
    "Tarefas",
    "Meu PC",
    "Brilho",
    "Painel"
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
class OlhosStark(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(44, 22)
        self.piscando = False

        # Pisca suavemente a cada ~4 segundos
        self.timer_piscar = QTimer(self)
        self.timer_piscar.timeout.connect(self._iniciar_piscar)
        self.timer_piscar.start(4000)

    def _iniciar_piscar(self):
        self.piscando = True
        self.update()
        QTimer.singleShot(130, self._fim_piscar)

    def _fim_piscar(self):
        self.piscando = False
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)

        # Brilho azul-ciano (estilo Reator Arc) atrás dos olhos
        for cx in (12, 32):
            grad = QRadialGradient(cx, 11, 13)
            grad.setColorAt(0, QColor(0, 212, 255, 130))
            grad.setColorAt(1, QColor(0, 212, 255, 0))
            p.setBrush(QBrush(grad))
            p.setPen(Qt.PenStyle.NoPen)
            p.drawEllipse(cx - 13, -2, 26, 26)

        # Desenho dos olhos angulares da máscara
        p.setBrush(QBrush(QColor("#E0F9FF")))
        p.setPen(Qt.PenStyle.NoPen)

        if self.piscando:
            # Fendas finas inclinadas quando pisca
            olho_esq = QPolygonF([
                QPointF(4, 10), QPointF(19, 12),
                QPointF(18, 13.5), QPointF(5, 11.5)
            ])
            olho_dir = QPolygonF([
                QPointF(25, 12), QPointF(40, 10),
                QPointF(39, 11.5), QPointF(26, 13.5)
            ])
        else:
            # Formato trapezoidal clássico do visor
            olho_esq = QPolygonF([
                QPointF(3, 7), QPointF(19, 10),
                QPointF(17, 14), QPointF(5, 12)
            ])
            olho_dir = QPolygonF([
                QPointF(25, 10), QPointF(41, 7),
                QPointF(39, 12), QPointF(27, 14)
            ])

        p.drawPolygon(olho_esq)
        p.drawPolygon(olho_dir)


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
class CardMeuPC(QWidget):
    def __init__(self):
        super().__init__()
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

        acoes = QVBoxLayout()
        btn_taskmgr = QPushButton("Gerenciador ↗")
        btn_taskmgr.setFixedHeight(28)
        btn_taskmgr.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_taskmgr.setStyleSheet("""
            QPushButton { background-color: rgba(255,255,255,0.08); color: #E4E4E7; border-radius: 10px; font-size: 11px; padding: 0 10px; border: 1px solid rgba(255,255,255,0.08); }
            QPushButton:hover { background-color: rgba(255,255,255,0.16); }
        """)
        btn_taskmgr.clicked.connect(self._abrir_gerenciador)
        acoes.addStretch()
        acoes.addWidget(btn_taskmgr)
        grid.addLayout(acoes, 1, 1)

        layout.addLayout(grid)
        self.lbl_info = QLabel("")
        self.lbl_info.setStyleSheet("font-size: 10px; color: #71717A;")
        layout.addWidget(self.lbl_info)

        self.timer = QTimer(self)
        self.timer.timeout.connect(self.atualizar)
        self.timer.start(2000)
        self.atualizar()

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

    def atualizar(self):
        cpu = int(psutil.cpu_percent())
        ram = psutil.virtual_memory()
        disco = psutil.disk_usage("C:\\")
        self.lbl_cpu.setText(f"{cpu}%")
        self.bar_cpu.setValue(cpu)
        self.lbl_ram.setText(f"{ram.used/(1024**3):.1f} / {ram.total/(1024**3):.0f} GB")
        self.bar_ram.setValue(int(ram.percent))
        self.lbl_disco.setText(f"{disco.used/(1024**3):.1f} / {disco.total/(1024**3):.0f} GB")
        self.bar_disco.setValue(int(disco.percent))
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
            r = requests.get(
                URL_RELEASES_API,
                timeout=6,
                headers={"Accept": "application/vnd.github+json"}
            )
            if r.status_code != 200:
                if avisar_se_atualizado:
                    self.sem_atualizacao.emit()
                return
            dados = r.json()
            tag = dados.get("tag_name", "").strip()
            url_pagina = dados.get("html_url", f"https://github.com/{REPO_GITHUB}/releases")

            # Procura o anexo Instalar_Stark.exe (ou qualquer .exe) para baixar direto
            url_download = url_pagina
            for asset in dados.get("assets", []):
                nome = asset.get("name", "").lower()
                if nome == "instalar_stark.exe" or nome.endswith(".exe"):
                    url_download = asset.get("browser_download_url", url_pagina)
                    break

            if tag and _versao_para_tupla(tag) > _versao_para_tupla(VERSAO_ATUAL):
                self.atualizacao_encontrada.emit(tag, url_download)
            elif avisar_se_atualizado:
                self.sem_atualizacao.emit()
        except Exception:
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
        lbl_a2 = QLabel("● Gemini Pronto")
        lbl_a2.setStyleSheet("font-size: 11px; color: #A1A1AA; border: none; background: transparent;")
        l3.addWidget(lbl_a)
        l3.addWidget(lbl_a2)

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
        dlg.setWindowTitle("Configurar Agentes / Chaves API")
        dlg.setWindowFlags(dlg.windowFlags() | Qt.WindowType.WindowStaysOnTopHint)
        dlg.setFixedSize(460, 210)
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

        lay.addWidget(QLabel("Escolha o agente / provedor de IA:"))
        combo = QComboBox()
        combo.addItems(list(PROVEDORES_IA.keys()))
        lay.addWidget(combo)

        lbl_var = QLabel("")
        lbl_var.setStyleSheet("color: #A1A1AA; font-size: 11px;")
        lay.addWidget(lbl_var)

        campo = QLineEdit()
        campo.setPlaceholderText("Cole sua chave de API aqui...")
        lay.addWidget(campo)

        def atualizar_provedor():
            nome = combo.currentText()
            var_nome, _ = PROVEDORES_IA[nome]
            lbl_var.setText(f"Variável no .env: {var_nome}")
            campo.setText(self._ler_chave_env(var_nome))

        combo.currentIndexChanged.connect(atualizar_provedor)
        atualizar_provedor()

        botoes = QHBoxLayout()
        btn_site = QPushButton("🌐 Pegar Chave")
        btn_site.clicked.connect(lambda: webbrowser.open(PROVEDORES_IA[combo.currentText()][1]))

        btn_salvar = QPushButton("Salvar")
        btn_salvar.setStyleSheet("background-color: #2ED573; color: #09090B; padding: 6px 16px; border-radius: 6px; font-weight: bold;")

        def ao_salvar():
            var_nome, _ = PROVEDORES_IA[combo.currentText()]
            chave = campo.text().strip()
            if not chave:
                return
            try:
                self._salvar_chave_env(var_nome, chave)
            except Exception as e:
                QMessageBox.warning(dlg, "Erro ao salvar", f"Não foi possível salvar a chave:\n{e}")
                return
            msg = QMessageBox(dlg)
            msg.setWindowTitle("Salvo")
            msg.setText(f"Chave de {combo.currentText()} salva em {var_nome}!")
            msg.setWindowFlags(msg.windowFlags() | Qt.WindowType.WindowStaysOnTopHint)
            msg.setStyleSheet("QMessageBox { background-color: #18181B; } QLabel { color: #FFFFFF; } QPushButton { background-color: #27272A; color: #FFFFFF; padding: 5px 14px; border-radius: 6px; }")
            msg.exec()

        btn_salvar.clicked.connect(ao_salvar)

        btn_fechar = QPushButton("Fechar")
        btn_fechar.clicked.connect(dlg.close)

        botoes.addWidget(btn_site)
        botoes.addStretch()
        botoes.addWidget(btn_fechar)
        botoes.addWidget(btn_salvar)
        lay.addLayout(botoes)

        # Posiciona logo abaixo da Ilha Stark
        topo = self.window().geometry()
        dlg.move(topo.center().x() - 230, topo.bottom() + 12)
        dlg.exec()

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

        if getattr(sys, "frozen", False):
            cmd = [sys.executable, "--modo", "voz"]
        else:
            cmd = [sys.executable, "-m", "stark", "--modo", "voz"]

        try:
            env = os.environ.copy()
            env["STARK_SEM_UI"] = "1"
            env.update(self._ler_todas_chaves_env())
            if not getattr(sys, "frozen", False):
                env["PYTHONPATH"] = os.path.join(pasta_base, "src")
            self.processo_voz = subprocess.Popen(
                cmd,
                cwd=pasta_dados,
                env=env,
                creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
            )
            self.btn_voz.setText("🔴 Parar Voz")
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


# ==========================================================
# JANELA PRINCIPAL DA ILHA
# ==========================================================
class IlhaStarkV2(QWidget):
    def __init__(self):
        super().__init__()
        self.expandida = False
        self.indice_atual = 0

        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint |
            Qt.WindowType.WindowStaysOnTopHint |
            Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)

        self.container = QFrame(self)
        self.container.setObjectName("Container")
        self.container.setStyleSheet("""
            QFrame#Container {
                background-color: rgba(14, 15, 18, 245);
                border-radius: 22px;
                border: 1px solid rgba(255, 255, 255, 0.08);
            }
            QLabel { color: #FFFFFF; font-family: 'Segoe UI', sans-serif; }
            QPushButton#SetaNav {
                background-color: rgba(255, 255, 255, 0.06);
                color: #A1A1AA;
                border-radius: 14px;
                border: none;
                font-size: 16px;
                font-weight: bold;
            }
            QPushButton#SetaNav:hover { background-color: rgba(255, 255, 255, 0.16); color: #FFFFFF; }
        """)

        self.olhos = OlhosStark()
        self.lbl_titulo = QLabel(PAGINAS[self.indice_atual])
        self.lbl_titulo.setStyleSheet("font-size: 13px; font-weight: bold; color: #FFFFFF;")
        self.lbl_titulo.hide()

        self.lbl_hora = QLabel("00:00")
        self.lbl_hora.setStyleSheet("font-size: 14px; font-weight: 600; color: #E4E4E7;")

        header_layout = QHBoxLayout()
        header_layout.setContentsMargins(14, 0, 14, 0)
        header_layout.addWidget(self.olhos)
        header_layout.addSpacing(6)
        header_layout.addWidget(self.lbl_titulo)
        header_layout.addStretch()
        header_layout.addWidget(self.lbl_hora)

        self.header_widget = QWidget()
        self.header_widget.setFixedHeight(ALTURA_COMPACTA)
        self.header_widget.setLayout(header_layout)

        self.corpo_widget = QWidget()
        self.corpo_widget.hide()
        corpo_layout = QHBoxLayout(self.corpo_widget)
        corpo_layout.setContentsMargins(10, 0, 10, 4)

        self.btn_esq = QPushButton("‹")
        self.btn_esq.setObjectName("SetaNav")
        self.btn_esq.setFixedSize(28, 28)
        self.btn_esq.clicked.connect(lambda: self.mudar_pagina(-1))

        self.stack = QStackedWidget()
        self.stack.addWidget(CardMidia())
        self.stack.addWidget(CardClima())
        self.stack.addWidget(CardFoco())
        self.stack.addWidget(CardTarefas())
        self.stack.addWidget(CardMeuPC())
        self.stack.addWidget(CardBrilho())
        self.card_painel = CardPainel(self.ir_para_pagina)
        self.stack.addWidget(self.card_painel)

        self.btn_dir = QPushButton("›")
        self.btn_dir.setObjectName("SetaNav")
        self.btn_dir.setFixedSize(28, 28)
        self.btn_dir.clicked.connect(lambda: self.mudar_pagina(1))

        corpo_layout.addWidget(self.btn_esq)
        corpo_layout.addWidget(self.stack, 1)
        corpo_layout.addWidget(self.btn_dir)

        self.rodape_widget = QWidget()
        self.rodape_widget.hide()
        rodape_layout = QHBoxLayout(self.rodape_widget)
        rodape_layout.setContentsMargins(0, 0, 0, 10)
        rodape_layout.setSpacing(6)
        rodape_layout.addStretch()

        self.pontos = []
        for i in range(len(PAGINAS)):
            ponto = QFrame()
            ponto.setCursor(Qt.CursorShape.PointingHandCursor)
            ponto.mousePressEvent = lambda e, idx=i: self.ir_para_pagina(idx)
            rodape_layout.addWidget(ponto)
            self.pontos.append(ponto)
        rodape_layout.addStretch()

        layout_principal = QVBoxLayout(self.container)
        layout_principal.setContentsMargins(0, 0, 0, 0)
        layout_principal.setSpacing(0)
        layout_principal.addWidget(self.header_widget)
        layout_principal.addWidget(self.corpo_widget, 1)
        layout_principal.addWidget(self.rodape_widget)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(self.container)

        self.anim = QPropertyAnimation(self, b"geometry")
        self.anim.setDuration(220)
        self.anim.setEasingCurve(QEasingCurve.Type.OutCubic)

        self.timer_hora = QTimer(self)
        self.timer_hora.timeout.connect(self._atualizar_hora)
        self.timer_hora.start(1000)
        self._atualizar_hora()

        self._atualizar_pontos()
        self._posicionar_topo(LARGURA_COMPACTA, ALTURA_COMPACTA, animar=False)

        self.verificador = VerificadorAtualizacao()
        self.verificador.atualizacao_encontrada.connect(self._ao_encontrar_atualizacao)
        self.verificador.sem_atualizacao.connect(self._ao_estar_atualizado)
        QTimer.singleShot(3000, self.verificador.iniciar)

    def verificar_atualizacao_manual(self):
        self.card_painel.btn_checar_update.setEnabled(False)
        self.card_painel.btn_checar_update.setText("Verificando...")
        self.verificador.iniciar(avisar_se_atualizado=True)

    def _ao_estar_atualizado(self):
        self.card_painel.btn_checar_update.setEnabled(True)
        self.card_painel.btn_checar_update.setText("🔄 Atualizar")

        msg = QMessageBox(self)
        msg.setWindowTitle("Stark Atualizado")
        msg.setText(f"Você já está usando a versão mais recente (v{VERSAO_ATUAL}).")
        msg.setIcon(QMessageBox.Icon.Information)
        msg.setStandardButtons(QMessageBox.StandardButton.Ok)
        msg.setWindowFlags(msg.windowFlags() | Qt.WindowType.WindowStaysOnTopHint)
        msg.setStyleSheet("""
            QMessageBox { background-color: #18181B; border: 1px solid #3F3F46; }
            QLabel { color: #FFFFFF; font-size: 12px; }
            QPushButton { background-color: #27272A; color: #FFFFFF; padding: 6px 16px; border-radius: 6px; font-weight: bold; }
            QPushButton:hover { background-color: #3F3F46; }
        """)
        msg.exec()

    def _ao_encontrar_atualizacao(self, versao_nova, url):
        self.card_painel.btn_checar_update.setEnabled(True)
        self.card_painel.btn_checar_update.setText("🔄 Atualizar")
        self.card_painel.mostrar_atualizacao(versao_nova, url)

        msg = QMessageBox(self)
        msg.setWindowTitle("Atualização do Stark")
        msg.setText(
            f"Nova versão disponível: {versao_nova}\n"
            f"Você está usando a v{VERSAO_ATUAL}.\n\n"
            "Deseja baixar e instalar agora?"
        )
        msg.setIcon(QMessageBox.Icon.Information)
        msg.setStandardButtons(QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
        msg.setDefaultButton(QMessageBox.StandardButton.Yes)
        msg.setWindowFlags(msg.windowFlags() | Qt.WindowType.WindowStaysOnTopHint)
        msg.setStyleSheet("""
            QMessageBox { background-color: #18181B; border: 1px solid #3F3F46; }
            QLabel { color: #FFFFFF; font-size: 12px; }
            QPushButton { background-color: #27272A; color: #FFFFFF; padding: 6px 16px; border-radius: 6px; font-weight: bold; }
            QPushButton:hover { background-color: #3F3F46; }
        """)
        # Fechar no "X" retorna Rejected / No e NÃO fecha o Stark
        resp = msg.exec()
        if resp == QMessageBox.StandardButton.Yes:
            self.card_painel._baixar_e_instalar(versao_nova, url)

    def _atualizar_hora(self):
        self.lbl_hora.setText(datetime.datetime.now().strftime("%H:%M"))

    def _posicionar_topo(self, w, h, animar=True):
        tela = QApplication.primaryScreen().geometry()
        x = (tela.width() - w) // 2
        y = 12
        destino = QRect(x, y, w, h)
        if animar:
            self.anim.stop()
            self.anim.setStartValue(self.geometry())
            self.anim.setEndValue(destino)
            self.anim.start()
        else:
            self.setGeometry(destino)

    def _atualizar_pontos(self):
        for i, ponto in enumerate(self.pontos):
            if i == self.indice_atual:
                ponto.setFixedSize(20, 5)
                ponto.setStyleSheet("background-color: #FFFFFF; border-radius: 2px;")
            else:
                ponto.setFixedSize(5, 5)
                ponto.setStyleSheet("background-color: rgba(255, 255, 255, 0.25); border-radius: 2px;")
        self.lbl_titulo.setText(PAGINAS[self.indice_atual])

    def mudar_pagina(self, delta):
        self.ir_para_pagina((self.indice_atual + delta) % len(PAGINAS))

    def ir_para_pagina(self, indice):
        self.indice_atual = indice
        self.stack.setCurrentIndex(indice)
        self._atualizar_pontos()

    def alternar_expansao(self):
        self.expandida = not self.expandida
        if self.expandida:
            self.lbl_titulo.show()
            self.corpo_widget.show()
            self.rodape_widget.show()
            self._posicionar_topo(LARGURA_EXPANDIDA, ALTURA_EXPANDIDA, animar=True)
        else:
            self.lbl_titulo.hide()
            self.corpo_widget.hide()
            self.rodape_widget.hide()
            self._posicionar_topo(LARGURA_COMPACTA, ALTURA_COMPACTA, animar=True)

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and event.position().y() <= ALTURA_COMPACTA:
            self.alternar_expansao()
        super().mousePressEvent(event)

    def wheelEvent(self, event):
        if self.expandida:
            self.mudar_pagina(-1 if event.angleDelta().y() > 0 else 1)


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