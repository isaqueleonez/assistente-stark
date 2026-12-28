"""Provedores de IA de TEXTO do Stark (a voz continua sendo o Gemini Live).

As ferramentas de texto (resumir, traduzir, roteiros, ideias...) podem usar o
provedor escolhido em ``Settings.provedor_texto`` com a chave do proprio usuario:
Gemini, Render, Groq e OpenRouter (gratis), Ollama/OmniRoute (locais, sem chave
obrigatoria) ou OpenAI e Anthropic (pagos). ``Settings.modelo_texto`` vazio usa o
modelo padrao do provedor.

Regra de reserva (fallback): ``gerar_texto`` tenta o provedor escolhido; se ele
falhar e nao for o Gemini, tenta o Gemini UMA vez (e gratis e a chave ja existe
para a voz). Opcionalmente, com ``STARK_OLLAMA_FALLBACK=1`` (e sem transporte
de teste), tenta o Ollama local por ultimo. Nunca cai silenciosamente para outro
provedor PAGO. Se tudo falhar, devolve ``None`` e quem chama decide a mensagem
para o usuario.

Seguranca: chave e prompt NUNCA vao para o log (so o nome do provedor e o
status/classe do erro), e o prompt e redigido via ``stark_safety.redact`` antes
de ir para qualquer provedor externo/gateway.
"""

from __future__ import annotations

import logging
import os
import re
import threading
import time
from typing import TYPE_CHECKING, Any

import httpx
from google import genai
from google.genai import types

from stark import armazenamento

if TYPE_CHECKING:
    from stark.config import Settings

logger = logging.getLogger(__name__)

TIMEOUT_S = 20.0
LOCAL_CONNECT_TIMEOUT_S = 1.5
GEMINI_TIMEOUT_MS = 12_000
COOLDOWN_S = 30.0

_THINK_BLOCK_RE = re.compile(r"<think>[\s\S]*?</think>", re.IGNORECASE)
_YES_ENV: frozenset[str] = frozenset({"1", "true", "sim", "on", "yes"})

_cooldown_lock = threading.Lock()
_cooldown_ate: dict[str, float] = {}

# Catalogo ordenado (a ordem e a que a janela mostra): id -> dados do provedor.
# modelo_padrao "" (Gemini) significa "usa Settings.text_model".
PROVEDORES: dict[str, dict[str, Any]] = {
    "gemini": {
        "nome": "Google Gemini",
        "tipo": "gratis",
        "modelo_padrao": "",
        "descricao": "O padrão do Stark. Grátis e já usa a sua chave do Google.",
        "onde_pegar": "Google AI Studio (aistudio.google.com/apikey)",
        "precisa_chave": True,
    },
    "render": {
        "nome": "Servidor Render (central)",
        "tipo": "gratis",
        "modelo_padrao": "POST /conversar",
        "descricao": "Usa o seu servidor central no Render, sem chave do Google no PC.",
        "onde_pegar": "STARK_RENDER_URL (padrão já embutido no Stark).",
        "precisa_chave": False,
    },
    "groq": {
        "nome": "Groq",
        "tipo": "gratis",
        "modelo_padrao": "openai/gpt-oss-120b",
        "descricao": "Grátis e muito rápido, com modelos abertos fortes.",
        "onde_pegar": "Console da Groq (console.groq.com/keys)",
        "precisa_chave": True,
    },
    "openrouter": {
        "nome": "OpenRouter",
        "tipo": "gratis",
        "modelo_padrao": "openrouter/free",
        "descricao": "Grátis: usa um modelo gratuito disponível no momento.",
        "onde_pegar": "OpenRouter (openrouter.ai/keys)",
        "precisa_chave": True,
    },
    "ollama": {
        "nome": "Ollama (no seu PC)",
        "tipo": "local",
        "modelo_padrao": "qwen2.5:3b",
        "descricao": "Roda no seu computador, sem chave e sem internet. Precisa do Ollama aberto.",
        "onde_pegar": "Instale o Ollama (ollama.com) e baixe um modelo (ollama pull qwen2.5:3b)",
        "precisa_chave": False,
    },
    "omniroute": {
        "nome": "OmniRoute (gateway local)",
        "tipo": "local",
        "modelo_padrao": "stark-free",
        "descricao": "Gateway local compatível com OpenAI (OMNIROUTE_URL / OMNIROUTE_MODELS).",
        "onde_pegar": "Rode o gateway local na porta 20128 ou defina OMNIROUTE_URL.",
        "precisa_chave": False,
    },
    "openai": {
        "nome": "OpenAI (ChatGPT)",
        "tipo": "pago",
        "modelo_padrao": "gpt-5-mini",
        "descricao": "Pago por uso, com a sua chave da OpenAI.",
        "onde_pegar": "Plataforma da OpenAI (platform.openai.com/api-keys)",
        "precisa_chave": True,
    },
    "anthropic": {
        "nome": "Anthropic (Claude)",
        "tipo": "pago",
        "modelo_padrao": "claude-sonnet-4-5",
        "descricao": "Pago por uso, com a sua chave da Anthropic.",
        "onde_pegar": "Console da Anthropic (console.anthropic.com)",
        "precisa_chave": True,
    },
}

# Bases compativeis com a API da OpenAI (POST {base}/chat/completions).
_BASES_OPENAI: dict[str, str] = {
    "groq": "https://api.groq.com/openai/v1",
    "openrouter": "https://openrouter.ai/api/v1",
    "openai": "https://api.openai.com/v1",
    "ollama": "http://localhost:11434/v1",
    "omniroute": "http://127.0.0.1:20128/v1",
}
_ANTHROPIC_URL = "https://api.anthropic.com/v1/messages"


def _em_cooldown(provedor: str) -> bool:
    with _cooldown_lock:
        return time.monotonic() < _cooldown_ate.get(provedor, 0.0)


def _marcar_cooldown(provedor: str, segundos: float = COOLDOWN_S) -> None:
    with _cooldown_lock:
        _cooldown_ate[provedor] = time.monotonic() + segundos


def _limpar_cooldown(provedor: str) -> None:
    with _cooldown_lock:
        _cooldown_ate.pop(provedor, None)


def _normalizar_base_openai(url: str) -> str:
    try:
        from stark.stark_engines import normalize_openai_base_url

        return normalize_openai_base_url(url)
    except Exception:  # noqa: BLE001
        limpa = (url or "").strip().rstrip("/")
        if limpa.endswith("/v1/v1"):
            return limpa[:-3]
        if not limpa.endswith("/v1"):
            return f"{limpa}/v1"
        return limpa


def _base_openai(provedor: str) -> str:
    if provedor == "ollama":
        url = os.environ.get("STARK_OLLAMA_URL", "").strip() or _BASES_OPENAI["ollama"]
        return _normalizar_base_openai(url)
    if provedor == "omniroute":
        url = os.environ.get("OMNIROUTE_URL", "").strip() or _BASES_OPENAI["omniroute"]
        return _normalizar_base_openai(url)
    return _BASES_OPENAI[provedor]


def _redact_para_provedor(prompt: str, provedor: str) -> str:
    """Redige segredos antes de enviar para qualquer provedor externo ou gateway."""
    if provedor == "ollama":
        return prompt
    try:
        from stark.stark_safety import redact

        return redact(prompt)
    except Exception:  # noqa: BLE001 - falha no filtro nunca derruba o fluxo
        return prompt


_UM_IA_RE = re.compile(
    r"\b(um)(\s+intelig[eê]ncia\s+artificial)(?:(\s+)(criad|feit|desenvolvid|treinad)o)?\b",
    re.IGNORECASE,
)


def _corrigir_concordancia_ia(texto: str) -> str:
    """Ajusta 'um Inteligência Artificial criado' -> 'uma Inteligência Artificial criada'."""

    def _sub(m: re.Match[str]) -> str:
        raw_um = m.group(1)
        um = "UMA" if raw_um.isupper() else ("Uma" if raw_um[0].isupper() else "uma")
        ia = m.group(2)
        if m.group(4):
            adj = m.group(4)
            sufixo = "A" if adj.isupper() else "a"
            return f"{um}{ia}{m.group(3)}{adj}{sufixo}"
        return f"{um}{ia}"

    return _UM_IA_RE.sub(_sub, texto)


def _limpar_resposta(texto: str) -> str:
    """Remove blocos <think>...</think>, aplica a persona do Stark e ajusta concordancia."""
    limpo = _THINK_BLOCK_RE.sub("", texto or "")
    try:
        from stark.stark_engines import apply_persona

        limpo = apply_persona(limpo)
    except Exception:  # noqa: BLE001
        pass
    return _corrigir_concordancia_ia(limpo).strip()


def _timeout_para(provedor: str) -> httpx.Timeout:
    if provedor in ("ollama", "omniroute"):
        return httpx.Timeout(TIMEOUT_S, connect=LOCAL_CONNECT_TIMEOUT_S)
    return httpx.Timeout(TIMEOUT_S)


def _chave(settings: Settings, provedor: str) -> str:
    """A chave guardada para o provedor ("" se nao tem / nao precisa)."""
    return {
        "gemini": settings.api_key,
        "render": settings.render_token,
        "groq": settings.groq_api_key,
        "openrouter": settings.openrouter_api_key,
        "openai": settings.openai_api_key,
        "anthropic": settings.anthropic_api_key,
        "omniroute": os.environ.get("OMNIROUTE_API_KEY", "") or os.environ.get("STARK_API_KEY", ""),
    }.get(provedor, "")


def chave_configurada(settings: Settings, provedor: str) -> bool:
    """True quando da para usar o provedor (Ollama/OmniRoute nao precisam de chave)."""
    dados = PROVEDORES.get(provedor)
    if dados is None:
        return False
    if provedor == "render":
        return bool(_render_url(settings))
    if not dados["precisa_chave"]:
        return True
    return bool(_chave(settings, provedor).strip())


def _modelo(settings: Settings, provedor: str) -> str:
    """Modelo a usar: o escolhido (so vale p/ o provedor atual) ou o padrao."""
    escolhido = settings.modelo_texto.strip() if provedor == settings.provedor_texto else ""
    if escolhido:
        return escolhido
    if provedor == "omniroute":
        env_models = os.environ.get("OMNIROUTE_MODELS", "").strip()
        if env_models:
            return env_models.split(",", 1)[0].strip()
    padrao = str(PROVEDORES[provedor]["modelo_padrao"])
    return padrao or settings.text_model


def _gerar_gemini(
    settings: Settings,
    prompt: str,
    modelo: str = "",
    *,
    ignorar_cooldown: bool = False,
) -> str | None:
    """Uma pergunta ao Gemini, com reserva em ``text_fallback_model``; erro = None."""
    if not settings.api_key.strip():
        return None
    if not ignorar_cooldown and _em_cooldown("gemini"):
        return None

    primario = (modelo or settings.text_model).strip()
    reserva = (getattr(settings, "text_fallback_model", "") or "").strip()
    candidatos = [primario]
    if reserva and reserva != primario:
        candidatos.append(reserva)

    prompt_seguro = _redact_para_provedor(prompt, "gemini")
    try:
        cliente = genai.Client(
            api_key=settings.api_key,
            http_options=types.HttpOptions(
                timeout=GEMINI_TIMEOUT_MS,
                retry_options=types.HttpRetryOptions(attempts=1),
            ),
        )
    except Exception as erro:  # noqa: BLE001
        logger.warning("provedor gemini falhou ao iniciar (%s)", type(erro).__name__)
        if not ignorar_cooldown:
            _marcar_cooldown("gemini")
        return None

    for idx, nome_modelo in enumerate(candidatos):
        try:
            resposta = cliente.models.generate_content(model=nome_modelo, contents=prompt_seguro)
            texto = _limpar_resposta(resposta.text or "")
            if texto:
                _limpar_cooldown("gemini")
                return texto
        except Exception as erro:  # noqa: BLE001 - provedor nunca levanta; quem chama decide
            codigo = getattr(erro, "code", None)
            logger.warning(
                "provedor gemini falhou no modelo %s (%s%s)",
                idx + 1,
                type(erro).__name__,
                f" HTTP {codigo}" if isinstance(codigo, int) else "",
            )
            # Nao insiste no modelo reserva em erro de chave ou requisicao invalida.
            if codigo in (400, 401, 403):
                break

    if not ignorar_cooldown:
        _marcar_cooldown("gemini")
    return None


def _post_json(
    provedor: str,
    url: str,
    headers: dict[str, str],
    corpo: dict[str, Any],
    transporte: httpx.BaseTransport | None,
) -> dict[str, Any] | None:
    """POST JSON; qualquer erro (rede, HTTP, JSON invalido) vira None."""
    try:
        with httpx.Client(transport=transporte, timeout=_timeout_para(provedor)) as cliente:
            resposta = cliente.post(url, headers=headers, json=corpo)
        if resposta.status_code != 200:
            logger.warning("provedor %s respondeu HTTP %s", provedor, resposta.status_code)
            return None
        dados = resposta.json()
        return dados if isinstance(dados, dict) else None
    except Exception as erro:  # noqa: BLE001 - sem logar chave/prompt/corpo
        logger.warning("provedor %s falhou (%s)", provedor, type(erro).__name__)
        return None


def _gerar_compativel_openai(
    settings: Settings,
    provedor: str,
    prompt: str,
    transporte: httpx.BaseTransport | None,
) -> str | None:
    """Groq/OpenRouter/OpenAI/Ollama/OmniRoute: POST {base}/chat/completions."""
    chave = _chave(settings, provedor).strip()
    if PROVEDORES[provedor]["precisa_chave"] and not chave:
        return None

    headers: dict[str, str] = {}
    if chave:
        headers["Authorization"] = f"Bearer {chave}"
    elif provedor == "ollama":
        headers["Authorization"] = "Bearer ollama"  # Ollama ignora a chave

    corpo: dict[str, Any] = {
        "model": _modelo(settings, provedor),
        "messages": [{"role": "user", "content": _redact_para_provedor(prompt, provedor)}],
    }
    if provedor == "omniroute":
        reasoning = os.environ.get("OMNIROUTE_REASONING", "").strip()
        if reasoning:
            corpo["reasoning_effort"] = reasoning

    dados = _post_json(
        provedor,
        f"{_base_openai(provedor)}/chat/completions",
        headers,
        corpo,
        transporte,
    )
    if dados is None:
        return None
    try:
        texto = dados["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError):
        logger.warning("provedor %s devolveu resposta inesperada", provedor)
        return None
    if not isinstance(texto, str):
        return None
    return _limpar_resposta(texto) or None


def _gerar_anthropic(
    settings: Settings, prompt: str, transporte: httpx.BaseTransport | None
) -> str | None:
    """Claude: POST /v1/messages; a resposta vem em content[].text."""
    chave = settings.anthropic_api_key.strip()
    if not chave:
        return None
    dados = _post_json(
        "anthropic",
        _ANTHROPIC_URL,
        {"x-api-key": chave, "anthropic-version": "2023-06-01"},
        {
            "model": _modelo(settings, "anthropic"),
            "max_tokens": 1024,
            "messages": [{"role": "user", "content": _redact_para_provedor(prompt, "anthropic")}],
        },
        transporte,
    )
    if dados is None:
        return None
    blocos = dados.get("content")
    if not isinstance(blocos, list):
        logger.warning("provedor anthropic devolveu resposta inesperada")
        return None
    texto = "".join(
        str(bloco.get("text", ""))
        for bloco in blocos
        if isinstance(bloco, dict) and bloco.get("type") == "text"
    )
    return _limpar_resposta(texto) or None


def _render_url(settings: Settings) -> str:
    """URL base efetiva do servidor Render (usa a padrao se vazia)."""
    from stark.render_client import RENDER_URL_PADRAO

    return (settings.render_url or "").strip() or RENDER_URL_PADRAO


def _gerar_render(
    settings: Settings, prompt: str, transporte: httpx.BaseTransport | None = None
) -> str | None:
    """Servidor Render: POST /conversar reaproveitando render_client."""
    from stark.render_client import RENDER_TIMEOUT_S, enviar_mensagem_render

    url_base = _render_url(settings)
    timeout_s = settings.render_timeout_s or RENDER_TIMEOUT_S
    prompt_seguro = _redact_para_provedor(prompt, "render")
    try:
        if transporte is not None:
            with httpx.Client(transport=transporte, timeout=timeout_s) as cliente:
                resposta = enviar_mensagem_render(
                    prompt_seguro,
                    url_base,
                    origem="pc",
                    token=settings.render_token,
                    timeout_s=timeout_s,
                    cliente=cliente,
                )
        else:
            resposta = enviar_mensagem_render(
                prompt_seguro,
                url_base,
                origem="pc",
                token=settings.render_token,
                timeout_s=timeout_s,
            )
    except Exception as erro:  # noqa: BLE001 - provedor nunca levanta; sem logar prompt/token
        logger.warning("provedor render falhou (%s)", type(erro).__name__)
        return None
    return _limpar_resposta(resposta) or None if isinstance(resposta, str) else None


def _gerar_um(
    settings: Settings,
    provedor: str,
    prompt: str,
    transporte: httpx.BaseTransport | None,
    *,
    ignorar_cooldown: bool = False,
) -> str | None:
    """Gera com UM provedor, sem reserva (usado no teste e na tentativa principal)."""
    usar_cooldown = transporte is None and not ignorar_cooldown
    if usar_cooldown and _em_cooldown(provedor):
        return None

    if provedor == "gemini":
        return _gerar_gemini(
            settings,
            prompt,
            _modelo(settings, "gemini"),
            ignorar_cooldown=not usar_cooldown,
        )
    if provedor == "render":
        texto = _gerar_render(settings, prompt, transporte)
    elif provedor in _BASES_OPENAI:
        texto = _gerar_compativel_openai(settings, provedor, prompt, transporte)
    elif provedor == "anthropic":
        texto = _gerar_anthropic(settings, prompt, transporte)
    else:
        return None

    if usar_cooldown:
        if texto is None:
            _marcar_cooldown(provedor)
        else:
            _limpar_cooldown(provedor)
    elif texto is not None:
        _limpar_cooldown(provedor)
    return texto


def _ollama_fallback_ativo() -> bool:
    return os.environ.get("STARK_OLLAMA_FALLBACK", "").strip().lower() in _YES_ENV


def gerar_texto(
    settings: Settings, prompt: str, *, transporte: httpx.BaseTransport | None = None
) -> str | None:
    """Gera texto com o provedor escolhido em ``settings.provedor_texto``.

    Se o escolhido falhar e nao for o Gemini, tenta o Gemini uma vez (gratis);
    nunca cai para outro provedor pago. Com ``STARK_OLLAMA_FALLBACK=1`` (e sem
    ``transporte`` de teste), tenta o Ollama local por ultimo. Tudo falhando
    (ou sem chave/modelo invalido), devolve None.
    """
    provedor = settings.provedor_texto if settings.provedor_texto in PROVEDORES else "gemini"
    if settings.uses_render and provedor == "gemini":
        provedor = "render"
    texto = _gerar_um(settings, provedor, prompt, transporte)
    if texto is None and provedor != "gemini":
        logger.info("provedor %s falhou; tentando o Gemini (gratis)", provedor)
        texto = _gerar_gemini(
            settings,
            prompt,
            ignorar_cooldown=transporte is not None,
        )  # modelo_texto e do outro provedor
    if (
        texto is None
        and transporte is None
        and provedor != "ollama"
        and _ollama_fallback_ativo()
    ):
        logger.info("nuvem indisponivel; tentando o Ollama local")
        texto = _gerar_um(settings, "ollama", prompt, None)
    return texto


def testar_provedor(
    settings: Settings, provedor: str, *, transporte: httpx.BaseTransport | None = None
) -> tuple[bool, str]:
    """Testa UM provedor com uma geracao curtinha (sem reserva e ignorando cooldown)."""
    dados = PROVEDORES.get(provedor)
    if dados is None:
        return False, "Provedor desconhecido, senhor."
    nome = str(dados["nome"])
    if not chave_configurada(settings, provedor):
        return False, f"Falta a chave do {nome}, senhor. Cole a chave e tente de novo."
    if _gerar_um(settings, provedor, "Diga só: ok", transporte, ignorar_cooldown=True) is None:
        if provedor == "ollama":
            return False, (
                "Não consegui falar com o Ollama, senhor. Confira se ele está "
                "aberto e se o modelo já foi baixado."
            )
        if provedor == "omniroute":
            return False, (
                "Não consegui falar com o OmniRoute, senhor. Confira se o gateway "
                "está aberto em OMNIROUTE_URL."
            )
        if provedor == "render":
            return False, (
                "Não consegui falar com o servidor no Render, senhor. Confira "
                "STARK_RENDER_URL, STARK_RENDER_TOKEN (se houver) e a internet "
                "(ele pode estar acordando)."
            )
        return False, (
            f"Não consegui falar com o {nome}, senhor. Confira a chave, o modelo e a internet."
        )
    return True, f"{nome} funcionando, senhor!"


def catalogo_para_janela(settings: Settings) -> list[dict[str, Any]]:
    """Catalogo seguro para a janela: nunca inclui a chave, so o final dela."""
    catalogo: list[dict[str, Any]] = []
    for provedor, dados in PROVEDORES.items():
        catalogo.append(
            {
                "id": provedor,
                "nome": dados["nome"],
                "tipo": dados["tipo"],
                "descricao": dados["descricao"],
                "onde_pegar": dados["onde_pegar"],
                # Gemini: mostra o modelo de texto atual em vez de "".
                "modelo_padrao": dados["modelo_padrao"] or settings.text_model,
                "precisa_chave": dados["precisa_chave"],
                "configurado": chave_configurada(settings, provedor),
                "chave_final": armazenamento.final_da_chave(_chave(settings, provedor)),
            }
        )
    return catalogo