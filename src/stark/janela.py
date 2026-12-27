from __future__ import annotations

import json
import logging
from typing import Any, Callable

from PyQt6.QtCore import Qt, QTimer, QUrl
from PyQt6.QtGui import (
    QAction,
    QColor,
    QIcon,
    QPainter,
    QPen,
    QPixmap,
    QRadialGradient,
)
from PyQt6.QtWebEngineCore import QWebEnginePage
from PyQt6.QtWebEngineWidgets import QWebEngineView
from PyQt6.QtWidgets import QApplication, QMainWindow, QMenu, QSystemTrayIcon

from stark.caminhos import PASTA_UI

log = logging.getLogger("stark.janela")
PREFIXO_IPC = "__STARK_IPC__:"


def _criar_icone_bandeja(cor_hex: str = "#00e5ff") -> QIcon:
    tam = 64
    pix = QPixmap(tam, tam)
    pix.fill(Qt.GlobalColor.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)

    cor = QColor(cor_hex)
    grad = QRadialGradient(tam / 2, tam / 2, tam * 0.44)
    grad.setColorAt(0.0, QColor(255, 255, 255, 240))
    grad.setColorAt(0.4, QColor(cor.red(), cor.green(), cor.blue(), 190))
    grad.setColorAt(1.0, QColor(cor.red(), cor.green(), cor.blue(), 0))
    p.setBrush(grad)
    p.setPen(Qt.PenStyle.NoPen)
    p.drawEllipse(6, 6, tam - 12, tam - 12)

    pen = QPen(cor)
    pen.setWidth(3)
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.setPen(pen)
    p.drawEllipse(10, 10, tam - 20, tam - 20)
    p.end()
    return QIcon(pix)


class PaginaStark(QWebEnginePage):
    def __init__(self, parent: QWebEngineView, ao_receber_ipc: Callable[[dict[str, Any]], None]):
        super().__init__(parent)
        self._ao_receber_ipc = ao_receber_ipc

    def javaScriptConsoleMessage(self, level, message, lineNumber, sourceID) -> None:
        if message.startswith(PREFIXO_IPC):
            bruto = message[len(PREFIXO_IPC):]
            try:
                msg = json.loads(bruto)
            except json.JSONDecodeError:
                log.warning("IPC inválido recebido da UI: %s", bruto[:120])
                return
            self._ao_receber_ipc(msg)
            return
        if level == QWebEnginePage.JavaScriptConsoleMessageLevel.ErrorMessageLevel:
            log.error("UI JS [L%s]: %s", lineNumber, message)


class JanelaStark(QMainWindow):
    def __init__(self, app: QApplication):
        super().__init__()
        self._app = app
        self._largura = 260
        self._altura = 216
        self._topo_margem = 18
        self._bloqueado = False
        self._bloqueado_preview = False
        self._tema_atual = "stark"
        self._sensores = {"mic_id": False, "camera": False}

        tela = self._app.primaryScreen().availableGeometry()
        self._centro_x = tela.center().x()
        self._topo_y = tela.top() + self._topo_margem

        self.setWindowTitle("Stark")
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )

        self.web = QWebEngineView(self)
        self.web.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.web.setStyleSheet("background: transparent;")
        self.pagina = PaginaStark(self.web, self._tratar_ipc)
        self.pagina.setBackgroundColor(Qt.GlobalColor.transparent)
        self.web.setPage(self.pagina)
        self.web.setContextMenuPolicy(Qt.ContextMenuPolicy.NoContextMenu)
        self.setCentralWidget(self.web)

        self._aplicar_geometria()
        self._configurar_bandeja()

        url = QUrl.fromLocalFile(str((PASTA_UI / "orb.html").resolve()))
        self.web.loadFinished.connect(self._ao_carregar_ui)
        self.web.load(url)

    def _ao_carregar_ui(self, ok: bool) -> None:
        if not ok:
            log.error("Falha ao carregar orb.html")
            return
        self.enviar_ui({
            "tipo": "nenhum",
            "tema": self._tema_atual,
            "estado_holograma": "ocioso",
            "sensores": self._sensores,
            "modo": "rapido",
        })

    def _aplicar_geometria(self) -> None:
        tela = self._app.primaryScreen().availableGeometry()
        x = int(self._centro_x - self._largura / 2)
        y = int(self._topo_y)
        x = max(tela.left(), min(x, tela.right() - self._largura + 1))
        y = max(tela.top(), min(y, tela.bottom() - self._altura + 1))
        self.setGeometry(x, y, self._largura, self._altura)

    def centralizar_no_topo(self) -> None:
        tela = self._app.primaryScreen().availableGeometry()
        self._centro_x = tela.center().x()
        self._topo_y = tela.top() + self._topo_margem
        self._aplicar_geometria()

    def enviar_ui(self, payload: dict[str, Any]) -> None:
        dados_json = json.dumps(payload, ensure_ascii=True)
        self.web.page().runJavaScript(
            f"window.starkUI && window.starkUI.receber({dados_json});"
        )

    def _tratar_ipc(self, msg: dict[str, Any]) -> None:
        acao = msg.get("acao")

        if acao == "redimensionar" and not self._bloqueado:
            larg = max(240, int(msg.get("largura", self._largura)))
            alt = max(200, int(msg.get("altura", self._altura)))
            if larg != self._largura or alt != self._altura:
                self._largura = larg
                self._altura = alt
                self._aplicar_geometria()

        elif acao == "mover_delta" and not self._bloqueado:
            self._centro_x += int(msg.get("dx", 0))
            self._topo_y += int(msg.get("dy", 0))
            self._aplicar_geometria()

        elif acao == "abrir_central":
            log.info("Central de Controle solicitada (entra na Etapa 1D).")

        elif acao == "painel_fechado":
            log.info("Painel fechado: %s", msg.get("tipo", ""))

        elif acao == "acao_usuario":
            log.info("Ação da UI: %s", msg)

    def _definir_tema(self, tema: str) -> None:
        self._tema_atual = tema
        cor = "#ffb347" if tema == "sexta_feira" else "#00e5ff"
        self.bandeja.setIcon(_criar_icone_bandeja(cor))
        self.enviar_ui({"tema": tema})

    def _alternar_sensor(self, chave: str) -> None:
        self._sensores[chave] = not self._sensores[chave]
        self.enviar_ui({"sensores": dict(self._sensores)})

    def _alternar_cadeado_preview(self) -> None:
        self._bloqueado_preview = not self._bloqueado_preview
        self.enviar_ui({"bloqueado_visual": self._bloqueado_preview})

    def _simular_otimizacao(self) -> None:
        etapas = [
            (0, 25, True, "Limpando arquivos temporários...", "180 MB", "340 MB", "38%"),
            (1100, 68, True, "Liberando cache de memória...", "610 MB", "920 MB", "29%"),
            (2200, 100, False, "Sistema otimizado com sucesso", "1.1 GB", "1.4 GB", "14%"),
        ]
        for atraso, pct, ativo, texto, ram, tmp, cpu in etapas:
            QTimer.singleShot(
                atraso,
                lambda p=pct, a=ativo, t=texto, r=ram, tm=tmp, c=cpu: self.enviar_ui({
                    "tipo": "otimizacao",
                    "modo": "rapido",
                    "duracao_s": 10,
                    "dados": {
                        "em_andamento": a,
                        "progresso": p,
                        "etapa": t,
                        "ram_liberada": r,
                        "temp_removido": tm,
                        "cpu": c,
                    },
                }),
            )

    def _adicionar_testes_paineis(self, menu: QMenu) -> None:
        sub = menu.addMenu("Testar painéis rápidos (10s)")

        demos = [
            ("Clima", {
                "tipo": "clima", "modo": "rapido", "duracao_s": 10,
                "dados": {
                    "temperatura": 28, "condicao": "Parcialmente nublado",
                    "local": "Cidade exemplo (demo)", "min": 24, "max": 31,
                    "umidade": 68, "vento": 18,
                },
            }),
            ("Novidades diárias (vertical)", {
                "tipo": "noticias", "modo": "rapido", "duracao_s": 10,
                "dados": {
                    "titulo": "Novidades do dia",
                    "subtitulo": "3 destaques selecionados",
                    "itens": [
                        {"titulo": "Novo recurso local acelera modelos leves em PCs", "fonte": "Tech Demo", "tempo": "1h"},
                        {"titulo": "Atualização do Python melhora uso de memória", "fonte": "Dev News", "tempo": "3h"},
                        {"titulo": "Missão espacial divulga novos dados orbitais", "fonte": "Ciência", "tempo": "5h"},
                    ],
                },
            }),
            ("Horário (holograma puro)", {
                "tipo": "horario", "modo": "rapido", "duracao_s": 10, "dados": {},
            }),
            ("Calendário (grade holográfica)", {
                "tipo": "calendario", "modo": "rapido", "duracao_s": 10,
                "dados": {"dias_com_evento": [5, 12, 18, 27]},
            }),
            ("Drivers e melhorias", {
                "tipo": "drivers", "modo": "rapido", "duracao_s": 10,
                "dados": {
                    "resumo": "2 atualizações encontradas (demo)",
                    "itens": [
                        {"nome": "Driver de Vídeo", "atual": "v32.0.1", "nova": "v32.0.4"},
                        {"nome": "Áudio Bluetooth", "atual": "v1.8", "nova": "v2.0"},
                    ],
                },
            }),
            ("Dispositivos (10m) e Casa", {
                "tipo": "dispositivos", "modo": "rapido", "duracao_s": 10,
                "dados": {
                    "proximos": [
                        {"modelo": "Caixa de Som Bluetooth (Modelo Demo)", "tipo": "Áudio BT", "distancia": "~3 m"},
                        {"modelo": "Fone Bluetooth (Modelo Demo)", "tipo": "Áudio BT", "distancia": "~1 m"},
                    ],
                    "casa": [
                        {"nome": "Smart TV", "estado": "Online", "ativo": True},
                        {"nome": "Luz Sala", "estado": "ON", "ativo": True},
                        {"nome": "Ar", "estado": "23°C", "ativo": False},
                    ],
                },
            }),
            ("Resposta de App (Spotify)", {
                "tipo": "app", "modo": "rapido", "duracao_s": 10,
                "dados": {
                    "app": "Spotify",
                    "titulo": "Reproduzindo agora",
                    "subtitulo": "Playlist Foco • Modo demonstração",
                    "mensagem": "Faixa de exemplo em andamento no dispositivo conectado.",
                    "acoes": [
                        {"id": "anterior", "rotulo": "Anterior"},
                        {"id": "pausar", "rotulo": "Pausar", "primario": True},
                        {"id": "proxima", "rotulo": "Próxima"},
                    ],
                },
            }),
            ("Resposta de App (Tradutor)", {
                "tipo": "app", "modo": "rapido", "duracao_s": 10,
                "dados": {
                    "app": "Tradutor",
                    "titulo": "Tradução rápida",
                    "subtitulo": "PT-BR → EN",
                    "mensagem": "“Sistema online.” → “System online.”",
                    "acoes": [{"id": "copiar", "rotulo": "Copiar", "primario": True}],
                },
            }),
        ]

        for rotulo, payload in demos:
            ac = QAction(rotulo, self)
            ac.triggered.connect(lambda checked=False, p=payload: self.enviar_ui(p))
            sub.addAction(ac)

        ac_otim = QAction("Otimização do PC (ao vivo + 10s)", self)
        ac_otim.triggered.connect(self._simular_otimizacao)
        sub.addAction(ac_otim)

        sub.addSeparator()
        ac_fechar = QAction("Fechar painel atual", self)
        ac_fechar.triggered.connect(lambda: self.enviar_ui({"tipo": "fechar", "forcar": True}))
        sub.addAction(ac_fechar)

    def _configurar_bandeja(self) -> None:
        self.bandeja = QSystemTrayIcon(_criar_icone_bandeja("#00e5ff"), self)
        self.bandeja.setToolTip("Stark")

        menu = QMenu()

        a_central = QAction("Centralizar no topo", self)
        a_central.triggered.connect(self.centralizar_no_topo)
        menu.addAction(a_central)
        menu.addSeparator()

        self._adicionar_testes_paineis(menu)
        menu.addSeparator()

        menu_tema = menu.addMenu("Tema / Identidade")
        for rotulo, chave in (("Stark (Ciano)", "stark"), ("Sexta-Feira (Âmbar)", "sexta_feira")):
            ac = QAction(rotulo, self)
            ac.triggered.connect(lambda checked=False, t=chave: self._definir_tema(t))
            menu_tema.addAction(ac)

        menu_estado = menu.addMenu("Testar estado do holograma")
        for rotulo, chave in (
            ("Ocioso", "ocioso"),
            ("Ouvindo", "ouvindo"),
            ("Pensando", "pensando"),
            ("Falando", "falando"),
        ):
            ac = QAction(rotulo, self)
            ac.triggered.connect(
                lambda checked=False, e=chave: self.enviar_ui({"estado_holograma": e})
            )
            menu_estado.addAction(ac)

        menu_sens = menu.addMenu("Testar indicadores")
        a_mic = QAction("Alternar Mic ID", self)
        a_mic.triggered.connect(lambda: self._alternar_sensor("mic_id"))
        a_cam = QAction("Alternar Câmera", self)
        a_cam.triggered.connect(lambda: self._alternar_sensor("camera"))
        a_cad = QAction("Alternar ícone de cadeado", self)
        a_cad.triggered.connect(self._alternar_cadeado_preview)
        menu_sens.addActions([a_mic, a_cam, a_cad])

        menu.addSeparator()
        a_vis = QAction("Mostrar / Ocultar holograma", self)
        a_vis.triggered.connect(lambda: self.setVisible(not self.isVisible()))
        menu.addAction(a_vis)

        a_sair = QAction("Sair", self)
        a_sair.triggered.connect(self._app.quit)
        menu.addAction(a_sair)

        self.bandeja.setContextMenu(menu)
        self.bandeja.show()