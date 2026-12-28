"""Cliente do servidor Render para o Stark (rota POST /conversar)."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any

import httpx

if TYPE_CHECKING:
    from stark.config import Settings
    from stark.tools import ToolRegistry

logger = logging.getLogger(__name__)

RENDER_URL_PADRAO = "https://stark-ai-4o27.onrender.com"
RENDER_TIMEOUT_S = 60.0
EXIT_WORDS = ("sair", "exit")

TIMEOUT_MESSAGE = (
    "O servidor no Render demorou para responder (talvez esteja acordando). "
    "Tente novamente em alguns segundos, senhor."
)
CONNECT_MESSAGE = (
    "Não consegui conectar ao servidor no Render. "
    "Verifique sua internet ou STARK_RENDER_URL, senhor."
)
AUTH_MESSAGE = (
    "O servidor no Render recusou a autorização. "
    "Verifique STARK_RENDER_TOKEN, senhor."
)
GENERIC_MESSAGE = "Senhor, tive um problema ao falar com o servidor no Render. Pode repetir?"


def url_endpoint_render(url_base: str) -> str:
    """Normaliza a URL base e devolve o endpoint completo ``.../conversar``."""
    base = (url_base or RENDER_URL_PADRAO).strip().strip("\"'").rstrip("/")
    if base.lower().endswith("/index.html"):
        base = base[: -len("/index.html")].rstrip("/")
    if base.lower().endswith("/conversar"):
        return base
    return f"{base}/conversar"


def enviar_mensagem_render(
    texto: str,
    url_base: str,
    *,
    origem: str = "pc",
    token: str = "",
    timeout_s: float = RENDER_TIMEOUT_S,
    cliente: httpx.Client | None = None,
) -> str:
    """Envia uma mensagem de texto para ``POST /conversar`` no servidor Render."""
    endpoint = url_endpoint_render(url_base)
    headers = {
        "Content-Type": "application/json",
        "Accept": "application/json",
    }
    token_limpo = token.strip()
    if token_limpo:
        headers["Authorization"] = f"Bearer {token_limpo}"

    payload = {"texto": texto, "origem": origem}
    if cliente is not None:
        resposta = cliente.post(endpoint, json=payload, headers=headers, timeout=timeout_s)
    else:
        resposta = httpx.post(endpoint, json=payload, headers=headers, timeout=timeout_s)

    if resposta.status_code in (401, 403):
        raise PermissionError(f"Render HTTP {resposta.status_code}")
    resposta.raise_for_status()

    dados = resposta.json()
    if not isinstance(dados, dict) or not isinstance(dados.get("resposta"), str):
        raise ValueError("resposta inesperada do servidor Render")
    return dados["resposta"].strip() or "Feito, senhor."


class RenderTextAssistant:
    """Chat por texto no terminal conectado ao servidor Render."""

    def __init__(
        self,
        settings: Settings,
        registry: ToolRegistry | None = None,
        *,
        observer: Any = None,
    ) -> None:
        self.settings = settings
        self.url_base = settings.render_url or RENDER_URL_PADRAO
        self.endpoint = url_endpoint_render(self.url_base)
        self.token = settings.render_token
        self.timeout_s = settings.render_timeout_s
        self.registry = registry
        self.observer = observer
        self._client = httpx.Client(timeout=self.timeout_s)
        self._roteador = None
        if registry is not None:
            from stark.render_tools import RoteadorLocal

            self._roteador = RoteadorLocal(settings, registry, observer=observer)

    def _emitir_estado(self, estado: str) -> None:
        if self.observer is not None and hasattr(self.observer, "on_state"):
            try:
                self.observer.on_state(estado)
            except Exception:  # noqa: BLE001 - falha no observer nao trava o chat
                pass

    def _emitir_fala(self, quem: str, texto: str) -> None:
        if self.observer is not None and hasattr(self.observer, "on_transcript"):
            try:
                self.observer.on_transcript(quem, texto)
            except Exception:  # noqa: BLE001
                pass

    def ask(self, text: str) -> str:
        """Executa comando local quando aplicavel; senao envia ao servidor Render."""
        self._emitir_fala("user", text)
        self._emitir_estado("thinking")
        try:
            limpo = text.strip()
            if limpo.lower().startswith("/ia "):
                texto_envio = limpo[4:].strip()
                if not texto_envio:
                    return "Digite a mensagem depois de /ia, senhor."
                text = texto_envio
            elif self._roteador is not None:
                local = self._roteador.tentar_executar(limpo)
                if local is not None:
                    self._emitir_fala("assistant", local)
                    return local
            from stark import fake_demo as _fd

            if _fd.esta_ativo():
                resposta = _fd.simular_chat_render(text)
                self._emitir_fala("assistant", resposta)
                return resposta

            resposta = enviar_mensagem_render(
                text,
                self.url_base,
                origem="pc",
                token=self.token,
                timeout_s=self.timeout_s,
                cliente=self._client,
            )
            from stark.roteador_inteligente import filtrar_resposta_render as _filtrar_render

            resposta = _filtrar_render(resposta)
            self._emitir_fala("assistant", resposta)
            return resposta
        except httpx.TimeoutException:
            logger.warning("timeout ao consultar servidor Render")
            return TIMEOUT_MESSAGE
        except httpx.ConnectError:
            logger.warning("falha de conexao com servidor Render")
            return CONNECT_MESSAGE
        except PermissionError:
            logger.error("servidor Render recusou autorizacao")
            return AUTH_MESSAGE
        except httpx.HTTPStatusError as erro:
            codigo = erro.response.status_code
            logger.warning("servidor Render respondeu HTTP %s", codigo)
            return f"O servidor no Render respondeu HTTP {codigo}, senhor."
        except Exception:  # noqa: BLE001
            logger.exception("falha ao consultar servidor Render")
            return GENERIC_MESSAGE
        finally:
            self._emitir_estado("idle")

    def close(self) -> None:
        """Fecha o cliente HTTP subjacente."""
        try:
            self._client.close()
        except Exception:  # noqa: BLE001
            pass

    def run(self) -> None:
        """REPL no terminal: 'Voce:' / 'Stark:'; linha vazia e ignorada; 'sair' encerra."""
        extra = " | comandos locais ativos" if self._roteador is not None else ""
        print(f"Stark pronto (Render: {self.endpoint}{extra}). Digite 'menu' ou 'sair'.")
        try:
            while True:
                try:
                    text = input("Voce: ").strip()
                except EOFError:
                    break
                if not text:
                    continue
                if text.lower() in EXIT_WORDS:
                    break
                print("Stark:", self.ask(text))
        finally:
            self.close()
