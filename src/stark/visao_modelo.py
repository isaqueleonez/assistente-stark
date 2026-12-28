"""Selecao de modelo, leitura de .env e fallback inteligente para chamadas de visao."""

from __future__ import annotations

import logging
import os
import threading
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

# Ordem calibrada no benchmark real 1920x1080 (28/12/2026):
# - gemini-3.5-flash-lite: ~7.4s | erro 1.3px | HIGH=True  | label preenchido
# - gemini-3.5-flash:      ~15.7s | erro 0.2px | HIGH=True
# - gemini-3.6-flash:      ~15.3s | erro 0.2px | HIGH=False
# (gemini-3.8-flash=503, gemini-3.7-flash=504, gemini-2.5-pro=404.)
CADEIA_PADRAO_VISAO: tuple[str, ...] = (
    "gemini-3.5-flash-lite",
    "gemini-3.5-flash",
    "gemini-3.6-flash",
)
CADEIA_PRECISAO_VISAO: tuple[str, ...] = (
    "gemini-3.5-flash",
    "gemini-3.6-flash",
    "gemini-3.5-flash-lite",
)
TIMEOUT_VISAO_MS = 22_000

_lock = threading.Lock()
_modelos_sem_mr: set[str] = set()
_env_cache: dict[str, str] | None = None


def _carregar_dotenv() -> dict[str, str]:
    global _env_cache
    with _lock:
        if _env_cache is not None:
            return _env_cache
    dados: dict[str, str] = {}
    candidatos = [
        Path.cwd() / ".env",
        Path(__file__).resolve().parents[2] / ".env",
    ]
    for arq in candidatos:
        if not arq.is_file():
            continue
        try:
            from stark.config import dotenv_values

            lido = dotenv_values(arq)
            for k, v in lido.items():
                ks = str(k).strip()
                vs = str(v or "").strip()
                if ks and ks not in dados:
                    dados[ks] = vs
            continue
        except Exception:  # noqa: BLE001
            pass
        for linha in arq.read_text(encoding="utf-8", errors="replace").splitlines():
            s = linha.strip()
            if not s or s.startswith("#") or "=" not in s:
                continue
            if s.startswith("export "):
                s = s[7:].strip()
            k, v = s.split("=", 1)
            k = k.strip()
            v = v.strip()
            if len(v) >= 2 and v[0] == v[-1] and v[0] in ("'", '"'):
                v = v[1:-1]
            if k and k not in dados:
                dados[k] = v
    with _lock:
        _env_cache = dados
    return dados


def env_visao(nome: str, padrao: str = "") -> str:
    """Le variavel do ambiente com fallback para o .env do projeto."""
    val = os.getenv(nome, "").strip()
    if val:
        return val
    return _carregar_dotenv().get(nome, "").strip() or padrao


def cadeia_modelos(
    modelo_padrao: str | None = None,
    *,
    priorizar_precisao: bool = False,
) -> list[str]:
    """Monta lista ordenada sem duplicatas para chamadas de visao."""
    lista: list[str] = []

    def _add(nome: str | None) -> None:
        n = str(nome or "").strip()
        if n and n not in lista:
            lista.append(n)

    csv_override = env_visao("STARK_VISION_MODELS")
    if csv_override:
        for item in csv_override.split(","):
            _add(item)
    _add(env_visao("STARK_VISION_MODEL"))

    base = CADEIA_PRECISAO_VISAO if priorizar_precisao else CADEIA_PADRAO_VISAO
    for m in base:
        _add(m)
    _add(modelo_padrao)
    return lista


def modelo_sem_mr(modelo: str) -> bool:
    with _lock:
        return modelo in _modelos_sem_mr


def marcar_sem_mr(modelo: str) -> None:
    with _lock:
        _modelos_sem_mr.add(modelo)


def _parece_erro_mr(exc: Exception) -> bool:
    msg = str(exc).lower()
    if any(t in msg for t in ("503", "504", "429", "404", "deadline", "unavailable", "quota", "not found")):
        return False
    return any(
        t in msg
        for t in ("media_resolution", "mediaresolution", "invalid_argument", "invalid argument", "not supported", "unsupported")
    )


def gerar_conteudo_visao(
    cliente: Any,
    contents: list[Any],
    *,
    modelos: list[str],
    config_base: dict[str, Any] | None = None,
    usar_high: bool = True,
) -> tuple[Any, str]:
    """Executa generate_content com cache de MEDIA_RESOLUTION_HIGH e fallback."""
    from google.genai import types as genai_types

    cfg_fields = getattr(genai_types.GenerateContentConfig, "model_fields", {})
    mr_enum = getattr(genai_types, "MediaResolution", None)
    mr_high = getattr(mr_enum, "MEDIA_RESOLUTION_HIGH", None) if mr_enum is not None else None
    sdk_suporta_mr = bool(usar_high and mr_high is not None and "media_resolution" in cfg_fields)

    ultimo_erro: Exception | None = None
    for mod in modelos:
        tentar_mr = sdk_suporta_mr and not modelo_sem_mr(mod)
        kw = dict(config_base or {})
        if tentar_mr:
            kw["media_resolution"] = mr_high
        try:
            resp = cliente.models.generate_content(
                model=mod,
                contents=contents,
                config=genai_types.GenerateContentConfig(**kw),
            )
            return resp, mod
        except Exception as exc:  # noqa: BLE001
            if tentar_mr and _parece_erro_mr(exc):
                marcar_sem_mr(mod)
                logger.debug("modelo %s rejeitou MEDIA_RESOLUTION_HIGH; repetindo sem ele", mod)
                kw.pop("media_resolution", None)
                try:
                    resp = cliente.models.generate_content(
                        model=mod,
                        contents=contents,
                        config=genai_types.GenerateContentConfig(**kw),
                    )
                    return resp, mod
                except Exception as exc2:  # noqa: BLE001
                    ultimo_erro = exc2
                    logger.warning("visao falhou em %s (sem MR): %s", mod, exc2)
                    continue
            ultimo_erro = exc
            logger.warning("visao falhou em %s: %s", mod, exc)

    if ultimo_erro is not None:
        raise ultimo_erro
    raise RuntimeError("Nenhum modelo de visao configurado.")
