"""Parada de emergencia global (Esc 2x) para o assistente-stark.

Usa polling leve via GetAsyncKeyState no Windows (sem dependencias extras) e
bloqueia acoes de controle/sistema no ToolRegistry por alguns segundos apos o
disparo, alem de cancelar overlays e acoes em voo.
"""

from __future__ import annotations

import atexit
import ctypes
import logging
import os
import sys
import threading
import time
from collections.abc import Callable
from typing import Any

logger = logging.getLogger(__name__)

VK_ESCAPE = 0x1B
JANELA_DUPLO_ESC_S = 0.60
INTERVALO_POLL_S = 0.025
COOLDOWN_S = 5.0
DESLIGAR_VISAO_AO_ABORTAR = False

MSG_ABORTADO = (
    "Parada de emergencia acionada (Esc 2x). Acao interrompida por seguranca; "
    "aguarde alguns segundos ou digite 'retomar'."
)

# Ferramentas barradas imediatamente durante a janela de parada de emergencia.
FERRAMENTAS_BLOQUEADAS: frozenset[str] = frozenset(
    {
        # Mouse, teclado e tela
        "digitar_texto",
        "abrir_e_digitar",
        "pressionar_teclas",
        "clicar_mouse",
        "mover_mouse",
        "apontar_na_tela",
        "rolar_pagina",
        # Sistema, shell e energia
        "executar_comando_windows",
        "desligar_pc",
        "reiniciar_pc",
        "suspender_pc",
        "bloquear_tela",
        # Apps e rotinas
        "open_app",
        "close_app",
        "rotina_modo_estudo",
        "rotina_modo_jogo",
        "rotina_boa_noite",
        # Arquivos (gravacao/exclusao) e limpeza
        "delete_to_trash",
        "limpar_temporarios",
        "create_folder",
        "move_or_rename",
        "copy_item",
        "create_text_file",
        "write_word_document",
        # Dispositivos externos
        "acionar_alexa",
        "ligar_pc",
        "abrir_aparelho",
    }
)

_lock = threading.Lock()
_stop_event = threading.Event()
_thread: threading.Thread | None = None
_versao = 0
_abort_until = 0.0
_ultimo_motivo = ""
_callbacks: list[Callable[[str], Any]] = []
_atexit_registrado = False


def registrar_callback(callback: Callable[[str], Any]) -> None:
    """Registra funcao chamada sempre que a parada de emergencia disparar."""
    with _lock:
        if callback not in _callbacks:
            _callbacks.append(callback)


def versao_disparo() -> int:
    """Contador incremental de disparos (permite detectar aborto no meio de uma chamada)."""
    with _lock:
        return _versao


def esta_abortado() -> bool:
    """True enquanto estiver dentro da janela de seguranca apos o disparo."""
    with _lock:
        return time.monotonic() < _abort_until


def foi_abortado_desde(versao_inicial: int) -> bool:
    """True se houve disparo depois de ``versao_inicial`` ou ainda esta em cooldown."""
    with _lock:
        return _versao > versao_inicial or time.monotonic() < _abort_until


def segundos_restantes() -> float:
    """Segundos restantes da trava de emergencia (0.0 se liberado)."""
    with _lock:
        return max(0.0, _abort_until - time.monotonic())


def ultimo_motivo() -> str:
    """Motivo do ultimo disparo."""
    with _lock:
        return _ultimo_motivo


def ferramenta_bloqueada(nome: str) -> bool:
    """True se a ferramenta deve ser barrada agora por causa de parada de emergencia."""
    return nome in FERRAMENTAS_BLOQUEADAS and esta_abortado()


def resetar() -> None:
    """Encerra o cooldown de emergencia imediatamente (mantendo ``_versao``)."""
    global _abort_until, _ultimo_motivo
    with _lock:
        _abort_until = 0.0
        _ultimo_motivo = ""


def _tocar_alerta() -> None:
    if sys.platform != "win32":
        return

    def _beep() -> None:
        try:
            import winsound

            winsound.Beep(520, 120)
        except Exception:  # noqa: BLE001
            try:
                import winsound

                winsound.MessageBeep(winsound.MB_ICONEXCLAMATION)
            except Exception:  # noqa: BLE001
                pass

    threading.Thread(target=_beep, daemon=True, name="stark-emergencia-beep").start()


def acionar(motivo: str = "Esc 2x") -> None:
    """Dispara a parada de emergencia, desliga visao/overlay e chama callbacks."""
    global _versao, _abort_until, _ultimo_motivo
    with _lock:
        _versao += 1
        _abort_until = time.monotonic() + COOLDOWN_S
        _ultimo_motivo = motivo
        cbs = list(_callbacks)

    logger.warning("PARADA DE EMERGENCIA acionada (%s); bloqueio por %.1fs", motivo, COOLDOWN_S)
    _tocar_alerta()

    if DESLIGAR_VISAO_AO_ABORTAR:
        try:
            from stark import visao_tela

            visao_tela.fonte_tela.desligar()
        except Exception:  # noqa: BLE001
            logger.debug("falha ao desligar visao de tela na emergencia", exc_info=True)

    try:
        from stark import overlay_dryrun

        overlay_dryrun.fechar_overlay()
    except Exception:  # noqa: BLE001
        logger.debug("falha ao fechar overlay na emergencia", exc_info=True)

    for cb in cbs:
        try:
            cb(motivo)
        except Exception:  # noqa: BLE001
            logger.debug("callback de emergencia falhou", exc_info=True)


def _loop_monitor() -> None:
    try:
        user32 = ctypes.windll.user32
        user32.GetAsyncKeyState.argtypes = [ctypes.c_int]
        user32.GetAsyncKeyState.restype = ctypes.c_short
    except Exception:  # noqa: BLE001
        logger.debug("GetAsyncKeyState indisponivel; monitor Esc 2x desativado", exc_info=True)
        return

    estava_apertado = False
    ultimo_toque = 0.0

    while not _stop_event.is_set():
        try:
            estado_raw = int(user32.GetAsyncKeyState(VK_ESCAPE))
            apertado = bool(estado_raw & 0x8000)
            agora = time.monotonic()
            if apertado and not estava_apertado:
                if ultimo_toque > 0.0 and (agora - ultimo_toque) <= JANELA_DUPLO_ESC_S:
                    ultimo_toque = 0.0
                    acionar("Esc 2x")
                else:
                    ultimo_toque = agora
            elif not apertado and ultimo_toque > 0.0 and (agora - ultimo_toque) > JANELA_DUPLO_ESC_S:
                ultimo_toque = 0.0
            estava_apertado = apertado
            _stop_event.wait(INTERVALO_POLL_S)
        except Exception:  # noqa: BLE001
            logger.debug("erro transitorio no monitor Esc 2x", exc_info=True)
            _stop_event.wait(0.25)


def iniciar_monitor() -> bool:
    """Inicia a thread de escuta global de Esc 2x (idempotente)."""
    global _thread, _atexit_registrado
    if sys.platform != "win32" or os.getenv("PYTEST_CURRENT_TEST"):
        return False
    with _lock:
        if _thread is not None and _thread.is_alive():
            return True
        _stop_event.clear()
        _thread = threading.Thread(
            target=_loop_monitor,
            daemon=True,
            name="stark-emergencia-esc2x",
        )
        _thread.start()
        if not _atexit_registrado:
            atexit.register(parar_monitor)
            _atexit_registrado = True
    logger.info("monitor de parada de emergencia ativo (Esc 2x em %.2fs)", JANELA_DUPLO_ESC_S)
    return True


def parar_monitor() -> None:
    """Encerra a thread de monitoramento (chamado automaticamente no exit)."""
    _stop_event.set()


def monitor_ativo() -> bool:
    """True se a thread global de Esc 2x estiver rodando."""
    with _lock:
        return _thread is not None and _thread.is_alive()
