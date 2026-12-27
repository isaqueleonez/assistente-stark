from __future__ import annotations

import logging
import math
import os
import re
import shutil
import subprocess
import threading
import unicodedata
import urllib.parse
import urllib.request
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

from PyQt6.QtCore import QObject, QRectF, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QAction, QColor, QFont, QPainter, QPainterPath, QPen
from PyQt6.QtWidgets import (
    QApplication,
    QCheckBox,
    QDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMenu,
    QMessageBox,
    QPushButton,
    QSystemTrayIcon,
    QVBoxLayout,
    QWidget,
)

from stark.holograma_api_ui import JanelaHologramaAPI
from stark.localizacao_holo import HologramaLocalizacao
from stark.tradutor_holo import HologramaTradutor
from stark.nucleo.apps import GerenciadorApps
from stark.nucleo.atualizador import (
    VERSAO_ATUAL,
    aplicar_staging_em_usuario,
    iniciar_monitor_atualizacao,
    obter_update_pendente,
)
from stark.nucleo.api_ia import ClienteIA, normalizar_persona
from stark.nucleo.hub_cliente import (
    ClienteHubStark,
    caminho_config_hub,
    carregar_config_hub,
    salvar_config_hub,
)
from stark.nucleo.localizacao import LocalizacaoStark, caminho_config_localizacao
from stark.nucleo.localizacao_precisa import detectar_melhor_localizacao
from stark.nucleo.mente import MenteStark
from stark.nucleo.pc_controle import ControlePC
from stark.nucleo.skills import GerenciadorSkills
from stark.nucleo.voz import VozStark
from stark.olho_de_deus_ui import JanelaOlhoDeDeus
from stark.ui_holografica import (
    TelaBloqueioStark,
    DialogConfirmarAdmin,
    PainelCentralHolografico,
    PainelRapidoHolo,
)

log = logging.getLogger("stark.integrador")


def _norm_label(texto: str) -> str:
    limpo = (texto or "").replace("&", "")
    limpo = unicodedata.normalize("NFKD", limpo).encode("ascii", "ignore").decode("ascii")
    return re.sub(r"\s+", " ", limpo.lower()).strip()


def _estilo_dialog_holo(tema: str) -> str:
    prim = "#00e5ff" if tema == "stark" else "#ffb347"
    bg = "#061422" if tema == "stark" else "#1a1107"
    card = "#0c2438" if tema == "stark" else "#2d1d0b"
    txt = "#eafbff" if tema == "stark" else "#fff6e6"
    return f"""
        QDialog {{ background:{bg}; color:{txt}; font-family:"Segoe UI"; }}
        QLabel {{ color:{txt}; }}
        QLineEdit {{ background:{card}; color:{txt}; border:1px solid {prim}; border-radius:7px; padding:5px; }}
        QCheckBox {{ color:{txt}; }}
        QPushButton {{ background:{card}; color:{txt}; border:1px solid {prim}; border-radius:7px; padding:6px 12px; font-weight:600; }}
        QPushButton:hover {{ background:{prim}; color:#041524; }}
    """


class IndicadorEstadoHolograma(QWidget):
    """Pílula holográfica animada abaixo do holograma (OUVINDO / PENSANDO / FALANDO)."""

    CORES = {
        "stark": ("#00e5ff", "#041624", "#e8fcff"),
        "sexta_feira": ("#ffb347", "#211304", "#fff5e2"),
    }
    ROTULOS = {"ouvindo": "OUVINDO", "pensando": "PENSANDO", "falando": "FALANDO"}

    def __init__(self, tema: str = "stark") -> None:
        super().__init__(None)
        self._tema = tema if tema in self.CORES else "stark"
        self._estado = "ocioso"
        self._fase = 0.0
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
            | Qt.WindowType.WindowTransparentForInput
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.resize(196, 40)

    def definir_tema(self, tema: str) -> None:
        if tema in self.CORES:
            self._tema = tema
            self.update()

    def definir_estado(self, estado: str) -> None:
        self._estado = estado if estado in self.ROTULOS else "ocioso"
        if self._estado == "ocioso":
            self.hide()
        else:
            self.show()
            self.raise_()
            self.update()

    def avancar_animacao(self, janela_holo: Any) -> None:
        if self._estado == "ocioso":
            if self.isVisible():
                self.hide()
            return
        self._fase += 0.28
        try:
            tela = QApplication.primaryScreen()
            ag = tela.availableGeometry() if tela is not None else None
            if janela_holo is not None and janela_holo.isVisible():
                geo = janela_holo.frameGeometry()
                x = geo.center().x() - self.width() // 2
                y = geo.bottom() - 4
            elif ag is not None:
                x = ag.center().x() - self.width() // 2
                y = ag.top() + 24
            else:
                x, y = 400, 40
            if ag is not None:
                x = max(ag.left() + 8, min(x, ag.right() - self.width() - 8))
                y = max(ag.top() + 8, min(y, ag.bottom() - self.height() - 8))
            self.move(x, y)
        except Exception:
            pass
        if not self.isVisible():
            self.show()
        self.raise_()
        self.update()

    def paintEvent(self, _event: Any) -> None:
        if self._estado not in self.ROTULOS:
            return
        prim_h, fundo_h, txt_h = self.CORES[self._tema]
        cor_p = QColor(prim_h)
        cor_f = QColor(fundo_h)
        cor_f.setAlpha(222)
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        path = QPainterPath()
        path.addRoundedRect(QRectF(4, 4, self.width() - 8, self.height() - 8), 15, 15)
        p.fillPath(path, cor_f)
        p.setPen(QPen(cor_p, 1.5))
        p.drawPath(path)

        bx, cy = 20.0, self.height() / 2.0
        p.setPen(Qt.PenStyle.NoPen)
        if self._estado == "falando":
            for i in range(6):
                amp = 4.0 + abs(math.sin(self._fase * 1.9 + i * 0.85)) * 10.0
                p.setBrush(cor_p)
                p.drawRoundedRect(QRectF(bx + i * 6.5, cy - amp, 3.8, amp * 2), 1.8, 1.8)
        elif self._estado == "ouvindo":
            for i in range(6):
                amp = 3.0 + abs(math.sin(self._fase * 0.9 + i * 0.55)) * 6.5
                p.setBrush(QColor(cor_p.red(), cor_p.green(), cor_p.blue(), 190))
                p.drawRoundedRect(QRectF(bx + i * 6.5, cy - amp, 3.8, amp * 2), 1.8, 1.8)
        else:
            for i in range(3):
                r = 3.2 + (math.sin(self._fase * 1.5 - i * 1.1) * 0.5 + 0.5) * 3.0
                p.setBrush(cor_p)
                p.drawEllipse(QRectF(bx + 6 + i * 12 - r, cy - r, r * 2, r * 2))

        pontos = "." * (int(self._fase * 0.6) % 4)
        p.setPen(QColor(txt_h))
        p.setFont(QFont("Segoe UI", 9, QFont.Weight.Bold))
        p.drawText(
            QRectF(66, 0, self.width() - 78, self.height()),
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            f"{self.ROTULOS[self._estado]}{pontos}",
        )


class DialogConfigHub(QDialog):
    def __init__(self, hub: ClienteHubStark, tema: str = "stark") -> None:
        super().__init__()
        self.hub = hub
        self.setWindowTitle("Stark — Hub Remoto (TX3 mini-A)")
        self.setWindowFlags(self.windowFlags() | Qt.WindowType.WindowStaysOnTopHint)
        self.resize(460, 270)
        self.setStyleSheet(_estilo_dialog_holo(tema))

        cfg = carregar_config_hub()
        lay = QVBoxLayout(self)
        self.lbl_status = QLabel(f"Status atual: {self.hub.status_atual()}")
        lay.addWidget(self.lbl_status)
        lbl_a = QLabel(f"Arquivo (fora do Git): {caminho_config_hub()}")
        lbl_a.setWordWrap(True)
        lay.addWidget(lbl_a)

        form = QFormLayout()
        self.chk_ativo = QCheckBox("Ativar polling com o stark-hub")
        self.chk_ativo.setChecked(bool(cfg.get("ativo", False)))
        self.edit_url = QLineEdit(str(cfg.get("url_base", "")))
        self.edit_url.setPlaceholderText("Ex.: http://100.x.y.z:8000")
        self.edit_token = QLineEdit(str(cfg.get("token", "")))
        self.edit_token.setEchoMode(QLineEdit.EchoMode.Password)
        self.edit_dev = QLineEdit(str(cfg.get("device_id", "pc-stark-win")))
        self.edit_fila = QLineEdit(str(cfg.get("rota_fila", "/api/v1/fila/pc")))
        self.edit_ack = QLineEdit(str(cfg.get("rota_ack", "/api/v1/comandos/{id}/ack")))
        form.addRow("", self.chk_ativo)
        form.addRow("URL base:", self.edit_url)
        form.addRow("Token:", self.edit_token)
        form.addRow("Device ID:", self.edit_dev)
        form.addRow("Rota fila:", self.edit_fila)
        form.addRow("Rota ack:", self.edit_ack)
        lay.addLayout(form)

        self.lbl_res = QLabel("")
        self.lbl_res.setWordWrap(True)
        lay.addWidget(self.lbl_res)

        btns = QHBoxLayout()
        bt = QPushButton("Testar")
        bt.clicked.connect(self._testar)
        bs = QPushButton("Salvar")
        bs.clicked.connect(self._salvar)
        bf = QPushButton("Fechar")
        bf.clicked.connect(self.close)
        btns.addWidget(bt)
        btns.addStretch(1)
        btns.addWidget(bs)
        btns.addWidget(bf)
        lay.addLayout(btns)

    def _ler(self) -> dict[str, Any]:
        c = carregar_config_hub()
        c.update(
            {
                "ativo": self.chk_ativo.isChecked(),
                "url_base": self.edit_url.text().strip().rstrip("/"),
                "token": self.edit_token.text().strip(),
                "device_id": self.edit_dev.text().strip() or "pc-stark-win",
                "rota_fila": self.edit_fila.text().strip() or "/api/v1/fila/pc",
                "rota_ack": self.edit_ack.text().strip() or "/api/v1/comandos/{id}/ack",
            }
        )
        return c

    def _testar(self) -> None:
        ok, msg = self.hub.testar_conexao(self._ler())
        self.lbl_res.setText(("OK: " if ok else "ERRO: ") + msg)

    def _salvar(self) -> None:
        salvar_config_hub(self._ler())
        self.hub.recarregar_config()
        self.lbl_status.setText(f"Status atual: {self.hub.status_atual()}")
        self.lbl_res.setText("Salvo e aplicado.")


class DialogLocalizacao(QDialog):
    sinal_det = pyqtSignal(bool, object, str)

    def __init__(
        self,
        localizacao: LocalizacaoStark,
        tema: str = "stark",
        ao_atualizar: Callable[[dict[str, Any]], None] | None = None,
        ao_mostrar_holo: Callable[[], None] | None = None,
    ) -> None:
        super().__init__()
        self.localizacao = localizacao
        self._ao_atualizar = ao_atualizar
        self._ao_mostrar_holo = ao_mostrar_holo
        self.setWindowTitle("Stark — Localização Atual")
        self.setWindowFlags(self.windowFlags() | Qt.WindowType.WindowStaysOnTopHint)
        self.resize(490, 360)
        self.setStyleSheet(_estilo_dialog_holo(tema))

        lay = QVBoxLayout(self)
        self.lbl_st = QLabel("")
        self.lbl_st.setWordWrap(True)
        lay.addWidget(self.lbl_st)
        lbl_a = QLabel(f"Arquivo: {caminho_config_localizacao()}")
        lbl_a.setWordWrap(True)
        lay.addWidget(lbl_a)

        form = QFormLayout()
        self.chk_ativo = QCheckBox("Incluir localização no contexto e Hub")
        self.chk_ip = QCheckBox("Usar IP como plano B (se Windows não der GPS)")
        self.edit_cidade = QLineEdit()
        self.edit_estado = QLineEdit()
        self.edit_pais = QLineEdit()
        self.edit_lat = QLineEdit()
        self.edit_lon = QLineEdit()
        self.edit_fuso = QLineEdit()
        form.addRow("", self.chk_ativo)
        form.addRow("", self.chk_ip)
        form.addRow("Cidade:", self.edit_cidade)
        form.addRow("Estado:", self.edit_estado)
        form.addRow("País:", self.edit_pais)
        form.addRow("Latitude:", self.edit_lat)
        form.addRow("Longitude:", self.edit_lon)
        form.addRow("Fuso:", self.edit_fuso)
        lay.addLayout(form)

        self.lbl_res = QLabel("")
        self.lbl_res.setWordWrap(True)
        lay.addWidget(self.lbl_res)

        btns = QHBoxLayout()
        self.btn_det = QPushButton("Detectar (GPS/IP)")
        self.btn_det.clicked.connect(self._detectar)
        btn_h = QPushButton("Ver Globo")
        btn_h.clicked.connect(lambda: self._ao_mostrar_holo and self._ao_mostrar_holo())
        btn_s = QPushButton("Salvar manual")
        btn_s.clicked.connect(self._salvar)
        btn_f = QPushButton("Fechar")
        btn_f.clicked.connect(self.close)
        btns.addWidget(self.btn_det)
        btns.addWidget(btn_h)
        btns.addStretch(1)
        btns.addWidget(btn_s)
        btns.addWidget(btn_f)
        lay.addLayout(btns)

        self.sinal_det.connect(self._ao_det)
        self.recarregar_campos()

    def recarregar_campos(self) -> None:
        d = self.localizacao.obter()
        self.chk_ativo.setChecked(bool(d.get("ativo", True)))
        self.chk_ip.setChecked(bool(d.get("permitir_ip_fallback", True)))
        self.edit_cidade.setText(str(d.get("cidade") or ""))
        self.edit_estado.setText(str(d.get("estado") or ""))
        self.edit_pais.setText(str(d.get("pais") or "Brasil"))
        self.edit_lat.setText("" if d.get("latitude") is None else str(d.get("latitude")))
        self.edit_lon.setText("" if d.get("longitude") is None else str(d.get("longitude")))
        self.edit_fuso.setText(str(d.get("fuso") or ""))
        self.lbl_st.setText(
            f"Atual: {self.localizacao.resumo_curto()} | Fonte: {d.get('fonte', 'nao_definida')}"
        )

    def _detectar(self) -> None:
        self.btn_det.setEnabled(False)
        self.lbl_res.setText("Consultando serviço nativo do Windows (sem app Mapas)...")
        ip_ok = self.chk_ip.isChecked()

        def _t() -> None:
            ok, dados, msg = detectar_melhor_localizacao(permitir_ip=ip_ok)
            self.sinal_det.emit(ok, dados, msg)

        threading.Thread(target=_t, daemon=True, name="StarkLocDlg").start()

    def _ao_det(self, ok: bool, dados: Any, msg: str) -> None:
        self.btn_det.setEnabled(True)
        if ok and isinstance(dados, dict):
            atual = self.localizacao.obter()
            if str(atual.get("fonte") or "") == "manual" and str(dados.get("fonte") or "") == "ip_aproximada":
                self.lbl_res.setText("Windows não forneceu GPS; mantendo sua cidade manual (o IP cai na capital vizinha).")
                return
            salvo = self.localizacao.definir_manual(
                cidade=str(dados.get("cidade") or ""),
                estado=str(dados.get("estado") or ""),
                pais=str(dados.get("pais") or "Brasil"),
                latitude=dados.get("latitude"),
                longitude=dados.get("longitude"),
                fuso=str(dados.get("fuso") or ""),
                fonte=str(dados.get("fonte") or "windows_gps_wifi"),
                ativo=self.chk_ativo.isChecked(),
                permitir_ip_fallback=self.chk_ip.isChecked(),
            )
            self.recarregar_campos()
            if self._ao_atualizar:
                self._ao_atualizar(salvo)
        self.lbl_res.setText(msg)

    def _salvar(self) -> None:
        try:
            salvo = self.localizacao.definir_manual(
                cidade=self.edit_cidade.text(),
                estado=self.edit_estado.text(),
                pais=self.edit_pais.text(),
                latitude=self.edit_lat.text(),
                longitude=self.edit_lon.text(),
                fuso=self.edit_fuso.text(),
                fonte="manual",
                ativo=self.chk_ativo.isChecked(),
                permitir_ip_fallback=self.chk_ip.isChecked(),
            )
            self.recarregar_campos()
            self.lbl_res.setText("Localização manual salva.")
            if self._ao_atualizar:
                self._ao_atualizar(salvo)
        except ValueError as exc:
            self.lbl_res.setText(f"Erro: {exc}")


class IntegradorStark(QObject):
    sinal_api = pyqtSignal(str)
    sinal_update = pyqtSignal(dict, str)
    sinal_acao_ui = pyqtSignal(str, object)
    sinal_status_hub = pyqtSignal(str)
    sinal_localizacao = pyqtSignal(dict)
    sinal_painel = pyqtSignal(str, str)
    sinal_estado_auto = pyqtSignal(str)

    def __init__(self, app: QApplication, janela: Any, raiz: Path) -> None:
        super().__init__(app)
        self.app = app
        self.janela = janela
        self.raiz = raiz
        self._tema = "stark"
        self._sincronizando_tema = False

        self.ia = ClienteIA()
        self.localizacao = LocalizacaoStark()
        self.apps = GerenciadorApps()
        self.pc = ControlePC()
        self.skills = GerenciadorSkills(localizacao=self.localizacao, apps=self.apps, pc=self.pc)
        self.mente = MenteStark(
            cliente_ia=self.ia,
            localizacao=self.localizacao,
            gerenciador_apps=self.apps,
            gerenciador_skills=self.skills,
        )
        self.voz = VozStark()
        self.hub = ClienteHubStark(
            ao_comando=self._processar_comando_hub,
            provedor_estado=self._estado_para_hub,
            ao_status=lambda s: self.sinal_status_hub.emit(s),
        )

        self._holo_api: JanelaHologramaAPI | None = None
        self._olho: JanelaOlhoDeDeus | None = None
        self._holo_loc: HologramaLocalizacao | None = None
        self._tradutor: HologramaTradutor | None = None
        self._menu_holo: PainelCentralHolografico | None = None
        self._trava: TelaBloqueioStark | None = None
        self._dlg_hub: DialogConfigHub | None = None
        self._dlg_loc: DialogLocalizacao | None = None
        self._paineis_ativos: list[Any] = []
        self._indicador = IndicadorEstadoHolograma(tema=self._tema)

        self._tray: QSystemTrayIcon | None = None
        self._tentativas_tray = 0
        self._refs_orig: list[Any] = []
        self._acoes_estado_holo: dict[str, QAction] = {}
        self._acoes_tema_holo: dict[str, QAction] = {}
        self._act_centralizar_holo: QAction | None = None
        self._estado_base = "ocioso"
        self._estado_exibido = "ocioso"

        self._status_api = "Inicializando modo API leve..."
        self._info_update: dict[str, Any] | None = obter_update_pendente()

        self.sinal_api.connect(self._ao_status_api)
        self.sinal_update.connect(self._ao_update_encontrado)
        self.sinal_acao_ui.connect(self._executar_acao_ui)
        self.sinal_status_hub.connect(lambda m: log.info("Hub: %s", m))
        self.sinal_localizacao.connect(self._ao_localizacao_atualizada)
        self.sinal_painel.connect(self._mostrar_painel_rapido)
        self.sinal_estado_auto.connect(self.definir_estado_base)
        self._instalar_hooks_estado()
        self.app.aboutToQuit.connect(self._encerrar)

        self._garantir_topo_janela()
        QTimer.singleShot(350, self._injetar_menu_bandeja)

        self._timer_estado_holo = QTimer(self)
        self._timer_estado_holo.setInterval(110)
        self._timer_estado_holo.timeout.connect(self._sincronizar_estado_holograma)
        self._timer_estado_holo.start()

        self._iniciar_api_bg()
        self._atualizar_localizacao_bg()
        self.hub.iniciar()
        iniciar_monitor_atualizacao(
            ao_encontrar=lambda info, arq: self.sinal_update.emit(info, str(arq) if arq else "")
        )

    def _garantir_topo_janela(self) -> None:
        try:
            flags = self.janela.windowFlags()
            if not (flags & Qt.WindowType.WindowStaysOnTopHint):
                self.janela.setWindowFlags(flags | Qt.WindowType.WindowStaysOnTopHint)
                self.janela.show()
        except Exception:
            pass

    def _localizar_tray(self) -> QSystemTrayIcon | None:
        if isinstance(self._tray, QSystemTrayIcon):
            return self._tray
        candidatos: list[QSystemTrayIcon] = []
        for fn in (lambda: self.janela.findChildren(QSystemTrayIcon), lambda: self.app.findChildren(QSystemTrayIcon)):
            try:
                candidatos.extend(fn())
            except Exception:
                pass
        if candidatos:
            self._tray = candidatos[0]
        return self._tray

    def _mapear_sub_estados(self, sub: QMenu) -> None:
        chaves = {
            "ouvindo": ("ouvindo", "escuta", "escutando", "ouvir", "listen"),
            "pensando": ("pensando", "processando", "pensar", "think", "analis"),
            "falando": ("falando", "fala", "respond", "speak"),
            "ocioso": ("ocioso", "repouso", "idle", "normal", "aguard", "pronto", "parado", "standby"),
        }
        for act in sub.actions():
            if act.isSeparator():
                continue
            tn = _norm_label(act.text())
            for estado, termos in chaves.items():
                if estado not in self._acoes_estado_holo and any(t in tn for t in termos):
                    self._acoes_estado_holo[estado] = act
                    break

    def _mapear_sub_tema(self, sub: QMenu) -> None:
        for act in sub.actions():
            if act.isSeparator():
                continue
            tn = _norm_label(act.text())
            if "sexta" in tn or "friday" in tn:
                self._acoes_tema_holo["sexta_feira"] = act
                act.triggered.connect(lambda _c=False: (not self._sincronizando_tema) and self.definir_tema("sexta_feira", False))
            elif "stark" in tn or "jarvis" in tn:
                self._acoes_tema_holo["stark"] = act
                act.triggered.connect(lambda _c=False: (not self._sincronizando_tema) and self.definir_tema("stark", False))

    def _injetar_menu_bandeja(self) -> None:
        tray = self._localizar_tray()
        menu: QMenu | None = tray.contextMenu() if tray else None
        if not tray or not isinstance(menu, QMenu):
            self._tentativas_tray += 1
            if self._tentativas_tray < 6:
                QTimer.singleShot(500, self._injetar_menu_bandeja)
            return
        if getattr(menu, "_stark_v3_unificado", False):
            return

        # 2 cliques no ícone da bandeja abrem o Menu Holográfico
        try:
            tray.activated.connect(self._ao_clicar_tray)
        except Exception:
            pass

        acoes_orig = list(menu.actions())
        for a in acoes_orig:
            self._refs_orig.append(a)
            if a.menu() is not None:
                self._refs_orig.append(a.menu())
            menu.removeAction(a)

        act_centralizar = act_mostrar = act_sair = None
        act_sub_tema = act_sub_estados = act_sub_paineis = act_sub_indicadores = None
        extras_acoes: list[QAction] = []
        extras_menus: list[QAction] = []

        for a in acoes_orig:
            if a.isSeparator():
                continue
            sub = a.menu()
            tn = _norm_label(a.text())
            if sub is not None:
                if "estado" in tn:
                    act_sub_estados = a
                    self._mapear_sub_estados(sub)
                elif "tema" in tn or "identidade" in tn:
                    act_sub_tema = a
                    self._mapear_sub_tema(sub)
                elif "pain" in tn or "rapido" in tn or "widget" in tn or "card" in tn:
                    act_sub_paineis = a
                elif "indicador" in tn:
                    act_sub_indicadores = a
                else:
                    itens_sub = [_norm_label(x.text()) for x in sub.actions() if not x.isSeparator()]
                    chaves_painel = ("clima", "horario", "hora", "calend", "otimiz", "driver")
                    if act_sub_paineis is None and sum(1 for x in itens_sub if any(c in x for c in chaves_painel)) >= 2:
                        act_sub_paineis = a
                    else:
                        extras_menus.append(a)
            else:
                if "centraliz" in tn:
                    act_centralizar = a
                    self._act_centralizar_holo = a
                elif "mostrar" in tn or "ocultar" in tn:
                    act_mostrar = a
                elif tn == "sair":
                    act_sair = a
                else:
                    extras_acoes.append(a)

        for rotulo, fn in (
            ("Menu Holográfico (8 Abas)", lambda: self.abrir_menu_holografico("geral")),
            ("Olho de Deus (Mundo ao Vivo)", self.abrir_olho_de_deus),
            ("Holograma da Localização (Zoom + Seta)", lambda: self.mostrar_holograma_localizacao()),
            ("Tradutor Rápido (Auto Google)", lambda: self.abrir_tradutor()),
            ("Trava de Bloqueio Stark", self.abrir_trava_bloqueio),
            ("Holograma API && Voz", self.abrir_holograma_api),
        ):
            act = QAction(rotulo, menu)
            act.triggered.connect(fn)
            menu.addAction(act)

        menu.addSeparator()

        sub_p_orig = act_sub_paineis.menu() if act_sub_paineis is not None else None
        if act_sub_paineis is not None and sub_p_orig is not None:
            nomes_orig = [_norm_label(x.text()) for x in sub_p_orig.actions() if not x.isSeparator()]
            act_sub_paineis.setText("Painéis Rápidos (10s)")
            sub_p_orig.setTitle("Painéis Rápidos (10s)")
            if not any("driver" in n for n in nomes_orig):
                sub_p_orig.addSeparator()
                act_drv = QAction("Aviso de Drivers", sub_p_orig)
                act_drv.triggered.connect(self._painel_drivers)
                sub_p_orig.addAction(act_drv)
            menu.addAction(act_sub_paineis)
            log.info("Paineis originais promovidos: %s", ", ".join(nomes_orig))
        else:
            sub_p = QMenu("Painéis Rápidos (10s)", menu)
            for rotulo, fn in (
                ("Horário && Calendário", self._painel_hora_calendario),
                ("Clima Local", self._painel_clima),
                ("Otimização do PC (CPU / RAM / Disco)", self._painel_otimizacao),
                ("Aviso de Drivers", self._painel_drivers),
            ):
                act = QAction(rotulo, sub_p)
                act.triggered.connect(fn)
                sub_p.addAction(act)
            menu.addMenu(sub_p)

        sub_voz = QMenu("Voz (API + fallback)", menu)
        for rotulo, fn in (
            ("Testar voz Stark", lambda: self.voz.falar("Sistemas locais online, senhor.", "stark")),
            ("Testar voz Sexta-Feira", lambda: self.voz.falar("Sexta-Feira conectada.", "sexta_feira")),
            ("Calar voz agora", self.voz.parar_fala),
            ("Preset: Antonio + Thalita (BR)", lambda: self._trocar_preset_voz("br_filme")),
            ("Preset: Duarte + Francisca", lambda: self._trocar_preset_voz("jarvis_mordomo")),
            ("Diagnóstico de vozes / microfone", self.mostrar_diagnostico_voz),
        ):
            act = QAction(rotulo, sub_voz)
            act.triggered.connect(fn)
            sub_voz.addAction(act)
        menu.addMenu(sub_voz)

        sub_holo = QMenu("Holograma && Testes", menu)
        for a in (act_sub_tema, act_sub_estados, act_sub_indicadores, *extras_menus):
            if a is not None:
                sub_holo.addAction(a)
        sub_holo.addSeparator()
        act_uac = QAction("Testar Confirmação Admin (UAC)", sub_holo)
        act_uac.triggered.connect(lambda: self.abrir_confirmar_admin("winget upgrade"))
        sub_holo.addAction(act_uac)
        menu.addMenu(sub_holo)

        sub_cfg = QMenu("Configurações", menu)
        for rotulo, fn in (
            ("Apps && Skills de Agentes", self.abrir_apps_skills),
            ("Localização Atual (GPS / IP / Manual)", self.abrir_config_localizacao),
            ("Hub Remoto (TX3 mini-A / Mobile)", self.abrir_config_hub),
            ("Capturar Print da Tela", self._capturar_print_qt),
            (f"Atualizações (v{VERSAO_ATUAL})", self.mostrar_status_update),
        ):
            act = QAction(rotulo, sub_cfg)
            act.triggered.connect(fn)
            sub_cfg.addAction(act)
        menu.addMenu(sub_cfg)

        for a in extras_acoes:
            menu.addAction(a)

        menu.addSeparator()
        if act_centralizar:
            menu.addAction(act_centralizar)
        if act_mostrar:
            menu.addAction(act_mostrar)
        if act_sair:
            menu.addAction(act_sair)
        else:
            aq = QAction("Sair", menu)
            aq.triggered.connect(self.app.quit)
            menu.addAction(aq)

        setattr(menu, "_stark_v3_unificado", True)

    def _ao_clicar_tray(self, reason: Any) -> None:
        if reason == QSystemTrayIcon.ActivationReason.DoubleClick:
            self.abrir_menu_holografico("geral")

    # ---- Painéis rápidos (10s) ----
    def _mostrar_painel_rapido(self, titulo: str, corpo: str) -> None:
        painel = PainelRapidoHolo(titulo, corpo, tema=self._tema, duracao_s=10)
        painel.show()
        self._paineis_ativos.append(painel)
        self._paineis_ativos = [p for p in self._paineis_ativos if p.isVisible()]

    def _painel_hora_calendario(self) -> None:
        dias = ["Segunda", "Terça", "Quarta", "Quinta", "Sexta", "Sábado", "Domingo"]
        agora = datetime.now().astimezone()
        self._mostrar_painel_rapido(
            "HORÁRIO & CALENDÁRIO",
            f"{agora.strftime('%H:%M:%S')}\n{dias[agora.weekday()]}, {agora.strftime('%d/%m/%Y')}\nFuso: {agora.tzname()}",
        )

    def _painel_otimizacao(self) -> None:
        partes: list[str] = []
        try:
            import psutil

            mem = psutil.virtual_memory()
            partes.append(f"CPU: {psutil.cpu_percent(interval=0.1):.0f}%")
            partes.append(f"RAM: {mem.percent:.0f}% ({mem.used/(1024**3):.1f}/{mem.total/(1024**3):.1f} GB)")
        except Exception:
            partes.append(f"Núcleos CPU: {os.cpu_count()}")
        uso = shutil.disk_usage("C:\\" if os.name == "nt" else "/")
        partes.append(f"Disco C: {uso.free/(1024**3):.1f} GB livres")
        self._mostrar_painel_rapido("OTIMIZAÇÃO DO PC", "\n".join(partes))

    def _painel_clima(self) -> None:
        loc = self.localizacao.obter()
        cidade = str(loc.get("cidade") or "Sao Goncalo do Amarante").strip()
        lat = loc.get("latitude")
        lon = loc.get("longitude")

        def _t() -> None:
            try:
                alvo = ""
                if lat is not None and lon is not None:
                    try:
                        alvo = f"{float(lat):.4f},{float(lon):.4f}"
                    except (TypeError, ValueError):
                        alvo = ""
                if not alvo:
                    alvo = urllib.parse.quote(cidade, safe="")
                url = f"https://wttr.in/{alvo}?format=%l:+%C+%t+(umidade+%h)&lang=pt"
                req = urllib.request.Request(url, headers={"User-Agent": "Stark/3.0"})
                with urllib.request.urlopen(req, timeout=6.0) as resp:
                    txt_clima = resp.read().decode("utf-8", errors="replace").strip()
                self.sinal_painel.emit("CLIMA LOCAL", txt_clima or "Sem dados de clima retornados.")
            except Exception as exc:
                self.sinal_painel.emit("CLIMA LOCAL", f"Sem conexão de clima agora: {exc}")

        threading.Thread(target=_t, daemon=True, name="StarkClima").start()

    def _painel_drivers(self) -> None:
        def _t() -> None:
            msg = "Nenhum dispositivo com erro reportado."
            if os.name == "nt":
                ps = "Get-PnpDevice | Where-Object { $_.Status -eq 'Error' } | Select-Object -ExpandProperty FriendlyName"
                try:
                    res = subprocess.run(
                        ["powershell", "-NoProfile", "-Command", ps],
                        capture_output=True,
                        text=True,
                        timeout=7.0,
                        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                    )
                    erros = [ln.strip() for ln in res.stdout.splitlines() if ln.strip()]
                    if erros:
                        msg = "Drivers/dispositivos com alerta:\n• " + "\n• ".join(erros[:5])
                except Exception as exc:
                    msg = f"Falha ao checar drivers: {exc}"
            self.sinal_painel.emit("AVISO DE DRIVERS", msg)

        threading.Thread(target=_t, daemon=True, name="StarkDrivers").start()

    # ---- Estados animados ----

    def _instalar_hooks_estado(self) -> None:
        if not getattr(self.mente, "_stark_hook_estado", False):
            orig_conv = self.mente.conversar

            def _conv_wrap(*args: Any, **kwargs: Any) -> Any:
                self.sinal_estado_auto.emit("pensando")
                try:
                    return orig_conv(*args, **kwargs)
                finally:
                    self.sinal_estado_auto.emit("ocioso")

            self.mente.conversar = _conv_wrap  # type: ignore[method-assign]
            setattr(self.mente, "_stark_hook_estado", True)

        if hasattr(self.voz, "ouvir_uma_vez") and not getattr(self.voz, "_stark_hook_ouvir", False):
            orig_ouvir = self.voz.ouvir_uma_vez

            def _ouvir_wrap(*args: Any, **kwargs: Any) -> Any:
                self.sinal_estado_auto.emit("ouvindo")
                try:
                    return orig_ouvir(*args, **kwargs)
                finally:
                    self.sinal_estado_auto.emit("ocioso")

            self.voz.ouvir_uma_vez = _ouvir_wrap  # type: ignore[method-assign]
            setattr(self.voz, "_stark_hook_ouvir", True)

    def definir_estado_base(self, estado: str) -> None:
        self._estado_base = estado if estado in ("ouvindo", "pensando", "falando", "ocioso") else "ocioso"
        self._sincronizar_estado_holograma()

    def _aplicar_estado_holograma(self, estado: str) -> None:
        if estado == self._estado_exibido:
            return
        self._estado_exibido = estado
        self._indicador.definir_estado(estado)
        act = self._acoes_estado_holo.get(estado)
        if act is not None:
            try:
                act.trigger()
                return
            except Exception:
                pass

    def _sincronizar_estado_holograma(self) -> None:
        alvo = "falando" if self.voz.esta_falando() else self._estado_base
        self._aplicar_estado_holograma(alvo)
        self._indicador.avancar_animacao(self.janela)

    def _capturar_print_qt(self) -> tuple[bool, str]:
        tela = QApplication.primaryScreen()
        if tela is not None:
            try:
                pasta = Path.home() / "Pictures" / "Stark_Prints"
                pasta.mkdir(parents=True, exist_ok=True)
                arq = pasta / f"stark_print_{datetime.now().strftime('%Y%m%d_%H%M%S')}.png"
                pix = tela.grabWindow(0)
                if not pix.isNull() and pix.save(str(arq), "PNG"):
                    return True, f"Print salvo em {arq}"
            except Exception:
                pass
        return self.pc.tirar_print_fallback()

    def _centralizar_holograma(self) -> None:
        if self._act_centralizar_holo is not None:
            self._act_centralizar_holo.trigger()
            return
        tela = QApplication.primaryScreen()
        if tela is not None:
            ag = tela.availableGeometry()
            self.janela.move(ag.center().x() - self.janela.width() // 2, ag.top() + 24)
            self.janela.show()

    def _trocar_preset_voz(self, preset: str) -> None:
        if hasattr(self.voz, "aplicar_preset") and self.voz.aplicar_preset(preset):
            self.voz.falar("Perfil de voz atualizado.", self._tema)

    def _iniciar_api_bg(self) -> None:
        def _t() -> None:
            try:
                st = self.ia.status_provedor()
                self.sinal_api.emit(f"API pronta: {st}")
            except Exception as exc:
                self.sinal_api.emit(f"Aviso API: {exc}")

        threading.Thread(target=_t, daemon=True, name="StarkAPIBoot").start()

    def _ao_status_api(self, msg: str) -> None:
        self._status_api = msg
        log.info(msg)

    def _atualizar_localizacao_bg(self) -> None:
        def _t() -> None:
            cur = self.localizacao.obter()
            if str(cur.get("fonte") or "") == "manual":
                self.sinal_localizacao.emit(cur)
                return
            ok, dados, _msg = detectar_melhor_localizacao(permitir_ip=bool(cur.get("permitir_ip_fallback", True)))
            if ok and isinstance(dados, dict):
                salvo = self.localizacao.definir_manual(
                    cidade=str(dados.get("cidade") or ""),
                    estado=str(dados.get("estado") or ""),
                    pais=str(dados.get("pais") or "Brasil"),
                    latitude=dados.get("latitude"),
                    longitude=dados.get("longitude"),
                    fuso=str(dados.get("fuso") or ""),
                    fonte=str(dados.get("fonte") or "windows_gps_wifi"),
                    ativo=bool(cur.get("ativo", True)),
                    permitir_ip_fallback=bool(cur.get("permitir_ip_fallback", True)),
                )
                self.sinal_localizacao.emit(salvo)

        threading.Thread(target=_t, daemon=True, name="StarkLocBoot").start()

    def _ao_localizacao_atualizada(self, dados: dict[str, Any]) -> None:
        if self._holo_loc is not None and self._holo_loc.isVisible():
            self._holo_loc.atualizar_dados(dados)
        if self._dlg_loc is not None and self._dlg_loc.isVisible():
            self._dlg_loc.recarregar_campos()
        if self._olho is not None and hasattr(self._olho, "definir_localizacao"):
            try:
                self._olho.definir_localizacao(dados)
            except Exception:
                pass

    def _estado_para_hub(self) -> dict[str, Any]:
        api_on = self.ia.servidor_online()
        estado: dict[str, Any] = {
            "persona": self._tema,
            "api_online": api_on,
            "ollama_online": api_on,
            "provedor_api": self.ia.status_provedor(),
            "update_pendente": bool(obter_update_pendente()),
            "skills_ativas": sum(1 for s in self.skills.listar() if s.get("ativo")),
            "estado_holograma": self._estado_exibido,
        }
        loc = self.localizacao.resumo_para_hub()
        if loc is not None:
            estado["localizacao"] = loc
        return estado

    def _processar_comando_hub(self, cmd: dict[str, Any]) -> tuple[bool, str]:
        acao = str(cmd.get("tipo") or cmd.get("acao") or cmd.get("cmd") or "").strip().lower()
        persona = normalizar_persona(str(cmd.get("persona") or self._tema))
        texto = str(cmd.get("texto") or cmd.get("mensagem") or "").strip()

        if acao in ("ping", "status"):
            return True, f"Stark v{VERSAO_ATUAL} | {self._tema} | estado={self._estado_exibido} | loc={self.localizacao.resumo_curto()}"
        if acao == "bloquear_trava":
            self.sinal_acao_ui.emit("bloquear_trava", None)
            return True, "Trava de bloqueio Stark ativada."
        if acao == "desbloquear_trava":
            self.sinal_acao_ui.emit("desbloquear_trava", None)
            return True, "Trava de bloqueio Stark liberada remotamente."
        if acao == "bloquear_pc":
            self.sinal_acao_ui.emit("bloquear_trava", None)
            return True, "Trava de bloqueio Stark ativada."
        if acao in ("localizacao", "mostrar_localizacao"):
            self.sinal_acao_ui.emit("mostrar_localizacao", self.localizacao.obter())
            return True, f"Localização: {self.localizacao.resumo_curto()}"
        if acao in ("atualizar_localizacao", "set_localizacao"):
            dados = self.localizacao.definir_manual(
                cidade=str(cmd.get("cidade") or ""),
                estado=str(cmd.get("estado") or ""),
                pais=str(cmd.get("pais") or "Brasil"),
                latitude=cmd.get("latitude"),
                longitude=cmd.get("longitude"),
                fonte="stark_mobile",
                ativo=True,
            )
            self.sinal_localizacao.emit(dados)
            self.sinal_acao_ui.emit("mostrar_localizacao", dados)
            return True, f"Localização recebida do mobile: {self.localizacao.resumo_curto()}"
        res_est = self.skills.executar_acao_estruturada({"tipo": acao, "alvo": texto or str(cmd.get("app") or "")})
        if res_est is not None:
            if res_est.get("acao_ui"):
                self.sinal_acao_ui.emit(str(res_est["acao_ui"]), res_est.get("dados_ui"))
            return True, str(res_est.get("resposta", ""))
        if texto:
            res = self.mente.conversar(texto, persona=persona)
            if res.get("acao_ui"):
                self.sinal_acao_ui.emit(str(res["acao_ui"]), res.get("dados_ui"))
            return True, str(res.get("resposta", ""))
        return False, f"Comando não reconhecido: {acao}"

    def _executar_acao_ui(self, acao: str, arg: Any) -> None:
        if acao == "tema" and isinstance(arg, str):
            self.definir_tema(arg, True)
        elif acao == "abrir_olho":
            self.abrir_olho_de_deus()
        elif acao == "fechar_olho" and self._olho:
            self._olho.hide()
        elif acao == "abrir_central":
            self.abrir_menu_holografico("geral")
        elif acao == "fechar_central" and self._menu_holo:
            self._menu_holo.hide()
        elif acao == "abrir_holograma_api":
            self.abrir_holograma_api()
        elif acao == "fechar_holograma_api" and self._holo_api:
            self._holo_api.fechar()
        elif acao == "abrir_localizacao":
            self.abrir_config_localizacao()
        elif acao == "mostrar_localizacao":
            self.mostrar_holograma_localizacao(arg if isinstance(arg, dict) else None)
        elif acao == "fechar_localizacao" and self._holo_loc:
            self._holo_loc.hide()
        elif acao == "abrir_tradutor":
            if isinstance(arg, dict):
                self.abrir_tradutor(str(arg.get("texto") or ""), str(arg.get("destino") or "en"), bool(arg.get("auto", True)))
            else:
                self.abrir_tradutor(str(arg or ""), "en", bool(arg))
        elif acao == "fechar_tradutor" and self._tradutor:
            self._tradutor.hide()
        elif acao == "abrir_apps_skills":
            self.abrir_menu_holografico("skills")
        elif acao == "fechar_apps_skills" and self._menu_holo:
            self._menu_holo.hide()
        elif acao == "abrir_hub":
            self.abrir_config_hub()
        elif acao == "abrir_atualizacoes":
            self.mostrar_status_update()
        elif acao == "bloquear_trava":
            self.abrir_trava_bloqueio()
        elif acao == "desbloquear_trava" and self._trava:
            self._trava.desbloquear_remoto()
        elif acao == "bloquear_pc":
            self.abrir_trava_bloqueio()
        elif acao == "mostrar_holograma":
            self.janela.show()
            self.janela.raise_()
        elif acao == "ocultar_holograma":
            self.janela.hide()
        elif acao == "centralizar_holograma":
            self._centralizar_holograma()
        elif acao == "estado_holograma" and isinstance(arg, str):
            self.definir_estado_base(arg)
        elif acao == "calar_voz":
            self.voz.parar_fala()
        elif acao == "preset_voz" and isinstance(arg, str):
            self._trocar_preset_voz(arg)
        elif acao == "tirar_print":
            _ok, msg = self._capturar_print_qt()
            self._mostrar_painel_rapido("PRINT DA TELA", msg)

    def _ao_update_encontrado(self, info: dict[str, Any], caminho: str) -> None:
        self._info_update = obter_update_pendente() or {**info, "caminho_pacote": caminho}
        tray = self._localizar_tray()
        if tray and tray.isVisible():
            tray.showMessage("Stark — Atualização pronta", f"Versão {info.get('versao')} baixada.", QSystemTrayIcon.MessageIcon.Information, 5000)

    def definir_tema(self, tema: str, sincronizar_holograma: bool = True) -> None:
        if tema not in ("stark", "sexta_feira"):
            return
        self._tema = tema
        self._indicador.definir_tema(tema)
        for obj, fn in (
            (self._holo_api, lambda o: o.definir_tema(tema)),
            (self._olho, lambda o: o.definir_tema(tema)),
            (self._holo_loc, lambda o: o.definir_tema(tema)),
            (self._tradutor, lambda o: o.definir_tema(tema)),
            (self._menu_holo, lambda o: o.aplicar_tema(tema, notificar=False)),
            (self._trava, lambda o: o.definir_tema(tema)),
        ):
            if obj is not None:
                fn(obj)
        if sincronizar_holograma:
            act_t = self._acoes_tema_holo.get(tema)
            if act_t is not None:
                self._sincronizando_tema = True
                try:
                    act_t.trigger()
                finally:
                    self._sincronizando_tema = False

    # ---- Abertura das janelas ----
    def abrir_menu_holografico(self, aba: str = "geral") -> None:
        if self._menu_holo is None:
            self._menu_holo = PainelCentralHolografico(
                raiz_projeto=self.raiz,
                apps=self.apps,
                skills=self.skills,
                localizacao=self.localizacao,
                hub=self.hub,
                voz=self.voz,
                tema=self._tema,
                ao_mudar_tema=lambda t: self.definir_tema(t, True),
                ao_abrir_trava=self.abrir_trava_bloqueio,
                ao_abrir_mentores=self.abrir_holograma_api,
                ao_abrir_config_hub=self.abrir_config_hub,
                ao_abrir_config_loc=self.abrir_config_localizacao,
                ao_mostrar_holo_loc=lambda: self.mostrar_holograma_localizacao(),
                ao_confirmar_admin=self.abrir_confirmar_admin,
                ao_preset_voz=self._trocar_preset_voz,
            )
        self._menu_holo.aplicar_tema(self._tema, False)
        self._menu_holo.abrir_aba(aba)

    def abrir_apps_skills(self) -> None:
        self.abrir_menu_holografico("skills")

    def abrir_trava_bloqueio(self) -> None:
        if self._trava is None:
            self._trava = TelaBloqueioStark(voz=self.voz, tema=self._tema)
        self._trava.definir_tema(self._tema)
        self._trava.ativar()

    def abrir_tradutor(self, texto: str = "", destino: str = "en", auto: bool = False) -> None:
        if self._tradutor is None:
            self._tradutor = HologramaTradutor(tema=self._tema, cerebro=self.ia)
        self._tradutor.definir_tema(self._tema)
        self._tradutor.mostrar_traducao(texto=texto, destino=destino, auto_traduzir=auto)

    def abrir_confirmar_admin(self, comando: str) -> None:
        dlg = DialogConfirmarAdmin(comando, tema="sexta_feira", duracao_s=10)
        dlg.show()
        self._paineis_ativos.append(dlg)

    def mostrar_holograma_localizacao(self, dados: dict[str, Any] | None = None, duracao_s: int = 10) -> None:
        if self._holo_loc is None:
            self._holo_loc = HologramaLocalizacao(
                tema=self._tema,
                ao_atualizar=self._atualizar_localizacao_bg,
                ao_configurar=self.abrir_config_localizacao,
            )
        self._holo_loc.definir_tema(self._tema)
        self._holo_loc.mostrar_localizacao(dados if dados is not None else self.localizacao.obter(), duracao_s=duracao_s)

    def abrir_holograma_api(self) -> None:
        if self._holo_api is None:
            self._holo_api = JanelaHologramaAPI(
                persona=self._tema,
                ao_salvar=self._ao_salvar_api,
                ao_trocar_tema=lambda t: self.definir_tema(t, True),
                voz=self.voz,
            )
        self._holo_api.definir_tema(self._tema)
        self._holo_api.abrir()

    def _ao_salvar_api(self) -> None:
        self.voz.recarregar_config()
        st = self.ia.status_provedor()
        self._status_api = f"API pronta: {st}"
        log.info("Config API/Voz atualizada: %s", st)

    def abrir_olho_de_deus(self) -> None:
        if self._olho is None:
            self._olho = JanelaOlhoDeDeus(tema=self._tema, modo="universo")
        self._olho.definir_tema(self._tema)
        self._olho.show()
        self._olho.raise_()

    def abrir_config_localizacao(self) -> None:
        if self._dlg_loc is None:
            self._dlg_loc = DialogLocalizacao(
                self.localizacao,
                tema=self._tema,
                ao_atualizar=lambda d: self.sinal_localizacao.emit(d),
                ao_mostrar_holo=lambda: self.mostrar_holograma_localizacao(),
            )
        self._dlg_loc.setStyleSheet(_estilo_dialog_holo(self._tema))
        self._dlg_loc.recarregar_campos()
        self._dlg_loc.show()
        self._dlg_loc.raise_()

    def abrir_config_hub(self) -> None:
        if self._dlg_hub is None:
            self._dlg_hub = DialogConfigHub(self.hub, tema=self._tema)
        self._dlg_hub.setStyleSheet(_estilo_dialog_holo(self._tema))
        self._dlg_hub.show()
        self._dlg_hub.raise_()

    def mostrar_diagnostico_voz(self) -> None:
        vozes = self.voz.listar_vozes(recarregar=True)
        stt = self.voz.diagnostico_stt()
        lista_v = "\n".join(f"- {v.get('nome')} ({v.get('cultura')})" for v in vozes) or "(nenhuma)"
        QMessageBox.information(
            None,
            "Diagnóstico de Voz — Stark",
            f"API TTS: {'OK' if self.voz.api_tts_disponivel() else 'SEM CHAVE'} | Motor atual: {self.voz._ultimo_motor}\nÚltimo aviso TTS: {self.voz._ultimo_erro_tts or 'nenhum'}\nVozes:\n{lista_v}\n\n"
            f"STT: {'PRONTO' if stt['pronto'] else 'PENDENTE'}\nMicrofones: {len(stt.get('microfones', []))}",
        )

    def mostrar_status_update(self) -> None:
        pendente = obter_update_pendente() or self._info_update
        if not pendente:
            QMessageBox.information(
                None,
                "Atualizações — Stark",
                f"Versão atual: {VERSAO_ATUAL}\nAPI: {self._status_api}\nLocalização: {self.localizacao.resumo_curto()}\n"
                f"Hub remoto: {self.hub.status_atual()}\nNenhuma atualização pendente.",
            )
            return
        if pendente.get("pasta_staging"):
            resp = QMessageBox.question(None, "Atualização pronta", f"Aplicar versão {pendente.get('versao')} com backup?")
            if resp == QMessageBox.StandardButton.Yes:
                aplicar_staging_em_usuario(self.raiz)

    def _encerrar(self) -> None:
        self._timer_estado_holo.stop()
        self._indicador.close()
        self.hub.parar()
        self.voz.encerrar()
        for w in (self._holo_api, self._holo_loc, self._tradutor, self._olho, self._menu_holo, self._trava):
            if w is not None:
                w.close()