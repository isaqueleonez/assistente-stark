from __future__ import annotations

import math
from typing import Any, Callable

from PyQt6.QtCore import QPoint, QPointF, QRectF, Qt, QTimer
from PyQt6.QtGui import (
    QColor,
    QFont,
    QMouseEvent,
    QPainter,
    QPainterPath,
    QPen,
    QPolygonF,
    QRadialGradient,
)
from PyQt6.QtWidgets import QApplication, QPushButton, QWidget

SIGLAS_UF = {
    "rio grande do norte": "RN",
    "paraiba": "PB",
    "pernambuco": "PE",
    "ceara": "CE",
    "alagoas": "AL",
    "sergipe": "SE",
    "bahia": "BA",
    "piaui": "PI",
    "maranhao": "MA",
    "sao paulo": "SP",
    "rio de janeiro": "RJ",
    "minas gerais": "MG",
    "espirito santo": "ES",
    "parana": "PR",
    "santa catarina": "SC",
    "rio grande do sul": "RS",
    "distrito federal": "DF",
    "goias": "GO",
    "mato grosso": "MT",
    "mato grosso do sul": "MS",
    "amazonas": "AM",
    "para": "PA",
    "acre": "AC",
    "rondonia": "RO",
    "roraima": "RR",
    "amapa": "AP",
    "tocantins": "TO",
}

# Silhueta simplificada do Brasil em (lat, lon)
BRASIL_POLY: list[tuple[float, float]] = [
    (5.2, -60.2), (4.4, -51.6), (2.2, -50.1), (0.0, -49.5), (-0.6, -47.2),
    (-2.4, -44.2), (-2.9, -41.3), (-3.7, -38.5), (-5.2, -35.4), (-5.8, -35.2),
    (-7.1, -34.8), (-8.1, -34.9), (-9.6, -35.7), (-11.0, -37.0), (-13.0, -38.5),
    (-15.8, -38.9), (-18.0, -39.5), (-20.3, -40.3), (-22.9, -42.0), (-23.0, -43.2),
    (-24.0, -46.3), (-25.5, -48.5), (-27.6, -48.5), (-29.3, -49.7), (-32.1, -52.1),
    (-33.7, -53.4), (-32.0, -53.8), (-30.2, -57.6), (-27.4, -55.9), (-25.5, -54.6),
    (-24.0, -54.3), (-22.2, -55.7), (-20.2, -57.9), (-18.0, -57.6), (-16.3, -58.4),
    (-13.5, -60.6), (-10.0, -65.3), (-11.0, -69.5), (-9.4, -70.6), (-7.5, -73.9),
    (-4.2, -70.0), (-1.5, -69.5), (1.2, -66.8), (2.0, -64.0), (4.0, -64.5),
]

TEMAS_LOC = {
    "stark": {
        "prim": "#00e5ff",
        "fundo": "#051524",
        "texto": "#eefcff",
        "suave": "#9fdbe8",
    },
    "sexta_feira": {
        "prim": "#ffb347",
        "fundo": "#1c1206",
        "texto": "#fff7e8",
        "suave": "#e8c897",
    },
}


class HologramaLocalizacao(QWidget):
    """Globo aramado -> cone de zoom -> lente circular do Brasil com ponto vermelho, seta e 10s."""

    def __init__(
        self,
        tema: str = "stark",
        ao_atualizar: Callable[[], None] | None = None,
        ao_configurar: Callable[[], None] | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._tema = tema if tema in TEMAS_LOC else "stark"
        self._ao_atualizar = ao_atualizar
        self._ao_configurar = ao_configurar
        self._dados: dict[str, Any] = {}
        self._fase = 0.0
        self._restante_s = 10
        self._fixado = False
        self._arrastando = False
        self._offset = QPoint()

        self.setWindowTitle("Stark — Localização (Zoom)")
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.resize(650, 265)

        self._criar_botoes()

        self._timer_anim = QTimer(self)
        self._timer_anim.setInterval(45)
        self._timer_anim.timeout.connect(self._tick_anim)

        self._timer_contagem = QTimer(self)
        self._timer_contagem.setInterval(1000)
        self._timer_contagem.timeout.connect(self._tick_contagem)

    def _criar_botoes(self) -> None:
        self.btn_badge = QPushButton("10s", self)
        self.btn_badge.setGeometry(426, 20, 48, 24)
        self.btn_badge.setToolTip("Clique para fixar/soltar (10s ou contínuo)")
        self.btn_badge.clicked.connect(self._alternar_fixado)

        self.btn_fechar = QPushButton("×", self)
        self.btn_fechar.setGeometry(612, 16, 24, 24)
        self.btn_fechar.clicked.connect(self.hide)

        self.btn_atualizar = QPushButton("Atualizar", self)
        self.btn_atualizar.setGeometry(456, 222, 82, 26)
        self.btn_atualizar.clicked.connect(self._clique_atualizar)

        self.btn_config = QPushButton("Config", self)
        self.btn_config.setGeometry(544, 222, 74, 26)
        self.btn_config.clicked.connect(self._clique_config)
        self._estilizar_botoes()

    def _estilizar_botoes(self) -> None:
        t = TEMAS_LOC[self._tema]
        estilo_mini = f"""
            QPushButton {{
                background: rgba(8, 26, 40, 205);
                color: {t['texto']};
                border: 1px solid {t['prim']};
                border-radius: 12px;
                font-family: "Segoe UI";
                font-size: 10px;
                font-weight: 700;
            }}
            QPushButton:hover {{
                background: {t['prim']};
                color: #03131c;
            }}
        """
        for b in (self.btn_badge, self.btn_fechar, self.btn_atualizar, self.btn_config):
            b.setStyleSheet(estilo_mini)

    def _alternar_fixado(self) -> None:
        self._fixado = not self._fixado
        if self._fixado:
            self.btn_badge.setText("∞")
        else:
            self._restante_s = 10
            self.btn_badge.setText(f"{self._restante_s}s")

    def _clique_atualizar(self) -> None:
        if callable(self._ao_atualizar):
            self._ao_atualizar()
        if not self._fixado:
            self._restante_s = 10
            self.btn_badge.setText("10s")

    def _clique_config(self) -> None:
        if callable(self._ao_configurar):
            self._ao_configurar()

    def definir_tema(self, tema: str) -> None:
        if tema in TEMAS_LOC:
            self._tema = tema
            self._estilizar_botoes()
            self.update()

    def atualizar_dados(self, dados: dict[str, Any]) -> None:
        self._dados = dict(dados or {})
        self.update()

    def mostrar_localizacao(self, dados: dict[str, Any], duracao_s: int = 10) -> None:
        self._dados = dict(dados or {})
        self._fixado = False
        self._restante_s = max(3, int(duracao_s))
        self.btn_badge.setText(f"{self._restante_s}s")
        self._posicionar_abaixo_centro()
        self.show()
        self.raise_()
        self._timer_anim.start()
        self._timer_contagem.start()
        self.update()

    def _posicionar_abaixo_centro(self) -> None:
        tela = QApplication.primaryScreen()
        if tela is not None:
            ag = tela.availableGeometry()
            x = ag.center().x() - (self.width() // 2)
            y = ag.top() + 220
            self.move(x, y)

    def _tick_anim(self) -> None:
        if not self.isVisible():
            self._timer_anim.stop()
            return
        self._fase += 0.08
        self.update()

    def _tick_contagem(self) -> None:
        if not self.isVisible():
            self._timer_contagem.stop()
            return
        if self._fixado:
            self.btn_badge.setText("∞")
            return
        self._restante_s -= 1
        self.btn_badge.setText(f"{max(0, self._restante_s)}s")
        if self._restante_s <= 0:
            self.hide()

    def _projetar_brasil(self, lat: float, lon: float, cx: float, cy: float, r: float) -> QPointF:
        # Enquadramento confortável para o Brasil (lat 6..-34.5, lon -74.5..-34)
        nx = (lon - (-54.25)) / 21.5
        ny = ((-14.25) - lat) / 21.5
        return QPointF(cx + nx * (r * 0.86), cy + ny * (r * 0.86))

    def _rotulo_curto(self) -> tuple[str, str]:
        cidade = str(self._dados.get("cidade") or "").strip()
        estado = str(self._dados.get("estado") or "").strip()
        fonte = str(self._dados.get("fonte") or "desconhecida")
        uf = SIGLAS_UF.get(estado.lower(), estado[:2].upper() if len(estado) >= 2 else estado)
        if cidade and uf:
            linha1 = f"{cidade}, {uf}"
        elif cidade:
            linha1 = cidade
        else:
            linha1 = "Localização não definida"
        return linha1, fonte

    def paintEvent(self, _event: Any) -> None:
        t = TEMAS_LOC[self._tema]
        cor_p = QColor(t["prim"])
        cor_bg = QColor(t["fundo"])
        cor_bg.setAlpha(224)
        cor_txt = QColor(t["texto"])
        cor_sub = QColor(t["suave"])

        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        # Painel de vidro discreto
        rect = QRectF(6, 6, self.width() - 12, self.height() - 12)
        bg_path = QPainterPath()
        bg_path.addRoundedRect(rect, 18, 18)
        p.fillPath(bg_path, cor_bg)
        p.setPen(QPen(QColor(cor_p.red(), cor_p.green(), cor_p.blue(), 110), 1.3))
        p.drawPath(bg_path)

        # Centro do globo (esquerda) e da lente circular (direita-centro)
        gx, gy, gr = 114.0, 136.0, 74.0
        lx, ly, lr = 328.0, 134.0, 96.0

        # ---- 1. Globo terrestre holográfico (esquerda) ----
        grad_g = QRadialGradient(gx - 18, gy - 20, gr * 1.15)
        grad_g.setColorAt(0.0, QColor(cor_p.red(), cor_p.green(), cor_p.blue(), 95))
        grad_g.setColorAt(0.75, QColor(cor_p.red(), cor_p.green(), cor_p.blue(), 28))
        grad_g.setColorAt(1.0, QColor(cor_p.red(), cor_p.green(), cor_p.blue(), 8))
        p.setBrush(grad_g)
        p.setPen(QPen(cor_p, 1.6))
        p.drawEllipse(QPointF(gx, gy), gr, gr)

        p.save()
        clip_g = QPainterPath()
        clip_g.addEllipse(QPointF(gx, gy), gr - 2, gr - 2)
        p.setClipPath(clip_g)

        # Paralelos
        p.setPen(QPen(QColor(cor_p.red(), cor_p.green(), cor_p.blue(), 90), 0.9))
        p.setBrush(Qt.BrushStyle.NoBrush)
        for frac in (-0.55, -0.25, 0.0, 0.25, 0.55):
            yy = gy + frac * gr
            rw = math.sqrt(max(0.0, 1.0 - frac * frac)) * gr
            p.drawEllipse(QPointF(gx, yy), rw, rw * 0.22)

        # Meridianos girando suavemente
        for i in range(6):
            ang = self._fase * 0.45 + i * (math.pi / 6.0)
            rx = abs(math.cos(ang)) * gr
            p.drawEllipse(QPointF(gx, gy), max(2.0, rx), gr)

        # Pequeno ponto luminoso aproximando a América do Sul no globo
        br_gx = gx + 14.0
        br_gy = gy + 24.0
        p.setBrush(cor_p)
        p.setPen(Qt.PenStyle.NoPen)
        p.drawEllipse(QPointF(br_gx, br_gy), 4.0, 4.0)
        p.restore()

        # ---- 2. Cone de zoom ligando globo -> lente do Brasil ----
        p.setPen(QPen(QColor(cor_p.red(), cor_p.green(), cor_p.blue(), 135), 1.2))
        p.drawLine(QPointF(br_gx, br_gy - 8), QPointF(lx - lr * 0.65, ly - lr * 0.72))
        p.drawLine(QPointF(br_gx, br_gy + 8), QPointF(lx - lr * 0.65, ly + lr * 0.72))

        cone_fill = QPolygonF([
            QPointF(br_gx, br_gy - 8),
            QPointF(lx - lr * 0.52, ly - lr * 0.80),
            QPointF(lx - lr * 0.52, ly + lr * 0.80),
            QPointF(br_gx, br_gy + 8),
        ])
        p.setBrush(QColor(cor_p.red(), cor_p.green(), cor_p.blue(), 22))
        p.setPen(Qt.PenStyle.NoPen)
        p.drawPolygon(cone_fill)

        # ---- 3. Lente circular (Zoom Brasil) ----
        # Arcos externos de radar
        p.setBrush(Qt.BrushStyle.NoBrush)
        for ex, alpha in ((lr + 8, 70), (lr + 16, 40)):
            p.setPen(QPen(QColor(cor_p.red(), cor_p.green(), cor_p.blue(), alpha), 1.3))
            p.drawArc(QRectF(lx - ex, ly - ex, ex * 2, ex * 2), -25 * 16, 55 * 16)
            p.drawArc(QRectF(lx - ex, ly - ex, ex * 2, ex * 2), 155 * 16, 55 * 16)

        p.save()
        clip_l = QPainterPath()
        clip_l.addEllipse(QPointF(lx, ly), lr, lr)
        p.setClipPath(clip_l)

        p.fillPath(clip_l, QColor(4, 24, 38, 225) if self._tema == "stark" else QColor(34, 20, 6, 225))

        # Grade suave dentro da lente
        p.setPen(QPen(QColor(cor_p.red(), cor_p.green(), cor_p.blue(), 42), 0.8))
        for rr in (lr * 0.35, lr * 0.68):
            p.drawEllipse(QPointF(lx, ly), rr, rr)

        # Silhueta do Brasil
        poly_br = QPolygonF([self._projetar_brasil(la, lo, lx, ly, lr) for la, lo in BRASIL_POLY])
        p.setBrush(QColor(cor_p.red(), cor_p.green(), cor_p.blue(), 68))
        p.setPen(QPen(cor_p, 1.5))
        p.drawPolygon(poly_br)

        # Ponto vermelho do usuário
        lat_raw = self._dados.get("latitude")
        lon_raw = self._dados.get("longitude")
        if lat_raw is not None and lon_raw is not None:
            try:
                pin = self._projetar_brasil(float(lat_raw), float(lon_raw), lx, ly, lr)
            except (TypeError, ValueError):
                pin = self._projetar_brasil(-5.7950, -35.3314, lx, ly, lr)
        else:
            pin = self._projetar_brasil(-5.7950, -35.3314, lx, ly, lr)

        # Pulso animado ao redor do pino
        pulso = 6.0 + (math.sin(self._fase * 2.2) * 0.5 + 0.5) * 9.0
        p.setBrush(QColor(255, 59, 48, 70))
        p.setPen(QPen(QColor(255, 82, 72, 190), 1.2))
        p.drawEllipse(pin, pulso, pulso)

        p.setBrush(QColor("#ff3b30"))
        p.setPen(QPen(QColor("#ffd1cc"), 1.2))
        p.drawEllipse(pin, 4.6, 4.6)
        p.restore()

        # Borda brilhante da lente
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(cor_p, 2.2))
        p.drawEllipse(QPointF(lx, ly), lr, lr)

        # ---- 4. Seta apontando para o pino + Rótulo da cidade ----
        ponta = QPointF(pin.x() + 9.0, pin.y() - 5.0)
        cauda = QPointF(444.0, 88.0)
        p.setPen(QPen(cor_p, 2.6))
        p.drawLine(cauda, ponta)

        ang = math.atan2(ponta.y() - cauda.y(), ponta.x() - cauda.x())
        asa1 = QPointF(ponta.x() - 10 * math.cos(ang - 0.5), ponta.y() - 10 * math.sin(ang - 0.5))
        asa2 = QPointF(ponta.x() - 10 * math.cos(ang + 0.5), ponta.y() - 10 * math.sin(ang + 0.5))
        p.setBrush(cor_p)
        p.setPen(Qt.PenStyle.NoPen)
        p.drawPolygon(QPolygonF([ponta, asa1, asa2]))

        rotulo, fonte = self._rotulo_curto()
        p.setPen(cor_txt)
        p.setFont(QFont("Segoe UI", 11, QFont.Weight.Bold))
        p.drawText(
            QRectF(450, 74, 186, 44),
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter | Qt.TextFlag.TextWordWrap,
            rotulo,
        )

        # Coordenadas e origem discretas abaixo do rótulo
        coord_txt = (
            f"LAT {float(lat_raw):.4f}  |  LON {float(lon_raw):.4f}"
            if (lat_raw is not None and lon_raw is not None)
            else "Sem coordenadas GPS ainda"
        )
        p.setPen(cor_sub)
        p.setFont(QFont("Segoe UI", 8))
        p.drawText(QRectF(450, 122, 186, 18), Qt.AlignmentFlag.AlignLeft, coord_txt)
        p.drawText(QRectF(450, 140, 186, 18), Qt.AlignmentFlag.AlignLeft, f"Fonte: {fonte}")
        if fonte == "ip_aproximada":
            p.setPen(QColor("#ffb347"))
            p.drawText(
                QRectF(450, 160, 186, 36),
                Qt.AlignmentFlag.AlignLeft | Qt.TextFlag.TextWordWrap,
                "Dica: ative Localização no Windows ou use Config p/ fixar sua cidade.",
            )

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._arrastando = True
            self._offset = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
            event.accept()

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self._arrastando:
            self.move(event.globalPosition().toPoint() - self._offset)
            event.accept()

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        self._arrastando = False
        super().mouseReleaseEvent(event)