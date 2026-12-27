from __future__ import annotations

import json
import math
import os
import shutil
import subprocess
import threading
import urllib.request
import webbrowser
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

from PyQt6.QtCore import QPoint, QPointF, QRectF, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import (
    QColor,
    QFont,
    QMouseEvent,
    QPainter,
    QPainterPath,
    QPen,
    QRadialGradient,
)
from PyQt6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QStackedWidget,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from stark.nucleo.apps import GerenciadorApps
from stark.nucleo.atualizador import VERSAO_ATUAL
from stark.nucleo.hub_cliente import ClienteHubStark, carregar_config_hub
from stark.nucleo.localizacao import LocalizacaoStark
from stark.nucleo.localizacao_precisa import detectar_melhor_localizacao
from stark.nucleo.pc_controle import ControlePC
from stark.nucleo.seguranca_admin import (
    caminho_permissoes,
    carregar_casa,
    carregar_geral,
    carregar_permissoes,
    definir_inicio_windows,
    definir_senha_trava,
    executar_comando_uac,
    inicio_windows_ativo,
    remover_senha_trava,
    salvar_casa,
    salvar_geral,
    salvar_permissoes,
    senha_trava_definida,
    verificar_senha_trava,
)
from stark.nucleo.skills import GerenciadorSkills, pasta_skills_extras
from stark.nucleo.voz import VozStark

PALETAS: dict[str, dict[str, str]] = {
    "stark": {
        "prim": "#00e5ff",
        "prim_dim": "rgba(0, 229, 255, 115)",
        "fundo": "rgba(6, 20, 34, 236)",
        "card": "rgba(11, 32, 50, 220)",
        "sidebar": "rgba(5, 16, 28, 232)",
        "sel": "rgba(0, 229, 255, 58)",
        "texto": "#eafbff",
        "suave": "#93c9d4",
        "btn_txt": "#03131c",
    },
    "sexta_feira": {
        "prim": "#ffb347",
        "prim_dim": "rgba(255, 179, 71, 128)",
        "fundo": "rgba(26, 17, 7, 238)",
        "card": "rgba(42, 27, 11, 220)",
        "sidebar": "rgba(20, 12, 5, 232)",
        "sel": "rgba(255, 179, 71, 66)",
        "texto": "#fff6e6",
        "suave": "#dec299",
        "btn_txt": "#1a0f02",
    },
}


class ToggleSwitch(QCheckBox):
    """Chave deslizante holográfica no estilo dos mockups."""

    def __init__(self, checked: bool = False, prim: str = "#00e5ff", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._prim = QColor(prim)
        self.setChecked(checked)
        self.setFixedSize(46, 24)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def set_cor(self, prim: str) -> None:
        self._prim = QColor(prim)
        self.update()

    def hitButton(self, pos: Any) -> bool:
        return self.rect().contains(pos)

    def paintEvent(self, _event: Any) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        trilha = QRectF(1, 2, self.width() - 2, self.height() - 4)
        if self.isChecked():
            p.setBrush(self._prim)
            p.setPen(Qt.PenStyle.NoPen)
        else:
            p.setBrush(QColor(45, 62, 76, 210))
            p.setPen(QPen(QColor(self._prim.red(), self._prim.green(), self._prim.blue(), 95), 1.0))
        p.drawRoundedRect(trilha, 10, 10)
        x_bola = self.width() - 20 if self.isChecked() else 4
        p.setBrush(QColor("#ffffff") if self.isChecked() else QColor("#b8d4dc"))
        p.setPen(Qt.PenStyle.NoPen)
        p.drawEllipse(QRectF(x_bola, 4, 16, 16))


class CardVidroHolo(QWidget):
    """Contêiner base com cantos luminosos estilo Stark."""

    def __init__(self, tema: str = "stark", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._tema = tema if tema in PALETAS else "stark"
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)

    def set_tema_card(self, tema: str) -> None:
        self._tema = tema if tema in PALETAS else "stark"
        self.update()

    def paintEvent(self, _event: Any) -> None:
        t = PALETAS[self._tema]
        cor_p = QColor(t["prim"])
        bg = QColor(6, 20, 34, 236) if self._tema == "stark" else QColor(26, 17, 7, 238)

        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = QRectF(5, 5, self.width() - 10, self.height() - 10)
        path = QPainterPath()
        path.addRoundedRect(rect, 16, 16)
        p.fillPath(path, bg)
        p.setPen(QPen(QColor(cor_p.red(), cor_p.green(), cor_p.blue(), 120), 1.3))
        p.drawPath(path)

        # Cantoneiras neon nos 4 vértices
        p.setPen(QPen(cor_p, 2.4))
        c = 18.0
        l, tp, r, bt = rect.left(), rect.top(), rect.right(), rect.bottom()
        p.drawLine(QPointF(l, tp + c), QPointF(l, tp + 6))
        p.drawLine(QPointF(l + 6, tp), QPointF(l + c, tp))
        p.drawLine(QPointF(r - c, tp), QPointF(r - 6, tp))
        p.drawLine(QPointF(r, tp + 6), QPointF(r, tp + c))
        p.drawLine(QPointF(l, bt - c), QPointF(l, bt - 6))
        p.drawLine(QPointF(l + 6, bt), QPointF(l + c, bt))
        p.drawLine(QPointF(r - c, bt), QPointF(r - 6, bt))
        p.drawLine(QPointF(r, bt - 6), QPointF(r, bt - c))


class WidgetQRCode(QWidget):
    """Desenha um QR Code escaneável real via QPainter (requer apenas 'qrcode')."""

    def __init__(self, payload: str = "", cor: str = "#00e5ff", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._payload = payload
        self._cor = QColor(cor)
        self.setFixedSize(166, 166)

    def atualizar(self, payload: str, cor: str) -> None:
        self._payload = payload
        self._cor = QColor(cor)
        self.update()

    def paintEvent(self, _event: Any) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setBrush(QColor("#ffffff"))
        p.setPen(QPen(self._cor, 2.0))
        p.drawRoundedRect(QRectF(2, 2, self.width() - 4, self.height() - 4), 10, 10)
        try:
            import qrcode

            qr = qrcode.QRCode(border=2, box_size=1)
            qr.add_data(self._payload or "stark-mobile")
            qr.make(fit=True)
            mat = qr.get_matrix()
            n = len(mat)
            if n > 0:
                area = self.width() - 18
                cell = area / n
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QColor("#041524"))
                for r, row in enumerate(mat):
                    for c, val in enumerate(row):
                        if val:
                            p.drawRect(QRectF(9 + c * cell, 9 + r * cell, cell + 0.35, cell + 0.35))
                return
        except Exception:
            pass
        p.setPen(QColor("#041524"))
        p.setFont(QFont("Segoe UI", 8, QFont.Weight.Bold))
        p.drawText(
            QRectF(12, 12, self.width() - 24, self.height() - 24),
            Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap,
            "QR Code\n\nInstale na .venv:\npip install qrcode",
        )


# ------------------------------------------------------------------
# 1. Confirmar comando (Admin / Elevação UAC) — 10s
# ------------------------------------------------------------------
class DialogConfirmarAdmin(QWidget):
    def __init__(self, comando: str, tema: str = "sexta_feira", duracao_s: int = 10) -> None:
        super().__init__(None)
        self._comando = comando
        self._tema = tema if tema in PALETAS else "sexta_feira"
        self._restante = duracao_s
        self.setWindowTitle("Stark — Confirmar comando (Admin)")
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.resize(450, 218)

        card = CardVidroHolo(self._tema, self)
        card.setGeometry(0, 0, 450, 218)
        lay = QVBoxLayout(card)
        lay.setContentsMargins(24, 18, 24, 16)
        lay.setSpacing(10)

        topo = QHBoxLayout()
        lbl_tit = QLabel("🛡  Confirmar comando (Admin)")
        lbl_tit.setStyleSheet("color:#fff6e6; font-size:14px; font-weight:700;")
        self.lbl_10s = QLabel(f"{self._restante}s")
        self.lbl_10s.setStyleSheet(
            "background:rgba(255,179,71,48); color:#ffb347; border:1px solid #ffb347; border-radius:10px; padding:2px 9px; font-size:10px; font-weight:700;"
        )
        topo.addWidget(lbl_tit, 1)
        topo.addWidget(self.lbl_10s)
        lay.addLayout(topo)

        lbl_cmd = QLabel(self._comando)
        lbl_cmd.setWordWrap(True)
        lbl_cmd.setStyleSheet(
            "background:rgba(5,16,26,230); color:#eafbff; border:1px solid rgba(255,179,71,105); border-radius:8px; padding:10px; font-family:Consolas, monospace; font-size:12px;"
        )
        lay.addWidget(lbl_cmd)

        lbl_uac = QLabel("●  Elevação UAC — requer sua autorização")
        lbl_uac.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lbl_uac.setStyleSheet("color:#ffb347; font-size:11px; font-weight:600;")
        lay.addWidget(lbl_uac)

        btns = QHBoxLayout()
        btn_ok = QPushButton("Autorizar")
        btn_ok.setStyleSheet(
            "background:#00e5ff; color:#03131c; border:none; border-radius:8px; padding:8px 20px; font-weight:700;"
        )
        btn_ok.clicked.connect(self._autorizar)
        btn_no = QPushButton("Cancelar")
        btn_no.setStyleSheet(
            "background:rgba(255,255,255,20); color:#eafbff; border:1px solid rgba(255,255,255,80); border-radius:8px; padding:8px 20px; font-weight:600;"
        )
        btn_no.clicked.connect(self.close)
        btns.addStretch(1)
        btns.addWidget(btn_ok)
        btns.addWidget(btn_no)
        btns.addStretch(1)
        lay.addLayout(btns)

        self.lbl_res = QLabel(f"Execução segura • Stark v{VERSAO_ATUAL}")
        self.lbl_res.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_res.setStyleSheet("color:#dec299; font-size:10px;")
        lay.addWidget(self.lbl_res)

        tela = QApplication.primaryScreen()
        if tela is not None:
            ag = tela.availableGeometry()
            self.move(ag.center().x() - self.width() // 2, ag.top() + 230)

        self._timer = QTimer(self)
        self._timer.setInterval(1000)
        self._timer.timeout.connect(self._tick)
        self._timer.start()

    def _tick(self) -> None:
        self._restante -= 1
        self.lbl_10s.setText(f"{max(0, self._restante)}s")
        if self._restante <= 0:
            self._timer.stop()
            self.close()

    def _autorizar(self) -> None:
        self._timer.stop()
        ok, msg = executar_comando_uac(self._comando)
        self.lbl_res.setText(("OK: " if ok else "AVISO: ") + msg)
        QTimer.singleShot(1600, self.close)


# ------------------------------------------------------------------
# 2. Trava de Bloqueio Stark (Fullscreen)
# ------------------------------------------------------------------
class TelaBloqueioStark(QWidget):
    sinal_voz_unlock = pyqtSignal(bool, str)

    def __init__(self, voz: VozStark, tema: str = "stark") -> None:
        super().__init__(None)
        self.voz = voz
        self._tema = tema if tema in PALETAS else "stark"
        self._fase = 0.0
        self.setWindowTitle("Stark \u2014 Sistema Bloqueado")
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint
        )
        self._timer = QTimer(self)
        self._timer.setInterval(40)
        self._timer.timeout.connect(self._tick)

        self.edit_senha = QLineEdit(self)
        self.edit_senha.setEchoMode(QLineEdit.EchoMode.Password)
        self.edit_senha.setPlaceholderText("Digite a senha da trava...")
        self.edit_senha.returnPressed.connect(self._tentar_desbloquear)

        self.btn_mic = QPushButton("Mic", self)
        self.btn_mic.clicked.connect(self._ouvir_senha)

        self.btn_entrar = QPushButton("Desbloquear", self)
        self.btn_entrar.clicked.connect(self._tentar_desbloquear)

        self.lbl_msg = QLabel("Senha digitada ou por voz", self)
        self.lbl_msg.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self.sinal_voz_unlock.connect(self._ao_resultado_voz)
        self.definir_tema(self._tema)

    def definir_tema(self, tema: str) -> None:
        if tema not in PALETAS:
            return
        self._tema = tema
        t = PALETAS[tema]
        self.edit_senha.setStyleSheet(
            f"background:rgba(10,30,46,220); color:{t['texto']}; border:1px solid {t['prim']}; border-radius:16px; padding:8px 16px; font-size:14px;"
        )
        self.btn_mic.setStyleSheet(
            f"background:rgba(10,30,46,230); color:{t['prim']}; border:1px solid {t['prim']}; border-radius:16px; font-weight:700;"
        )
        self.btn_entrar.setStyleSheet(
            f"background:{t['prim']}; color:{t['btn_txt']}; border:none; border-radius:14px; font-weight:700; font-size:12px;"
        )
        self.lbl_msg.setStyleSheet(f"color:{t['suave']}; font-size:12px;")
        self.update()

    def ativar(self) -> None:
        self.edit_senha.clear()
        if not senha_trava_definida():
            self.lbl_msg.setText("Sem senha definida \u2014 clique em Desbloquear (configure na aba Geral).")
        else:
            self.lbl_msg.setText("Senha digitada ou por voz")
        self.showFullScreen()
        self.raise_()
        self.activateWindow()
        self.edit_senha.setFocus()
        self._timer.start()

    def desbloquear_remoto(self) -> None:
        self._timer.stop()
        self.hide()

    def keyPressEvent(self, event: Any) -> None:
        if event.key() == Qt.Key.Key_Escape and not senha_trava_definida():
            self.desbloquear_remoto()
            return
        super().keyPressEvent(event)

    def _tentar_desbloquear(self) -> None:
        if not senha_trava_definida() or verificar_senha_trava(self.edit_senha.text(), por_voz=False):
            self._timer.stop()
            self.hide()
        else:
            self.lbl_msg.setText("Senha incorreta. Tente novamente ou libere pelo stark-mobile.")
            self.edit_senha.clear()

    def _ouvir_senha(self) -> None:
        self.lbl_msg.setText("Ouvindo senha por voz...")

        def _t() -> None:
            try:
                txt = self.voz.ouvir_uma_vez(timeout_s=6.0)
                if txt and (not senha_trava_definida() or verificar_senha_trava(txt, por_voz=True)):
                    self.sinal_voz_unlock.emit(True, "")
                else:
                    self.sinal_voz_unlock.emit(False, "Frase de voz n\u00e3o reconhecida.")
            except Exception as exc:
                self.sinal_voz_unlock.emit(False, str(exc))

        threading.Thread(target=_t, daemon=True, name="StarkUnlockVoice").start()

    def _ao_resultado_voz(self, ok: bool, msg: str) -> None:
        if ok:
            self.desbloquear_remoto()
        else:
            self.lbl_msg.setText(msg)

    def _tick(self) -> None:
        if not self.isVisible():
            self._timer.stop()
            return
        self._fase += 0.06
        self.update()

    def resizeEvent(self, event: Any) -> None:
        super().resizeEvent(event)
        cx, cy = self.width() // 2, self.height() // 2
        self.edit_senha.setGeometry(cx - 170, cy + 72, 278, 38)
        self.btn_mic.setGeometry(cx + 114, cy + 72, 56, 38)
        self.btn_entrar.setGeometry(cx - 80, cy + 122, 160, 32)
        self.lbl_msg.setGeometry(cx - 240, cy + 162, 480, 24)

    def paintEvent(self, _event: Any) -> None:
        t = PALETAS[self._tema]
        cor_p = QColor(t["prim"])
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        bg = QColor("#04111d") if self._tema == "stark" else QColor("#140c04")
        p.fillRect(self.rect(), bg)

        cx, cy = self.width() / 2.0, self.height() / 2.0 - 80.0
        grad = QRadialGradient(cx, cy, 110)
        grad.setColorAt(0.0, QColor(cor_p.red(), cor_p.green(), cor_p.blue(), 110))
        grad.setColorAt(1.0, QColor(cor_p.red(), cor_p.green(), cor_p.blue(), 0))
        p.setBrush(grad)
        p.setPen(Qt.PenStyle.NoPen)
        p.drawEllipse(QPointF(cx, cy), 110, 110)

        p.setBrush(Qt.BrushStyle.NoBrush)
        for r, w, mult in ((88, 2.2, 1.0), (66, 1.5, -1.4), (44, 1.8, 1.9)):
            p.setPen(QPen(cor_p, w))
            ang = int((self._fase * 45 * mult) * 16) % (360 * 16)
            p.drawArc(QRectF(cx - r, cy - r, r * 2, r * 2), ang, 240 * 16)

        px, py = cx + 66, cy - 72
        p.setPen(QPen(cor_p, 3.0))
        p.drawArc(QRectF(px - 10, py - 18, 20, 22), 0, 180 * 16)
        p.setBrush(cor_p)
        p.drawRoundedRect(QRectF(px - 14, py - 6, 28, 22), 4, 4)

        p.setPen(QColor(t["texto"]))
        p.setFont(QFont("Segoe UI", 26, QFont.Weight.Bold))
        p.drawText(
            QRectF(0, self.height() / 2.0 + 18, self.width(), 44),
            Qt.AlignmentFlag.AlignCenter,
            "SISTEMA BLOQUEADO",
        )


# ------------------------------------------------------------------
# 3. Simulação Orbital — Olho de Deus (Contínuo)
# ------------------------------------------------------------------
class JanelaSimulacaoOrbital(QWidget):
    def __init__(self, tema: str = "stark") -> None:
        super().__init__(None)
        self._tema = tema if tema in PALETAS else "stark"
        self._fase = 0.0
        self._arrastando = False
        self._offset = QPoint()

        self.setWindowTitle("Stark — Simulação Orbital (Olho de Deus)")
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.resize(740, 390)

        self.btn_fechar = QPushButton("×", self)
        self.btn_fechar.setGeometry(700, 18, 26, 26)
        self.btn_fechar.clicked.connect(self.hide)
        self.definir_tema(self._tema)

        self._timer = QTimer(self)
        self._timer.setInterval(40)
        self._timer.timeout.connect(self._tick)

    def definir_tema(self, tema: str) -> None:
        if tema not in PALETAS:
            return
        self._tema = tema
        t = PALETAS[tema]
        self.btn_fechar.setStyleSheet(
            f"background:rgba(10,30,45,200); color:{t['texto']}; border:1px solid {t['prim']}; border-radius:13px; font-weight:700;"
        )
        self.update()

    def abrir(self) -> None:
        tela = QApplication.primaryScreen()
        if tela is not None:
            ag = tela.availableGeometry()
            self.move(ag.center().x() - self.width() // 2, ag.top() + 210)
        self.show()
        self.raise_()
        self._timer.start()

    def _tick(self) -> None:
        if not self.isVisible():
            self._timer.stop()
            return
        self._fase += 0.025
        self.update()

    def paintEvent(self, _event: Any) -> None:
        t = PALETAS[self._tema]
        cor_p = QColor(t["prim"])
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        rect = QRectF(6, 6, self.width() - 12, self.height() - 12)
        path = QPainterPath()
        path.addRoundedRect(rect, 18, 18)
        bg = QColor(5, 17, 29, 232) if self._tema == "stark" else QColor(24, 15, 6, 234)
        p.fillPath(path, bg)
        p.setPen(QPen(QColor(cor_p.red(), cor_p.green(), cor_p.blue(), 130), 1.4))
        p.drawPath(path)

        # Badge "Tempo real • Contínuo"
        p.setBrush(QColor(cor_p.red(), cor_p.green(), cor_p.blue(), 38))
        p.setPen(QPen(cor_p, 1.0))
        p.drawRoundedRect(QRectF(24, 20, 158, 24), 11, 11)
        p.setPen(QColor(t["texto"]))
        p.setFont(QFont("Segoe UI", 9, QFont.Weight.Bold))
        p.drawText(QRectF(24, 20, 158, 24), Qt.AlignmentFlag.AlignCenter, "Tempo real • Contínuo")

        cx, cy = self.width() / 2.0, self.height() / 2.0 + 8.0
        # Estrelas de fundo determinísticas
        p.setPen(Qt.PenStyle.NoPen)
        for i in range(42):
            sx = 25 + (i * 97) % (self.width() - 50)
            sy = 45 + (i * 53) % (self.height() - 90)
            p.setBrush(QColor(220, 248, 255, 45 + (i % 4) * 35))
            p.drawEllipse(QPointF(sx, sy), 1.2, 1.2)

        # Sol
        grad = QRadialGradient(cx, cy, 42)
        grad.setColorAt(0.0, QColor("#e8fcff" if self._tema == "stark" else "#fff5d6"))
        grad.setColorAt(0.45, cor_p)
        grad.setColorAt(1.0, QColor(cor_p.red(), cor_p.green(), cor_p.blue(), 0))
        p.setBrush(grad)
        p.drawEllipse(QPointF(cx, cy), 42, 42)
        p.setPen(QColor(t["texto"]))
        p.setFont(QFont("Segoe UI", 8, QFont.Weight.Bold))
        p.drawText(QRectF(cx - 20, cy + 18, 40, 14), Qt.AlignmentFlag.AlignCenter, "Sol")

        planetas = [
            ("Mercúrio", 68, 24, 1.9, 3.8, "#bfe9f5", False),
            ("Vênus", 104, 38, 1.4, 5.2, "#ffe3aa", False),
            ("Terra", 148, 55, 1.0, 6.2, "#4ecbff", False),
            ("Marte", 190, 72, 0.78, 4.8, "#ff9370", False),
            ("Júpiter", 248, 96, 0.45, 11.0, "#d8b48c", False),
            ("Saturno", 312, 122, 0.30, 9.2, "#ecd29b", True),
        ]
        for idx, (nome, rx, ry, vel, tam, cor_pl, anel) in enumerate(planetas):
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(QColor(cor_p.red(), cor_p.green(), cor_p.blue(), 82), 1.0, Qt.PenStyle.DashLine if idx % 2 else Qt.PenStyle.SolidLine))
            p.drawEllipse(QPointF(cx, cy), rx, ry)

            ang = self._fase * vel + idx * 1.15
            px = cx + rx * math.cos(ang)
            py = cy + ry * math.sin(ang)

            if anel:
                p.setPen(QPen(QColor("#e8c882"), 1.6))
                p.drawEllipse(QPointF(px, py), tam * 1.9, tam * 0.65)
            p.setBrush(QColor(cor_pl))
            p.setPen(Qt.PenStyle.NoPen)
            p.drawEllipse(QPointF(px, py), tam, tam)

            if nome == "Terra":
                la = self._fase * 5.2
                p.setBrush(QColor("#dce8f0"))
                p.drawEllipse(QPointF(px + 13 * math.cos(la), py + 8 * math.sin(la)), 2.2, 2.2)

            p.setPen(QColor(t["suave"]))
            p.setFont(QFont("Segoe UI", 8))
            p.drawText(QRectF(px - 28, py + tam + 2, 56, 14), Qt.AlignmentFlag.AlignCenter, nome)

        p.setPen(QColor(t["suave"]))
        p.setFont(QFont("Segoe UI", 9, QFont.Weight.Bold))
        p.drawText(
            QRectF(0, self.height() - 32, self.width(), 20),
            Qt.AlignmentFlag.AlignCenter,
            "Simulação Orbital — Olho de Deus",
        )

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._arrastando = True
            self._offset = event.globalPosition().toPoint() - self.frameGeometry().topLeft()

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self._arrastando:
            self.move(event.globalPosition().toPoint() - self._offset)

    def mouseReleaseEvent(self, _event: QMouseEvent) -> None:
        self._arrastando = False


# ------------------------------------------------------------------
# 4. Painel rápido holográfico (10s) abaixo do holograma
# ------------------------------------------------------------------
class PainelRapidoHolo(QWidget):
    def __init__(self, titulo: str, corpo: str, tema: str = "stark", duracao_s: int = 10) -> None:
        super().__init__(None)
        self._restante = duracao_s
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.resize(410, 148)

        card = CardVidroHolo(tema, self)
        card.setGeometry(0, 0, 410, 148)
        t = PALETAS[tema if tema in PALETAS else "stark"]

        lay = QVBoxLayout(card)
        lay.setContentsMargins(20, 16, 20, 14)
        topo = QHBoxLayout()
        lbl_t = QLabel(titulo)
        lbl_t.setStyleSheet(f"color:{t['prim']}; font-size:12px; font-weight:700;")
        self.lbl_cd = QLabel(f"{self._restante}s")
        self.lbl_cd.setStyleSheet(
            f"color:{t['prim']}; border:1px solid {t['prim']}; border-radius:9px; padding:1px 8px; font-size:10px; font-weight:700;"
        )
        btn_x = QPushButton("×")
        btn_x.setFixedSize(22, 22)
        btn_x.setStyleSheet(f"color:{t['texto']}; background:transparent; border:none; font-size:14px;")
        btn_x.clicked.connect(self.close)
        topo.addWidget(lbl_t, 1)
        topo.addWidget(self.lbl_cd)
        topo.addWidget(btn_x)
        lay.addLayout(topo)

        lbl_c = QLabel(corpo)
        lbl_c.setWordWrap(True)
        lbl_c.setStyleSheet(f"color:{t['texto']}; font-size:11px;")
        lay.addWidget(lbl_c, 1)

        tela = QApplication.primaryScreen()
        if tela is not None:
            ag = tela.availableGeometry()
            self.move(ag.center().x() - self.width() // 2, ag.top() + 215)

        self._timer = QTimer(self)
        self._timer.setInterval(1000)
        self._timer.timeout.connect(self._tick)
        self._timer.start()

    def _tick(self) -> None:
        self._restante -= 1
        self.lbl_cd.setText(f"{max(0, self._restante)}s")
        if self._restante <= 0:
            self._timer.stop()
            self.close()


# ------------------------------------------------------------------
# 5. MENU HOLOGRÁFICO (Central com 8 abas estilo mockup!)
# ------------------------------------------------------------------
class PainelCentralHolografico(QWidget):
    sinal_bt = pyqtSignal(list)
    sinal_loc = pyqtSignal(bool, object, str)

    ABAS = [
        ("geral", "⚙  Geral"),
        ("apps", "⊞  Apps"),
        ("dispositivos", "📡  Dispositivos"),
        ("casa", "⌂  Casa"),
        ("mobile", "📱  Mobile"),
        ("terminal", ">_  Terminal"),
        ("skills", "✦  Skills"),
        ("extensoes", "🧩  Extensões"),
    ]

    CONEXOES_APPS = [
        ("GitHub", "https://github.com/isaqueleonez/assistente-stark", "#3a4a5e"),
        ("Spotify", "https://open.spotify.com", "#1db954"),
        ("Gmail", "https://mail.google.com", "#ea4335"),
        ("Outlook", "https://outlook.live.com", "#0078d4"),
        ("WhatsApp", "https://web.whatsapp.com", "#25d366"),
        ("YouTube", "https://www.youtube.com", "#ff0000"),
        ("X", "https://x.com", "#55606e"),
        ("Office", "https://www.office.com", "#d83b01"),
        ("Tradutor", "https://translate.google.com", "#4285f4"),
        ("Agenda", "https://calendar.google.com", "#1a73e8"),
        ("Meu site", "", "#00bcd4"),
        ("Explorer", "explorer://", "#f0b429"),
    ]

    def __init__(
        self,
        raiz_projeto: Path,
        apps: GerenciadorApps,
        skills: GerenciadorSkills,
        localizacao: LocalizacaoStark,
        hub: ClienteHubStark,
        voz: VozStark,
        tema: str = "stark",
        ao_mudar_tema: Callable[[str], None] | None = None,
        ao_abrir_trava: Callable[[], None] | None = None,
        ao_abrir_mentores: Callable[[], None] | None = None,
        ao_abrir_config_hub: Callable[[], None] | None = None,
        ao_abrir_config_loc: Callable[[], None] | None = None,
        ao_mostrar_holo_loc: Callable[[], None] | None = None,
        ao_confirmar_admin: Callable[[str], None] | None = None,
        ao_preset_voz: Callable[[str], None] | None = None,
    ) -> None:
        super().__init__(None)
        self.raiz_projeto = raiz_projeto
        self.apps = apps
        self.skills = skills
        self.localizacao = localizacao
        self.hub = hub
        self.voz = voz
        self._tema = tema if tema in PALETAS else "stark"
        self._ao_mudar_tema = ao_mudar_tema
        self._ao_abrir_trava = ao_abrir_trava
        self._ao_abrir_mentores = ao_abrir_mentores
        self._ao_abrir_config_hub = ao_abrir_config_hub
        self._ao_abrir_config_loc = ao_abrir_config_loc
        self._ao_mostrar_holo_loc = ao_mostrar_holo_loc
        self._ao_confirmar_admin = ao_confirmar_admin
        self._ao_preset_voz = ao_preset_voz
        self._arrastando = False
        self._offset = QPoint()
        self._toggles: list[ToggleSwitch] = []
        self._botoes_nav: dict[str, QPushButton] = {}

        self.setWindowTitle("Stark — Menu Holográfico")
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.resize(800, 505)

        self.sinal_bt.connect(self._preencher_bt)
        self.sinal_loc.connect(self._ao_detectar_loc)
        self._montar_ui()
        self.aplicar_tema(self._tema, notificar=False)

    def _montar_ui(self) -> None:
        self.card = CardVidroHolo(self._tema, self)
        self.card.setGeometry(0, 0, self.width(), self.height())

        lay_raiz = QHBoxLayout(self.card)
        lay_raiz.setContentsMargins(12, 12, 12, 12)
        lay_raiz.setSpacing(12)

        # ---- Sidebar esquerda com as 8 abas ----
        self.sidebar = QFrame()
        self.sidebar.setFixedWidth(168)
        lay_side = QVBoxLayout(self.sidebar)
        lay_side.setContentsMargins(8, 12, 8, 12)
        lay_side.setSpacing(6)

        self.stack = QStackedWidget()
        for idx, (chave, rotulo) in enumerate(self.ABAS):
            b = QPushButton(rotulo)
            b.setCheckable(True)
            b.clicked.connect(lambda _c=False, k=chave, i=idx: self._selecionar_aba(k, i))
            lay_side.addWidget(b)
            self._botoes_nav[chave] = b

        lay_side.addStretch(1)
        self.btn_mentores_side = QPushButton("🧠  Mentores")
        self.btn_mentores_side.clicked.connect(lambda: self._ao_abrir_mentores and self._ao_abrir_mentores())
        lay_side.addWidget(self.btn_mentores_side)
        lay_raiz.addWidget(self.sidebar)

        # ---- Área direita (Cabeçalho + Conteúdo + Rodapé) ----
        col_dir = QVBoxLayout()
        col_dir.setContentsMargins(4, 6, 8, 4)
        col_dir.setSpacing(10)

        topo = QHBoxLayout()
        self.lbl_cab = QLabel("Configurações Gerais")
        self.btn_fechar = QPushButton("×")
        self.btn_fechar.setFixedSize(28, 28)
        self.btn_fechar.clicked.connect(self.hide)
        topo.addWidget(self.lbl_cab, 1)
        topo.addWidget(self.btn_fechar)
        col_dir.addLayout(topo)

        self.stack.addWidget(self._aba_geral())
        self.stack.addWidget(self._aba_apps())
        self.stack.addWidget(self._aba_dispositivos())
        self.stack.addWidget(self._aba_casa())
        self.stack.addWidget(self._aba_mobile())
        self.stack.addWidget(self._aba_terminal())
        self.stack.addWidget(self._aba_skills())
        self.stack.addWidget(self._aba_extensoes())
        col_dir.addWidget(self.stack, 1)

        self.lbl_rodape = QLabel(f"Central de Controle • Stark v{VERSAO_ATUAL}")
        self.lbl_rodape.setAlignment(Qt.AlignmentFlag.AlignCenter)
        col_dir.addWidget(self.lbl_rodape)

        lay_raiz.addLayout(col_dir, 1)
        self._selecionar_aba("geral", 0)

    def _linha_toggle(self, titulo: str, checked: bool, callback: Callable[[bool], None]) -> QFrame:
        fr = QFrame()
        fr.setObjectName("linhaCard")
        hl = QHBoxLayout(fr)
        hl.setContentsMargins(12, 8, 12, 8)
        hl.addWidget(QLabel(titulo), 1)
        sw = ToggleSwitch(checked, PALETAS[self._tema]["prim"])
        sw.toggled.connect(callback)
        self._toggles.append(sw)
        hl.addWidget(sw)
        return fr

    # ---- Aba 1: Geral ----
    def _aba_geral(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setSpacing(8)
        g = carregar_geral()

        def _toggle_boot(v: bool) -> None:
            ok, msg = definir_inicio_windows(v, self.raiz_projeto)
            self.lbl_geral_msg.setText(msg if ok else f"Aviso: {msg}")

        lay.addWidget(self._linha_toggle("Iniciar com o Windows", inicio_windows_ativo(), _toggle_boot))

        # Persona ativa
        fr_p = QFrame()
        fr_p.setObjectName("linhaCard")
        hp = QHBoxLayout(fr_p)
        hp.setContentsMargins(12, 8, 12, 8)
        hp.addWidget(QLabel("Persona ativa"), 1)
        self.btn_p_stark = QPushButton("Stark")
        self.btn_p_sexta = QPushButton("Sexta-Feira")
        self.btn_p_stark.clicked.connect(lambda: self.aplicar_tema("stark", notificar=True))
        self.btn_p_sexta.clicked.connect(lambda: self.aplicar_tema("sexta_feira", notificar=True))
        hp.addWidget(self.btn_p_stark)
        hp.addWidget(self.btn_p_sexta)
        lay.addWidget(fr_p)

        # Voz
        fr_v = QFrame()
        fr_v.setObjectName("linhaCard")
        hv = QHBoxLayout(fr_v)
        hv.setContentsMargins(12, 8, 12, 8)
        hv.addWidget(QLabel("Voz do assistente"), 1)
        self.combo_voz = QComboBox()
        self.combo_voz.addItem("Neural BR (Antonio + Thalita)", "br_filme")
        self.combo_voz.addItem("Mordomo (Duarte + Francisca)", "jarvis_mordomo")
        self.combo_voz.currentIndexChanged.connect(
            lambda _i: self._ao_preset_voz and self._ao_preset_voz(str(self.combo_voz.currentData()))
        )
        hv.addWidget(self.combo_voz)
        lay.addWidget(fr_v)

        def _set_flag(k: str, v: bool) -> None:
            d = carregar_geral()
            d[k] = bool(v)
            salvar_geral(d)

        lay.addWidget(
            self._linha_toggle("Reconhecimento de Voz", bool(g.get("reconhecimento_voz", True)), lambda v: _set_flag("reconhecimento_voz", v))
        )
        lay.addWidget(
            self._linha_toggle("Reconhecimento de Câmera", bool(g.get("reconhecimento_camera", False)), lambda v: _set_flag("reconhecimento_camera", v))
        )

        # Senha da Trava Stark
        fr_t = QFrame()
        fr_t.setObjectName("linhaCard")
        ht = QHBoxLayout(fr_t)
        ht.setContentsMargins(12, 8, 12, 8)
        self.edit_nova_senha = QLineEdit()
        self.edit_nova_senha.setEchoMode(QLineEdit.EchoMode.Password)
        self.edit_nova_senha.setPlaceholderText("Definir/alterar senha da Trava Stark...")
        btn_sv = QPushButton("Salvar senha")
        btn_sv.clicked.connect(self._salvar_senha_trava)
        btn_bl = QPushButton("Bloquear Stark")
        btn_bl.clicked.connect(lambda: self._ao_abrir_trava and self._ao_abrir_trava())
        ht.addWidget(self.edit_nova_senha, 1)
        ht.addWidget(btn_sv)
        ht.addWidget(btn_bl)
        lay.addWidget(fr_t)

        # Localização rápida
        fr_l = QFrame()
        fr_l.setObjectName("linhaCard")
        hl = QHBoxLayout(fr_l)
        hl.setContentsMargins(12, 8, 12, 8)
        self.lbl_loc_cur = QLabel(f"Localização: {self.localizacao.resumo_curto()}")
        btn_det = QPushButton("Detectar GPS/IP")
        btn_det.clicked.connect(self._detectar_loc_bg)
        btn_zoom = QPushButton("Ver Globo Zoom")
        btn_zoom.clicked.connect(lambda: self._ao_mostrar_holo_loc and self._ao_mostrar_holo_loc())
        btn_cfg = QPushButton("Fixar cidade")
        btn_cfg.clicked.connect(lambda: self._ao_abrir_config_loc and self._ao_abrir_config_loc())
        hl.addWidget(self.lbl_loc_cur, 1)
        hl.addWidget(btn_det)
        hl.addWidget(btn_zoom)
        hl.addWidget(btn_cfg)
        lay.addWidget(fr_l)

        self.lbl_geral_msg = QLabel(f"Trava Stark: {'protegida por hash' if senha_trava_definida() else 'sem senha definida'}")
        lay.addWidget(self.lbl_geral_msg)
        lay.addStretch(1)
        return w

    def _salvar_senha_trava(self) -> None:
        txt = self.edit_nova_senha.text().strip()
        if not txt:
            remover_senha_trava()
            self.lbl_geral_msg.setText("Senha da trava removida.")
            return
        try:
            definir_senha_trava(txt)
            self.edit_nova_senha.clear()
            self.lbl_geral_msg.setText("Senha da trava salva com hash PBKDF2-SHA256.")
        except ValueError as exc:
            self.lbl_geral_msg.setText(str(exc))

    def _detectar_loc_bg(self) -> None:
        self.lbl_loc_cur.setText("Localização: consultando Windows...")

        def _t() -> None:
            ok, dados, msg = detectar_melhor_localizacao(permitir_ip=True)
            self.sinal_loc.emit(ok, dados, msg)

        threading.Thread(target=_t, daemon=True, name="StarkLocMenu").start()

    def _ao_detectar_loc(self, ok: bool, dados: Any, msg: str) -> None:
        if ok and isinstance(dados, dict):
            self.localizacao.definir_manual(
                cidade=str(dados.get("cidade") or ""),
                estado=str(dados.get("estado") or ""),
                pais=str(dados.get("pais") or "Brasil"),
                latitude=dados.get("latitude"),
                longitude=dados.get("longitude"),
                fuso=str(dados.get("fuso") or ""),
                fonte=str(dados.get("fonte") or "windows_gps_wifi"),
                ativo=True,
                permitir_ip_fallback=True,
            )
            self.lbl_loc_cur.setText(f"Localização: {self.localizacao.resumo_curto()}")
        self.lbl_geral_msg.setText(msg)

    # ---- Aba 2: Apps e Navegador ----
    def _aba_apps(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setSpacing(10)

        topo = QHBoxLayout()
        topo.addWidget(QLabel("Navegador padrão:"))
        self.combo_nav = QComboBox()
        for label, key in (
            ("Padrão do Windows", "padrao"),
            ("Google Chrome", "chrome"),
            ("Microsoft Edge", "edge"),
            ("Vivaldi", "vivaldi"),
            ("Firefox", "firefox"),
            ("Brave", "brave"),
        ):
            self.combo_nav.addItem(label, key)
        atual = str(carregar_geral().get("navegador_padrao") or "padrao")
        idx = self.combo_nav.findData(atual)
        if idx >= 0:
            self.combo_nav.setCurrentIndex(idx)
        self.combo_nav.currentIndexChanged.connect(self._salvar_nav)
        topo.addWidget(self.combo_nav, 1)
        lay.addLayout(topo)

        lay.addWidget(QLabel("Conexões de Aplicativos"))
        grid = QGridLayout()
        grid.setSpacing(10)
        for i, (nome, url, cor_hex) in enumerate(self.CONEXOES_APPS):
            b = QPushButton(nome)
            b.setMinimumHeight(52)
            b.setStyleSheet(
                f"QPushButton {{ background:rgba(12,34,54,225); color:#eafbff; border:1px solid {cor_hex}; border-radius:10px; font-weight:700; }}"
                f"QPushButton:hover {{ background:{cor_hex}; color:#ffffff; }}"
            )
            b.clicked.connect(lambda _c=False, u=url: self._abrir_conexao(u))
            grid.addWidget(b, i // 4, i % 4)
        lay.addLayout(grid)

        self.lbl_apps_status = QLabel(f"Apps catalogados no Windows: {len(self.apps.listar())}")
        linha_bot = QHBoxLayout()
        linha_bot.addWidget(self.lbl_apps_status, 1)
        btn_scan = QPushButton("Reescanear Windows")
        btn_scan.clicked.connect(self._reescanear_apps)
        btn_add = QPushButton("+ Add executável")
        btn_add.clicked.connect(self._add_exe_rapido)
        linha_bot.addWidget(btn_scan)
        linha_bot.addWidget(btn_add)
        lay.addLayout(linha_bot)
        lay.addStretch(1)
        return w

    def _salvar_nav(self) -> None:
        d = carregar_geral()
        d["navegador_padrao"] = str(self.combo_nav.currentData())
        salvar_geral(d)

    def _abrir_conexao(self, url: str) -> None:
        if url == "explorer://":
            if os.name == "nt":
                os.startfile(str(Path.home()))
            return
        if not url:
            url = str(carregar_geral().get("meu_site_url") or "https://github.com/isaqueleonez/assistente-stark")
        nav = str(carregar_geral().get("navegador_padrao") or "padrao")
        caminhos = {
            "chrome": [r"C:\Program Files\Google\Chrome\Application\chrome.exe"],
            "edge": [r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"],
            "vivaldi": [str(Path.home() / r"AppData\Local\Vivaldi\Application\vivaldi.exe")],
            "firefox": [r"C:\Program Files\Mozilla Firefox\firefox.exe"],
            "brave": [r"C:\Program Files\BraveSoftware\Brave-Browser\Application\brave.exe"],
        }
        for exe in caminhos.get(nav, []):
            if Path(exe).exists():
                subprocess.Popen([exe, url])
                return
        webbrowser.open(url)

    def _reescanear_apps(self) -> None:
        self.lbl_apps_status.setText(f"Apps catalogados no Windows: {self.apps.reescanear()}")

    def _add_exe_rapido(self) -> None:
        arq, _ = QFileDialog.getOpenFileName(self, "Selecionar app", "", "Executáveis (*.exe *.lnk)")
        if arq:
            self.apps.adicionar_manual(Path(arq).stem, arq, [])
            self.lbl_apps_status.setText(f"Adicionado: {Path(arq).stem}")

    # ---- Aba 3: Dispositivos (10m) ----
    def _aba_dispositivos(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        topo = QHBoxLayout()
        topo.addWidget(QLabel("Dispositivos próximos / Bluetooth"), 1)
        btn_scan = QPushButton("Buscar Bluetooth")
        btn_scan.clicked.connect(self._scan_bt_bg)
        btn_win = QPushButton("Abrir Config BT")
        btn_win.clicked.connect(lambda: os.startfile("ms-settings:bluetooth") if os.name == "nt" else None)
        topo.addWidget(btn_scan)
        topo.addWidget(btn_win)
        lay.addLayout(topo)

        self.lista_bt = QListWidget()
        self.lista_bt.addItem("Clique em 'Buscar Bluetooth' para listar dispositivos do Windows.")
        lay.addWidget(self.lista_bt, 1)
        return w

    def _scan_bt_bg(self) -> None:
        self.lista_bt.clear()
        self.lista_bt.addItem("Consultando dispositivos Bluetooth...")

        def _t() -> None:
            nomes: list[str] = []
            if os.name == "nt":
                ps = "Get-PnpDevice -Class Bluetooth | Where-Object { $_.Status -eq 'OK' -and $_.FriendlyName -notmatch 'Enum|Adapter|Protocol|Radio|Generic' } | Select-Object -ExpandProperty FriendlyName"
                try:
                    res = subprocess.run(
                        ["powershell", "-NoProfile", "-Command", ps],
                        capture_output=True,
                        text=True,
                        timeout=8.0,
                        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                    )
                    nomes = [ln.strip() for ln in res.stdout.splitlines() if ln.strip()]
                except Exception:
                    pass
            self.sinal_bt.emit(nomes)

        threading.Thread(target=_t, daemon=True, name="StarkBTScan").start()

    def _preencher_bt(self, nomes: list[str]) -> None:
        self.lista_bt.clear()
        if not nomes:
            self.lista_bt.addItem("Nenhum dispositivo Bluetooth ativo listado.")
            return
        for n in sorted(set(nomes)):
            self.lista_bt.addItem(f"●  {n}  [OK]")

    # ---- Aba 4: Casa Inteligente ----
    def _aba_casa(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.addWidget(QLabel("Casa Inteligente (local / webhooks configuráveis em casa_config.json)"))
        self.grid_casa = QGridLayout()
        lay.addLayout(self.grid_casa)
        self._render_casa()
        lay.addStretch(1)
        return w

    def _render_casa(self) -> None:
        while self.grid_casa.count():
            item = self.grid_casa.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        itens = carregar_casa()
        for idx, d in enumerate(itens):
            fr = QFrame()
            fr.setObjectName("linhaCard")
            vl = QVBoxLayout(fr)
            st = "ON" if d.get("ativo") else "OFF"
            lbl = QLabel(f"● {d['nome']} — {d.get('estado', st)}")
            btn = QPushButton("Alternar")
            btn.clicked.connect(lambda _c=False, i=idx: self._toggle_casa(i))
            vl.addWidget(lbl)
            vl.addWidget(btn)
            self.grid_casa.addWidget(fr, idx // 3, idx % 3)

    def _toggle_casa(self, idx: int) -> None:
        itens = carregar_casa()
        if 0 <= idx < len(itens):
            itens[idx]["ativo"] = not bool(itens[idx].get("ativo"))
            itens[idx]["estado"] = "ON" if itens[idx]["ativo"] else "OFF"
            url = str(itens[idx].get("webhook") or "").strip()
            if url:
                threading.Thread(
                    target=lambda u=url: urllib.request.urlopen(u, timeout=3.0), daemon=True
                ).start()
            salvar_casa(itens)
            self._render_casa()

    # ---- Aba 5: Conector Mobile (QR Code) ----
    def _aba_mobile(self) -> QWidget:
        w = QWidget()
        lay = QHBoxLayout(w)
        lay.setSpacing(18)

        cfg = carregar_config_hub()
        payload = json.dumps(
            {
                "app": "stark-mobile",
                "hub_url": cfg.get("url_base") or "http://100.x.y.z:8000",
                "device_id": cfg.get("device_id") or "pc-stark-win",
                "rota_fila": cfg.get("rota_fila") or "/api/v1/fila/pc",
            },
            ensure_ascii=False,
        )
        col_qr = QVBoxLayout()
        self.qr_widget = WidgetQRCode(payload, PALETAS[self._tema]["prim"])
        col_qr.addWidget(self.qr_widget, 0, Qt.AlignmentFlag.AlignCenter)
        lbl_sc = QLabel("Escaneie no stark-mobile")
        lbl_sc.setAlignment(Qt.AlignmentFlag.AlignCenter)
        col_qr.addWidget(lbl_sc)
        col_qr.addStretch(1)
        lay.addLayout(col_qr)

        col_d = QVBoxLayout()
        col_d.addWidget(QLabel(f"Status Hub: {self.hub.status_atual()}"))
        col_d.addWidget(QLabel(f"URL: {cfg.get('url_base') or '(não configurada)'}"))
        col_d.addWidget(
            self._linha_toggle(
                "Acesso total (confiável)",
                bool(carregar_geral().get("acesso_total_mobile", False)),
                self._set_acesso_mobile,
            )
        )
        fr_link = QFrame()
        fr_link.setObjectName("linhaCard")
        hl = QHBoxLayout(fr_link)
        hl.addWidget(QLabel("💻  PC  ⟷  📱  Mobile", alignment=Qt.AlignmentFlag.AlignCenter))
        col_d.addWidget(fr_link)

        btn_hub = QPushButton("Configurar URL / Token do Hub")
        btn_hub.clicked.connect(lambda: self._ao_abrir_config_hub and self._ao_abrir_config_hub())
        col_d.addWidget(btn_hub)
        col_d.addStretch(1)
        lay.addLayout(col_d, 1)
        return w

    def _set_acesso_mobile(self, v: bool) -> None:
        d = carregar_geral()
        d["acesso_total_mobile"] = bool(v)
        salvar_geral(d)

    # ---- Aba 6: Terminal e Admin (UAC) ----
    def _aba_terminal(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.addWidget(QLabel("Executar comando com confirmação holográfica (Admin / UAC):"))

        hl = QHBoxLayout()
        self.edit_cmd = QLineEdit()
        self.edit_cmd.setPlaceholderText("Ex.: winget upgrade  ou  ipconfig /flushdns")
        btn_uac = QPushButton("Pedir autorização (UAC)")
        btn_uac.clicked.connect(self._disparar_uac)
        hl.addWidget(self.edit_cmd, 1)
        hl.addWidget(btn_uac)
        lay.addLayout(hl)

        lay.addWidget(QLabel(f"Regras de permissão ({caminho_permissoes()}):"))
        self.edit_perms = QTextEdit()
        self.edit_perms.setPlainText(json.dumps(carregar_permissoes(), ensure_ascii=False, indent=2))
        lay.addWidget(self.edit_perms, 1)

        btns = QHBoxLayout()
        btn_sv = QPushButton("Salvar permissoes.json")
        btn_sv.clicked.connect(self._salvar_perms)
        btns.addStretch(1)
        btns.addWidget(btn_sv)
        lay.addLayout(btns)
        return w

    def _disparar_uac(self) -> None:
        cmd = self.edit_cmd.text().strip()
        if cmd and self._ao_confirmar_admin:
            self._ao_confirmar_admin(cmd)

    def _salvar_perms(self) -> None:
        try:
            d = json.loads(self.edit_perms.toPlainText())
            if isinstance(d, dict):
                salvar_permissoes(d)
                QMessageBox.information(self, "Permissões", "permissoes.json salvo.")
        except Exception as exc:
            QMessageBox.warning(self, "JSON inválido", str(exc))

    # ---- Aba 7: Skills ----
    def _aba_skills(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        self.lista_skills = QListWidget()
        self.lista_skills.itemChanged.connect(self._toggle_skill)
        lay.addWidget(self.lista_skills, 1)
        btns = QHBoxLayout()
        b_rec = QPushButton("Recarregar")
        b_rec.clicked.connect(self._recarregar_skills)
        b_dir = QPushButton("Abrir pasta skills_extras")
        b_dir.clicked.connect(lambda: os.startfile(str(pasta_skills_extras())) if os.name == "nt" else None)
        btns.addWidget(b_rec)
        btns.addWidget(b_dir)
        btns.addStretch(1)
        lay.addLayout(btns)
        self._recarregar_skills()
        return w

    def _recarregar_skills(self) -> None:
        self.skills.recarregar()
        self.lista_skills.blockSignals(True)
        self.lista_skills.clear()
        for s in self.skills.listar():
            it = QListWidgetItem(f"{s['nome']} [{s['origem']}] — {s['descricao']}")
            it.setFlags(it.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            it.setCheckState(Qt.CheckState.Checked if s.get("ativo") else Qt.CheckState.Unchecked)
            it.setData(Qt.ItemDataRole.UserRole, s["id"])
            self.lista_skills.addItem(it)
        self.lista_skills.blockSignals(False)

    def _toggle_skill(self, item: QListWidgetItem) -> None:
        sid = str(item.data(Qt.ItemDataRole.UserRole) or "")
        if sid:
            self.skills.definir_ativo(sid, item.checkState() == Qt.CheckState.Checked)

    # ---- Aba 8: Extensões ----
    def _aba_extensoes(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.addWidget(QLabel(f"Plugins externos em: {pasta_skills_extras()}"))
        lista = QListWidget()
        arqs = sorted(pasta_skills_extras().glob("*.*"))
        if not arqs:
            lista.addItem("Nenhuma extensão externa adicionada ainda (.json ou .py).")
        else:
            for a in arqs:
                lista.addItem(f"🧩  {a.name}")
        lay.addWidget(lista, 1)
        b_open = QPushButton("Abrir pasta de extensões")
        b_open.clicked.connect(lambda: os.startfile(str(pasta_skills_extras())) if os.name == "nt" else None)
        lay.addWidget(b_open)
        return w

    def _selecionar_aba(self, chave: str, idx: int) -> None:
        self.stack.setCurrentIndex(idx)
        for k, b in self._botoes_nav.items():
            b.setChecked(k == chave)
        titulos = {
            "geral": "Configurações Gerais",
            "apps": "Aplicativos e Navegador",
            "dispositivos": "Dispositivos (10m)",
            "casa": "Casa Inteligente",
            "mobile": "Conector Mobile",
            "terminal": "Terminal e Admin (UAC)",
            "skills": "Skills de Agentes",
            "extensoes": "Extensões e Plugins",
        }
        self.lbl_cab.setText(titulos.get(chave, "Central Stark"))

    def abrir_aba(self, chave: str = "geral") -> None:
        for idx, (k, _rot) in enumerate(self.ABAS):
            if k == chave:
                self._selecionar_aba(k, idx)
                break
        if hasattr(self, "lbl_loc_cur"):
            self.lbl_loc_cur.setText(f"Localização: {self.localizacao.resumo_curto()}")
        self.show()
        self.raise_()
        self.activateWindow()

    def aplicar_tema(self, tema: str, notificar: bool = False) -> None:
        if tema not in PALETAS:
            return
        self._tema = tema
        t = PALETAS[tema]
        self.card.set_tema_card(tema)
        for sw in self._toggles:
            sw.set_cor(t["prim"])
        if hasattr(self, "qr_widget"):
            cfg = carregar_config_hub()
            self.qr_widget.atualizar(
                json.dumps({"app": "stark-mobile", "hub_url": cfg.get("url_base", ""), "device_id": cfg.get("device_id", "pc-stark-win")}),
                t["prim"],
            )

        self.setStyleSheet(
            f"""
            QLabel {{ color:{t['texto']}; font-family:"Segoe UI"; font-size:12px; }}
            QFrame#linhaCard {{
                background:{t['card']};
                border:1px solid {t['prim_dim']};
                border-radius:10px;
            }}
            QPushButton {{
                background:{t['card']};
                color:{t['texto']};
                border:1px solid {t['prim_dim']};
                border-radius:8px;
                padding:6px 10px;
                font-size:11px;
                font-weight:600;
            }}
            QPushButton:hover {{ background:{t['sel']}; }}
            QPushButton:checked {{
                background:{t['sel']};
                border:1px solid {t['prim']};
                color:{t['prim']};
            }}
            QLineEdit, QComboBox, QListWidget, QTextEdit {{
                background:{t['card']};
                color:{t['texto']};
                border:1px solid {t['prim_dim']};
                border-radius:8px;
                padding:6px;
                font-size:11px;
            }}
            """
        )
        self.sidebar.setStyleSheet(
            f"background:{t['sidebar']}; border:1px solid {t['prim_dim']}; border-radius:12px;"
        )
        self.lbl_cab.setStyleSheet(f"color:{t['prim']}; font-size:17px; font-weight:700;")
        self.lbl_rodape.setStyleSheet(f"color:{t['suave']}; font-size:10px;")
        if hasattr(self, "btn_p_stark"):
            ativo_css = f"background:{t['prim']}; color:{t['btn_txt']}; border:none;"
            inativo_css = f"background:transparent; color:{t['suave']}; border:1px solid {t['prim_dim']};"
            self.btn_p_stark.setStyleSheet(ativo_css if tema == "stark" else inativo_css)
            self.btn_p_sexta.setStyleSheet(ativo_css if tema == "sexta_feira" else inativo_css)
        if notificar and callable(self._ao_mudar_tema):
            self._ao_mudar_tema(tema)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton and event.position().y() <= 54:
            self._arrastando = True
            self._offset = event.globalPosition().toPoint() - self.frameGeometry().topLeft()

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self._arrastando:
            self.move(event.globalPosition().toPoint() - self._offset)

    def mouseReleaseEvent(self, _event: QMouseEvent) -> None:
        self._arrastando = False