"""Registro das ferramentas do Stark: a LISTA FECHADA de acoes que a IA pode chamar.

Acao nova = metodo na classe de ferramentas + nome na tupla ``TOOL_NAMES`` dela + uma linha
no mapa ``EXIGENCIAS`` de ``tools/permissoes.py`` (sem isso ela fica sempre bloqueada).
Cada acao passa por ``safe_tool``: erro vira uma frase simples, nunca trava o Stark.
Antes de rodar, cada acao confere as permissoes ATUAIS (lidas na hora da chamada), a trava
de emergencia, o bloqueio de tela com campo de senha (para ferramentas de visao na nuvem),
a auditoria via ``stark_safety.log_action`` e a redacao de segredos na saida.
"""

from __future__ import annotations

import functools
import logging
import os
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

from stark.config import Settings
from stark.errors import safe_tool
from stark.logging_setup import registrar_segredos
from stark.tools import permissoes
from stark.tools.agenda_tools import AgendaTools
from stark.tools.alexa_tools import AlexaTools
from stark.tools.aparelhos_tools import AparelhosTools
from stark.tools.app_tools import AppTools
from stark.tools.controle_tools import ControleTools
from stark.tools.diversao_tools import DiversaoTools
from stark.tools.extras_tools import ExtrasTools
from stark.tools.file_tools import FileTools
from stark.tools.financas_tools import FinancasTools
from stark.tools.geral_tools import GeralTools
from stark.tools.internet_tools import InternetTools
from stark.tools.memoria_tools import MemoriaTools
from stark.tools.novidades_tools import NovidadesTools
from stark.tools.obsidian_tools import ObsidianTools
from stark.tools.office_tools import OfficeTools
from stark.tools.otimizacao_tools import OtimizacaoTools
from stark.tools.ouvir_pc_tools import OuvirPcTools
from stark.tools.security import PathGuard
from stark.tools.system_tools import SystemTools
from stark.tools.tempo_tools import TempoTools
from stark.tools.tradutor_tools import TradutorTools
from stark.tools.util_tools import UtilTools
from stark.tools.web_tools import WebTools
from stark.tools.youtube_tools import YouTubeTools

logger = logging.getLogger(__name__)

__all__ = ["ToolRegistry", "confirm_timeout_for"]

# Acoes que esperam o senhor clicar numa janela ganham mais tempo.
SLOW_TOOLS = frozenset({"delete_to_trash",
    "ouvir_pc",
})

# Ferramentas de visao que nao devem rodar com campo de senha/segredo visivel na tela.
CLOUD_SCREEN_TOOLS = frozenset({"descrever_tela"})

_MAX_LOG_STR = 500
_MSG_TELA_SEGREDO = (
    "Por segurança, não enviei a captura da tela porque detectei um campo de "
    "senha ou segredo visível, senhor."
)

# A janela de confirmacao fecha sozinha esta folga ANTES de o Stark desistir de esperar.
# Assim um clique atrasado em "Sim" nunca apaga nada depois que a IA ja ouviu "falhou".
DIALOG_MARGIN_S = 10.0


def confirm_timeout_for(settings: Settings) -> float:
    """Tempo (segundos) que a janela de apagar fica aberta: sempre menor que delete_timeout_s.

    Args:
        settings: configuracoes com ``delete_timeout_s``.
    """
    total = settings.delete_timeout_s
    return max(total - DIALOG_MARGIN_S, total / 2)


def _pasta_usuario() -> Path:
    from stark.armazenamento import pasta_usuario

    return pasta_usuario()


def _permissoes_salvas() -> Mapping[str, Any]:
    """Padrao: le o preferencias.json a cada chamada (mudar no painel vale na hora)."""
    from stark.ui import preferencias

    return preferencias.carregar_permissoes()


def _ler_permissoes(fonte: Callable[[], Mapping[str, Any]]) -> dict[str, Any]:
    """Permissoes atuais; qualquer erro (ou valor estranho) vira tudo desligado."""
    try:
        return permissoes.normalizar(fonte())
    except Exception:  # noqa: BLE001 - ler permissao nunca derruba o Stark
        logger.warning("nao consegui ler as permissoes; tudo desligado", exc_info=True)
        return permissoes.normalizar(None)


def _redact(texto: str) -> str:
    try:
        from stark import stark_safety

        return stark_safety.redact(texto)
    except Exception:  # noqa: BLE001 - filtro nunca derruba o Stark
        return texto


def _sanitizar_para_log(valor: Any) -> Any:
    """Redige segredos e trunca textos longos antes de gravar no stark.db."""
    if isinstance(valor, str):
        limpo = _redact(valor)
        if len(limpo) > _MAX_LOG_STR:
            return f"{limpo[:_MAX_LOG_STR]}... (+{len(limpo) - _MAX_LOG_STR} chars)"
        return limpo
    if isinstance(valor, dict):
        return {str(k): _sanitizar_para_log(v) for k, v in valor.items()}
    if isinstance(valor, (list, tuple)):
        return [_sanitizar_para_log(v) for v in valor]
    if isinstance(valor, (int, float, bool)) or valor is None:
        return valor
    return _sanitizar_para_log(repr(valor))


def _montar_args_log(args: tuple[Any, ...], kwargs: dict[str, Any]) -> dict[str, Any]:
    payload: dict[str, Any] = {}
    if args:
        payload["args"] = _sanitizar_para_log(args)
    if kwargs:
        payload["kwargs"] = _sanitizar_para_log(kwargs)
    return payload


def _log_acao(tool: str, args: Any, result: Any, status: str = "ok") -> None:
    try:
        from stark import stark_safety

        stark_safety.log_action(tool, args, result, status=status)
    except Exception:  # noqa: BLE001 - auditoria nunca derruba o Stark
        logger.debug("falha ao registrar acao em stark.db", exc_info=True)


def _tela_tem_segredo() -> bool:
    try:
        from stark import stark_desktop

        return bool(stark_desktop.IS_WINDOWS and stark_desktop.screen_has_secret_field())
    except Exception:  # noqa: BLE001
        return False


def _com_permissao(
    nome: str, func: Callable[..., str], fonte: Callable[[], Mapping[str, Any]]
) -> Callable[..., str]:
    """Embrulha a ferramenta: bloqueada devolve a frase do contrato SEM executar.

    Mantem nome, docstring e assinatura (a SDK do Gemini monta o schema com eles).
    """

    @functools.wraps(func)
    def checar(*args: Any, **kwargs: Any) -> str:
        args_log = _montar_args_log(args, kwargs)
        if not permissoes.permitido(nome, _ler_permissoes(fonte)):
            logger.info("ferramenta bloqueada pelas permissoes: %s", nome)
            msg = permissoes.mensagem_bloqueio(nome)
            _log_acao(nome, args_log, msg, status="denied")
            return msg
        from stark import emergencia

        if emergencia.ferramenta_bloqueada(nome):
            logger.warning("ferramenta barrada por emergencia (Esc 2x): %s", nome)
            _log_acao(nome, args_log, emergencia.MSG_ABORTADO, status="blocked")
            return emergencia.MSG_ABORTADO
        if nome in CLOUD_SCREEN_TOOLS and _tela_tem_segredo():
            logger.warning("ferramenta de tela bloqueada por campo sensivel: %s", nome)
            _log_acao(nome, args_log, _MSG_TELA_SEGREDO, status="blocked")
            return _MSG_TELA_SEGREDO
        try:
            resultado = func(*args, **kwargs)
        except Exception as erro:
            _log_acao(nome, args_log, _redact(f"{type(erro).__name__}: {erro}"), status="error")
            raise
        seguro = _redact(resultado) if isinstance(resultado, str) else resultado
        _log_acao(nome, args_log, _sanitizar_para_log(seguro), status="ok")
        return seguro

    return checar


class ToolRegistry:
    """Monta as ferramentas, embrulha cada uma com ``safe_tool`` e entrega a lista fechada."""

    def __init__(
        self,
        settings: Settings,
        confirm: Callable[[str, str], bool] | None = None,
        permissoes_atuais: Callable[[], Mapping[str, Any]] | None = None,
    ) -> None:
        """Cria o registro.

        Args:
            settings: configuracoes do Stark (pasta do projeto e tempos limite).
            confirm: confirmacao manual (titulo, mensagem) -> bool; None usa a janela do Windows.
            permissoes_atuais: funcao que devolve as permissoes de AGORA (chamada a cada
                ferramenta); None le o preferencias.json. Erro = tudo desligado.
        """
        self._settings = settings
        self._permissoes_atuais = permissoes_atuais or _permissoes_salvas
        # O log apaga o valor exato das chaves em uso, qualquer que seja o formato delas.
        segredos = [
            s
            for s in (
                settings.api_key,
                settings.elevenlabs_api_key,
                settings.groq_api_key,
                settings.openrouter_api_key,
                settings.openai_api_key,
                settings.anthropic_api_key,
                settings.email_senha_app,
                getattr(settings, "render_token", ""),
                os.getenv("OMNIROUTE_API_KEY", ""),
                os.getenv("STARK_API_KEY", ""),
            )
            if isinstance(s, str) and s.strip()
        ]
        if segredos:
            registrar_segredos(*segredos)
        # A pasta de dados do usuario guarda as chaves (.env): nenhuma acao mexe nela.
        # "Outros discos" e conferido no PathGuard a cada caminho: as ferramentas de arquivo
        # (de hoje e as novas) herdam a regra sem mudar nada nelas.
        self._guard = PathGuard(
            settings.project_root,
            extra_protected=[_pasta_usuario()],
            outros_drives=self._outros_drives,
        )
        self._apps = AppTools()
        files = FileTools(
            self._guard, confirm=confirm, confirm_timeout_s=confirm_timeout_for(settings)
        )
        tempo = TempoTools()
        providers: tuple[Any, ...] = (
            SystemTools(),
            self._apps,
            WebTools(),
            YouTubeTools(self._settings),
            GeralTools(self._settings, self._guard),
            MemoriaTools(),
            FinancasTools(self._settings),
            tempo,
            InternetTools(self._settings),
            UtilTools(self._settings, self._guard),
            AlexaTools(),
            AgendaTools(self._settings),
            AparelhosTools(self._settings),
            TradutorTools(),
            DiversaoTools(),
            ControleTools(),
            NovidadesTools(
                self._settings,
                abrir_app=self._apps.open_app,
                iniciar_pomodoro=tempo.iniciar_pomodoro,
            ),
            ExtrasTools(self._settings, self._guard),
            ObsidianTools(self._guard, self._permissoes_atuais),
            files,
            OfficeTools(self._guard),
            OtimizacaoTools(),
            OuvirPcTools(),
        )

        self._tools: dict[str, Callable[..., str]] = {}
        for provider in providers:
            for name in provider.TOOL_NAMES:
                if name in self._tools:
                    raise ValueError(f"ferramenta duplicada: {name}")
                self._tools[name] = _com_permissao(
                    name, safe_tool(getattr(provider, name)), self._permissoes_atuais
                )
        from stark import emergencia

        emergencia.iniciar_monitor()
        logger.info("ferramentas registradas: %s", ", ".join(self._tools))

    def _outros_drives(self) -> bool:
        return permissoes.outros_drives(_ler_permissoes(self._permissoes_atuais))

    def permissoes(self) -> dict[str, Any]:
        """Permissoes valendo agora (completas; erro = tudo desligado)."""
        return _ler_permissoes(self._permissoes_atuais)

    @property
    def functions(self) -> list[Callable[..., str]]:
        """Funcoes embrulhadas, na ordem: system, apps, web, youtube, files."""
        return list(self._tools.values())

    @property
    def names(self) -> list[str]:
        """Nomes das ferramentas, na mesma ordem de ``functions``."""
        return list(self._tools)

    def get(self, name: str) -> Callable[..., str] | None:
        """Devolve a ferramenta embrulhada pelo nome, ou None se nao existir.

        Args:
            name: nome da ferramenta (ex.: "create_folder").
        """
        return self._tools.get(name)

    def timeout_for(self, name: str, settings: Settings) -> float:
        """Tempo limite (segundos) para executar a ferramenta.

        Args:
            name: nome da ferramenta.
            settings: configuracoes com ``tool_timeout_s`` e ``delete_timeout_s``.
        """
        return settings.delete_timeout_s if name in SLOW_TOOLS else settings.tool_timeout_s

    @property
    def guard(self) -> PathGuard:
        """Guarda de caminhos compartilhado (pastas do usuario e pastas protegidas)."""
        return self._guard

    @property
    def app_names(self) -> list[str]:
        """Nomes falados dos apps conhecidos (para o prompt de sistema)."""
        return self._apps.app_names