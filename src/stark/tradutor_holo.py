from __future__ import annotations

import json
import re
import threading
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

from PyQt6.QtCore import QPoint, QPointF, QRectF, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QColor, QFont, QMouseEvent, QPainter, QPainterPath, QPen
from PyQt6.QtWidgets import (
    QApplication,
    QComboBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

IDIOMAS_DESTINO: list[tuple[str, str]] = [
    ("Portugu\u00eas (BR)", "pt"),
    ("Ingl\u00eas", "en"),
    ("Espanhol", "es"),
    ("Franc\u00eas", "fr"),
    ("Alem\u00e3o", "de"),
    ("Italiano", "it"),
    ("Japon\u00eas", "ja"),
    ("Chin\u00eas (Simpl.)", "zh-CN"),
]

SIGLAS_IDIOMA: dict[str, str] = {
    "pt": "PT-BR",
    "pt-br": "PT-BR",
    "pt-pt": "PT-PT",
    "en": "EN",
    "es": "ES",
    "fr": "FR",
    "de": "DE",
    "it": "IT",
    "ja": "JA",
    "zh": "ZH",
    "zh-cn": "ZH",
    "zh-tw": "ZH-TW",
    "ru": "RU",
    "ko": "KO",
    "auto": "AUTO",
}

TEMAS_TRAD = {
    "stark": {
        "prim": "#00e5ff",
        "fundo": "#051624",
        "card": "rgba(9, 30, 48, 225)",
        "texto": "#eefcff",
        "suave": "#9fdbe8",
        "btn_txt": "#03131c",
    },
    "sexta_feira": {
        "prim": "#ffb347",
        "fundo": "#1c1206",
        "card": "rgba(38, 24, 9, 225)",
        "texto": "#fff7e8",
        "suave": "#e8c897",
        "btn_txt": "#1a0f02",
    },
}


def formatar_sigla(codigo: str) -> str:
    c = (codigo or "auto").strip().lower()
    return SIGLAS_IDIOMA.get(c, c.upper()[:6] or "AUTO")


def traduzir_google_auto(texto: str, destino: str = "en", timeout_s: float = 7.0) -> tuple[bool, str, str, str]:
    """Detecta automaticamente o idioma de origem (sl=auto) e traduz para o idioma destino."""
    limpo = (texto or "").strip()
    tl = (destino or "en").strip()
    if not limpo:
        return False, "", "", "Digite ou cole um texto para traduzir."

    q = urllib.parse.quote(limpo, safe="")
    tl_q = urllib.parse.quote(tl, safe="")
    url = f"https://translate.googleapis.com/translate_a/single?client=gtx&sl=auto&tl={tl_q}&dt=t&q={q}"
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 Stark/3.0"})
    try:
        with urllib.request.urlopen(req, timeout=timeout_s) as resp:
            bruto = resp.read().decode("utf-8", errors="replace")
        dados = json.loads(bruto)
        partes: list[str] = []
        if isinstance(dados, list) and dados and isinstance(dados[0], list):
            for seg in dados[0]:
                if isinstance(seg, list) and seg and seg[0] is not None:
                    partes.append(str(seg[0]))
        traduzido = "".join(partes).strip()
        origem = ""
        if isinstance(dados, list) and len(dados) > 2 and isinstance(dados[2], str):
            origem = dados[2]
        elif isinstance(dados, list) and len(dados) > 8 and isinstance(dados[8], list):
            try:
                origem = str(dados[8][0][0])
            except Exception:
                origem = "auto"
        if not traduzido:
            return False, origem or "auto", "", "Resposta vazia do tradutor."
        return True, origem or "auto", traduzido, "google_auto"
    except (urllib.error.URLError, OSError, ValueError, json.JSONDecodeError) as exc:
        return False, "auto", "", f"Falha ao conectar no tradutor: {exc}"


class HologramaTradutor(QWidget):
    """Card holografico: badge TRADUTOR, AUTO -> destino, Copiar e barra 10s."""

    sinal_resultado = pyqtSignal(bool, str, str, str, str, str)

    def __init__(self, tema: str = "stark", cerebro: Any | None = None) -> None:
        super().__init__(None)
        self._tema = tema if tema in TEMAS_TRAD else "stark"
        self._cerebro = cerebro
        self._duracao_s = 10
        self._restante_s = 10.0
        self._fixado = False
        self._ultimo_traduzido = ""
        self._arrastando = False
        self._offset = QPoint()

        self.setWindowTitle("Stark \u2014 Tradutor R\u00e1pido")
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.resize(470, 212)

        self.sinal_resultado.connect(self._ao_resultado)
        self._montar_ui()
        self.definir_tema(self._tema)

        self._timer = QTimer(self)
        self._timer.setInterval(100)
        self._timer.timeout.connect(self._tick)

    def _montar_ui(self) -> None:
        lay = QVBoxLayout(self)
        lay.setContentsMargins(20, 16, 20, 18)
        lay.setSpacing(8)

        topo = QHBoxLayout()
        self.lbl_badge = QLabel("TRADUTOR")
        self.lbl_titulo = QLabel("Tradu\u00e7\u00e3o r\u00e1pida")
        self.btn_tempo = QPushButton("10s")
        self.btn_tempo.setFixedSize(44, 22)
        self.btn_tempo.setToolTip("Clique para fixar/soltar (10s ou \u221e)")
        self.btn_tempo.clicked.connect(self._alternar_fixado)
        self.btn_fechar = QPushButton("\u00d7")
        self.btn_fechar.setFixedSize(24, 22)
        self.btn_fechar.clicked.connect(self.hide)
        topo.addWidget(self.lbl_badge)
        topo.addWidget(self.lbl_titulo, 1)
        topo.addWidget(self.btn_tempo)
        topo.addWidget(self.btn_fechar)
        lay.addLayout(topo)

        linha_in = QHBoxLayout()
        linha_in.setSpacing(6)
        self.edit_entrada = QLineEdit()
        self.edit_entrada.setPlaceholderText("Digite ou cole em qualquer idioma (AUTO)...")
        self.edit_entrada.returnPressed.connect(self.executar_traducao)
        self.combo_dest = QComboBox()
        for rot, cod in IDIOMAS_DESTINO:
            self.combo_dest.addItem(rot, cod)
        self.combo_dest.setCurrentIndex(1)
        self.combo_dest.currentIndexChanged.connect(self._ao_trocar_destino)
        self.btn_traduzir = QPushButton("Traduzir")
        self.btn_traduzir.clicked.connect(self.executar_traducao)
        linha_in.addWidget(self.edit_entrada, 1)
        linha_in.addWidget(self.combo_dest)
        linha_in.addWidget(self.btn_traduzir)
        lay.addLayout(linha_in)

        self.lbl_par = QLabel("AUTO \u2192 EN")
        lay.addWidget(self.lbl_par)

        self.lbl_resultado = QLabel("\u201cSistema online.\u201d \u2192 \u201cSystem online.\u201d")
        self.lbl_resultado.setWordWrap(True)
        lay.addWidget(self.lbl_resultado, 1)

        rod = QHBoxLayout()
        self.btn_copiar = QPushButton("Copiar")
        self.btn_copiar.setFixedWidth(92)
        self.btn_copiar.clicked.connect(self._copiar)
        self.lbl_fonte = QLabel("Detec\u00e7\u00e3o autom\u00e1tica (Google)")
        rod.addWidget(self.btn_copiar)
        rod.addWidget(self.lbl_fonte, 1, Qt.AlignmentFlag.AlignRight)
        lay.addLayout(rod)

    def definir_tema(self, tema: str) -> None:
        if tema not in TEMAS_TRAD:
            return
        self._tema = tema
        t = TEMAS_TRAD[tema]
        self.lbl_badge.setStyleSheet(
            f"background:{t['prim']}; color:{t['btn_txt']}; border-radius:6px; padding:2px 8px; font-size:10px; font-weight:800;"
        )
        self.lbl_titulo.setStyleSheet(f"color:{t['texto']}; font-size:13px; font-weight:700;")
        self.lbl_par.setStyleSheet(f"color:{t['suave']}; font-size:10px; font-weight:700;")
        self.lbl_resultado.setStyleSheet(f"color:{t['texto']}; font-size:12px; font-weight:600;")
        self.lbl_fonte.setStyleSheet(f"color:{t['suave']}; font-size:9px;")
        self.btn_tempo.setStyleSheet(
            f"background:rgba(8,26,40,210); color:{t['prim']}; border:1px solid {t['prim']}; border-radius:10px; font-size:10px; font-weight:700;"
        )
        self.btn_fechar.setStyleSheet(
            f"background:transparent; color:{t['texto']}; border:none; font-size:14px; font-weight:700;"
        )
        self.btn_copiar.setStyleSheet(
            f"background:{t['prim']}; color:{t['btn_txt']}; border:none; border-radius:8px; padding:6px 14px; font-size:11px; font-weight:800;"
        )
        self.btn_traduzir.setStyleSheet(
            f"background:{t['card']}; color:{t['prim']}; border:1px solid {t['prim']}; border-radius:7px; padding:5px 10px; font-size:11px; font-weight:700;"
        )
        self.edit_entrada.setStyleSheet(
            f"background:{t['card']}; color:{t['texto']}; border:1px solid {t['prim']}; border-radius:7px; padding:5px 8px; font-size:11px;"
        )
        self.combo_dest.setStyleSheet(
            f"background:{t['card']}; color:{t['texto']}; border:1px solid {t['prim']}; border-radius:7px; padding:4px; font-size:10px;"
        )
        self.update()

    def _alternar_fixado(self) -> None:
        self._fixado = not self._fixado
        if self._fixado:
            self.btn_tempo.setText("\u221e")
        else:
            self._restante_s = float(self._duracao_s)
            self.btn_tempo.setText(f"{self._duracao_s}s")

    def _ao_trocar_destino(self) -> None:
        tl = str(self.combo_dest.currentData() or "en")
        if self.edit_entrada.text().strip():
            self.executar_traducao()
        else:
            self.lbl_par.setText(f"AUTO \u2192 {formatar_sigla(tl)}")

    def mostrar_traducao(self, texto: str = "", destino: str = "en", auto_traduzir: bool = False) -> None:
        idx = self.combo_dest.findData(destino)
        if idx >= 0:
            self.combo_dest.blockSignals(True)
            self.combo_dest.setCurrentIndex(idx)
            self.combo_dest.blockSignals(False)
        else:
            tl_alt = destino.lower()
            for i in range(self.combo_dest.count()):
                if str(self.combo_dest.itemData(i)).lower().startswith(tl_alt[:2]):
                    self.combo_dest.blockSignals(True)
                    self.combo_dest.setCurrentIndex(i)
                    self.combo_dest.blockSignals(False)
                    break

        tl = str(self.combo_dest.currentData() or "en")
        self.lbl_par.setText(f"AUTO \u2192 {formatar_sigla(tl)}")
        self._fixado = not auto_traduzir and not texto
        self._restante_s = float(self._duracao_s)
        self.btn_tempo.setText("\u221e" if self._fixado else f"{self._duracao_s}s")

        tela = QApplication.primaryScreen()
        if tela is not None:
            ag = tela.availableGeometry()
            self.move(ag.center().x() - self.width() // 2, ag.top() + 215)

        if texto:
            self.edit_entrada.setText(texto)
            if auto_traduzir:
                self.executar_traducao()
        else:
            self.edit_entrada.setFocus()

        self.show()
        self.raise_()
        self.activateWindow()
        self._timer.start()
        self.update()

    def executar_traducao(self) -> None:
        texto = self.edit_entrada.text().strip()
        tl = str(self.combo_dest.currentData() or "en")
        if not texto:
            self.lbl_fonte.setText("Digite ou cole um texto acima.")
            return
        self.btn_traduzir.setEnabled(False)
        self.lbl_fonte.setText("Detectando idioma e traduzindo...")
        self.lbl_par.setText(f"AUTO \u2192 {formatar_sigla(tl)}")
        if not self._fixado:
            self._restante_s = float(self._duracao_s)

        def _t() -> None:
            ok, origem, trad, via = traduzir_google_auto(texto, tl)
            if not ok and self._cerebro is not None:
                try:
                    if self._cerebro.servidor_online():
                        prompt = (
                            f"Detecte o idioma do texto abaixo e traduza para '{tl}'. "
                            'Responda SOMENTE JSON: {"origem":"codigo_iso","traducao":"texto"}. '
                            f"Texto: {texto}"
                        )
                        resp = str(self._cerebro.responder(mensagem=prompt, persona="stark", usar_contexto_ram=False) or "")
                        m = re.search(r"\{.*\}", resp, flags=re.DOTALL)
                        if m:
                            obj = json.loads(m.group(0))
                            tr = str(obj.get("traducao") or "").strip()
                            orig_ia = str(obj.get("origem") or "auto").strip()
                            if tr:
                                ok, origem, trad, via = True, orig_ia, tr, "api_cloud"
                except Exception:
                    pass
            self.sinal_resultado.emit(ok, texto, origem, tl, trad, via)

        threading.Thread(target=_t, daemon=True, name="StarkTradutor").start()

    def _ao_resultado(self, ok: bool, original: str, origem: str, destino: str, trad: str, via: str) -> None:
        self.btn_traduzir.setEnabled(True)
        if ok:
            self._ultimo_traduzido = trad
            self.lbl_par.setText(f"{formatar_sigla(origem)} \u2192 {formatar_sigla(destino)}")
            self.lbl_resultado.setText(f"\u201c{original}\u201d \u2192 \u201c{trad}\u201d")
            self.lbl_fonte.setText("Google Translate (AUTO)" if via == "google_auto" else "Fallback API")
            self.btn_copiar.setText("Copiar")
        else:
            self.lbl_resultado.setText(trad)
            self.lbl_fonte.setText("Erro de tradu\u00e7\u00e3o")
        if not self._fixado:
            self._restante_s = float(self._duracao_s)
            self.btn_tempo.setText(f"{self._duracao_s}s")
        self.update()

    def _copiar(self) -> None:
        alvo = self._ultimo_traduzido or "System online."
        QApplication.clipboard().setText(alvo)
        self.btn_copiar.setText("Copiado!")
        QTimer.singleShot(1400, lambda: self.btn_copiar.setText("Copiar"))

    def _tick(self) -> None:
        if not self.isVisible():
            self._timer.stop()
            return
        if self._fixado or self.edit_entrada.hasFocus():
            self.btn_tempo.setText("\u221e" if self._fixado else f"{int(round(self._restante_s))}s")
            self.update()
            return
        self._restante_s -= 0.1
        self.btn_tempo.setText(f"{max(0, int(round(self._restante_s)))}s")
        self.update()
        if self._restante_s <= 0:
            self.hide()

    def paintEvent(self, _event: Any) -> None:
        t = TEMAS_TRAD[self._tema]
        cor_p = QColor(t["prim"])
        bg = QColor(t["fundo"])
        bg.setAlpha(232)

        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = QRectF(5, 5, self.width() - 10, self.height() - 10)
        path = QPainterPath()
        path.addRoundedRect(rect, 15, 15)
        p.fillPath(path, bg)
        p.setPen(QPen(QColor(cor_p.red(), cor_p.green(), cor_p.blue(), 115), 1.3))
        p.drawPath(path)

        p.setPen(QPen(cor_p, 2.6))
        c = 16.0
        l, tp, r, bt = rect.left(), rect.top(), rect.right(), rect.bottom()
        p.drawLine(QPointF(l, tp + c), QPointF(l, tp + 5))
        p.drawLine(QPointF(l + 5, tp), QPointF(l + c, tp))
        p.drawLine(QPointF(r - c, tp), QPointF(r - 5, tp))
        p.drawLine(QPointF(r, tp + 5), QPointF(r, tp + c))
        p.drawLine(QPointF(l, bt - c), QPointF(l, bt - 5))
        p.drawLine(QPointF(l + 5, bt), QPointF(l + c, bt))
        p.drawLine(QPointF(r - c, bt), QPointF(r - 5, bt))
        p.drawLine(QPointF(r, bt - 5), QPointF(r, bt - c))

        bx1, bx2, by = 22.0, self.width() - 22.0, self.height() - 12.0
        p.setPen(QPen(QColor(cor_p.red(), cor_p.green(), cor_p.blue(), 55), 3.0))
        p.drawLine(QPointF(bx1, by), QPointF(bx2, by))
        frac = 1.0 if self._fixado else max(0.0, min(1.0, self._restante_s / float(self._duracao_s)))
        p.setPen(QPen(cor_p, 3.0))
        p.drawLine(QPointF(bx1, by), QPointF(bx1 + (bx2 - bx1) * frac, by))

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._arrastando = True
            self._offset = event.globalPosition().toPoint() - self.frameGeometry().topLeft()

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self._arrastando:
            self.move(event.globalPosition().toPoint() - self._offset)

    def mouseReleaseEvent(self, _event: QMouseEvent) -> None:
        self._arrastando = False
