from __future__ import annotations

import sys
from typing import Any, Callable

from PyQt6.QtCore import QPoint, QRectF, Qt, QThread, QTimer, pyqtSignal
from PyQt6.QtGui import QColor, QFont, QPainter, QPalette, QPen
from PyQt6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from stark.nucleo.api_ia import (
    PROVEDORES_PRESET,
    caminho_config_api,
    carregar_config,
    normalizar_item_provedor,
    normalizar_persona,
    salvar_config,
    testar_provedor,
)
from stark.nucleo.voz import VozStark

VOZES_GEMINI_STARK = ["Charon", "Orus", "Fenrir", "Puck", "Enceladus"]
VOZES_GEMINI_SEXTA = ["Kore", "Aoede", "Leda", "Zephyr", "Despina"]
VOZES_OPENAI_STARK = ["onyx", "echo", "ash", "fable"]
VOZES_OPENAI_SEXTA = ["nova", "shimmer", "alloy", "coral"]
VOZES_NEURAIS_STARK = ["pt-BR-AntonioNeural", "pt-PT-DuarteNeural"]
VOZES_NEURAIS_SEXTA = ["pt-BR-ThalitaMultilingualNeural", "pt-BR-FranciscaNeural"]


class _WorkerTesteAPI(QThread):
    finalizado = pyqtSignal(bool, str)

    def __init__(self, prov: dict[str, Any], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._prov = dict(prov)

    def run(self) -> None:
        ok, msg = testar_provedor(self._prov)
        self.finalizado.emit(ok, msg)


class JanelaHologramaAPI(QWidget):
    """Painel holográfico leve para Chaves API de IA e Voz (API + Stark/Sexta-Feira)."""

    def __init__(
        self,
        persona: str = "stark",
        ao_salvar: Callable[[], None] | None = None,
        ao_trocar_tema: Callable[[str], None] | None = None,
        voz: VozStark | None = None,
    ) -> None:
        super().__init__(None)
        self._persona = normalizar_persona(persona)
        self._ao_salvar = ao_salvar
        self._ao_trocar_tema = ao_trocar_tema
        self._voz_propria = voz is None
        self._voz = voz or VozStark()
        self._cfg = carregar_config()
        self._provedores: list[dict[str, Any]] = list(self._cfg.get("provedores") or [])
        self._idx_atual = -1
        self._carregando = False
        self._arrastando = False
        self._offset = QPoint()
        self._worker_teste: _WorkerTesteAPI | None = None
        self._poll_voz_restante = 0
        self._timer_voz = QTimer(self)
        self._timer_voz.timeout.connect(self._atualizar_feedback_voz)

        self.setWindowTitle("Stark — Holograma API & Voz")
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.resize(940, 660)
        self.setMinimumSize(840, 580)

        self._montar_ui()
        self._aplicar_tema_qss()
        self._recarregar_lista_provedores(selecionar=0 if self._provedores else -1)
        self._carregar_aba_voz()
        self.atualizar_status()
        self.centralizar()

    def _cor_accent(self) -> str:
        return "#ff9d2e" if self._persona == "sexta_feira" else "#00e5ff"

    def _cor_fundo(self) -> tuple[int, int, int, int]:
        return (20, 11, 5, 234) if self._persona == "sexta_feira" else (4, 15, 26, 234)

    def paintEvent(self, event: Any) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(8, 8, self.width() - 16, self.height() - 16)
        fr, fg, fb, fa = self._cor_fundo()
        acc = QColor(self._cor_accent())

        # Fundo translúcido
        p.setBrush(QColor(fr, fg, fb, fa))
        glow = QColor(acc.red(), acc.green(), acc.blue(), 110)
        p.setPen(QPen(glow, 1.4, Qt.PenStyle.SolidLine))
        p.drawRoundedRect(r, 12, 12)

        # Scanlines holográficas discretas
        scan = QColor(acc.red(), acc.green(), acc.blue(), 11)
        p.setPen(QPen(scan, 1))
        y = int(r.top()) + 10
        while y < int(r.bottom()) - 6:
            p.drawLine(int(r.left()) + 6, y, int(r.right()) - 6, y)
            y += 6

        # Cantoneiras estilo HUD Stark / Sexta-Feira
        p.setPen(QPen(acc, 2.6, Qt.PenStyle.SolidLine))
        t = 22.0
        l, tp, rt, bt = r.left(), r.top(), r.right(), r.bottom()
        p.drawLine(int(l), int(tp + t), int(l), int(tp))
        p.drawLine(int(l), int(tp), int(l + t), int(tp))
        p.drawLine(int(rt - t), int(tp), int(rt), int(tp))
        p.drawLine(int(rt), int(tp), int(rt), int(tp + t))
        p.drawLine(int(l), int(bt - t), int(l), int(bt))
        p.drawLine(int(l), int(bt), int(l + t), int(bt))
        p.drawLine(int(rt - t), int(bt), int(rt), int(bt))
        p.drawLine(int(rt), int(bt), int(rt), int(bt - t))

    def mousePressEvent(self, event: Any) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton and event.position().y() <= 58:
            self._arrastando = True
            self._offset = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: Any) -> None:  # noqa: N802
        if self._arrastando and (event.buttons() & Qt.MouseButton.LeftButton):
            self.move(event.globalPosition().toPoint() - self._offset)
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: Any) -> None:  # noqa: N802
        self._arrastando = False
        super().mouseReleaseEvent(event)

    def _montar_ui(self) -> None:
        raiz = QVBoxLayout(self)
        raiz.setContentsMargins(20, 18, 20, 16)
        raiz.setSpacing(10)

        # Cabeçalho HUD
        topo = QHBoxLayout()
        topo.setSpacing(8)
        self.lbl_titulo = QLabel("STARK // HOLOGRAMA API & VOZ")
        self.lbl_titulo.setFont(QFont("Segoe UI", 13, QFont.Weight.Bold))
        topo.addWidget(self.lbl_titulo)
        topo.addStretch(1)

        self.btn_tema = QPushButton("Alternar Sexta-Feira")
        self.btn_tema.clicked.connect(self._alternar_tema)
        topo.addWidget(self.btn_tema)

        btn_min = QPushButton("–")
        btn_min.setFixedWidth(34)
        btn_min.clicked.connect(self.showMinimized)
        topo.addWidget(btn_min)

        btn_fechar = QPushButton("✕")
        btn_fechar.setFixedWidth(34)
        btn_fechar.clicked.connect(self.fechar)
        topo.addWidget(btn_fechar)
        raiz.addLayout(topo)

        # Subtítulo
        self.lbl_sub = QLabel("Modo leve: chaves de IA em api_config.json • voz da API + Stark/Sexta-Feira • zero memória / Ollama / chat local.")
        self.lbl_sub.setWordWrap(True)
        raiz.addWidget(self.lbl_sub)

        # Abas
        self.tabs = QTabWidget()
        self.tabs.addTab(self._criar_aba_api(), "CHAVES API")
        self.tabs.addTab(self._criar_aba_voz(), "VOZ (API + STARK / SEXTA-FEIRA)")
        raiz.addWidget(self.tabs, 1)

        # Rodapé
        rodape = QHBoxLayout()
        self.lbl_status = QLabel("Status: pronto")
        self.lbl_status.setWordWrap(True)
        rodape.addWidget(self.lbl_status, 1)

        self.btn_salvar = QPushButton("Salvar Tudo")
        self.btn_salvar.clicked.connect(self._salvar_tudo)
        rodape.addWidget(self.btn_salvar)
        raiz.addLayout(rodape)

    def _criar_aba_api(self) -> QWidget:
        w = QWidget()
        w.setObjectName("holoTabPage")
        w.setAutoFillBackground(False)
        lay = QHBoxLayout(w)
        lay.setContentsMargins(6, 10, 6, 6)
        lay.setSpacing(12)

        # Lista à esquerda
        esq = QVBoxLayout()
        self.lista_provs = QListWidget()
        self.lista_provs.setMinimumWidth(250)
        self.lista_provs.currentRowChanged.connect(self._ao_selecionar_provedor)
        esq.addWidget(self.lista_provs, 1)

        btns_l = QHBoxLayout()
        b_add = QPushButton("+ Novo")
        b_add.clicked.connect(self._adicionar_provedor)
        b_rem = QPushButton("Remover")
        b_rem.clicked.connect(self._remover_provedor)
        b_up = QPushButton("↑")
        b_up.setFixedWidth(34)
        b_up.clicked.connect(lambda: self._mover_provedor(-1))
        b_dn = QPushButton("↓")
        b_dn.setFixedWidth(34)
        b_dn.clicked.connect(lambda: self._mover_provedor(1))
        btns_l.addWidget(b_add)
        btns_l.addWidget(b_rem)
        btns_l.addWidget(b_up)
        btns_l.addWidget(b_dn)
        esq.addLayout(btns_l)
        lay.addLayout(esq, 0)

        # Formulário à direita
        card = QFrame()
        card.setObjectName("holoCard")
        form_wrap = QVBoxLayout(card)
        form = QFormLayout()
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.ExpandingFieldsGrow)
        form.setSpacing(8)

        self.edt_nome = QLineEdit()
        self.cmb_provedor = QComboBox()
        for k, meta in PROVEDORES_PRESET.items():
            self.cmb_provedor.addItem(f"{meta['rotulo']} ({k})", k)
        self.cmb_provedor.currentIndexChanged.connect(self._ao_mudar_preset_provedor)

        self.edt_base_url = QLineEdit()
        self.edt_base_url.setPlaceholderText("Automática no Gemini; ex.: https://api.openai.com/v1")

        self.cmb_modelo = QComboBox()
        self.cmb_modelo.setEditable(True)
        self.cmb_modelo.lineEdit().setPlaceholderText("Digite o ID exato do modelo na sua conta")

        chave_row = QHBoxLayout()
        self.edt_chave = QLineEdit()
        self.edt_chave.setEchoMode(QLineEdit.EchoMode.Password)
        self.edt_chave.setPlaceholderText("Cole sua chave API aqui")
        self.btn_ver_chave = QPushButton("Mostrar")
        self.btn_ver_chave.setCheckable(True)
        self.btn_ver_chave.toggled.connect(self._alternar_visibilidade_chave)
        chave_row.addWidget(self.edt_chave, 1)
        chave_row.addWidget(self.btn_ver_chave)

        self.spn_prioridade = QSpinBox()
        self.spn_prioridade.setRange(1, 99)
        self.chk_ativo = QCheckBox("Ativo (prioridade 1 é chamado primeiro)")

        form.addRow("Nome:", self.edt_nome)
        form.addRow("Provedor:", self.cmb_provedor)
        form.addRow("URL Base:", self.edt_base_url)
        form.addRow("Modelo (editável):", self.cmb_modelo)
        form.addRow("Chave API:", chave_row)
        form.addRow("Prioridade:", self.spn_prioridade)
        form.addRow("", self.chk_ativo)
        form_wrap.addLayout(form)

        dica = QLabel(
            "Dica: os IDs de modelo são sugestões editáveis. Se a API mudar o nome do modelo ou "
            "houver limite de cota, digite o ID atualizado aqui mesmo e salve."
        )
        dica.setWordWrap(True)
        dica.setObjectName("holoDica")
        form_wrap.addWidget(dica)

        teste_row = QHBoxLayout()
        self.btn_testar_api = QPushButton("Testar Conexão")
        self.btn_testar_api.clicked.connect(self._testar_api_atual)
        self.lbl_teste_api = QLabel("")
        self.lbl_teste_api.setWordWrap(True)
        teste_row.addWidget(self.btn_testar_api)
        teste_row.addWidget(self.lbl_teste_api, 1)
        form_wrap.addLayout(teste_row)
        form_wrap.addStretch(1)

        lay.addWidget(card, 1)
        return w

    def _criar_card_voz_persona(self, persona: str, titulo: str, vozes_g: list[str], vozes_o: list[str], vozes_n: list[str]) -> tuple[QFrame, dict[str, Any]]:
        card = QFrame()
        card.setObjectName("holoCard")
        v = QVBoxLayout(card)
        v.setSpacing(6)

        lbl_t = QLabel(titulo)
        lbl_t.setFont(QFont("Segoe UI", 10, QFont.Weight.Bold))
        v.addWidget(lbl_t)

        form = QFormLayout()
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.ExpandingFieldsGrow)
        form.setSpacing(6)

        cmb_modo = QComboBox()
        cmb_modo.addItem("Híbrido: API + Stark/Sexta-Feira", "hibrido")
        cmb_modo.addItem("Somente Voz da API", "api")
        cmb_modo.addItem("Somente Stark/Sexta-Feira (Neural)", "stark_neural")

        cmb_api_prov = QComboBox()
        cmb_api_prov.addItem("Auto (Gemini ou OpenAI ativo)", "auto")
        cmb_api_prov.addItem("Gemini TTS", "gemini")
        cmb_api_prov.addItem("OpenAI TTS", "openai")

        edt_mod_gem = QLineEdit()
        cmb_voz_gem = QComboBox()
        cmb_voz_gem.setEditable(True)
        cmb_voz_gem.addItems(vozes_g)

        edt_mod_oai = QLineEdit()
        cmb_voz_oai = QComboBox()
        cmb_voz_oai.setEditable(True)
        cmb_voz_oai.addItems(vozes_o)

        cmb_voz_n = QComboBox()
        cmb_voz_n.setEditable(True)
        cmb_voz_n.addItems(vozes_n)

        rp_row = QHBoxLayout()
        edt_rate = QLineEdit()
        edt_rate.setPlaceholderText("ex.: -4%")
        edt_pitch = QLineEdit()
        edt_pitch.setPlaceholderText("ex.: -6Hz")
        rp_row.addWidget(QLabel("Rate:"))
        rp_row.addWidget(edt_rate)
        rp_row.addWidget(QLabel("Pitch:"))
        rp_row.addWidget(edt_pitch)

        form.addRow("Modo:", cmb_modo)
        form.addRow("Provedor TTS:", cmb_api_prov)
        form.addRow("Modelo Gemini TTS:", edt_mod_gem)
        form.addRow("Voz Gemini:", cmb_voz_gem)
        form.addRow("Modelo OpenAI TTS:", edt_mod_oai)
        form.addRow("Voz OpenAI:", cmb_voz_oai)
        form.addRow("Voz Neural:", cmb_voz_n)
        form.addRow("Ajuste Neural:", rp_row)
        v.addLayout(form)

        btn_testar = QPushButton(f"Testar Voz {'Stark' if persona == 'stark' else 'Sexta-Feira'}")
        btn_testar.clicked.connect(lambda: self._testar_voz(persona))
        v.addWidget(btn_testar)

        widgets = {
            "modo": cmb_modo,
            "api_provedor": cmb_api_prov,
            "modelo_gemini_tts": edt_mod_gem,
            "voz_gemini": cmb_voz_gem,
            "modelo_openai_tts": edt_mod_oai,
            "voz_openai": cmb_voz_oai,
            "voz_neural": cmb_voz_n,
            "rate_neural": edt_rate,
            "pitch_neural": edt_pitch,
        }
        return card, widgets

    def _criar_aba_voz(self) -> QWidget:
        scroll = QScrollArea()
        scroll.setObjectName("holoScroll")
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setAutoFillBackground(False)
        cont = QWidget()
        cont.setObjectName("holoScrollCont")
        v = QVBoxLayout(cont)
        v.setContentsMargins(6, 10, 6, 6)
        v.setSpacing(10)

        cards_row = QHBoxLayout()
        cards_row.setSpacing(10)
        card_s, self._w_stark = self._criar_card_voz_persona(
            "stark", "STARK (Voz Masculina)", VOZES_GEMINI_STARK, VOZES_OPENAI_STARK, VOZES_NEURAIS_STARK
        )
        card_f, self._w_sexta = self._criar_card_voz_persona(
            "sexta_feira", "SEXTA-FEIRA (Voz Feminina)", VOZES_GEMINI_SEXTA, VOZES_OPENAI_SEXTA, VOZES_NEURAIS_SEXTA
        )
        cards_row.addWidget(card_s, 1)
        cards_row.addWidget(card_f, 1)
        v.addLayout(cards_row)

        self.chk_sapi5 = QCheckBox("Permitir fallback SAPI5 offline do Windows se API e Neural falharem")
        v.addWidget(self.chk_sapi5)

        self.lbl_status_voz = QLabel("Motor de voz: aguardando teste.")
        self.lbl_status_voz.setWordWrap(True)
        self.lbl_status_voz.setObjectName("holoDica")
        v.addWidget(self.lbl_status_voz)
        v.addStretch(1)

        scroll.setWidget(cont)
        # Qt força autoFillBackground(True) ao chamar setWidget(); desliga logo depois:
        cont.setAutoFillBackground(False)
        pal_c = cont.palette()
        pal_c.setColor(QPalette.ColorRole.Window, QColor(0, 0, 0, 0))
        pal_c.setColor(QPalette.ColorRole.Base, QColor(0, 0, 0, 0))
        cont.setPalette(pal_c)
        vp = scroll.viewport()
        if vp is not None:
            vp.setObjectName("holoScrollViewport")
            vp.setAutoFillBackground(False)
            pal_v = vp.palette()
            pal_v.setColor(QPalette.ColorRole.Window, QColor(0, 0, 0, 0))
            pal_v.setColor(QPalette.ColorRole.Base, QColor(0, 0, 0, 0))
            vp.setPalette(pal_v)
            vp.setStyleSheet("background: transparent; border: none;")
        return scroll

    def _aplicar_tema_qss(self) -> None:
        acc = self._cor_accent()
        if self._persona == "sexta_feira":
            self.lbl_titulo.setText("SEXTA-FEIRA // HOLOGRAMA API & VOZ")
            self.btn_tema.setText("Alternar Stark")
            bg_in = "rgba(38, 19, 8, 220)"
            bg_card = "rgba(30, 15, 7, 178)"
            bg_pane = "rgba(18, 9, 4, 90)"
            bg_menu = "#1e0f07"
            txt = "#ffe8cc"
            sub = "#d4a679"
        else:
            self.lbl_titulo.setText("STARK // HOLOGRAMA API & VOZ")
            self.btn_tema.setText("Alternar Sexta-Feira")
            bg_in = "rgba(7, 26, 42, 220)"
            bg_card = "rgba(6, 22, 36, 178)"
            bg_pane = "rgba(3, 12, 22, 90)"
            bg_menu = "#071a2a"
            txt = "#dff8ff"
            sub = "#7ec8db"

        self.setStyleSheet(f"""
            QWidget {{
                color: {txt};
                font-family: 'Segoe UI';
                font-size: 9.5pt;
            }}
            QWidget#holoTabPage,
            QWidget#holoScrollCont,
            QWidget#holoScrollViewport,
            QScrollArea#holoScroll,
            QScrollArea#holoScroll > QWidget,
            QScrollArea#holoScroll > QWidget > QWidget {{
                background: transparent;
                border: none;
            }}
            QLabel {{ background: transparent; }}
            QLabel#holoDica {{ color: {sub}; font-size: 8.6pt; }}
            QFrame#holoCard {{
                background: {bg_card};
                border: 1px solid {acc};
                border-radius: 8px;
                padding: 8px;
            }}
            QTabWidget::pane {{
                border: 1px solid {acc};
                border-radius: 8px;
                background: {bg_pane};
            }}
            QTabBar::tab {{
                background: {bg_card};
                border: 1px solid {acc};
                padding: 6px 14px;
                margin-right: 4px;
                border-top-left-radius: 6px;
                border-top-right-radius: 6px;
                color: {txt};
            }}
            QTabBar::tab:selected {{
                background: {acc};
                color: #041019;
                font-weight: bold;
            }}
            QLineEdit, QComboBox, QSpinBox, QListWidget {{
                background: {bg_in};
                border: 1px solid {acc};
                border-radius: 5px;
                padding: 4px 6px;
                color: {txt};
            }}
            QComboBox QAbstractItemView {{
                background: {bg_menu};
                border: 1px solid {acc};
                color: {txt};
                selection-background-color: {acc};
                selection-color: #041019;
                outline: 0;
            }}
            QPushButton {{
                background: {bg_in};
                border: 1px solid {acc};
                border-radius: 6px;
                padding: 5px 12px;
                color: {txt};
                font-weight: bold;
            }}
            QPushButton:hover {{
                background: {acc};
                color: #041019;
            }}
            QCheckBox {{
                background: transparent;
                spacing: 8px;
                color: {txt};
            }}
            QCheckBox::indicator {{
                width: 16px;
                height: 16px;
                border: 1px solid {acc};
                border-radius: 3px;
                background: {bg_in};
            }}
            QCheckBox::indicator:checked {{
                background: {acc};
                border: 2px solid {bg_in};
            }}
            QScrollBar:vertical {{
                background: transparent;
                width: 8px;
                margin: 2px;
            }}
            QScrollBar::handle:vertical {{
                background: {acc};
                border-radius: 4px;
                min-height: 24px;
            }}
            QScrollBar::add-line:vertical,
            QScrollBar::sub-line:vertical,
            QScrollBar::add-page:vertical,
            QScrollBar::sub-page:vertical {{
                background: none;
                height: 0px;
            }}
        """)
        self.update()

    def _alternar_tema(self) -> None:
        self._persona = "sexta_feira" if self._persona == "stark" else "stark"
        self._aplicar_tema_qss()
        if self._ao_trocar_tema:
            try:
                self._ao_trocar_tema(self._persona)
            except Exception:
                pass

    def _alternar_visibilidade_chave(self, mostrar: bool) -> None:
        self.edt_chave.setEchoMode(QLineEdit.EchoMode.Normal if mostrar else QLineEdit.EchoMode.Password)
        self.btn_ver_chave.setText("Ocultar" if mostrar else "Mostrar")

    def _salvar_form_no_item(self) -> None:
        if self._carregando or not (0 <= self._idx_atual < len(self._provedores)):
            return
        prov_k = str(self.cmb_provedor.currentData() or "gemini")
        preset = PROVEDORES_PRESET[prov_k]
        item = self._provedores[self._idx_atual]
        item["nome"] = self.edt_nome.text().strip() or preset["rotulo"]
        item["provedor"] = prov_k
        item["formato"] = preset["formato"]
        item["base_url"] = self.edt_base_url.text().strip()
        item["modelo"] = self.cmb_modelo.currentText().strip()
        item["api_key"] = self.edt_chave.text().strip()
        item["prioridade"] = int(self.spn_prioridade.value())
        item["ativo"] = bool(self.chk_ativo.isChecked())
        it_lw = self.lista_provs.item(self._idx_atual)
        if it_lw is not None:
            st = "ON" if item["ativo"] else "OFF"
            it_lw.setText(f"[{st}] {item['nome']} • {item['modelo'] or 'sem modelo'}")

    def _preencher_form(self, idx: int) -> None:
        self._carregando = True
        try:
            habilitado = 0 <= idx < len(self._provedores)
            for w in (self.edt_nome, self.cmb_provedor, self.edt_base_url, self.cmb_modelo, self.edt_chave, self.spn_prioridade, self.chk_ativo, self.btn_testar_api):
                w.setEnabled(habilitado)
            if not habilitado:
                self.edt_nome.clear()
                self.edt_base_url.clear()
                self.cmb_modelo.setEditText("")
                self.edt_chave.clear()
                self.chk_ativo.setChecked(False)
                return

            item = self._provedores[idx]
            self.edt_nome.setText(str(item.get("nome") or ""))
            p_idx = self.cmb_provedor.findData(item.get("provedor", "gemini"))
            self.cmb_provedor.setCurrentIndex(p_idx if p_idx >= 0 else 0)
            preset = PROVEDORES_PRESET[str(self.cmb_provedor.currentData() or "gemini")]
            self.edt_base_url.setText(str(item.get("base_url") or ""))
            self.edt_base_url.setEnabled(preset["formato"] != "gemini")
            self.cmb_modelo.clear()
            self.cmb_modelo.addItems(list(preset["modelos"]))
            self.cmb_modelo.setEditText(str(item.get("modelo") or ""))
            if self.cmb_modelo.lineEdit() is not None:
                self.cmb_modelo.lineEdit().setCursorPosition(0)
            self.edt_chave.setText(str(item.get("api_key") or ""))
            self.spn_prioridade.setValue(max(1, min(99, int(item.get("prioridade", idx + 1)))))
            self.chk_ativo.setChecked(bool(item.get("ativo", True)))
        finally:
            self._carregando = False

    def _recarregar_lista_provedores(self, selecionar: int = -1) -> None:
        self.lista_provs.blockSignals(True)
        self.lista_provs.clear()
        for p in self._provedores:
            st = "ON" if p.get("ativo", True) else "OFF"
            self.lista_provs.addItem(QListWidgetItem(f"[{st}] {p.get('nome', '')} • {p.get('modelo') or 'sem modelo'}"))
        self.lista_provs.blockSignals(False)
        if 0 <= selecionar < len(self._provedores):
            self._idx_atual = selecionar
            self.lista_provs.setCurrentRow(selecionar)
            self._preencher_form(selecionar)
        else:
            self._idx_atual = -1
            self._preencher_form(-1)

    def _ao_selecionar_provedor(self, row: int) -> None:
        if row == self._idx_atual:
            return
        self._salvar_form_no_item()
        self._idx_atual = row
        self._preencher_form(row)

    def _ao_mudar_preset_provedor(self) -> None:
        if self._carregando:
            return
        prov_k = str(self.cmb_provedor.currentData() or "gemini")
        preset = PROVEDORES_PRESET[prov_k]
        self.edt_base_url.setEnabled(preset["formato"] != "gemini")
        self.edt_base_url.setText(str(preset["base_url"]))
        atual_m = self.cmb_modelo.currentText().strip()
        self.cmb_modelo.clear()
        self.cmb_modelo.addItems(list(preset["modelos"]))
        if preset["modelos"]:
            self.cmb_modelo.setEditText(preset["modelos"][0])
        else:
            self.cmb_modelo.setEditText(atual_m)

    def _adicionar_provedor(self) -> None:
        self._salvar_form_no_item()
        novo = normalizar_item_provedor(
            {"nome": f"Gemini {len(self._provedores) + 1}", "provedor": "gemini", "prioridade": len(self._provedores) + 1},
            idx=len(self._provedores) + 1,
        )
        self._provedores.append(novo)
        self._recarregar_lista_provedores(selecionar=len(self._provedores) - 1)
        self.edt_chave.setFocus()

    def _remover_provedor(self) -> None:
        if not (0 <= self._idx_atual < len(self._provedores)):
            return
        resp = QMessageBox.question(
            self,
            "Remover provedor",
            f"Remover '{self._provedores[self._idx_atual]['nome']}' da lista?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if resp != QMessageBox.StandardButton.Yes:
            return
        self._provedores.pop(self._idx_atual)
        novo_idx = min(self._idx_atual, len(self._provedores) - 1)
        self._recarregar_lista_provedores(selecionar=novo_idx)

    def _mover_provedor(self, delta: int) -> None:
        self._salvar_form_no_item()
        i = self._idx_atual
        j = i + delta
        if not (0 <= i < len(self._provedores) and 0 <= j < len(self._provedores)):
            return
        self._provedores[i], self._provedores[j] = self._provedores[j], self._provedores[i]
        for k, p in enumerate(self._provedores):
            p["prioridade"] = k + 1
        self._recarregar_lista_provedores(selecionar=j)

    def _carregar_aba_voz(self) -> None:
        v = self._cfg.get("voz") or {}
        self.chk_sapi5.setChecked(bool(v.get("usar_sapi5_fallback", True)))
        for persona, ws in (("stark", self._w_stark), ("sexta_feira", self._w_sexta)):
            perf = v.get(persona) or {}
            im = ws["modo"].findData(str(perf.get("modo") or "hibrido"))
            ws["modo"].setCurrentIndex(im if im >= 0 else 0)
            ip = ws["api_provedor"].findData(str(perf.get("api_provedor") or "auto"))
            ws["api_provedor"].setCurrentIndex(ip if ip >= 0 else 0)
            ws["modelo_gemini_tts"].setText(str(perf.get("modelo_gemini_tts") or "gemini-2.5-flash-preview-tts"))
            ws["voz_gemini"].setEditText(str(perf.get("voz_gemini") or ("Charon" if persona == "stark" else "Kore")))
            ws["modelo_openai_tts"].setText(str(perf.get("modelo_openai_tts") or "gpt-4o-mini-tts"))
            ws["voz_openai"].setEditText(str(perf.get("voz_openai") or ("onyx" if persona == "stark" else "nova")))
            ws["voz_neural"].setEditText(
                str(perf.get("voz_neural") or ("pt-BR-AntonioNeural" if persona == "stark" else "pt-BR-ThalitaMultilingualNeural"))
            )
            ws["rate_neural"].setText(str(perf.get("rate_neural") or "+0%"))
            ws["pitch_neural"].setText(str(perf.get("pitch_neural") or "+0Hz"))
            for _ck in ("voz_gemini", "voz_openai", "voz_neural"):
                _le = ws[_ck].lineEdit()
                if _le is not None:
                    _le.setCursorPosition(0)

    def _coletar_aba_voz(self) -> dict[str, Any]:
        out: dict[str, Any] = {"usar_sapi5_fallback": bool(self.chk_sapi5.isChecked())}
        for persona, ws in (("stark", self._w_stark), ("sexta_feira", self._w_sexta)):
            out[persona] = {
                "modo": str(ws["modo"].currentData() or "hibrido"),
                "api_provedor": str(ws["api_provedor"].currentData() or "auto"),
                "modelo_gemini_tts": ws["modelo_gemini_tts"].text().strip() or "gemini-2.5-flash-preview-tts",
                "voz_gemini": ws["voz_gemini"].currentText().strip() or ("Charon" if persona == "stark" else "Kore"),
                "modelo_openai_tts": ws["modelo_openai_tts"].text().strip() or "gpt-4o-mini-tts",
                "voz_openai": ws["voz_openai"].currentText().strip() or ("onyx" if persona == "stark" else "nova"),
                "voz_neural": ws["voz_neural"].currentText().strip(),
                "voz_neural_fallback": "pt-PT-DuarteNeural" if persona == "stark" else "pt-BR-FranciscaNeural",
                "rate_neural": ws["rate_neural"].text().strip() or "+0%",
                "pitch_neural": ws["pitch_neural"].text().strip() or "+0Hz",
                "volume_neural": "+0%",
            }
        return out

    def _salvar_tudo(self, silencioso: bool = False) -> None:
        self._salvar_form_no_item()
        self._cfg = {"provedores": self._provedores, "voz": self._coletar_aba_voz()}
        arq = salvar_config(self._cfg)
        self._cfg = carregar_config()
        self._provedores = list(self._cfg["provedores"])
        self._voz.recarregar_config()
        self._recarregar_lista_provedores(selecionar=min(self._idx_atual, len(self._provedores) - 1))
        self.atualizar_status()
        if not silencioso:
            self.lbl_status.setText(f"Salvo em {arq} • Memória/Ollama/Chat local: removidos.")
        if self._ao_salvar:
            try:
                self._ao_salvar()
            except Exception:
                pass

    def _testar_api_atual(self) -> None:
        self._salvar_form_no_item()
        if not (0 <= self._idx_atual < len(self._provedores)):
            return
        if self._worker_teste is not None and self._worker_teste.isRunning():
            return
        self.btn_testar_api.setEnabled(False)
        self.lbl_teste_api.setText("Testando...")
        self._worker_teste = _WorkerTesteAPI(self._provedores[self._idx_atual], self)
        self._worker_teste.finalizado.connect(self._ao_terminar_teste_api)
        self._worker_teste.start()

    def _ao_terminar_teste_api(self, ok: bool, msg: str) -> None:
        self.btn_testar_api.setEnabled(True)
        self.lbl_teste_api.setText(("✓ " if ok else "✕ ") + msg)

    def _testar_voz(self, persona: str) -> None:
        self._salvar_tudo(silencioso=True)
        frase = (
            "Sistemas Stark em modo API leve. Voz pronta para execução, senhor."
            if persona == "stark"
            else "Sexta-Feira online em modo API leve. Tudo pronto por aqui."
        )
        ok = self._voz.falar(frase, persona=persona)
        if not ok:
            self.lbl_status_voz.setText("Nenhum motor de voz disponível para testar.")
            return
        self.lbl_status_voz.setText(f"Sintetizando teste ({persona})...")
        self._poll_voz_restante = 80
        self._timer_voz.start(250)

    def _atualizar_feedback_voz(self) -> None:
        self._poll_voz_restante -= 1
        motor = self._voz.ultimo_motor
        erro = self._voz.ultimo_erro_tts
        if not self._voz.esta_falando() or self._poll_voz_restante <= 0:
            self._timer_voz.stop()
        txt = f"Motor usado: {motor}"
        if erro:
            txt += f"  |  Aviso: {erro}"
        self.lbl_status_voz.setText(txt)

    def atualizar_status(self) -> None:
        ativos = [p for p in self._provedores if p.get("ativo", True) and p.get("api_key") and p.get("modelo")]
        if ativos:
            p0 = ativos[0]
            self.lbl_status.setText(f"Ativo: {p0['nome']} ({p0['modelo']}) • {len(ativos)} chave(s) ativa(s) • {caminho_config_api()}")
        else:
            self.lbl_status.setText(f"Nenhuma chave API ativa ainda • Arquivo: {caminho_config_api()}")

    def definir_tema(self, persona: str) -> None:
        self._persona = normalizar_persona(persona)
        self._aplicar_tema_qss()

    def centralizar(self) -> None:
        screen = QApplication.primaryScreen()
        if not screen:
            return
        geo = screen.availableGeometry()
        self.move(geo.center().x() - self.width() // 2, geo.center().y() - self.height() // 2)

    def abrir(self) -> None:
        self._cfg = carregar_config()
        self._provedores = list(self._cfg.get("provedores") or [])
        self._recarregar_lista_provedores(selecionar=0 if self._provedores else -1)
        self._carregar_aba_voz()
        self.atualizar_status()
        self.show()
        self.raise_()
        self.activateWindow()

    def mostrar(self) -> None:
        self.abrir()

    def fechar(self) -> None:
        self.hide()

    def closeEvent(self, event: Any) -> None:  # noqa: N802
        self._timer_voz.stop()
        if self._voz_propria:
            self._voz.encerrar()
        super().closeEvent(event)


def main() -> int:
    app = QApplication(sys.argv)
    win = JanelaHologramaAPI()
    win.abrir()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
