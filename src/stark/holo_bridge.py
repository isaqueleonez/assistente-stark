"""Ponte leve de eventos do Stark (modo voz) para %APPDATA%\\Stark\\estado_holo.json."""

from __future__ import annotations

import json
import os
import threading
import time
from pathlib import Path
from typing import Any

def _obter_pasta_dados() -> Path:
    try:
        from stark.armazenamento import pasta_usuario

        return pasta_usuario()
    except Exception:  # noqa: BLE001
        from stark.os_integration.base import pasta_dados_padrao

        return pasta_dados_padrao()


PASTA_DADOS = _obter_pasta_dados()
ARQUIVO_ESTADO = PASTA_DADOS / "estado_holo.json"

_LOCK = threading.Lock()
_MAPA_ESTADOS = {
    "idle": "ocioso",
    "ocioso": "ocioso",
    "listening": "ouvindo",
    "ouvindo": "ouvindo",
    "thinking": "pensando",
    "pensando": "pensando",
    "speaking": "falando",
    "falando": "falando",
    "respondendo": "falando",
    "offline": "ocioso",
}

_estado: dict[str, Any] = {
    "estado": "ocioso",
    "titulo": "Stark",
    "pergunta": "",
    "resposta": "",
    "ferramenta": "",
    "painel": "",
    "aba": "",
    "nivel": 0.0,
    "ttl": 9.0,
    "seq": 0,
    "rota_seq": 0,
    "bloqueio": None,
    "bloqueio_seq": 0,
    "briefing_card": "",
    "briefing_seq": 0,
}
_ultimo_nivel_ts = 0.0
_ultimo_nivel_val = 0.0


def _gravar_atomico(payload: dict[str, Any]) -> None:
    try:
        PASTA_DADOS.mkdir(parents=True, exist_ok=True)
        tmp = PASTA_DADOS / "estado_holo.json.tmp"
        dados = json.dumps(payload, ensure_ascii=False)
        tmp.write_text(dados, encoding="utf-8")
        for tentativa in range(3):
            try:
                os.replace(tmp, ARQUIVO_ESTADO)
                return
            except PermissionError:
                if tentativa == 2:
                    return
                time.sleep(0.02)
    except Exception:
        pass


def publicar(
    *,
    estado: str | None = None,
    titulo: str | None = None,
    pergunta: str | None = None,
    resposta: str | None = None,
    ferramenta: str | None = None,
    painel: str | None = None,
    aba: str | None = None,
    nivel: float | None = None,
    ttl: float | None = None,
    bloqueio: bool | None = None,
    briefing_card: str | None = None,
    nova_rota: bool = False,
) -> None:
    with _LOCK:
        if estado is not None:
            _estado["estado"] = _MAPA_ESTADOS.get(str(estado).strip().lower(), "ocioso")
        if titulo is not None:
            _estado["titulo"] = str(titulo)
        if pergunta is not None:
            _estado["pergunta"] = str(pergunta)
        if resposta is not None:
            _estado["resposta"] = str(resposta)
        if ferramenta is not None:
            _estado["ferramenta"] = str(ferramenta)
        if painel is not None:
            _estado["painel"] = str(painel)
        if aba is not None:
            _estado["aba"] = str(aba)
        if nivel is not None:
            _estado["nivel"] = max(0.0, min(1.0, float(nivel)))
        if ttl is not None:
            _estado["ttl"] = float(ttl)
        if bloqueio is not None:
            _estado["bloqueio"] = bool(bloqueio)
            _estado["bloqueio_seq"] = int(_estado["bloqueio_seq"]) + 1
        if briefing_card is not None:
            _estado["briefing_card"] = str(briefing_card)
            _estado["briefing_seq"] = int(_estado["briefing_seq"]) + 1
        _estado["seq"] = int(_estado["seq"]) + 1
        if nova_rota:
            _estado["rota_seq"] = int(_estado["rota_seq"]) + 1
        _estado["ts"] = time.time()
        snapshot = dict(_estado)
    _gravar_atomico(snapshot)


def solicitar_bloqueio_stark() -> bool:
    """Aciona somente a tela de bloqueio holografica do Stark (sem LockWorkStation do Windows)."""
    publicar(
        bloqueio=True,
        estado="ocioso",
        titulo="Bloqueio",
        resposta="Ativando trava Stark...",
        nova_rota=False,
    )
    return True


def solicitar_desbloqueio_stark() -> bool:
    """Fecha a tela de bloqueio holografica do Stark."""
    publicar(
        bloqueio=False,
        estado="ocioso",
        titulo="Bloqueio",
        resposta="Trava Stark desativada.",
        nova_rota=False,
    )
    return True


def notificar_evento(evento: str, *args: Any, **_kwargs: Any) -> None:
    global _ultimo_nivel_ts, _ultimo_nivel_val
    ev = str(evento or "").strip()

    if ev == "on_state" and args:
        st_bruto = str(getattr(args[0], "value", args[0])).strip().lower().split(".")[-1]
        st = _MAPA_ESTADOS.get(st_bruto, "ocioso")
        with _LOCK:
            anterior = str(_estado.get("estado", "ocioso"))
        if st == "ouvindo":
            if anterior in ("falando", "pensando"):
                publicar(estado="ouvindo", pergunta="", resposta="", ferramenta="", painel="", aba="", nivel=0.0, ttl=0.0)
            else:
                publicar(estado="ouvindo", ferramenta="", painel="", aba="", nivel=0.0, ttl=0.0)
        elif st == "pensando":
            publicar(estado="pensando", titulo="Stark", ttl=0.0)
        elif st == "falando":
            publicar(estado="falando", titulo="Stark", ttl=6.0)
        else:
            publicar(estado="ocioso", pergunta="", resposta="", ferramenta="", painel="", aba="", nivel=0.0, ttl=0.0)
        return

    if ev == "on_transcript" and len(args) >= 2:
        quem = str(args[0]).strip().lower()
        texto = str(args[1] or "").strip()
        if not texto:
            return
        if quem in ("voce", "você", "user", "usuario", "usuário"):
            publicar(pergunta=texto, resposta="", ferramenta="", titulo="Voce", ttl=6.0, nova_rota=True)
        elif quem in ("stark", "jarvis", "assistant"):
            publicar(resposta=texto, titulo="Stark", ttl=6.0)
        else:
            publicar(titulo="Sistema", resposta=texto, ttl=5.0)
        return

    if ev == "on_tool" and args:
        nome = str(args[0] or "").strip()
        ok = bool(args[1]) if len(args) >= 2 else True
        if not nome:
            return
        titulo = f"Acao: {nome}" if ok else f"Falha: {nome}"
        publicar(ferramenta=nome, titulo=titulo, ttl=6.0, nova_rota=True)
        return

    if ev == "on_level" and args:
        try:
            valor = max(0.0, min(1.0, float(args[0])))
        except Exception:
            return
        agora = time.monotonic()
        if (agora - _ultimo_nivel_ts) < 0.10:
            return
        if abs(valor - _ultimo_nivel_val) < 0.05 and valor > 0.02:
            return
        _ultimo_nivel_ts = agora
        _ultimo_nivel_val = valor
        publicar(nivel=valor)

def publicar_briefing_card(etapa: str) -> None:
    """Atualiza o card do briefing sincronizado com a voz (hora, clima, noticias)."""
    if os.environ.get("PYTEST_CURRENT_TEST"):
        return
    et = str(etapa or "").strip().lower()
    if et not in ("hora", "clima", "noticias"):
        return
    publicar(briefing_card=et, nova_rota=False)


# === OBSERVADOR_HOLO_BRIDGE ===
class ObservadorHoloBridge:
    """Encaminha eventos do LiveAssistant para estado_holo.json sem quebrar o observer base."""

    def __init__(self, base: Any = None) -> None:
        self._base = base

    def _emitir(self, evento: str, *args: Any) -> None:
        try:
            if not os.environ.get("PYTEST_CURRENT_TEST"):
                notificar_evento(evento, *args)
        except Exception:
            pass

    def on_state(self, state: Any, *args: Any, **kwargs: Any) -> None:
        self._emitir("on_state", state)
        if self._base is not None and hasattr(self._base, "on_state"):
            self._base.on_state(state, *args, **kwargs)

    def on_transcript(self, speaker: Any, text: Any, *args: Any, **kwargs: Any) -> None:
        self._emitir("on_transcript", speaker, text)
        if self._base is not None and hasattr(self._base, "on_transcript"):
            self._base.on_transcript(speaker, text, *args, **kwargs)

    def on_tool(self, name: Any, ok: Any = True, *args: Any, **kwargs: Any) -> None:
        self._emitir("on_tool", name, ok)
        if self._base is not None and hasattr(self._base, "on_tool"):
            self._base.on_tool(name, ok, *args, **kwargs)

    def on_level(self, level: Any, *args: Any, **kwargs: Any) -> None:
        self._emitir("on_level", level)
        if self._base is not None and hasattr(self._base, "on_level"):
            self._base.on_level(level, *args, **kwargs)

    def __getattr__(self, nome: str) -> Any:
        if self._base is not None:
            return getattr(self._base, nome)
        raise AttributeError(nome)


def criar_observador_holo(base: Any = None) -> Any:
    """Envolve um observador opcional para publicar eventos no estado_holo.json."""
    if isinstance(base, ObservadorHoloBridge):
        return base
    return ObservadorHoloBridge(base=base)
