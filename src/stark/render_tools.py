"""Roteador local de comandos do menu e sistema para o modo Render.

Executa acoes diretamente pelo ToolRegistry (respeitando permissoes.json e
safe_tool), pelo holo_bridge (trava Stark) e pelo controle de brilho, sem
precisar mandar comandos de maquina para a nuvem. Tudo que nao casar com um
comando local segue normalmente para o POST /conversar no Render.
"""

from __future__ import annotations

import inspect
import logging
import os
import re
import subprocess
import sys
import unicodedata
from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from stark.config import Settings
    from stark.tools import ToolRegistry

logger = logging.getLogger(__name__)

_CONFIRMAR_PALAVRAS = frozenset({"sim", "s", "confirmar", "confirma", "ok"})
_CANCELAR_PALAVRAS = frozenset({"nao", "n", "cancelar", "cancela"})

# Comandos sem argumentos (chave normalizada sem acento/pontuacao -> nome no ToolRegistry).
_EXATOS: dict[str, str] = {
    # Hora e data
    "horas": "current_time",
    "hora": "current_time",
    "hora atual": "current_time",
    "que horas sao": "current_time",
    "que dia e hoje": "current_time",
    "data de hoje": "current_time",
    # Volume e midia
    "aumentar volume": "aumentar_volume",
    "aumenta o volume": "aumentar_volume",
    "sobe o volume": "aumentar_volume",
    "volume mais": "aumentar_volume",
    "mais volume": "aumentar_volume",
    "abaixar volume": "abaixar_volume",
    "abaixa o volume": "abaixar_volume",
    "diminuir volume": "abaixar_volume",
    "baixa o volume": "abaixar_volume",
    "volume menos": "abaixar_volume",
    "menos volume": "abaixar_volume",
    "mutar": "mutar_volume",
    "mutar volume": "mutar_volume",
    "mudo": "mutar_volume",
    "silenciar": "mutar_volume",
    "desmutar": "mutar_volume",
    "tirar o som": "mutar_volume",
    "voltar o som": "mutar_volume",
    "play": "play_pause_musica",
    "pause": "play_pause_musica",
    "play pause": "play_pause_musica",
    "pausar musica": "play_pause_musica",
    "pausar som": "play_pause_musica",
    "continuar musica": "play_pause_musica",
    "retomar musica": "play_pause_musica",
    "proxima musica": "proxima_musica",
    "pular musica": "proxima_musica",
    "avancar musica": "proxima_musica",
    "proxima faixa": "proxima_musica",
    "musica anterior": "musica_anterior",
    "voltar musica": "musica_anterior",
    "faixa anterior": "musica_anterior",
    # Meu PC e sistema
    "otimizar pc": "otimizar_pc",
    "otimiza o pc": "otimizar_pc",
    "otimizar computador": "otimizar_pc",
    "otimizar sistema": "otimizar_pc",
    "diagnosticar pc": "diagnosticar_pc",
    "diagnostico": "diagnosticar_pc",
    "diagnostico do pc": "diagnosticar_pc",
    "diagnosticar computador": "diagnosticar_pc",
    "saude do pc": "saude_do_pc",
    "status do pc": "saude_do_pc",
    "meu pc": "saude_do_pc",
    "uso de disco": "uso_de_disco",
    "espaco em disco": "uso_de_disco",
    "processos pesados": "processos_pesados",
    "o que esta pesando": "processos_pesados",
    "info do sistema": "info_do_sistema",
    "informacoes do sistema": "info_do_sistema",
    "configuracao do pc": "info_do_sistema",
    "meu ip": "endereco_ip_local",
    "ip local": "endereco_ip_local",
    "endereco ip": "endereco_ip_local",
    "velocidade da internet": "velocidade_internet",
    "velocidade internet": "velocidade_internet",
    "teste de internet": "velocidade_internet",
    "speedtest": "velocidade_internet",
    "bloquear tela": "bloquear_tela",
    "bloquear pc": "bloquear_tela",
    "bloquear computador": "bloquear_tela",
    "trancar tela": "bloquear_tela",
    "trancar pc": "bloquear_tela",
    # Apps, web e atalhos
    "apps abertos": "list_open_apps",
    "programas abertos": "list_open_apps",
    "listar apps": "list_open_apps",
    "abrir whatsapp": "abrir_whatsapp_web",
    "abrir whatsapp web": "abrir_whatsapp_web",
    "abrir gmail": "abrir_gmail",
    "abrir maps": "abrir_maps",
    "abrir google maps": "abrir_maps",
    "abrir youtube studio": "abrir_youtube_studio",
    "abrir meu canal": "abrir_meu_canal",
    # Foco e tempo
    "iniciar pomodoro": "iniciar_pomodoro",
    "comecar pomodoro": "iniciar_pomodoro",
    "modo foco": "iniciar_pomodoro",
    "parar pomodoro": "parar_pomodoro",
    "encerrar pomodoro": "parar_pomodoro",
    "status pomodoro": "status_pomodoro",
    "pomodoro": "status_pomodoro",
    "iniciar cronometro": "iniciar_cronometro",
    "comecar cronometro": "iniciar_cronometro",
    "parar cronometro": "parar_cronometro",
    "ver cronometro": "ver_cronometro",
    "listar timers": "listar_timers",
    "ver timers": "listar_timers",
    "timers": "listar_timers",
    "listar lembretes": "listar_lembretes",
    "ver lembretes": "listar_lembretes",
    "meus lembretes": "listar_lembretes",
    # Tarefas, memoria, agenda e casa
    "listar tarefas": "listar_tarefas",
    "ver tarefas": "listar_tarefas",
    "minhas tarefas": "listar_tarefas",
    "tarefas": "listar_tarefas",
    "o que voce lembra": "o_que_voce_lembra",
    "minha memoria": "o_que_voce_lembra",
    "listar memoria": "o_que_voce_lembra",
    "agenda": "proximos_compromissos",
    "compromissos": "proximos_compromissos",
    "proximos compromissos": "proximos_compromissos",
    "listar notas": "listar_notas_obsidian",
    "notas obsidian": "listar_notas_obsidian",
    "listar aparelhos": "listar_aparelhos",
    "meus aparelhos": "listar_aparelhos",
    "listar comandos alexa": "listar_comandos_alexa",
    "comandos alexa": "listar_comandos_alexa",
    "listar favoritos": "listar_favoritos",
    "meus favoritos": "listar_favoritos",
    "resumo financeiro": "resumo_financeiro",
    "minhas financas": "resumo_financeiro",
    # Informacoes
    "noticias": "noticias",
    "ultimas noticias": "noticias",
    "manchetes de tecnologia": "manchetes_tecnologia",
    "noticias de tecnologia": "manchetes_tecnologia",
    "taxa selic": "taxa_selic",
    "selic": "taxa_selic",
    # Rotinas
    "rotina bom dia": "rotina_bom_dia",
    "modo estudo": "rotina_modo_estudo",
    "rotina modo estudo": "rotina_modo_estudo",
    "modo jogo": "rotina_modo_jogo",
    "rotina modo jogo": "rotina_modo_jogo",
    "rotina boa noite": "rotina_boa_noite",
    # Visao e captura
    "ligar visao": "ligar_visao_tela",
    "ligar visao da tela": "ligar_visao_tela",
    "ativar visao": "ligar_visao_tela",
    "ver minha tela": "ligar_visao_tela",
    "desligar visao": "desligar_visao_tela",
    "desligar visao da tela": "desligar_visao_tela",
    "desativar visao": "desligar_visao_tela",
    "parar de ver a tela": "desligar_visao_tela",
    "tirar print": "tirar_print",
    "print da tela": "tirar_print",
    "capturar tela": "tirar_print",
    "screenshot": "tirar_print",
    "descrever tela": "descrever_tela",
    "descreve a tela": "descrever_tela",
    "o que tem na minha tela": "descrever_tela",
    "leia a tela": "descrever_tela",
    # Utilidades rapidas
    "contar piada": "contar_piada",
    "me conta uma piada": "contar_piada",
    "piada": "contar_piada",
    "charada": "charada",
    "fato curioso": "fato_curioso",
    "cara ou coroa": "cara_ou_coroa",
    "rolar dado": "rolar_dado",
    "frase motivacional": "frase_motivacional",
}

_CRITICOS: dict[str, tuple[str, str]] = {
    "desligar pc": ("desligar_pc", "desligar o PC"),
    "desligar computador": ("desligar_pc", "desligar o PC"),
    "reiniciar pc": ("reiniciar_pc", "reiniciar o PC"),
    "reiniciar computador": ("reiniciar_pc", "reiniciar o PC"),
    "suspender pc": ("suspender_pc", "suspender o PC"),
    "suspender computador": ("suspender_pc", "suspender o PC"),
    "limpar temporarios": ("limpar_temporarios", "limpar arquivos temporários"),
    "limpar arquivos temporarios": ("limpar_temporarios", "limpar arquivos temporários"),
}

_BLOQUEAR_STARK = frozenset(
    {"bloquear stark", "trava stark", "travar stark", "ativar bloqueio", "modo bloqueio"}
)
_DESBLOQUEAR_STARK = frozenset(
    {"desbloquear stark", "destravar stark", "remover bloqueio", "tirar bloqueio"}
)
_OLHO_DE_DEUS = frozenset(
    {"olho de deus", "abrir olho de deus", "ativar olho de deus", "iniciar olho de deus"}
)
_MENU_CMDS = frozenset(
    {"menu", "/menu", "ajuda", "/ajuda", "comandos", "/comandos", "recursos", "o que voce faz"}
)

# Regras com argumento (regex aplicada no texto original, case-insensitive).
_REGRAS_ARG: tuple[tuple[str, str], ...] = (
    (r"^executar\s+comando\s+(.+)$", "executar_comando_windows"),
    (r"^/cmd\s+(.+)$", "executar_comando_windows"),
    (r"^abrir\s+site\s+(.+)$", "open_website"),
    (r"^(?:pesquisar(?:\s+no\s+google|\s+na\s+web)?|buscar\s+na\s+web)\s+(.+)$", "web_search"),
    (r"^(?:adicionar|nova)\s+tarefa\s+(.+)$", "adicionar_tarefa"),
    (r"^concluir\s+tarefa\s+(.+)$", "concluir_tarefa"),
    (r"^(?:apagar|remover)\s+tarefa\s+(.+)$", "apagar_tarefa"),
    (r"^(?:lembrar(?:\s+que)?|lembra\s+que|anota(?:r)?\s+na\s+mem[oó]ria)\s+(.+)$", "lembrar"),
    (r"^esquecer\s+(.+)$", "esquecer"),
    (r"^ler\s+nota\s+(.+)$", "ler_nota_obsidian"),
    (r"^acionar\s+alexa\s+(.+)$", "acionar_alexa"),
    (r"^(?:apontar(?:\s+na\s+tela)?|aponta(?:\s+na\s+tela)?|procure\s+na\s+tela)\s+(.+)$", "apontar_na_tela"),
    (r"^(?:calcular|quanto\s+[eé])\s+([0-9+\-*/().,\s^%]+)$", "calculadora"),
    (r"^mudar\s+visual\s+(.+)$", "mudar_visual"),
    (r"^mudar\s+tema(?:\s+cor)?\s+(.+)$", "mudar_tema_cor"),
    (r"^tocar\s+(?:no\s+spotify\s+|spotify\s+)(.+)$", "tocar_spotify"),
    (r"^abrir\s+aparelho\s+(.+)$", "abrir_aparelho"),
    (r"^fechar\s+(?:o\s+|a\s+)?(.+)$", "close_app"),
    (r"^(?:abrir|abre)\s+(?:o\s+|a\s+)?(.+)$", "open_app"),
)


def _normalizar(texto: str) -> str:
    sem_acento = "".join(
        c for c in unicodedata.normalize("NFKD", texto) if not unicodedata.combining(c)
    )
    return re.sub(r"\s+", " ", sem_acento.strip().lower())


def _chave_comando(texto: str) -> str:
    return re.sub(r"[?!.,;:]+$", "", _normalizar(texto)).strip()


def _invocar(
    registry: ToolRegistry, nome: str, arg: str | None = None
) -> tuple[bool, str] | None:
    func = registry.get(nome)
    if func is None:
        return None
    if arg is None:
        return True, str(func())
    sig = inspect.signature(func)
    params = [
        p
        for p in sig.parameters.values()
        if p.kind
        in (
            inspect.Parameter.POSITIONAL_ONLY,
            inspect.Parameter.POSITIONAL_OR_KEYWORD,
            inspect.Parameter.KEYWORD_ONLY,
        )
    ]
    if not params:
        return True, str(func())
    primeiro = params[0]
    if primeiro.kind == inspect.Parameter.KEYWORD_ONLY:
        return True, str(func(**{primeiro.name: arg}))
    return True, str(func(arg))


class RoteadorLocal:
    """Despacha comandos do menu/sistema do Stark localmente antes de chamar o Render."""

    def __init__(
        self,
        settings: Settings,
        registry: ToolRegistry,
        *,
        observer: Any = None,
    ) -> None:
        self.settings = settings
        self.registry = registry
        self.observer = observer
        self._confirmacao_pendente: tuple[str, str] | None = None
        self._dry_run = False
        try:
            from stark import emergencia

            emergencia.registrar_callback(self._cancelar_por_emergencia)
        except Exception:  # noqa: BLE001
            pass

    def _cancelar_por_emergencia(self, motivo: str) -> None:
        self._confirmacao_pendente = None
        logger.info('confirmacao pendente limpa por emergencia: %s', motivo)

    def _apontar_com_modo(self, alvo: str, dry_run_forcado: bool = False) -> str:
        func = self.registry.get('apontar_na_tela')
        if func is None:
            return "Ferramenta 'apontar_na_tela' indisponivel."
        usar_dry = bool(dry_run_forcado or self._dry_run)
        try:
            sig = inspect.signature(func)
            if 'dry_run' in sig.parameters:
                res = str(func(alvo=alvo, clicar=False, dry_run=usar_dry))
            else:
                res = str(func(alvo))
            self._emitir_tool('apontar_na_tela', True)
            return res
        except Exception:  # noqa: BLE001
            logger.exception('falha ao executar apontar_na_tela')
            self._emitir_tool('apontar_na_tela', False)
            return "Nao consegui executar 'apontar_na_tela', senhor."

    def _emitir_tool(self, nome: str, ok: bool = True) -> None:
        if self.observer is not None and hasattr(self.observer, "on_tool"):
            try:
                self.observer.on_tool(nome, ok)
            except Exception:  # noqa: BLE001 - observer nunca derruba execucao
                pass

    def _tocar_spotify_local(self, busca: str | None = None) -> str:
        import ctypes
        import time as _t
        from urllib.parse import quote

        termo = " ".join(str(busca or "").split())

        if termo:
            fn_mus = self.registry.get("tocar_musica")
            if fn_mus is not None:
                try:
                    res = str(fn_mus(termo))
                    self._emitir_tool("tocar_musica", True)
                    return res
                except TypeError:
                    try:
                        res = str(fn_mus(nome=termo))
                        self._emitir_tool("tocar_musica", True)
                        return res
                    except Exception:  # noqa: BLE001
                        logger.exception("falha em tocar_musica(nome=...)")
                except Exception:  # noqa: BLE001
                    logger.exception("falha em tocar_musica; tentando URI spotify:search")
                    self._emitir_tool("tocar_musica", False)

            if not self.registry.permissoes().get("apps"):
                self._emitir_tool("tocar_spotify", False)
                return "Permissão de apps está desligada nas configurações, senhor."

            uri = f"spotify:search:{quote(termo)}"
            try:
                os.startfile(uri)  # type: ignore[attr-defined]
                self._emitir_tool("tocar_spotify", True)
                return f"Abri a busca '{termo}' no Spotify, senhor."
            except Exception:  # noqa: BLE001
                exe = Path(os.path.expandvars(r"%APPDATA%\Spotify\Spotify.exe"))
                if exe.is_file():
                    subprocess.Popen([str(exe), f"--protocol-uri={uri}"])
                    self._emitir_tool("tocar_spotify", True)
                    return f"Abri a busca '{termo}' no Spotify, senhor."
                self._emitir_tool("tocar_spotify", False)
                return f"Não consegui abrir o Spotify para buscar '{termo}', senhor."

        for nome_alt, pass_arg in (("tocar_spotify", False), ("tocar_musica", True)):
            fn = self.registry.get(nome_alt)
            if fn is not None:
                try:
                    res = str(fn("") if pass_arg else fn())
                    self._emitir_tool(nome_alt, True)
                    return res
                except Exception:  # noqa: BLE001
                    logger.exception("falha ao executar %s", nome_alt)

        if not self.registry.permissoes().get("apps"):
            self._emitir_tool("tocar_spotify", False)
            return "Permissão de apps está desligada nas configurações, senhor."

        exe = Path(os.path.expandvars(r"%APPDATA%\Spotify\Spotify.exe"))
        if exe.is_file():
            os.startfile(str(exe))  # type: ignore[attr-defined]
            _t.sleep(3.0)
            if os.name == "nt":
                ctypes.windll.user32.keybd_event(0xB3, 0, 0, 0)
                ctypes.windll.user32.keybd_event(0xB3, 0, 2, 0)
            self._emitir_tool("tocar_spotify", True)
            return "Spotify aberto e comando play enviado, senhor."
        self._emitir_tool("tocar_spotify", False)
        return "Não encontrei o executável do Spotify neste PC, senhor."

    def _executar_tool(self, nome: str, arg: str | None = None) -> str | None:
        if nome == "tocar_spotify":
            return self._tocar_spotify_local(arg)
        try:
            res = _invocar(self.registry, nome, arg)
            if res is None:
                return None
            ok, msg = res
            self._emitir_tool(nome, ok)
            return msg
        except Exception:  # noqa: BLE001
            logger.exception("falha ao executar ferramenta local %s", nome)
            self._emitir_tool(nome, False)
            return f"Não consegui executar '{nome}', senhor."

    def _abrir_olho_de_deus(self) -> str:
        env_v3 = os.getenv("STARK_V3_DIR", "").strip()
        bases = [
            Path(env_v3) if env_v3 else None,
            self.settings.project_root,
            self.settings.project_root.parent / "stark-v3",
            Path(__file__).resolve().parents[2],
            Path(__file__).resolve().parents[3] / "stark-v3",
            Path.home() / "Documents" / "stark-v3",
        ]
        v3_src = None
        for base in bases:
            if base is None:
                continue
            cand = base / "src" / "stark" / "olho_de_deus_ui.py"
            if cand.is_file():
                v3_src = base / "src"
                break
        if v3_src is None:
            self._emitir_tool("olho_de_deus", False)
            return (
                "Não encontrei src/stark/olho_de_deus_ui.py (defina STARK_V3_DIR apontando "
                "para a pasta stark-v3)."
            )
        script = (
            "import sys\n"
            "from PyQt6.QtCore import Qt\n"
            "from PyQt6.QtGui import QColor, QLinearGradient, QPainter\n"
            "from PyQt6.QtWidgets import QApplication\n"
            "from stark.olho_de_deus_ui import JanelaOlhoDeDeus\n"
            "class OlhoDeDeusCheio(JanelaOlhoDeDeus):\n"
            "    def __init__(self, *args, **kwargs):\n"
            "        super().__init__(*args, **kwargs)\n"
            "        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, False)\n"
            "        self.setAutoFillBackground(True)\n"
            "        self.setWindowOpacity(1.0)\n"
            "        pal = self.palette()\n"
            "        pal.setColor(self.backgroundRole(), QColor(2, 10, 24))\n"
            "        self.setPalette(pal)\n"
            "    def setAttribute(self, attr, on=True):\n"
            "        if attr == Qt.WidgetAttribute.WA_TranslucentBackground:\n"
            "            on = False\n"
            "        return super().setAttribute(attr, on)\n"
            "    def setWindowOpacity(self, level):\n"
            "        return super().setWindowOpacity(1.0)\n"
            "    def paintEvent(self, event):\n"
            "        p = QPainter(self)\n"
            "        grad = QLinearGradient(0, 0, self.width(), self.height())\n"
            "        grad.setColorAt(0.0, QColor(1, 5, 14))\n"
            "        grad.setColorAt(0.5, QColor(3, 13, 30))\n"
            "        grad.setColorAt(1.0, QColor(1, 6, 16))\n"
            "        p.fillRect(self.rect(), grad)\n"
            "app = QApplication(sys.argv)\n"
            "w = OlhoDeDeusCheio()\n"
            "w.show()\n"
            "sys.exit(app.exec())\n"
        )
        env = os.environ.copy()
        ant = env.get("PYTHONPATH", "")
        env["PYTHONPATH"] = f"{v3_src}{os.pathsep}{ant}" if ant else str(v3_src)
        flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
        subprocess.Popen(
            [sys.executable, "-c", script],
            cwd=str(v3_src.parent),
            env=env,
            creationflags=flags,
        )
        self._emitir_tool("olho_de_deus", True)
        return f"Abrindo o Olho de Deus ({v3_src.parent}), senhor."

    def _controle_brilho(self, chave: str) -> str | None:
        if chave in ("brilho", "ver brilho", "qual o brilho"):
            try:
                import screen_brightness_control as sbc

                valores = sbc.get_brightness()
                self._emitir_tool("brilho", True)
                return f"Brilho atual: {valores}%"
            except Exception as exc:  # noqa: BLE001
                return f"Não consegui ler o brilho da tela ({exc})."

        m = re.match(
            r"^(?:(?:ajustar|colocar|mudar|definir|por)\s+(?:o\s+)?)?brilho"
            r"(?:\s+(?:em|para|a))?\s*(\d{1,3})\s*%?$",
            chave,
        )
        if not m:
            return None
        pct = max(0, min(100, int(m.group(1))))
        try:
            import screen_brightness_control as sbc

            sbc.set_brightness(pct)
            self._emitir_tool("brilho", True)
            return f"Brilho ajustado para {pct}%, senhor."
        except Exception as exc:  # noqa: BLE001
            self._emitir_tool("brilho", False)
            return f"Não consegui ajustar o brilho ({exc})."

    def _texto_menu(self) -> str:
        perms = self.registry.permissoes()
        status_perms = (
            f"arquivos={perms.get('arquivos', 'nenhum')}, "
            f"apps={'on' if perms.get('apps') else 'off'}, "
            f"internet={'on' if perms.get('internet') else 'off'}, "
            f"email={'on' if perms.get('email') else 'off'}"
        )
        return (
            "Comandos locais ativos no modo Render (permissoes: " + status_perms + "):\n"
            "- Meu PC / Sistema: otimizar pc | diagnosticar pc | saude do pc | uso de disco | "
            "processos pesados | meu ip | velocidade internet | brilho 0-100 | /cmd <comando>\n"
            "- Midia / Volume: aumentar volume | abaixar volume | mutar | play | pause | "
            "proxima musica | musica anterior | tocar spotify <busca>\n"
            "- Apps / Web: apps abertos | abrir <app> | fechar <app> | abrir whatsapp | "
            "abrir gmail | abrir maps | abrir site <url> | pesquisar <termo>\n"
            "- Foco / Tarefas / Memoria: iniciar pomodoro | parar pomodoro | status pomodoro | "
            "listar timers | listar lembretes | listar tarefas | adicionar tarefa <x> | "
            "concluir tarefa <x> | lembrar <fato> | o que voce lembra | agenda | resumo financeiro\n"
            "- Visao / Bloqueio: ligar visao | desligar visao | tirar print | descrever tela | "
            "apontar na tela <alvo> | olho de deus | bloquear stark | desbloquear stark | bloquear tela\n"
            "- Clima / Energia: clima [cidade] | chuva [cidade] | noticias | selic | "
            "desligar pc | reiniciar pc | suspender pc (pede confirmacao)\n"
            "- Seguranca / Diagnostico: parar (ou Esc 2x) | retomar | doctor | doctor ping | "
            "dry run on/off | dry run <alvo>\n"
            "- Localizacao: minha localizacao | atualizar localizacao | status localizacao | ativar localizacao | definir localizacao <link/endereco/lat,lon> | abrir no mapa\n"
            "- Demo (sem cota): demo on | demo off | demo status | demo rodar\n"
            "- Dica: use '/ia <mensagem>' para enviar direto ao Render."
        )

    def _executar_plano(self, acoes: list[tuple[str, str | None]], sobra: str) -> str:
        import time as _time

        from stark import roteador_inteligente as _ri

        saidas: list[str] = []
        critico_pendente: tuple[str, str] | None = None
        prev_tool = ""
        prev_arg = ""

        for idx, (nome, arg) in enumerate(acoes):
            if nome in _ri.CRITICOS_MAP:
                critico_pendente = (nome, _ri.CRITICOS_MAP[nome])
                continue
            if (
                nome == "open_app"
                and (arg or "").strip().lower() == "spotify"
                and idx + 1 < len(acoes)
                and acoes[idx + 1][0] in ("tocar_spotify", "tocar_musica")
            ):
                continue
            if nome == "olho_de_deus":
                saidas.append(self._abrir_olho_de_deus())
            else:
                res = self._executar_tool(nome, arg)
                if res is None:
                    saidas.append(f"Ferramenta '{nome}' indisponivel neste ambiente, senhor.")
                else:
                    saidas.append(res)
            prev_tool = nome
            prev_arg = arg or ""

        if critico_pendente is not None:
            nome_c, desc_c = critico_pendente
            self._confirmacao_pendente = (nome_c, desc_c)
            saidas.append(f"Confirma {desc_c}? Digite 'sim' para confirmar ou 'nao' para cancelar.")

        if sobra:
            saidas.append(f"[Nao executei localmente: '{sobra}' — use /ia se quiser enviar ao Render.]")

        return "\n".join(saidas)

    def tentar_executar(self, texto: str) -> str | None:
        """Camada inteligente (typos, compostos, Olho de Deus, Spotify e Ollama opcional)."""
        bruto = texto.strip()
        if not bruto:
            return None

        from stark import fake_demo as _fd
        from stark import roteador_inteligente as _ri

        _ctrl_demo = _fd.processar_controle(bruto)
        if _ctrl_demo is not None:
            return _ctrl_demo

        if _fd.esta_ativo():
            return _fd.simular_comando(bruto, mostrar_overlay=True)

        if _ri.parece_saida_terminal(bruto):
            return "Parece que voce colou uma saida do terminal — nao enviei ao Render."

        from stark import localizacao as _loc

        _res_loc = _loc.processar_comando(bruto)
        if _res_loc is not None:
            self._emitir_tool("localizacao", True)
            return _res_loc

        if self._confirmacao_pendente is not None:
            return self._tentar_executar_legado(bruto)

        if _ri.deve_ir_direto_legado(bruto):
            return self._tentar_executar_legado(bruto)

        acoes, sobra = _ri.planejar_acoes(bruto, permitir_ollama=False)
        if acoes:
            return self._executar_plano(acoes, sobra)

        res_legado = self._tentar_executar_legado(bruto)
        if res_legado is not None:
            return res_legado

        acoes_ia, _ = _ri.planejar_acoes(bruto, permitir_ollama=True, so_ollama=True)
        if acoes_ia:
            return self._executar_plano(acoes_ia, "")

        return None

    def _tentar_executar_legado(self, texto: str) -> str | None:
        """Executa localmente se casar com um recurso do Stark; None envia ao Render."""
        bruto = texto.strip()
        if not bruto:
            return None
        chave = _chave_comando(bruto)

        # 0) Parada de emergencia, retomar, doctor e modo dry run
        if chave in ("parar", "stop", "abortar", "emergencia", "parada de emergencia"):
            from stark import emergencia

            self._confirmacao_pendente = None
            emergencia.acionar("comando de texto")
            return emergencia.MSG_ABORTADO

        if chave in ("retomar", "retomar stark", "destravar emergencia", "resetar emergencia"):
            from stark import emergencia

            emergencia.resetar()
            return "Trava de emergencia liberada, senhor."

        if chave in ("doctor", "/doctor", "readiness", "/readiness", "checar sistema", "verificar sistema"):
            from stark import doctor

            dados = doctor.executar_diagnostico(self.settings, salvar=True)
            return doctor.formatar_relatorio(dados)

        if chave in ("doctor ping", "/doctor --ping", "doctor --ping"):
            from stark import doctor

            dados = doctor.executar_diagnostico(self.settings, ping=True, salvar=True)
            return doctor.formatar_relatorio(dados)

        if chave in ("dry run", "status dry run", "dry run status"):
            env_on = os.getenv("STARK_DRY_RUN", "").strip().lower() in {"1", "true", "sim", "on"}
            estado = "ATIVO" if (self._dry_run or env_on) else "DESLIGADO"
            return f"Dry run visual: {estado} (sessao={self._dry_run}, env STARK_DRY_RUN={env_on})."

        if chave in ("dry run on", "ligar dry run", "ativar dry run", "modo dry run on"):
            self._dry_run = True
            return "Modo dry run visual ATIVADO nesta sessao (apontar na tela nao clica nem move o mouse)."

        if chave in ("dry run off", "desligar dry run", "desativar dry run", "modo dry run off"):
            self._dry_run = False
            return "Modo dry run visual DESLIGADO nesta sessao."

        m_dry = re.match(
            r"^(?:dry\s*run|simular\s+clique|testar\s+clique|ensaio(?:\s+visual)?|apontar\s+dry\s*run)\s+(.+)$",
            bruto,
            re.IGNORECASE,
        )
        if m_dry:
            alvo_dry = m_dry.group(1).strip().rstrip("?!.")
            if alvo_dry:
                return self._apontar_com_modo(alvo_dry, dry_run_forcado=True)

        m_apontar = re.match(
            r"^(?:apontar(?:\s+na\s+tela)?|aponta(?:\s+na\s+tela)?|procure\s+na\s+tela)\s+(.+)$",
            bruto,
            re.IGNORECASE,
        )
        if m_apontar:
            alvo_ap = m_apontar.group(1).strip().rstrip("?!.")
            if alvo_ap:
                return self._apontar_com_modo(alvo_ap, dry_run_forcado=False)

        # 1) Confirmacao pendente para acoes criticas
        if self._confirmacao_pendente is not None:
            nome_tool, descricao = self._confirmacao_pendente
            self._confirmacao_pendente = None
            if chave in _CONFIRMAR_PALAVRAS:
                return self._executar_tool(nome_tool) or f"Ferramenta '{nome_tool}' indisponível."
            if chave in _CANCELAR_PALAVRAS:
                return f"Ação cancelada: {descricao}."

        # 2) Menu de ajuda
        if chave in _MENU_CMDS:
            return self._texto_menu()

        # 3) Trava Stark (holo_bridge) e Olho de Deus
        if chave in _BLOQUEAR_STARK:
            from stark import holo_bridge

            ok = holo_bridge.solicitar_bloqueio_stark()
            self._emitir_tool("bloquear_stark", ok)
            return "Bloqueio Stark ativado, senhor." if ok else "Não consegui ativar o bloqueio Stark."

        if chave in _DESBLOQUEAR_STARK:
            from stark import holo_bridge

            ok = holo_bridge.solicitar_desbloqueio_stark()
            self._emitir_tool("desbloquear_stark", ok)
            return "Bloqueio Stark desativado, senhor." if ok else "Não consegui desativar o bloqueio Stark."

        if chave in _OLHO_DE_DEUS:
            return self._abrir_olho_de_deus()

        # 4) Acoes criticas (pedem confirmacao)
        if chave in _CRITICOS:
            nome_tool, descricao = _CRITICOS[chave]
            self._confirmacao_pendente = (nome_tool, descricao)
            return f"Confirma {descricao}? Digite 'sim' para confirmar ou 'nao' para cancelar."

        # 5) Brilho
        res_brilho = self._controle_brilho(chave)
        if res_brilho is not None:
            return res_brilho

        # 6) Comandos exatos sem argumento
        nome_exato = _EXATOS.get(chave)
        if nome_exato is not None:
            return self._executar_tool(nome_exato)

        # 7) Clima / chuva (com ou sem cidade)
        m_clima = re.match(
            r"^(?:qual\s+(?:[eé]\s+)?o\s+)?clima(?:\s+(?:em|de|na|no)\s+(.+?))?[?!.]*$",
            bruto,
            re.IGNORECASE,
        )
        if m_clima:
            cidade = (m_clima.group(1) or "").strip()
            return self._executar_tool("clima", cidade or None)

        m_chuva = re.match(
            r"^(?:vai\s+chover|chuva)(?:\s+(?:em|de|na|no)\s+(.+?))?[?!.]*$",
            bruto,
            re.IGNORECASE,
        )
        if m_chuva:
            cidade = (m_chuva.group(1) or "").strip()
            return self._executar_tool("chuva_proximas_horas", cidade or None)

        # 8) Regras com argumento
        for padrao, nome_tool in _REGRAS_ARG:
            m = re.match(padrao, bruto, re.IGNORECASE)
            if m:
                arg = m.group(1).strip().rstrip("?!.")
                if arg:
                    return self._executar_tool(nome_tool, arg)

        return None
