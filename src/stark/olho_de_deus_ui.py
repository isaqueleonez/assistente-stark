from __future__ import annotations

import math
import random
import threading
from datetime import datetime, timedelta, timezone
from typing import Any

from PyQt6.QtCore import QPoint, QPointF, QRectF, Qt, QTimer
from PyQt6.QtGui import (
    QColor,
    QFont,
    QKeyEvent,
    QMouseEvent,
    QPainter,
    QPainterPath,
    QPen,
    QRadialGradient,
    QWheelEvent,
)
from PyQt6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from stark.nucleo.dados_mundo import (
    BASE_LAT,
    BASE_LON,
    CIDADES,
    CONTINENTES,
    GerenciadorDadosMundo,
    calcular_satelites_modelo,
    calcular_sistema_solar,
    calcular_sol_utc,
)

R_TERRA = 115.0
CAM_DIST = 760.0

TEMAS_COSMOS: dict[str, dict[str, str]] = {
    "stark": {
        "destaque": "#00e5ff",
        "secundario": "#4c8dff",
        "nebulosa_a": "#00a6ff",
        "nebulosa_b": "#5d3dff",
        "nucleo": "#e8fdff",
        "texto": "#e6fbff",
        "suave": "#8ecad6",
        "vidro": "#030d18",
        "alerta": "#ffaa40",
        "perigo": "#ff4d6d",
        "ok": "#3df0a5",
        "btn_bg": "rgba(5, 22, 36, 195)",
        "btn_borda": "rgba(0, 229, 255, 118)",
        "btn_ativo": "rgba(0, 229, 255, 72)",
    },
    "sexta_feira": {
        "destaque": "#ffb347",
        "secundario": "#ff6a3d",
        "nebulosa_a": "#ff9e2c",
        "nebulosa_b": "#d9466a",
        "nucleo": "#fff6e5",
        "texto": "#fff4e0",
        "suave": "#dfc095",
        "vidro": "#140b03",
        "alerta": "#ffd166",
        "perigo": "#ff526f",
        "ok": "#5ef2a5",
        "btn_bg": "rgba(38, 22, 8, 195)",
        "btn_borda": "rgba(255, 179, 71, 128)",
        "btn_ativo": "rgba(255, 179, 71, 74)",
    },
}


def _cor(hex_str: str, alpha: int = 255) -> QColor:
    c = QColor(hex_str)
    c.setAlpha(max(0, min(255, int(alpha))))
    return c


def _lat_lon_para_xyz(lat_deg: float, lon_deg: float, raio: float) -> tuple[float, float, float]:
    """Sistema destro: +X Leste (+90°), +Y Norte (+90°), +Z Meridiano de Greenwich (0°)."""
    phi = math.radians(lat_deg)
    lam = math.radians(lon_deg)
    cp = math.cos(phi)
    return raio * cp * math.sin(lam), raio * math.sin(phi), raio * cp * math.cos(lam)


def _ang_curto(delta: float) -> float:
    return (delta + math.pi) % math.tau - math.pi


def _fmt_coord(lat: float, lon: float) -> str:
    ns = "N" if lat >= 0 else "S"
    ew = "L" if lon >= 0 else "O"
    return f"{abs(lat):.2f}°{ns}, {abs(lon):.2f}°{ew}"


def _ret_colide(r: tuple[float, float, float, float], lista: list[tuple[float, float, float, float]]) -> bool:
    x1, y1, w1, h1 = r
    for x2, y2, w2, h2 in lista:
        if not (x1 + w1 < x2 or x2 + w2 < x1 or y1 + h1 < y2 or y2 + h2 < y1):
            return True
    return False


class JanelaOlhoDeDeus(QWidget):
    """Holograma 3D interativo do Universo + Terra com dados globais e specs ao vivo."""

    def __init__(
        self,
        tema: str = "stark",
        modo: str = "universo",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._tema = tema if tema in TEMAS_COSMOS else "stark"
        self._modo = modo if modo in ("universo", "globo", "galaxia", "rede") else "universo"
        self._fundo_puro = True
        self._auto_girar = False

        # Camadas visíveis
        self._camadas: dict[str, bool] = {
            "terra": True,
            "satelites": True,
            "voos": True,
            "sismos": True,
            "eonet": True,
            "sistema": True,
            "galaxia": True,
            "rotulos": True,
        }

        # Câmera 3D iniciando voltada para o Brasil / Natal (RN)
        self._yaw = -math.radians(BASE_LON)
        self._pitch = math.radians(BASE_LAT + 6.0)
        self._zoom = 1.08
        self._tempo = 0.0

        # Interação e seleção ao vivo
        self._girando = False
        self._movendo = False
        self._arrastou = False
        self._pos_press = QPointF()
        self._ultimo_pos = QPointF()
        self._pos_mouse = QPointF(-1000, -1000)
        self._offset_janela = QPoint()

        self._alvos_tela: list[dict[str, Any]] = []
        self._alvo_hover: dict[str, Any] | None = None
        self._selecionado_id: str | None = None
        self._selecionado_cache: dict[str, Any] | None = None
        self._seguindo = False
        self._ultimo_update_card = 0.0

        # Estrelas e rede procedural de fundo
        self._estrelas_fundo: list[tuple[float, float, float, float, float, float]] = []
        self._estrelas_galaxia: list[tuple[float, float, float, float, float, int, float]] = []
        self._nos_rede: list[tuple[float, float, float, float]] = []
        self._arestas_rede: list[tuple[int, int]] = []
        self._gerar_universo()

        # Dados globais ao vivo
        self._dados_mundo = GerenciadorDadosMundo()
        self._dados_mundo.iniciar()
        self._snap: dict[str, Any] = self._dados_mundo.snapshot()

        # Telemetria local do PC + Ollama
        self._telemetria: dict[str, Any] = {
            "horario": datetime.now().strftime("%H:%M:%S"),
            "ollama_online": None,
            "cpu_pct": None,
            "ram_pct": None,
            "disco_c_pct": None,
        }
        self._atualizando_telemetria = False

        # Janela holográfica sempre no topo
        self.setWindowTitle("Stark — Olho de Deus (Universo & Mundo ao Vivo)")
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setMouseTracking(True)
        self.resize(1120, 720)
        self.setMinimumSize(780, 540)
        self.setCursor(Qt.CursorShape.OpenHandCursor)

        self._montar_hud()
        self._aplicar_estilo_hud()
        if self._modo == "globo":
            self._zoom = 1.48
        elif self._modo == "galaxia":
            self._zoom = 0.54
            self._auto_girar = True

        # Timers
        self._timer_anim = QTimer(self)
        self._timer_anim.timeout.connect(self._tick)
        self._timer_anim.start(33)

        self._timer_dados = QTimer(self)
        self._timer_dados.timeout.connect(self._atualizar_snapshot)
        self._timer_dados.start(1000)

        self._timer_tel = QTimer(self)
        self._timer_tel.timeout.connect(self._disparar_telemetria)
        self._timer_tel.start(3000)
        self._disparar_telemetria()

    def _gerar_universo(self) -> None:
        rng = random.Random(42)
        for _ in range(240):
            u = rng.uniform(-1.0, 1.0)
            ang = rng.uniform(0.0, math.tau)
            raio = rng.uniform(620.0, 920.0)
            s = math.sqrt(max(0.0, 1.0 - u * u))
            self._estrelas_fundo.append(
                (raio * s * math.cos(ang), raio * u, raio * s * math.sin(ang), rng.uniform(0.7, 1.9), rng.uniform(0.28, 0.85), rng.uniform(0.0, math.tau))
            )

        bracos = 4
        for _ in range(520):
            t = rng.random() ** 0.85
            braco = rng.randrange(bracos)
            raio = 180.0 + t * 520.0
            ang = braco * (math.tau / bracos) + raio * 0.011 + rng.gauss(0.0, 0.17 + 0.25 * t)
            x = raio * math.cos(ang)
            z = raio * math.sin(ang)
            y = rng.gauss(0.0, 32.0 * (1.0 - 0.65 * t) + 5.0)
            cor_idx = 0 if t < 0.2 else (1 if rng.random() < 0.65 else 2)
            self._estrelas_galaxia.append(
                (x, y, z, rng.uniform(0.9, 2.5) * (1.15 - 0.35 * t), rng.uniform(0.35, 0.92), cor_idx, rng.uniform(0.0, math.tau))
            )

        for _ in range(28):
            u = rng.uniform(-0.85, 0.85)
            ang = rng.uniform(0.0, math.tau)
            raio = rng.uniform(165.0, 290.0)
            s = math.sqrt(max(0.0, 1.0 - u * u))
            self._nos_rede.append((raio * s * math.cos(ang), raio * u * 0.72, raio * s * math.sin(ang), rng.uniform(0.0, math.tau)))

        arestas_set: set[tuple[int, int]] = set()
        for i, a in enumerate(self._nos_rede):
            dists = sorted(
                ((math.dist(a[:3], b[:3]), j) for j, b in enumerate(self._nos_rede) if i != j and math.dist(a[:3], b[:3]) < 190.0),
                key=lambda item: item[0],
            )
            for _, j in dists[:2]:
                arestas_set.add((min(i, j), max(i, j)))
        self._arestas_rede = sorted(arestas_set)

    def _montar_hud(self) -> None:
        raiz = QVBoxLayout(self)
        raiz.setContentsMargins(16, 12, 16, 12)
        raiz.setSpacing(6)

        # Topo
        topo = QHBoxLayout()
        titulos = QVBoxLayout()
        titulos.setSpacing(1)
        self.lbl_titulo = QLabel("OLHO DE DEUS // UNIVERSO & MUNDO AO VIVO")
        self.lbl_sub = QLabel(
            "Esq: girar 3D  •  Clique: specs ao vivo  •  Dir: mover  •  Scroll: zoom (revela detalhes)  •  Espaço: giro  •  F: tela cheia"
        )
        titulos.addWidget(self.lbl_titulo)
        titulos.addWidget(self.lbl_sub)
        topo.addLayout(titulos, 1)

        self.lbl_escala = QLabel("ORBITAL")
        topo.addWidget(self.lbl_escala)

        self.btn_zoom_out = QPushButton("−")
        self.btn_zoom_out.setFixedWidth(30)
        self.btn_zoom_out.clicked.connect(lambda: self._ajustar_zoom(0.78))
        self.btn_zoom_in = QPushButton("+")
        self.btn_zoom_in.setFixedWidth(30)
        self.btn_zoom_in.clicked.connect(lambda: self._ajustar_zoom(1.28))
        self.btn_refresh = QPushButton("Atualizar")
        self.btn_refresh.clicked.connect(self._forcar_refresh)
        self.btn_tela = QPushButton("Tela cheia")
        self.btn_tela.clicked.connect(self._alternar_tela_cheia)
        self.btn_fechar = QPushButton("×")
        self.btn_fechar.setFixedWidth(32)
        self.btn_fechar.clicked.connect(self.close)

        for b in (self.btn_zoom_out, self.btn_zoom_in, self.btn_refresh, self.btn_tela, self.btn_fechar):
            topo.addWidget(b)
        raiz.addLayout(topo)

        # Linha central: espaço livre à esquerda + cartão de especificações ao vivo à direita
        meio = QHBoxLayout()
        meio.addStretch(1)

        self._card_specs = QFrame()
        self._card_specs.setFixedWidth(292)
        self._card_specs.setVisible(False)
        lc = QVBoxLayout(self._card_specs)
        lc.setContentsMargins(14, 12, 14, 12)
        lc.setSpacing(6)

        hdr_card = QHBoxLayout()
        self.lbl_card_fonte = QLabel("AO VIVO")
        self.btn_card_fechar = QPushButton("×")
        self.btn_card_fechar.setFixedWidth(26)
        self.btn_card_fechar.clicked.connect(self._limpar_selecao)
        hdr_card.addWidget(self.lbl_card_fonte, 1)
        hdr_card.addWidget(self.btn_card_fechar)
        lc.addLayout(hdr_card)

        self.lbl_card_titulo = QLabel("—")
        self.lbl_card_titulo.setWordWrap(True)
        self.lbl_card_sub = QLabel("—")
        self.lbl_card_sub.setWordWrap(True)
        self.lbl_card_corpo = QLabel("—")
        self.lbl_card_corpo.setWordWrap(True)
        self.lbl_card_corpo.setTextFormat(Qt.TextFormat.RichText)
        lc.addWidget(self.lbl_card_titulo)
        lc.addWidget(self.lbl_card_sub)
        lc.addWidget(self.lbl_card_corpo)

        btns_card = QHBoxLayout()
        self.btn_seguir = QPushButton("Seguir alvo")
        self.btn_seguir.clicked.connect(self._alternar_seguir)
        self.btn_zoom_alvo = QPushButton("Dar zoom")
        self.btn_zoom_alvo.clicked.connect(self._zoom_no_alvo)
        btns_card.addWidget(self.btn_seguir, 1)
        btns_card.addWidget(self.btn_zoom_alvo, 1)
        lc.addLayout(btns_card)

        meio.addWidget(self._card_specs, 0, Qt.AlignmentFlag.AlignTop)
        raiz.addLayout(meio, 1)

        # Barra de camadas (switches rápidos)
        cam_row = QHBoxLayout()
        self._btns_camadas: dict[str, QPushButton] = {}
        for chave, rotulo in (
            ("terra", "Terra"),
            ("satelites", "ISS/Sat"),
            ("voos", "Voos"),
            ("sismos", "Sismos"),
            ("eonet", "NASA"),
            ("sistema", "Sistema"),
            ("galaxia", "Galáxia"),
            ("rotulos", "Rótulos Auto"),
        ):
            b = QPushButton(rotulo)
            b.clicked.connect(lambda _=False, k=chave: self._alternar_camada(k))
            cam_row.addWidget(b)
            self._btns_camadas[chave] = b

        cam_row.addStretch(1)
        self.btn_foco_iss = QPushButton("Focar ISS")
        self.btn_foco_iss.clicked.connect(self._focar_iss)
        self.btn_foco_rn = QPushButton("Base RN")
        self.btn_foco_rn.clicked.connect(self._focar_base)
        cam_row.addWidget(self.btn_foco_iss)
        cam_row.addWidget(self.btn_foco_rn)
        raiz.addLayout(cam_row)

        # Barra inferior: modos + opções visuais
        base = QHBoxLayout()
        self._btns_modo: dict[str, QPushButton] = {}
        for chave, rotulo in (
            ("universo", "Universo"),
            ("globo", "Globo ao vivo"),
            ("galaxia", "Galáxia"),
            ("rede", "Rede & Órbitas"),
        ):
            b = QPushButton(rotulo)
            b.clicked.connect(lambda _=False, m=chave: self.definir_modo(m))
            base.addWidget(b)
            self._btns_modo[chave] = b

        base.addStretch(1)
        self.btn_giro = QPushButton("Girar: OFF")
        self.btn_giro.clicked.connect(self._alternar_giro)
        self.btn_fundo = QPushButton("Fundo: Puro")
        self.btn_fundo.clicked.connect(self._alternar_fundo)
        self.btn_tema = QPushButton("Tema: Stark")
        self.btn_tema.clicked.connect(self._alternar_tema)
        for b in (self.btn_giro, self.btn_fundo, self.btn_tema):
            base.addWidget(b)
        raiz.addLayout(base)

    def _aplicar_estilo_hud(self) -> None:
        p = TEMAS_COSMOS[self._tema]
        self.lbl_titulo.setStyleSheet(
            f"color: {p['destaque']}; font-size: 14px; font-weight: 700; letter-spacing: 1px;"
        )
        self.lbl_sub.setStyleSheet(f"color: {p['suave']}; font-size: 10px;")
        self.lbl_escala.setStyleSheet(
            f"color: {p['nucleo']}; background: {p['btn_ativo']}; border: 1px solid {p['btn_borda']}; "
            f"border-radius: 10px; padding: 3px 10px; font-size: 10px; font-weight: 700;"
        )

        estilo_base = (
            f"QPushButton {{ background: {p['btn_bg']}; color: {p['suave']}; "
            f"border: 1px solid {p['btn_borda']}; border-radius: 11px; "
            f"padding: 3px 10px; font-size: 10px; font-weight: 600; }}"
            f"QPushButton:hover {{ background: {p['btn_ativo']}; color: {p['nucleo']}; }}"
        )
        estilo_ativo = (
            f"QPushButton {{ background: {p['btn_ativo']}; color: {p['nucleo']}; "
            f"border: 1px solid {p['destaque']}; border-radius: 11px; "
            f"padding: 3px 10px; font-size: 10px; font-weight: 700; }}"
        )

        for chave, btn in self._btns_modo.items():
            btn.setStyleSheet(estilo_ativo if chave == self._modo else estilo_base)
        for chave, btn in self._btns_camadas.items():
            btn.setStyleSheet(estilo_ativo if self._camadas[chave] else estilo_base)
        for btn in (
            self.btn_zoom_out, self.btn_zoom_in, self.btn_refresh, self.btn_tela,
            self.btn_fechar, self.btn_giro, self.btn_fundo, self.btn_tema,
            self.btn_foco_iss, self.btn_foco_rn, self.btn_card_fechar,
            self.btn_seguir, self.btn_zoom_alvo,
        ):
            btn.setStyleSheet(estilo_base)

        self._card_specs.setStyleSheet(
            f"QFrame {{ background: rgba(3, 14, 24, 218); border: 1px solid {p['destaque']}; border-radius: 12px; }}"
            if self._tema == "stark"
            else f"QFrame {{ background: rgba(24, 14, 5, 222); border: 1px solid {p['destaque']}; border-radius: 12px; }}"
        )
        self.lbl_card_fonte.setStyleSheet(f"color: {p['destaque']}; font-size: 10px; font-weight: 700; border: none;")
        self.lbl_card_titulo.setStyleSheet(f"color: {p['nucleo']}; font-size: 14px; font-weight: 700; border: none;")
        self.lbl_card_sub.setStyleSheet(f"color: {p['suave']}; font-size: 11px; border: none;")
        self.lbl_card_corpo.setStyleSheet(f"color: {p['texto']}; font-size: 11px; border: none;")

        self.btn_tema.setText("Tema: Stark" if self._tema == "stark" else "Tema: Sexta-Feira")
        self.btn_fundo.setText("Fundo: Puro" if self._fundo_puro else "Fundo: Vidro")
        self.btn_giro.setText("Girar: ON" if self._auto_girar else "Girar: OFF")
        self.btn_tela.setText("Janela" if self.isFullScreen() else "Tela cheia")
        self.btn_seguir.setText("Parar de seguir" if self._seguindo else "Seguir alvo")

    def definir_tema(self, tema: str) -> None:
        if tema in TEMAS_COSMOS:
            self._tema = tema
            self._aplicar_estilo_hud()
            self.update()

    def definir_modo(self, modo: str) -> None:
        if modo not in ("universo", "globo", "galaxia", "rede"):
            return
        self._modo = modo
        self._seguindo = False
        if modo == "globo":
            self._zoom = max(1.42, min(2.0, self._zoom))
            self._auto_girar = False
        elif modo == "galaxia":
            self._zoom = 0.50
            self._auto_girar = True
        elif modo == "universo":
            self._zoom = 1.05
        self._aplicar_estilo_hud()
        self.update()

    def _alternar_camada(self, chave: str) -> None:
        self._camadas[chave] = not self._camadas[chave]
        self._aplicar_estilo_hud()
        self.update()

    def _alternar_tema(self) -> None:
        self.definir_tema("sexta_feira" if self._tema == "stark" else "stark")

    def _alternar_fundo(self) -> None:
        self._fundo_puro = not self._fundo_puro
        self._aplicar_estilo_hud()
        self.update()

    def _alternar_giro(self) -> None:
        self._auto_girar = not self._auto_girar
        if self._auto_girar:
            self._seguindo = False
        self._aplicar_estilo_hud()

    def _alternar_tela_cheia(self) -> None:
        if self.isFullScreen():
            self.showNormal()
        else:
            self.showFullScreen()
        self._aplicar_estilo_hud()

    def _ajustar_zoom(self, fator: float) -> None:
        self._zoom = max(0.22, min(5.5, self._zoom * fator))
        self.update()

    def _forcar_refresh(self) -> None:
        ok = self._dados_mundo.forcar_atualizacao()
        self.btn_refresh.setText("Atualizando..." if ok else "Aguarde")
        QTimer.singleShot(2500, lambda: self.btn_refresh.setText("Atualizar"))

    def _focar_iss(self) -> None:
        self._selecionado_id = "iss:25544"
        self._seguindo = True
        self._auto_girar = False
        self._zoom = max(self._zoom, 1.65)
        self._aplicar_estilo_hud()
        self._atualizar_card_specs()

    def _focar_base(self) -> None:
        self._selecionado_id = "base:rn"
        self._seguindo = True
        self._auto_girar = False
        self._zoom = max(self._zoom, 2.05)
        self._aplicar_estilo_hud()
        self._atualizar_card_specs()

    def _limpar_selecao(self) -> None:
        self._selecionado_id = None
        self._selecionado_cache = None
        self._seguindo = False
        self._card_specs.setVisible(False)
        self._aplicar_estilo_hud()

    def _alternar_seguir(self) -> None:
        if self._selecionado_id:
            self._seguindo = not self._seguindo
            if self._seguindo:
                self._auto_girar = False
            self._aplicar_estilo_hud()

    def _zoom_no_alvo(self) -> None:
        if not self._selecionado_cache:
            return
        tipo = self._selecionado_cache.get("tipo", "")
        if tipo == "planeta":
            self._zoom = 0.48
        else:
            self._zoom = max(2.25, self._zoom)
            self._seguindo = True
        self._aplicar_estilo_hud()

    def _atualizar_snapshot(self) -> None:
        self._snap = self._dados_mundo.snapshot()
        if self._selecionado_id:
            self._atualizar_card_specs()

    def _atualizar_card_specs(self) -> None:
        alvo = None
        if self._selecionado_id:
            for item in self._alvos_tela:
                if item.get("id") == self._selecionado_id:
                    alvo = item
                    break
        if alvo is not None:
            self._selecionado_cache = alvo
        else:
            alvo = self._selecionado_cache
        if not alvo:
            return

        p = TEMAS_COSMOS[self._tema]
        self.lbl_card_fonte.setText(f"● {alvo.get('fonte', 'INFO')}")
        self.lbl_card_titulo.setText(str(alvo.get("nome", "—")))
        self.lbl_card_sub.setText(str(alvo.get("sub", "")))

        linhas_html = []
        for rot, val in alvo.get("specs", []):
            linhas_html.append(
                f"<div style='margin-bottom:3px;'>"
                f"<span style='color:{p['suave']};'>{rot}:</span> "
                f"<b style='color:{p['nucleo']};'>{val}</b></div>"
            )
        self.lbl_card_corpo.setText("".join(linhas_html))
        self._card_specs.setVisible(True)

    def _tick(self) -> None:
        self._tempo += 0.033
        if self._seguindo and self._selecionado_cache and not self._girando:
            lat = self._selecionado_cache.get("lat")
            lon = self._selecionado_cache.get("lon")
            if isinstance(lat, (int, float)) and isinstance(lon, (int, float)):
                alvo_yaw = -math.radians(lon)
                alvo_pitch = math.radians(lat)
                self._yaw += _ang_curto(alvo_yaw - self._yaw) * 0.14
                self._pitch += (alvo_pitch - self._pitch) * 0.14
        elif self._auto_girar and not self._girando:
            self._yaw += 0.0038

        # Atualiza badge de escala (LOD)
        if self._zoom < 0.72:
            self.lbl_escala.setText(f"UNIVERSO • {self._zoom:.2f}x")
        elif self._zoom < 1.55:
            self.lbl_escala.setText(f"MUNDO & ÓRBITAS • {self._zoom:.2f}x")
        elif self._zoom < 2.3:
            self.lbl_escala.setText(f"SPECS AO VIVO • {self._zoom:.2f}x")
        else:
            self.lbl_escala.setText(f"DETALHE MÁX • {self._zoom:.2f}x")

        self.update()

    def _disparar_telemetria(self) -> None:
        if self._atualizando_telemetria:
            return
        self._atualizando_telemetria = True

        def _worker() -> None:
            try:
                from stark.nucleo.olho_de_deus import coletar_estado_sistema

                dados = coletar_estado_sistema()
                if isinstance(dados, dict):
                    self._telemetria = dados
            except Exception:
                self._telemetria = {
                    **self._telemetria,
                    "horario": datetime.now().strftime("%H:%M:%S"),
                }
            finally:
                self._atualizando_telemetria = False

        threading.Thread(target=_worker, daemon=True).start()

    def _rotacionar(
        self, x: float, y: float, z: float, cos_y: float, sin_y: float, cos_x: float, sin_x: float
    ) -> tuple[float, float, float]:
        x1 = x * cos_y + z * sin_y
        z1 = -x * sin_y + z * cos_y
        y2 = y * cos_x - z1 * sin_x
        z2 = y * sin_x + z1 * cos_x
        return x1, y2, z2

    def _projetar(
        self,
        x: float,
        y: float,
        z: float,
        cx: float,
        cy: float,
        cos_y: float,
        sin_y: float,
        cos_x: float,
        sin_x: float,
        fov: float,
    ) -> tuple[float, float, float, float] | None:
        x1, y2, z2 = self._rotacionar(x, y, z, cos_y, sin_y, cos_x, sin_x)
        dist = CAM_DIST - z2
        if dist < 40.0:
            return None
        esc = fov / dist
        return cx + x1 * esc, cy - y2 * esc, z2, esc

    def _oculto_pela_terra(self, x1: float, y2: float, z2: float) -> bool:
        if z2 >= 0.0:
            return False
        # Verifica se o segmento câmera (0,0,CAM_DIST) -> ponto (x1,y2,z2) atravessa a esfera da Terra
        dx, dy, dz = x1, y2, z2 - CAM_DIST
        denom = dx * dx + dy * dy + dz * dz
        if denom <= 1e-6:
            return False
        t = -(CAM_DIST * dz) / denom
        t = max(0.0, min(1.0, t))
        cx_r = t * dx
        cy_r = t * dy
        cz_r = CAM_DIST + t * dz
        return (cx_r * cx_r + cy_r * cy_r + cz_r * cz_r) < (R_TERRA * R_TERRA * 0.94)

    def paintEvent(self, event: Any) -> None:
        del event
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        pal = TEMAS_COSMOS[self._tema]
        w = float(self.width())
        h = float(self.height())
        cx = w * 0.5
        cy = h * 0.5
        raio_hud = min(w, h) * 0.44
        escala_base = min(w, h) / 680.0
        fov = 680.0 * self._zoom * escala_base
        cos_y, sin_y = math.cos(self._yaw), math.sin(self._yaw)
        cos_x, sin_x = math.cos(self._pitch), math.sin(self._pitch)

        self._alvos_tela = []
        caixas_rotulos: list[tuple[float, float, float, float]] = []

        # Fundo holográfico
        if self._fundo_puro:
            grad_bg = QRadialGradient(QPointF(cx, cy), raio_hud * 1.25)
            grad_bg.setColorAt(0.0, _cor(pal["vidro"], 220))
            grad_bg.setColorAt(0.65, _cor(pal["vidro"], 145))
            grad_bg.setColorAt(0.92, _cor(pal["vidro"], 42))
            grad_bg.setColorAt(1.0, _cor(pal["vidro"], 0))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(grad_bg)
            p.drawEllipse(QPointF(cx, cy), raio_hud * 1.25, raio_hud * 1.25)
        else:
            p.setPen(QPen(_cor(pal["destaque"], 95), 1.2))
            p.setBrush(_cor(pal["vidro"], 218))
            p.drawRoundedRect(QRectF(8, 8, w - 16, h - 16), 18, 18)

        # Aro de mira externo
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(_cor(pal["destaque"], 44), 1.0))
        p.drawEllipse(QPointF(cx, cy), raio_hud, raio_hud)
        for i in range(4):
            a = self._tempo * 0.18 + i * (math.pi * 0.5)
            arc_r = raio_hud + 6.0
            p.setPen(QPen(_cor(pal["destaque"], 130), 2.0))
            p.drawArc(QRectF(cx - arc_r, cy - arc_r, arc_r * 2, arc_r * 2), int(math.degrees(a) * 16), 24 * 16)

        # Estrelas distantes (sempre)
        p.setPen(Qt.PenStyle.NoPen)
        for x, y, z, tam, brilho, fase in self._estrelas_fundo:
            proj = self._projetar(x, y, z, cx, cy, cos_y, sin_y, cos_x, sin_x, fov)
            if proj is None:
                continue
            sx, sy, _, esc = proj
            if -6 < sx < w + 6 and -6 < sy < h + 6:
                cint = 0.78 + 0.22 * math.sin(self._tempo * 2.0 + fase)
                p.setBrush(_cor(pal["nucleo"], int(185 * brilho * cint)))
                r = max(0.6, min(2.0, tam * esc * 1.15))
                p.drawEllipse(QPointF(sx, sy), r, r)

        # 1) Galáxia espiral (visível mais forte quando afasta o zoom ou modo galaxia)
        if self._camadas["galaxia"] and self._modo in ("universo", "galaxia"):
            peso_gal = 1.0 if self._modo == "galaxia" else max(0.18, min(1.0, 1.35 - self._zoom * 0.55))
            neb_r = min(w, h) * 0.42
            gn = QRadialGradient(QPointF(cx, cy), neb_r)
            gn.setColorAt(0.0, _cor(pal["nebulosa_a"], int(42 * peso_gal)))
            gn.setColorAt(0.55, _cor(pal["nebulosa_b"], int(22 * peso_gal)))
            gn.setColorAt(1.0, _cor(pal["nebulosa_b"], 0))
            p.setBrush(gn)
            p.drawEllipse(QPointF(cx, cy), neb_r, neb_r * 0.75)

            cores_g = (pal["nucleo"], pal["destaque"], pal["secundario"])
            for x, y, z, tam, brilho, ci, fase in self._estrelas_galaxia:
                proj = self._projetar(x, y, z, cx, cy, cos_y, sin_y, cos_x, sin_x, fov)
                if proj is None:
                    continue
                sx, sy, _, esc = proj
                if -10 < sx < w + 10 and -10 < sy < h + 10:
                    alfa = int(195 * brilho * peso_gal * (0.82 + 0.18 * math.sin(self._tempo * 2.3 + fase)))
                    p.setBrush(_cor(cores_g[ci], alfa))
                    r = max(0.7, min(2.6, tam * esc * 1.0))
                    p.drawEllipse(QPointF(sx, sy), r, r)

        # 2) Sistema Solar (órbitas e planetas em torno do globo central)
        if self._camadas["sistema"] and self._modo in ("universo", "galaxia"):
            self._desenhar_sistema_solar(p, pal, cx, cy, w, h, cos_y, sin_y, cos_x, sin_x, fov, caixas_rotulos)

        # 3) Rede de constelações (modo rede ou sutil no universo)
        if self._modo == "rede":
            self._desenhar_rede(p, pal, cx, cy, cos_y, sin_y, cos_x, sin_x, fov)

        # 4) Globo 3D da Terra + dia/noite real + continentes
        if self._camadas["terra"]:
            self._desenhar_terra(p, pal, cx, cy, cos_y, sin_y, cos_x, sin_x, fov)

        # 5) Cidades & Base RN
        if self._camadas["terra"]:
            self._desenhar_cidades(p, pal, cx, cy, cos_y, sin_y, cos_x, sin_x, fov, caixas_rotulos)

        # 6) Terremotos ao vivo (USGS)
        if self._camadas["sismos"] and self._camadas["terra"]:
            self._desenhar_sismos(p, pal, cx, cy, cos_y, sin_y, cos_x, sin_x, fov, caixas_rotulos)

        # 7) Eventos naturais globais (NASA EONET)
        if self._camadas["eonet"] and self._camadas["terra"]:
            self._desenhar_eonet(p, pal, cx, cy, cos_y, sin_y, cos_x, sin_x, fov, caixas_rotulos)

        # 8) Voos ao vivo (OpenSky)
        if self._camadas["voos"] and self._camadas["terra"]:
            self._desenhar_voos(p, pal, cx, cy, cos_y, sin_y, cos_x, sin_x, fov, caixas_rotulos)

        # 9) ISS ao vivo + rastro orbital + Lua + Tiangong + Hubble + JWST
        if self._camadas["satelites"]:
            self._desenhar_satelites(p, pal, cx, cy, w, h, cos_y, sin_y, cos_x, sin_x, fov, caixas_rotulos)

        # 10) Mira do selecionado e hover tooltip ao vivo
        self._desenhar_destaques_interativos(p, pal, w, h)

        # 11) Telemetria local + status dos feeds globais
        self._desenhar_telemetria(p, pal, h)

    def _desenhar_sistema_solar(
        self,
        p: QPainter,
        pal: dict[str, str],
        cx: float,
        cy: float,
        w: float,
        h: float,
        cos_y: float,
        sin_y: float,
        cos_x: float,
        sin_x: float,
        fov: float,
        caixas: list[tuple[float, float, float, float]],
    ) -> None:
        corpos = calcular_sistema_solar()
        alfa_orb = 78 if self._zoom < 0.85 else 34
        for c in corpos:
            r_orb = c["r_orb"]
            caminho = QPainterPath()
            ok = False
            for k in range(73):
                ang = (k / 72.0) * math.tau
                x = r_orb * math.cos(ang)
                z = r_orb * math.sin(ang)
                y = z * c["incl"]
                proj = self._projetar(x, y, z, cx, cy, cos_y, sin_y, cos_x, sin_x, fov)
                if proj is None:
                    ok = False
                    continue
                if not ok:
                    caminho.moveTo(QPointF(proj[0], proj[1]))
                    ok = True
                else:
                    caminho.lineTo(QPointF(proj[0], proj[1]))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(_cor(c["cor"], alfa_orb), 0.9, Qt.PenStyle.DotLine))
            p.drawPath(caminho)

            px = r_orb * math.cos(c["angulo"])
            pz = r_orb * math.sin(c["angulo"])
            py = pz * c["incl"]
            proj_p = self._projetar(px, py, pz, cx, cy, cos_y, sin_y, cos_x, sin_x, fov)
            if proj_p is None:
                continue
            sx, sy, _, esc = proj_p
            if not (-20 < sx < w + 20 and -20 < sy < h + 20):
                continue

            rp = max(2.6, min(14.0, c["tam"] * esc * 1.15))
            if c["id"] == "planeta:sol":
                gs = QRadialGradient(QPointF(sx, sy), rp * 2.8)
                gs.setColorAt(0.0, _cor("#fff6cf", 245))
                gs.setColorAt(0.45, _cor("#ffbf47", 140))
                gs.setColorAt(1.0, _cor("#ff8c00", 0))
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(gs)
                p.drawEllipse(QPointF(sx, sy), rp * 2.8, rp * 2.8)
            elif c["id"] == "planeta:saturno":
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.setPen(QPen(_cor(c["cor"], 175), 1.4))
                p.drawEllipse(QPointF(sx, sy), rp * 1.9, rp * 0.6)

            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(_cor(c["cor"], 235))
            p.drawEllipse(QPointF(sx, sy), rp, rp)

            self._alvos_tela.append(
                {
                    "id": c["id"],
                    "tipo": "planeta",
                    "nome": c["nome"],
                    "sub": c["tipo"],
                    "fonte": c["fonte"],
                    "sx": sx,
                    "sy": sy,
                    "r_hit": max(11.0, rp + 6.0),
                    "cor_hex": c["cor"],
                    "specs": [
                        ("Diâmetro", c["diametro"]),
                        ("Distância do Sol", c["dist_sol"]),
                        ("Período orbital", c["periodo"]),
                        ("Temperatura", c["temperatura"]),
                        ("Origem dos dados", "Cálculo J2000 aproximado"),
                    ],
                }
            )
            if self._camadas["rotulos"] and (self._zoom < 0.92 or c["id"] == "planeta:sol"):
                self._desenhar_rotulo(p, sx + rp + 5, sy - 2, c["nome"], c["cor"], caixas, 9)

    def _desenhar_rede(
        self, p: QPainter, pal: dict[str, str], cx: float, cy: float, cos_y: float, sin_y: float, cos_x: float, sin_x: float, fov: float
    ) -> None:
        nos_p = [self._projetar(x, y, z, cx, cy, cos_y, sin_y, cos_x, sin_x, fov) for x, y, z, _ in self._nos_rede]
        p.setPen(QPen(_cor(pal["destaque"], 72), 1.0))
        for i, j in self._arestas_rede:
            if nos_p[i] and nos_p[j]:
                p.drawLine(QPointF(nos_p[i][0], nos_p[i][1]), QPointF(nos_p[j][0], nos_p[j][1]))
        p.setPen(Qt.PenStyle.NoPen)
        for item in nos_p:
            if item:
                p.setBrush(_cor(pal["destaque"], 150))
                p.drawEllipse(QPointF(item[0], item[1]), 2.6, 2.6)

    def _desenhar_terra(
        self, p: QPainter, pal: dict[str, str], cx: float, cy: float, cos_y: float, sin_y: float, cos_x: float, sin_x: float, fov: float
    ) -> None:
        # Raio aparente da esfera da Terra
        r_tela = R_TERRA * (fov / CAM_DIST)
        if r_tela < 6.0:
            return

        # Atmosfera externa brilhante
        g_atm = QRadialGradient(QPointF(cx, cy), r_tela * 1.18)
        g_atm.setColorAt(0.75, _cor(pal["destaque"], 0))
        g_atm.setColorAt(0.86, _cor(pal["destaque"], 58))
        g_atm.setColorAt(1.0, _cor(pal["destaque"], 0))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(g_atm)
        p.drawEllipse(QPointF(cx, cy), r_tela * 1.18, r_tela * 1.18)

        # Corpo translúcido do planeta (lado diurno vs sombra suave)
        g_terra = QRadialGradient(QPointF(cx - r_tela * 0.25, cy - r_tela * 0.25), r_tela * 1.15)
        g_terra.setColorAt(0.0, _cor("#0b3b5a", 195) if self._tema == "stark" else _cor("#40250c", 195))
        g_terra.setColorAt(0.7, _cor("#041929", 215) if self._tema == "stark" else _cor("#1d1106", 215))
        g_terra.setColorAt(1.0, _cor("#020d17", 232) if self._tema == "stark" else _cor("#0e0803", 232))
        p.setBrush(g_terra)
        p.setPen(QPen(_cor(pal["destaque"], 135), 1.3))
        p.drawEllipse(QPointF(cx, cy), r_tela, r_tela)

        # Vetor solar em coordenadas da Terra para iluminar dia/noite
        decl_s, sub_lon_s = calcular_sol_utc()
        sol_x, sol_y, sol_z = _lat_lon_para_xyz(decl_s, sub_lon_s, 1.0)
        z_limite = (R_TERRA * R_TERRA) / CAM_DIST

        # Grade de paralelos e meridianos (recortada na face visível)
        passo_lat = 30
        passo_lon = 30
        for lat in range(-60, 90, passo_lat):
            cam_dia = QPainterPath()
            cam_noite = QPainterPath()
            aberto_d = aberto_n = False
            for lon in range(-180, 186, 6):
                x, y, z = _lat_lon_para_xyz(float(lat), float(lon), R_TERRA)
                proj = self._projetar(x, y, z, cx, cy, cos_y, sin_y, cos_x, sin_x, fov)
                if proj is None or proj[2] < z_limite:
                    aberto_d = aberto_n = False
                    continue
                iluminado = (x * sol_x + y * sol_y + z * sol_z) > 0.0
                if iluminado:
                    cam_dia.moveTo(QPointF(proj[0], proj[1])) if not aberto_d else cam_dia.lineTo(QPointF(proj[0], proj[1]))
                    aberto_d, aberto_n = True, False
                else:
                    cam_noite.moveTo(QPointF(proj[0], proj[1])) if not aberto_n else cam_noite.lineTo(QPointF(proj[0], proj[1]))
                    aberto_n, aberto_d = True, False
            p.setBrush(Qt.BrushStyle.NoBrush)
            larg = 1.0 if lat == 0 else 0.7
            p.setPen(QPen(_cor(pal["destaque"], 68 if lat == 0 else 36), larg))
            p.drawPath(cam_dia)
            p.setPen(QPen(_cor(pal["secundario"], 30 if lat == 0 else 18), larg))
            p.drawPath(cam_noite)

        for lon in range(-180, 180, passo_lon):
            cam = QPainterPath()
            aberto = False
            for lat in range(-84, 90, 6):
                x, y, z = _lat_lon_para_xyz(float(lat), float(lon), R_TERRA)
                proj = self._projetar(x, y, z, cx, cy, cos_y, sin_y, cos_x, sin_x, fov)
                if proj is None or proj[2] < z_limite:
                    aberto = False
                    continue
                cam.moveTo(QPointF(proj[0], proj[1])) if not aberto else cam.lineTo(QPointF(proj[0], proj[1]))
                aberto = True
            p.setPen(QPen(_cor(pal["destaque"], 44 if lon == 0 else 24), 0.7))
            p.drawPath(cam)

        # Continentes (dia brilhante, noite mais fria/sutil)
        for poli in CONTINENTES:
            cam_d = QPainterPath()
            cam_n = QPainterPath()
            ad = an = False
            for lat, lon in poli:
                x, y, z = _lat_lon_para_xyz(lat, lon, R_TERRA * 1.004)
                proj = self._projetar(x, y, z, cx, cy, cos_y, sin_y, cos_x, sin_x, fov)
                if proj is None or proj[2] < z_limite * 0.92:
                    ad = an = False
                    continue
                if (x * sol_x + y * sol_y + z * sol_z) > 0.0:
                    cam_d.moveTo(QPointF(proj[0], proj[1])) if not ad else cam_d.lineTo(QPointF(proj[0], proj[1]))
                    ad, an = True, False
                else:
                    cam_n.moveTo(QPointF(proj[0], proj[1])) if not an else cam_n.lineTo(QPointF(proj[0], proj[1]))
                    an, ad = True, False
            p.setPen(QPen(_cor(pal["nucleo"], 195), 1.35))
            p.drawPath(cam_d)
            p.setPen(QPen(_cor(pal["destaque"], 95), 1.15))
            p.drawPath(cam_n)

    def _desenhar_cidades(
        self,
        p: QPainter,
        pal: dict[str, str],
        cx: float,
        cy: float,
        cos_y: float,
        sin_y: float,
        cos_x: float,
        sin_x: float,
        fov: float,
        caixas: list[tuple[float, float, float, float]],
    ) -> None:
        z_limite = (R_TERRA * R_TERRA) / CAM_DIST
        agora_utc = datetime.now(timezone.utc)
        clima_base = self._snap.get("clima_base")
        status_clima = self._snap.get("status", {}).get("clima", "AGUARDANDO")

        for cid in CIDADES:
            x, y, z = _lat_lon_para_xyz(cid["lat"], cid["lon"], R_TERRA * 1.008)
            proj = self._projetar(x, y, z, cx, cy, cos_y, sin_y, cos_x, sin_x, fov)
            if proj is None or proj[2] < z_limite:
                continue
            sx, sy, _, _ = proj
            hora_local = (agora_utc + timedelta(hours=cid["tz"])).strftime("%H:%M")

            eh_base = bool(cid["base"])
            cor = pal["ok"] if eh_base else pal["nucleo"]
            r = 4.2 if eh_base else 2.1

            if eh_base:
                pulso = 1.0 + 0.55 * abs(math.sin(self._tempo * 2.8))
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.setPen(QPen(_cor(cor, 145), 1.2))
                p.drawEllipse(QPointF(sx, sy), r * 1.9 * pulso, r * 1.9 * pulso)

            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(_cor(cor, 235 if eh_base else 175))
            p.drawEllipse(QPointF(sx, sy), r, r)

            specs = [
                ("País", cid["pais"]),
                ("Coordenadas", _fmt_coord(cid["lat"], cid["lon"])),
                ("Hora local (est.)", hora_local),
            ]
            fonte = "BASE LOCAL" if eh_base else "MAPA GLOBAL"
            if eh_base and clima_base:
                fonte = f"BASE RN • {status_clima}"
                specs.extend(
                    [
                        ("Temperatura", f"{clima_base.get('temp_c', '—')} °C"),
                        ("Condição", str(clima_base.get("condicao", "—"))),
                        ("Umidade", f"{clima_base.get('umidade', '—')} %"),
                        ("Vento", f"{clima_base.get('vento_kmh', '—')} km/h"),
                    ]
                )

            self._alvos_tela.append(
                {
                    "id": cid["id"],
                    "tipo": "base" if eh_base else "cidade",
                    "nome": cid["nome"],
                    "sub": f"{cid['pais']} • {hora_local}",
                    "fonte": fonte,
                    "lat": cid["lat"],
                    "lon": cid["lon"],
                    "sx": sx,
                    "sy": sy,
                    "r_hit": 11.0 if eh_base else 8.0,
                    "cor_hex": cor,
                    "specs": specs,
                }
            )

            if self._camadas["rotulos"]:
                if eh_base and self._zoom >= 0.85:
                    tag = f"BASE RN • {clima_base['temp_c']}°C" if (clima_base and clima_base.get("temp_c") is not None) else "BASE RN"
                    self._desenhar_rotulo(p, sx + 9, sy - 3, tag, cor, caixas, 9, True)
                elif not eh_base and self._zoom >= 1.55:
                    tag = f"{cid['nome']} ({hora_local})" if self._zoom >= 2.2 else cid["nome"]
                    self._desenhar_rotulo(p, sx + 6, sy - 2, tag, pal["suave"], caixas, 8)

    def _desenhar_sismos(
        self,
        p: QPainter,
        pal: dict[str, str],
        cx: float,
        cy: float,
        cos_y: float,
        sin_y: float,
        cos_x: float,
        sin_x: float,
        fov: float,
        caixas: list[tuple[float, float, float, float]],
    ) -> None:
        z_limite = (R_TERRA * R_TERRA) / CAM_DIST
        for s in self._snap.get("sismos", []):
            x, y, z = _lat_lon_para_xyz(s["lat"], s["lon"], R_TERRA * 1.01)
            proj = self._projetar(x, y, z, cx, cy, cos_y, sin_y, cos_x, sin_x, fov)
            if proj is None or proj[2] < z_limite:
                continue
            sx, sy, _, _ = proj
            mag = float(s["mag"])
            cor = pal["perigo"] if mag >= 5.0 else (pal["alerta"] if mag >= 3.5 else "#ffdf6b")
            r = max(2.2, min(7.0, mag * 1.05))

            if mag >= 4.0:
                pulso = 1.0 + 0.9 * ((self._tempo * 0.9 + mag) % 1.0)
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.setPen(QPen(_cor(cor, int(165 * (2.0 - pulso))), 1.1))
                p.drawEllipse(QPointF(sx, sy), r * pulso * 1.7, r * pulso * 1.7)

            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(_cor(cor, 215))
            p.drawEllipse(QPointF(sx, sy), r, r)

            self._alvos_tela.append(
                {
                    "id": s["id"],
                    "tipo": "sismo",
                    "nome": f"Terremoto M {mag:.1f}",
                    "sub": s["local"],
                    "fonte": "USGS • AO VIVO (24h)",
                    "lat": s["lat"],
                    "lon": s["lon"],
                    "sx": sx,
                    "sy": sy,
                    "r_hit": max(9.0, r + 5.0),
                    "cor_hex": cor,
                    "specs": [
                        ("Magnitude", f"M {mag:.1f}"),
                        ("Profundidade", f"{s['prof_km']:.1f} km"),
                        ("Data/Hora", s["hora"]),
                        ("Coordenadas", _fmt_coord(s["lat"], s["lon"])),
                        ("Dist. Base RN", f"{s['dist_base_km']:,.0f} km".replace(",", ".")),
                        ("Alerta tsunami", "SIM" if s["tsunami"] else "Não"),
                    ],
                }
            )
            if self._camadas["rotulos"]:
                if (mag >= 4.7 and self._zoom >= 1.1) or (mag >= 3.0 and self._zoom >= 1.9):
                    txt = f"M{mag:.1f} • {s['prof_km']:.0f}km" if self._zoom >= 2.25 else f"M{mag:.1f}"
                    self._desenhar_rotulo(p, sx + r + 4, sy - 1, txt, cor, caixas, 8)

    def _desenhar_eonet(
        self,
        p: QPainter,
        pal: dict[str, str],
        cx: float,
        cy: float,
        cos_y: float,
        sin_y: float,
        cos_x: float,
        sin_x: float,
        fov: float,
        caixas: list[tuple[float, float, float, float]],
    ) -> None:
        z_limite = (R_TERRA * R_TERRA) / CAM_DIST
        for ev in self._snap.get("eonet", []):
            x, y, z = _lat_lon_para_xyz(ev["lat"], ev["lon"], R_TERRA * 1.012)
            proj = self._projetar(x, y, z, cx, cy, cos_y, sin_y, cos_x, sin_x, fov)
            if proj is None or proj[2] < z_limite:
                continue
            sx, sy, _, _ = proj
            cor = "#ff8552"
            d = 4.2
            # Losango para eventos NASA
            los = QPainterPath()
            los.moveTo(sx, sy - d)
            los.lineTo(sx + d, sy)
            los.lineTo(sx, sy + d)
            los.lineTo(sx - d, sy)
            los.closeSubpath()
            p.setPen(QPen(_cor("#fff0d6", 200), 0.9))
            p.setBrush(_cor(cor, 210))
            p.drawPath(los)

            self._alvos_tela.append(
                {
                    "id": ev["id"],
                    "tipo": "evento",
                    "nome": ev["titulo"],
                    "sub": ev["categoria"],
                    "fonte": "NASA EONET • AO VIVO",
                    "lat": ev["lat"],
                    "lon": ev["lon"],
                    "sx": sx,
                    "sy": sy,
                    "r_hit": 10.0,
                    "cor_hex": cor,
                    "specs": [
                        ("Categoria", ev["categoria"]),
                        ("Registrado", ev["data"] or "—"),
                        ("Coordenadas", _fmt_coord(ev["lat"], ev["lon"])),
                        ("Dist. Base RN", f"{ev['dist_base_km']:,.0f} km".replace(",", ".")),
                    ],
                }
            )
            if self._camadas["rotulos"] and self._zoom >= 1.55:
                nome_curto = ev["titulo"][:24] + ("…" if len(ev["titulo"]) > 24 else "")
                self._desenhar_rotulo(p, sx + 7, sy - 2, nome_curto, cor, caixas, 8)

    def _desenhar_voos(
        self,
        p: QPainter,
        pal: dict[str, str],
        cx: float,
        cy: float,
        cos_y: float,
        sin_y: float,
        cos_x: float,
        sin_x: float,
        fov: float,
        caixas: list[tuple[float, float, float, float]],
    ) -> None:
        z_limite = (R_TERRA * R_TERRA) / CAM_DIST
        cor_voo = "#6ef3ff" if self._tema == "stark" else "#ffd78a"
        for v in self._snap.get("voos", []):
            r_voo = R_TERRA * (1.015 + min(0.025, v["alt_m"] / 600000.0))
            x, y, z = _lat_lon_para_xyz(v["lat"], v["lon"], r_voo)
            proj = self._projetar(x, y, z, cx, cy, cos_y, sin_y, cos_x, sin_x, fov)
            if proj is None or proj[2] < z_limite:
                continue
            sx, sy, _, _ = proj
            ang = math.radians(v["rumo"] - 90.0)
            p.save()
            p.translate(sx, sy)
            p.rotate(math.degrees(ang))
            tri = QPainterPath()
            tri.moveTo(4.2, 0.0)
            tri.lineTo(-2.8, -2.1)
            tri.lineTo(-1.4, 0.0)
            tri.lineTo(-2.8, 2.1)
            tri.closeSubpath()
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(_cor(cor_voo, 215))
            p.drawPath(tri)
            p.restore()

            self._alvos_tela.append(
                {
                    "id": v["id"],
                    "tipo": "voo",
                    "nome": f"Voo {v['callsign']}",
                    "sub": f"{v['pais']} • ICAO {v['icao']}",
                    "fonte": "OPENSKY • AO VIVO",
                    "lat": v["lat"],
                    "lon": v["lon"],
                    "sx": sx,
                    "sy": sy,
                    "r_hit": 9.0,
                    "cor_hex": cor_voo,
                    "specs": [
                        ("Callsign", v["callsign"]),
                        ("País origem", v["pais"]),
                        ("Altitude", f"{v['alt_m']:,.0f} m ({v['alt_m']/1000.0:.1f} km)".replace(",", ".")),
                        ("Velocidade", f"{v['vel_kmh']:.0f} km/h"),
                        ("Rumo", f"{v['rumo']:.0f}°"),
                        ("Razão vertical", f"{v['razao_subida']:+.1f} m/s"),
                        ("Coordenadas", _fmt_coord(v["lat"], v["lon"])),
                        ("Dist. Base RN", f"{v['dist_base_km']:,.0f} km".replace(",", ".")),
                    ],
                }
            )
            if self._camadas["rotulos"] and self._zoom >= 1.85:
                if self._zoom >= 2.6:
                    txt = f"{v['callsign']} • {v['alt_m']/1000.0:.1f}km • {v['vel_kmh']:.0f}km/h"
                else:
                    txt = v["callsign"]
                self._desenhar_rotulo(p, sx + 6, sy - 2, txt, cor_voo, caixas, 8)

    def _desenhar_satelites(
        self,
        p: QPainter,
        pal: dict[str, str],
        cx: float,
        cy: float,
        w: float,
        h: float,
        cos_y: float,
        sin_y: float,
        cos_x: float,
        sin_x: float,
        fov: float,
        caixas: list[tuple[float, float, float, float]],
    ) -> None:
        # 1) Anel de satélites geoestacionários (modelo visual)
        cam_geo = QPainterPath()
        ok = False
        for lon in range(-180, 186, 6):
            x, y, z = _lat_lon_para_xyz(0.0, float(lon), 178.0)
            proj = self._projetar(x, y, z, cx, cy, cos_y, sin_y, cos_x, sin_x, fov)
            if proj is None:
                ok = False
                continue
            cam_geo.moveTo(QPointF(proj[0], proj[1])) if not ok else cam_geo.lineTo(QPointF(proj[0], proj[1]))
            ok = True
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(_cor(pal["destaque"], 34), 0.9, Qt.PenStyle.DashLine))
        p.drawPath(cam_geo)

        # 2) Satélites / estações do modelo orbital (Lua, Tiangong, Hubble, JWST)
        for sat in calcular_satelites_modelo():
            x, y, z = _lat_lon_para_xyz(sat["lat"], sat["lon"], sat["r_escala"])
            x1, y2, z2 = self._rotacionar(x, y, z, cos_y, sin_y, cos_x, sin_x)
            if self._oculto_pela_terra(x1, y2, z2):
                continue
            proj = self._projetar(x, y, z, cx, cy, cos_y, sin_y, cos_x, sin_x, fov)
            if proj is None:
                continue
            sx, sy, _, esc = proj
            if not (-20 < sx < w + 20 and -20 < sy < h + 20):
                continue
            r = max(2.8, min(9.0, sat["tam"] * esc * 1.1))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(_cor(sat["cor"], 230))
            p.drawEllipse(QPointF(sx, sy), r, r)
            if sat["id"] != "sat:lua":
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.setPen(QPen(_cor(sat["cor"], 140), 1.0))
                p.drawEllipse(QPointF(sx, sy), r * 2.0, r * 2.0)

            self._alvos_tela.append(
                {
                    "id": sat["id"],
                    "tipo": "satelite",
                    "nome": sat["nome"],
                    "sub": sat["categoria"],
                    "fonte": "MODELO ORBITAL",
                    "lat": sat["lat"],
                    "lon": sat["lon"],
                    "sx": sx,
                    "sy": sy,
                    "r_hit": max(10.0, r + 6.0),
                    "cor_hex": sat["cor"],
                    "specs": [
                        ("Altitude média", f"{sat['alt_km']:,.0f} km".replace(",", ".")),
                        ("Velocidade", f"{sat['vel_kmh']:,.0f} km/h".replace(",", ".")),
                        ("Inclinação", f"{sat['incl_deg']:.1f}°"),
                        ("Período", sat["periodo"]),
                        ("Pos. estimada", _fmt_coord(sat["lat"], sat["lon"])),
                    ],
                }
            )
            if self._camadas["rotulos"] and (self._zoom >= 0.65 or sat["id"] == "sat:lua"):
                tag = f"{sat['nome']} • {sat['alt_km']:.0f}km" if (self._zoom >= 1.75 and sat["id"] != "sat:lua") else sat["nome"]
                self._desenhar_rotulo(p, sx + r + 5, sy - 2, tag, sat["cor"], caixas, 8)

        # 3) Rastro e posição AO VIVO da ISS
        rastro = self._snap.get("rastro_iss", [])
        if len(rastro) >= 2:
            cam_iss = QPainterPath()
            ok = False
            for lat_r, lon_r in rastro:
                x, y, z = _lat_lon_para_xyz(lat_r, lon_r, 131.0)
                x1, y2, z2 = self._rotacionar(x, y, z, cos_y, sin_y, cos_x, sin_x)
                if self._oculto_pela_terra(x1, y2, z2):
                    ok = False
                    continue
                proj = self._projetar(x, y, z, cx, cy, cos_y, sin_y, cos_x, sin_x, fov)
                if proj is None:
                    ok = False
                    continue
                cam_iss.moveTo(QPointF(proj[0], proj[1])) if not ok else cam_iss.lineTo(QPointF(proj[0], proj[1]))
                ok = True
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(_cor("#48ffbd", 145), 1.4, Qt.PenStyle.DashLine))
            p.drawPath(cam_iss)

        iss = self._snap.get("iss")
        if iss:
            x, y, z = _lat_lon_para_xyz(iss["lat"], iss["lon"], 131.0)
            x1, y2, z2 = self._rotacionar(x, y, z, cos_y, sin_y, cos_x, sin_x)
            if not self._oculto_pela_terra(x1, y2, z2):
                proj = self._projetar(x, y, z, cx, cy, cos_y, sin_y, cos_x, sin_x, fov)
                if proj is not None:
                    sx, sy, _, _ = proj
                    cor_iss = "#48ffbd"
                    # Linha até o ponto exato na superfície
                    px_g, py_g, pz_g = _lat_lon_para_xyz(iss["lat"], iss["lon"], R_TERRA * 1.005)
                    proj_g = self._projetar(px_g, py_g, pz_g, cx, cy, cos_y, sin_y, cos_x, sin_x, fov)
                    if proj_g:
                        p.setPen(QPen(_cor(cor_iss, 130), 1.0))
                        p.drawLine(QPointF(sx, sy), QPointF(proj_g[0], proj_g[1]))

                    pulso = 1.0 + 0.45 * abs(math.sin(self._tempo * 3.5))
                    p.setBrush(Qt.BrushStyle.NoBrush)
                    p.setPen(QPen(_cor(cor_iss, 175), 1.3))
                    p.drawEllipse(QPointF(sx, sy), 6.5 * pulso, 6.5 * pulso)
                    # Ícone de painéis solares
                    p.setPen(QPen(_cor(cor_iss, 250), 2.0))
                    p.drawLine(QPointF(sx - 6.5, sy), QPointF(sx + 6.5, sy))
                    p.setPen(Qt.PenStyle.NoPen)
                    p.setBrush(_cor("#ffffff", 255))
                    p.drawEllipse(QPointF(sx, sy), 2.5, 2.5)

                    astros = [a for a in self._snap.get("astros", []) if "iss" in a.get("nave", "").lower()]
                    nomes_trip = ", ".join(a["nome"] for a in astros[:5]) if astros else "—"
                    if len(astros) > 5:
                        nomes_trip += f" (+{len(astros)-5})"

                    self._alvos_tela.append(
                        {
                            "id": "iss:25544",
                            "tipo": "iss",
                            "nome": "Estação Espacial Internacional (ISS)",
                            "sub": "NORAD 25544 • Em órbita baixa",
                            "fonte": "WHERETHEISS • AO VIVO",
                            "lat": iss["lat"],
                            "lon": iss["lon"],
                            "sx": sx,
                            "sy": sy,
                            "r_hit": 14.0,
                            "cor_hex": cor_iss,
                            "specs": [
                                ("Altitude", f"{iss['alt_km']:.1f} km"),
                                ("Velocidade", f"{iss['vel_kmh']:,.0f} km/h".replace(",", ".")),
                                ("Coordenadas", _fmt_coord(iss["lat"], iss["lon"])),
                                ("Visibilidade", "Luz solar" if iss["visibilidade"] == "daylight" else "Sombra da Terra"),
                                ("Pegada visual", f"{iss['footprint_km']:,.0f} km".replace(",", ".")),
                                ("Dist. Base RN", f"{iss['dist_base_km']:,.0f} km".replace(",", ".")),
                                ("Tripulação (ISS)", f"{len(astros)} ({nomes_trip})" if astros else "Indisponível"),
                            ],
                        }
                    )
                    if self._camadas["rotulos"]:
                        if self._zoom >= 1.1:
                            tag = f"ISS • {iss['alt_km']:.0f} km • {iss['vel_kmh']:,.0f} km/h".replace(",", ".")
                        else:
                            tag = "ISS [AO VIVO]"
                        self._desenhar_rotulo(p, sx + 10, sy - 4, tag, cor_iss, caixas, 9, True)

    def _desenhar_rotulo(
        self,
        p: QPainter,
        x: float,
        y: float,
        texto: str,
        cor_hex: str,
        caixas: list[tuple[float, float, float, float]],
        tam_fonte: int = 8,
        negrito: bool = False,
    ) -> None:
        fonte = QFont("Consolas", tam_fonte)
        if negrito:
            fonte.setWeight(QFont.Weight.Bold)
        p.setFont(fonte)
        fm = p.fontMetrics()
        tw = float(fm.horizontalAdvance(texto)) + 6.0
        th = float(fm.height()) + 2.0
        ret = (x - 2.0, y - th + 3.0, tw, th)
        if _ret_colide(ret, caixas):
            return
        caixas.append(ret)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(2, 10, 18, 165))
        p.drawRoundedRect(QRectF(ret[0], ret[1], ret[2], ret[3]), 3.0, 3.0)
        p.setPen(_cor(cor_hex, 238))
        p.drawText(QPointF(x + 1.0, y), texto)

    def _desenhar_destaques_interativos(self, p: QPainter, pal: dict[str, str], w: float, h: float) -> None:
        # Selecionado
        if self._selecionado_id:
            for item in self._alvos_tela:
                if item.get("id") == self._selecionado_id:
                    sx, sy = item["sx"], item["sy"]
                    r = 12.0 + 3.0 * math.sin(self._tempo * 5.0)
                    p.setBrush(Qt.BrushStyle.NoBrush)
                    p.setPen(QPen(_cor(item["cor_hex"], 235), 1.6))
                    p.drawEllipse(QPointF(sx, sy), r, r)
                    p.drawLine(QPointF(sx - r - 4, sy), QPointF(sx - r + 2, sy))
                    p.drawLine(QPointF(sx + r - 2, sy), QPointF(sx + r + 4, sy))
                    p.drawLine(QPointF(sx, sy - r - 4), QPointF(sx, sy - r + 2))
                    p.drawLine(QPointF(sx, sy + r - 2), QPointF(sx, sy + r + 4))
                    break

        # Hover tooltip ao lado do mouse
        hov = self._alvo_hover
        if not hov or hov.get("id") == self._selecionado_id:
            return
        sx, sy = hov["sx"], hov["sy"]
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(_cor(hov["cor_hex"], 210), 1.3))
        p.drawEllipse(QPointF(sx, sy), 10.5, 10.5)

        linhas = [f"{hov['nome']}", f"{hov['fonte']}"]
        for rot, val in hov.get("specs", [])[:3]:
            linhas.append(f"{rot}: {val}")

        p.setFont(QFont("Consolas", 8))
        fm = p.fontMetrics()
        larg = max(fm.horizontalAdvance(l) for l in linhas) + 18.0
        alt = len(linhas) * 14.0 + 12.0
        tx = min(w - larg - 14.0, max(14.0, self._pos_mouse.x() + 16.0))
        ty = min(h - alt - 56.0, max(54.0, self._pos_mouse.y() + 12.0))

        p.setPen(QPen(_cor(hov["cor_hex"], 185), 1.0))
        p.setBrush(QColor(3, 14, 24, 224))
        p.drawRoundedRect(QRectF(tx, ty, larg, alt), 6.0, 6.0)
        y = ty + 16.0
        for i, linha in enumerate(linhas):
            p.setPen(_cor(hov["cor_hex"] if i == 0 else pal["suave"], 245))
            p.drawText(QPointF(tx + 9.0, y), linha)
            y += 14.0

    def _desenhar_telemetria(self, p: QPainter, pal: dict[str, str], h: float) -> None:
        tel = self._telemetria
        st = self._snap.get("status", {})
        ollama_txt = (
            "ONLINE" if (tel.get("api_online") is True or tel.get("ollama_online") is True) else ("OFFLINE" if (tel.get("api_online") is False or tel.get("ollama_online") is False) else "…")
        )
        cpu = tel.get("cpu_pct")
        ram = tel.get("ram_pct")
        disco = tel.get("disco_c_pct")

        linhas = [
            f"HORA UTC : {datetime.now(timezone.utc).strftime('%H:%M:%S')}  |  LOCAL: {tel.get('horario', '--:--:--')}",
            f"SISTEMA  : API {ollama_txt}  |  CPU {f'{cpu:.0f}%' if isinstance(cpu,(int,float)) else '--'}  |  RAM {f'{ram:.0f}%' if isinstance(ram,(int,float)) else '--'}  |  C: {f'{disco:.0f}%' if isinstance(disco,(int,float)) else '--'}",
            f"FEEDS    : ISS [{st.get('iss','?')}]  •  VOOS {len(self._snap.get('voos',[]))} [{st.get('voos','?')}]  •  SISMOS {len(self._snap.get('sismos',[]))} [{st.get('sismos','?')}]",
            f"EXTRAS   : NASA {len(self._snap.get('eonet',[]))} [{st.get('eonet','?')}]  •  ASTROS {len(self._snap.get('astros',[]))} [{st.get('astros','?')}]  •  CLIMA RN [{st.get('clima','?')}]",
        ]
        p.setFont(QFont("Consolas", 8))
        y = h - 78.0 - (len(linhas) * 13.0)
        for linha in linhas:
            p.setPen(_cor(pal["suave"], 205))
            p.drawText(QPointF(22.0, y), linha)
            y += 13.0

    def _buscar_alvo_em(self, pos: QPointF) -> dict[str, Any] | None:
        melhor: dict[str, Any] | None = None
        melhor_d = 999.0
        px, py = pos.x(), pos.y()
        for item in self._alvos_tela:
            d = math.hypot(px - item["sx"], py - item["sy"])
            if d <= item["r_hit"] and d < melhor_d:
                melhor_d = d
                melhor = item
        return melhor

    # --- Interação ---
    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._girando = True
            self._arrastou = False
            self._pos_press = event.position()
            self._ultimo_pos = event.position()
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
            event.accept()
        elif event.button() == Qt.MouseButton.RightButton:
            self._movendo = True
            self._offset_janela = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
            event.accept()

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        self._pos_mouse = event.position()
        if self._girando:
            delta = event.position() - self._ultimo_pos
            if math.hypot(event.position().x() - self._pos_press.x(), event.position().y() - self._pos_press.y()) > 4.0:
                self._arrastou = True
                self._seguindo = False
                self.btn_seguir.setText("Seguir alvo")
            self._ultimo_pos = event.position()
            sens = 0.0075 / max(0.75, min(2.4, self._zoom * 0.7))
            self._yaw += delta.x() * sens
            self._pitch = max(-1.45, min(1.45, self._pitch + delta.y() * sens))
            self.update()
            event.accept()
        elif self._movendo:
            self.move(event.globalPosition().toPoint() - self._offset_janela)
            event.accept()
        else:
            self._alvo_hover = self._buscar_alvo_em(event.position())
            self.setCursor(Qt.CursorShape.PointingHandCursor if self._alvo_hover else Qt.CursorShape.OpenHandCursor)
            self.update()

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        era_clique_esq = event.button() == Qt.MouseButton.LeftButton and not self._arrastou
        self._girando = False
        self._movendo = False
        self.setCursor(Qt.CursorShape.OpenHandCursor)
        if era_clique_esq:
            alvo = self._buscar_alvo_em(event.position())
            if alvo is not None:
                self._selecionado_id = alvo["id"]
                self._selecionado_cache = alvo
                self._seguindo = False
                self._aplicar_estilo_hud()
                self._atualizar_card_specs()
            else:
                self._limpar_selecao()
            self.update()

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            if self._buscar_alvo_em(event.position()) is None:
                self._alternar_tela_cheia()
                event.accept()

    def wheelEvent(self, event: QWheelEvent) -> None:
        delta = event.angleDelta().y()
        fator = 1.12 if delta > 0 else 0.89
        self._ajustar_zoom(fator)
        event.accept()

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() == Qt.Key.Key_Escape:
            if self._selecionado_id:
                self._limpar_selecao()
            else:
                self.close()
        elif event.key() == Qt.Key.Key_Space:
            self._alternar_giro()
        elif event.key() == Qt.Key.Key_F:
            self._alternar_tela_cheia()
        elif event.key() in (Qt.Key.Key_Plus, Qt.Key.Key_Equal):
            self._ajustar_zoom(1.25)
        elif event.key() == Qt.Key.Key_Minus:
            self._ajustar_zoom(0.8)
        else:
            super().keyPressEvent(event)

    def closeEvent(self, event: Any) -> None:
        self._dados_mundo.parar()
        super().closeEvent(event)