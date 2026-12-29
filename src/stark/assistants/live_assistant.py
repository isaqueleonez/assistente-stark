"""Stark por voz em tempo real: Gemini Live (ouvido + cerebro + boca numa conexao so).

Use fone de ouvido de preferencia. Ctrl+C encerra.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import os
import queue
import re
import subprocess
import threading
import time
import tkinter as tk
import unicodedata
from pathlib import Path
from typing import TYPE_CHECKING, Any

from google import genai
from google.genai import types

from stark import avisos, memoria, vozes
from stark import camera as modulo_camera
from stark.assistants.audio import MIC_MIME_TYPE, AudioIO
from stark import pc_audio as modulo_pc_audio
from stark.assistants.elevenlabs_voice import ElevenLabsVoice
from stark.assistants.observer import AssistantObserver, NullObserver, pcm_level
from stark.assistants.voice_output import VoiceOutput
from stark.errors import (
    ChaveInvalidaError,
    SemRespostaError,
    dispositivo_do_erro,
    erro_de_autenticacao,
    friendly_message,
    marcar_dispositivo,
    tipo_de_queda,
)
from stark.logging_setup import registrar_segredos
from stark.persona import build_system_prompt

if TYPE_CHECKING:
    from stark.config import Settings
    from stark.tools import ToolRegistry

logger = logging.getLogger(__name__)

_YES_ENV: frozenset[str] = frozenset({"1", "true", "sim", "on", "yes"})

MAX_BACKOFF_S = 15
# Sessao que durou menos que isso nao conta como "voltou": a espera entre tentativas continua
# crescendo (conectar e cair na hora, sem parar, nao pode virar um laco de 2 em 2 s).
SESSAO_ESTAVEL_S = 30.0
# Um pedido do modelo com acoes demais de uma vez (texto injetado num PDF pode pedir 100
# sites ou 100 e-mails) so executa as primeiras; as outras recebem esta resposta.
MAX_ACOES_POR_PEDIDO = 8
MSG_ACOES_DEMAIS = (
    "Ação não executada: foram pedidas ações demais de uma vez. Faça uma de cada vez e só o "
    "que o senhor pediu."
)
TERMINAL_MAX_CHARS = 300  # o terminal mostra so o comeco da acao (read_file traz 20 mil)
ECHO_GAP_S = 0.2  # folga apos a fala para o eco morrer antes de reabrir o microfone
PLAYBACK_SLICE_BYTES = 2_048  # ~42 ms de audio a 24 kHz: o orb pulsa no ritmo da fala
MIC_LEVEL_FACTOR = 0.6  # ao ouvir, o orb reage ao microfone de forma mais discreta
INVALID_KEY_MESSAGE = (
    "O Google recusou a chave (GEMINI_API_KEY): ela está errada, foi apagada ou bloqueada. "
    "Abra o Stark pela janela e troque a chave na engrenagem (aba Chave do Google)."
)
CONNECT_TIMEOUT_S = 15.0  # conectar ao Google nunca espera mais que isso
WATCHDOG_STEP_S = 0.25  # de quanto em quanto tempo o vigia confere o silencio do modelo
AVISO_FOLGA_S = 2.0  # tempo extra, alem da duracao do aviso, antes de desistir de toca-lo
DISCONNECT_NOTICE = "Senhor, perdi a conexão. Tento de novo em {wait} s…"
QUOTA_NOTICE = (
    "Senhor, o Google pediu para esperar um pouco (limite de uso). Tento de novo em {wait} s…"
)
MIC_NOTICE = "Senhor, perdi o acesso ao microfone. Tento de novo em {wait} s…"
SPEAKER_NOTICE = "Senhor, tive um problema com o som. Tento de novo em {wait} s…"
RECONNECT_NOTICE = (
    "(Aviso do sistema: a conexão caiu e voltou. Diga ao senhor em uma frase curta que "
    "teve um problema de conexão, mas já está de volta.)"
)
CAMERA_LIGADA_NOTICE = (
    "(Aviso do sistema: a câmera foi ligada. Você agora recebe imagens dela e consegue "
    "ver o senhor e o que ele mostrar. Não precisa anunciar, a não ser que ele pergunte.)"
)
CAMERA_DESLIGADA_NOTICE = (
    "(Aviso do sistema: a câmera foi desligada. Você não recebe mais imagens e não "
    "consegue ver nada agora.)"
)
TELA_SEGREDO_PAUSADA_NOTICE = (
    "(Aviso do sistema: o envio de quadros da tela foi pausado temporariamente porque um "
    "campo de senha ou segredo está visível. Não descreva a tela antiga como atual.)"
)
TELA_SEGREDO_RETOMADA_NOTICE = (
    "(Aviso do sistema: o campo de senha não está mais visível. O envio de quadros da "
    "tela foi retomado normalmente.)"
)
MSG_TELA_SEGREDO_UI = (
    "Visão da tela pausada temporariamente: detectei um campo de senha visível."
)
MUTE_LIGADO_NOTICE = (
    "(Aviso do sistema: o senhor mutou o microfone no botão da janela. Você não "
    "consegue ouvir nada agora; não finja que ouviu. Ele desmuta no mesmo botão "
    "ou com Ctrl+M.)"
)
MUTE_DESLIGADO_NOTICE = (
    "(Aviso do sistema: o senhor desmutou o microfone. Você voltou a ouvir normalmente.)"
)
MUTE_POLL_S = 0.3  # de quanto em quanto tempo conferir o botao de mute
TEXTO_POLL_S = 0.15  # de quanto em quanto tempo conferir a fila do chat por texto
TEXTO_FILA_MAX = 20  # mensagens de texto esperando a sessao; alem disso, recusa
TRADUTOR_LIGADO_NOTICE = (
    "(Aviso do sistema: o Modo Tradutor foi LIGADO, de {de} para {para}. A partir de "
    "agora traduza TUDO o que ouvir, nos dois sentidos entre esses idiomas, sem "
    "conversar, sem comentar e sem usar ferramentas. So a traducao, em voz alta.)"
)
TRADUTOR_DESLIGADO_NOTICE = (
    "(Aviso do sistema: o Modo Tradutor foi DESLIGADO. Volte a conversar normalmente "
    "como o Stark.)"
)
PC_ECHO_COOLDOWN_S = 0.25
OUVIR_PC_LIGADO_NOTICE = (
    "(Aviso do sistema: Ouvir PC ao vivo foi LIGADO. Voce agora recebe misturado "
    "no mesmo audio em tempo real tanto a voz do senhor quanto o som que sai do "
    "computador (videos, musicas, aulas). Quando o senhor comentar ou perguntar sobre "
    "o que esta a tocar, responda diretamente com base no audio. Enquanto voce fala, "
    "o loopback e silenciado automaticamente para evitar eco.)"
)
OUVIR_PC_DESLIGADO_NOTICE = (
    "(Aviso do sistema: Ouvir PC ao vivo foi DESLIGADO. Voce voltou a receber "
    "apenas o microfone do senhor.)"
)

CRITICO_CONFIRMA_S = 30.0
ACOES_CRITICAS_VOZ: dict[str, str] = {
    "desligar_pc": "desligar o computador",
    "reiniciar_pc": "reiniciar o computador",
    "suspender_pc": "suspender o computador",
}
DESLIGAR_CONFIRMA_NOTICE = (
    "(Aviso do sistema: o senhor pediu para desligar o PC. NÃO desligue ainda. "
    "Pergunte em uma frase curta se ele confirma desligar o computador agora; "
    "se ele confirmar, chame a ferramenta desligar_pc.)"
)
_STARK_DESLIGAR_RE = re.compile(
    r"^(?:ei |oi |ola )?stark desligar(?:\s+(?:o\s+)?(?:pc|computador))?$"
)
_NEGACAO_CRITICA_RE = re.compile(
    r"\b(?:nao|nunca|jamais|cancela|cancelar|para|parar|abortar|espera|deixa|quieto|esquece)\b"
)
_CONFIRMA_CRITICA_RE = re.compile(
    r"\b(?:sim|confirma|confirmar|confirmo|pode desligar|pode reiniciar|"
    r"pode suspender|pode fazer|executa|executar|autorizo|ok)\b"
)
_PREFIXOS_NAO_OK: tuple[str, ...] = (
    "ERRO:",
    "Ação não permitida",
    "Ação não executada",
    "Essa ação está desligada",
    "Por segurança, não enviei",
    "Confirmação necessária",
    "ACESSO BLOQUEADO",
)


def _redact(texto: str) -> str:
    try:
        from stark import stark_safety

        return stark_safety.redact(texto)
    except Exception:  # noqa: BLE001 - filtro nunca derruba o assistente
        return texto


def _parar_piloto() -> None:
    try:
        from stark import stark_pilot

        stop_evt = getattr(stark_pilot, "_STOP", None)
        if stop_evt is not None and hasattr(stop_evt, "set"):
            stop_evt.set()
    except Exception:  # noqa: BLE001
        logger.debug("falha ao sinalizar parada do piloto", exc_info=True)


def _tela_tem_segredo() -> bool:
    try:
        from stark import stark_desktop

        return bool(stark_desktop.IS_WINDOWS and stark_desktop.screen_has_secret_field())
    except Exception:  # noqa: BLE001
        return False


def _normalizar_voz(texto: str) -> str:
    sem_acento = "".join(
        c for c in unicodedata.normalize("NFKD", texto) if not unicodedata.combining(c)
    )
    limpo = re.sub(r"[.,!?;:]+", " ", sem_acento.lower())
    return re.sub(r"\s+", " ", limpo).strip()


def _resultado_ok(result: Any) -> bool:
    texto = str(result)
    if texto.startswith(_PREFIXOS_NAO_OK):
        return False
    try:
        from stark import emergencia

        msg_abort = getattr(emergencia, "MSG_ABORTADO", "")
        if msg_abort and texto == msg_abort:
            return False
    except Exception:  # noqa: BLE001
        pass
    return True


def _digitar_senha_e_enter(senha: str) -> None:
    """Digita a senha de login configurada em STARK_WINDOWS_PIN e pressiona Enter."""
    if not senha:
        return
    time.sleep(1.0)  # aguarda a tela de bloqueio fechar e o foco voltar para a janela ativa
    try:
        import pyautogui  # type: ignore[import-untyped]

        pyautogui.write(senha, interval=0.05)
        pyautogui.press("enter")
    except Exception:  # noqa: BLE001 - fallback nativo do Windows via PowerShell sem interpolar a senha
        ps_cmd = (
            "Add-Type -AssemblyName System.Windows.Forms; "
            "$s = [regex]::Replace($env:STARK_TMP_PIN, '([+^%~(){}\\[\\]])', '{$1}'); "
            "[System.Windows.Forms.SendKeys]::SendWait($s + '{ENTER}')"
        )
        env = os.environ.copy()
        env["STARK_TMP_PIN"] = senha
        subprocess.run(
            ["powershell", "-NoProfile", "-Command", ps_cmd],
            check=False,
            env=env,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )


class TelaBloqueio:
    """Tela de bloqueio própria do Stark (overlay em tela cheia sem Secure Desktop)."""

    def __init__(self) -> None:
        self._root: tk.Tk | None = None
        self._thread: threading.Thread | None = None
        self._ativa = False

    def mostrar(self) -> None:
        if self._ativa:
            return
        self._ativa = True
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def _run(self) -> None:
        try:
            root = tk.Tk()
            self._root = root
            root.title("Stark - Bloqueado")
            root.configure(bg="#05080f")
            root.attributes("-fullscreen", True)
            root.attributes("-topmost", True)
            root.protocol("WM_DELETE_WINDOW", lambda: None)

            frame = tk.Frame(root, bg="#05080f")
            frame.place(relx=0.5, rely=0.5, anchor="center")

            tk.Label(
                frame,
                text="S T A R K",
                font=("Segoe UI", 42, "bold"),
                fg="#38bdf8",
                bg="#05080f",
            ).pack(pady=(0, 12))

            tk.Label(
                frame,
                text="ACESSO BLOQUEADO",
                font=("Segoe UI", 18, "bold"),
                fg="#f87171",
                bg="#05080f",
            ).pack(pady=(0, 8))

            tk.Label(
                frame,
                text='Diga "Stark" ou "Desbloqueia" e informe a senha de autorização.',
                font=("Segoe UI", 13),
                fg="#94a3b8",
                bg="#05080f",
            ).pack()

            root.mainloop()
        except Exception:  # noqa: BLE001
            logger.exception("falha na tela de bloqueio")
        finally:
            self._root = None
            self._ativa = False

    def fechar(self) -> None:
        root = self._root
        if root is not None:
            try:
                root.after(0, root.destroy)
            except Exception:  # noqa: BLE001
                pass
        self._ativa = False


class LiveAssistant:
    """Conversa por voz com o Gemini Live, executando ferramentas da lista fechada."""

    def __init__(
        self,
        settings: Settings,
        registry: ToolRegistry,
        observer: AssistantObserver | None = None,
    ) -> None:
        self.settings = settings
        self.registry = registry
        self.observer: AssistantObserver = observer or NullObserver()
        # O Live (preview) fica na API v1beta; a SDK 3.x usa v1 por padrao e da HTTP 404.
        self.client = genai.Client(
            api_key=settings.api_key,
            http_options=types.HttpOptions(api_version="v1beta"),
        )
        self.config = self._build_config()
        self.audio_queue: asyncio.Queue[bytes] = asyncio.Queue()
        self.voice = VoiceOutput(
            self.audio_queue,
            self.observer,
            self._build_elevenlabs(),
            aviso_elevenlabs=lambda: avisos.pcm_aviso(
                "elevenlabs", avisos.VOZ_RESERVA, self.avisos_dir
            ),
        )
        self.speaking = False  # enquanto ele fala, o microfone nao envia (evita eco)
        self.failures = 0  # quedas seguidas da conexao
        self._conectou_em: float | None = None  # relogio da ultima conexao (sessao estavel?)
        self._tool_tasks: set[asyncio.Task[None]] = set()  # acoes rodando em segundo plano
        self._tarefas_aviso: set[asyncio.Task[None]] = set()  # avisos enviados a sessao
        self._heard_at: float | None = None  # ultima vez que ouviu o senhor (para medir atraso)
        self._answer_logged = False
        self.audio: AudioIO | None = None
        self._pc_audio = modulo_pc_audio.PcLoopbackManager()
        self._pc_cooldown_ate = 0.0
        self._pc_estava_falando = False
        # Tempo limite de resposta: hora (relogio monotonic) em que o silencio do modelo vira
        # queda. None = nao esta esperando resposta. ``_turn_answered``: o modelo ja mandou
        # algo neste turno (transcricao atrasada do senhor nao arma o prazo de novo).
        self._clock = time.monotonic
        self._reply_deadline: float | None = None
        self._turn_answered = False
        self._internet_notice = avisos.LimiteDeAviso(
            avisos.INTERVALO_INTERNET_S, lambda: self._clock()
        )
        self.avisos_dir: Path | None = None  # None = pasta do pacote (testes trocam)
        # Fonte de quadros da camera (GerenciadorCamera, ligado pelo controlador
        # no modo janela). None = sem camera (terminal): so voz, como sempre.
        self._fonte_camera: Any = None
        # Estado do mute (GerenciadorMute, ligado pelo controlador no modo
        # janela). None = sem botao (terminal): microfone sempre aberto.
        self._fonte_mute: Any = None
        # Chat por texto da janela: fila thread-safe (quem enfileira e a thread
        # da janela, via controlador; quem envia e a tarefa _enviar_textos no
        # loop da sessao). Sobrevive a reconexoes: texto digitado com a sessao
        # caindo espera a proxima e vai nela.
        self._textos: queue.Queue[str] = queue.Queue(maxsize=TEXTO_FILA_MAX)
        self._voice_pin = (
            os.getenv("STARK_VOICE_PIN") or os.getenv("JARVIS_VOICE_PIN") or ""
        ).strip().lower()
        self._windows_pin = os.getenv("STARK_WINDOWS_PIN", "")
        self._bloqueio_voz_ativo = (
            os.getenv("STARK_BLOQUEIO_VOZ", "").strip().lower() in _YES_ENV
        )
        pin_segredos = [s for s in (self._voice_pin, self._windows_pin) if s]
        if pin_segredos:
            registrar_segredos(*pin_segredos)
        self._desbloqueado = True
        self._tela_bloqueio = TelaBloqueio()
        # Confirmacao deterministica para desligar/reiniciar/suspender via voz.
        self._turno_id = 0
        self._critico_pendente: tuple[str, float, int] | None = None
        self._critico_autorizado: tuple[str, float] | None = None
        try:
            from stark import emergencia

            emergencia.registrar_callback(self._ao_emergencia)
        except Exception:  # noqa: BLE001
            pass

    def _ao_emergencia(self, motivo: str) -> None:
        self._critico_pendente = None
        self._critico_autorizado = None
        _parar_piloto()
        logger.info("acoes criticas limpas e piloto parado por emergencia: %s", _redact(motivo))

    # -------------------------------------------------------------- configuracao
    def _build_elevenlabs(self) -> ElevenLabsVoice | None:
        """Cria a voz do ElevenLabs se a chave e a voz estiverem no .env."""
        if not self.settings.uses_elevenlabs:
            return None
        return ElevenLabsVoice(
            self.settings.elevenlabs_api_key,
            self.settings.elevenlabs_voice_id,
            self.settings.elevenlabs_model,
        )

    @property
    def voice_label(self) -> str:
        """Descricao curta da voz em uso (para o terminal e o log)."""
        if self.voice.uses_elevenlabs:
            return f"ElevenLabs {self.settings.elevenlabs_model}"
        return f"Google {self.settings.voice}"

    def _build_config(self) -> types.LiveConnectConfig:
        """Monta a configuracao da sessao Live (audio, persona, ferramentas, voz)."""
        system_prompt = build_system_prompt(
            self.registry.guard.user_folders(),
            self.registry.app_names,
            self.settings.user_name,
            modo_youtube=self.settings.modo_youtube,
            memoria=memoria.fatos_para_prompt(),
        )
        perfil = vozes.perfil_por_id(getattr(self.settings, "perfil_voz", ""))
        if perfil is not None:
            # Perfil de voz: o estilo entra aqui (persona.py nao muda). So o
            # jeito de falar; regras, ferramentas e personalidade ficam iguais.
            system_prompt += (
                f'\n\nEstilo de fala (perfil de voz "{perfil["nome"]}"): '
                f"{perfil['estilo']} Siga esse estilo ao falar, sem mudar suas "
                "regras nem deixar de ser o Stark."
            )
        declarations = [
            types.FunctionDeclaration.from_callable(client=self.client, callable=func)
            for func in self.registry.functions
        ]
        for declaration in declarations:
            # Assincrono: enquanto a acao roda, ele continua falando ("Um instante, senhor...").
            declaration.behavior = types.Behavior.NON_BLOCKING
        return types.LiveConnectConfig(
            response_modalities=[types.Modality.AUDIO],
            # Resolucao alta para ler menus, codigos e botoes pequenos com precisao.
            media_resolution=types.MediaResolution.MEDIA_RESOLUTION_HIGH,
            system_instruction=system_prompt,
            tools=[types.Tool(function_declarations=declarations)],
            speech_config=types.SpeechConfig(
                voice_config=types.VoiceConfig(
                    prebuilt_voice_config=types.PrebuiltVoiceConfig(voice_name=self.settings.voice)
                )
            ),
            # Fim da fala: sensibilidade alta + silencio curto = ele responde mais rapido.
            realtime_input_config=types.RealtimeInputConfig(
                automatic_activity_detection=types.AutomaticActivityDetection(
                    end_of_speech_sensitivity=types.EndSensitivity.END_SENSITIVITY_HIGH,
                    silence_duration_ms=self.settings.silence_ms,
                )
            ),
            input_audio_transcription=types.AudioTranscriptionConfig(),
            output_audio_transcription=types.AudioTranscriptionConfig(),
            # conversa longa sem estourar o contexto
            context_window_compression=types.ContextWindowCompressionConfig(
                sliding_window=types.SlidingWindow()
            ),
        )

    def definir_fonte_camera(self, fonte: Any) -> None:
        """Liga a fonte de quadros da camera (``ativa`` + ``quadro_jpeg()``).

        Quem chama e o controlador, no modo janela. A camera so envia quadros
        enquanto estiver ativa (a pessoa ligou no botao); desligada, nada muda.
        """
        self._fonte_camera = fonte

    def definir_fonte_mute(self, fonte: Any) -> None:
        """Liga o estado do mute (``mutado``). Quem chama e o controlador.

        Mutado, o audio do microfone e descartado em vez de enviado; o
        Stark continua falando e a camera nao muda. Desmutar volta a
        ouvir na hora, na mesma sessao.
        """
        self._fonte_mute = fonte

    @property
    def _mutado(self) -> bool:
        fonte = self._fonte_mute
        return bool(fonte is not None and getattr(fonte, "mutado", False))

    # ------------------------------------------------------------------ execucao
    async def run(self) -> None:
        """Loop principal: abre a sessao e reconecta sozinho com backoff se cair.

        Raises:
            ChaveInvalidaError: o Google recusou a chave. Reconectar nao resolve, entao o
                loop para e quem chamou avisa a pessoa (a janela mostra "Atualizar chave").
        """
        self.audio = AudioIO()
        try:
            while True:
                try:
                    await self._session()
                except Exception as error:  # noqa: BLE001 - inclui ExceptionGroup do TaskGroup
                    if erro_de_autenticacao(error):
                        logger.error("o Google recusou a chave; nao vou reconectar")
                        self._notify_optional("on_state", "offline")
                        raise ChaveInvalidaError(INVALID_KEY_MESSAGE) from None
                    try:
                        await self._handle_disconnect(error)
                    except Exception:  # noqa: BLE001 - tratar a queda nunca para o laco
                        logger.exception("falha ao tratar a queda; tento de novo")
                        await asyncio.sleep(1)
        finally:
            _parar_piloto()
            self._critico_pendente = None
            self._critico_autorizado = None
            self._tela_bloqueio.fechar()
            try:
                self.audio.close()
            except Exception:  # noqa: BLE001 - fechar nunca quebra o encerramento
                logger.exception("falha ao fechar o audio")
            try:
                self._pc_audio.fechar()
            except Exception:  # noqa: BLE001
                logger.exception("falha ao fechar o loopback de audio do PC")
            await self.voice.close()

    async def _handle_disconnect(self, error: BaseException) -> None:
        """Registra a queda, avisa (texto e, se for internet, o aviso gravado) e espera o backoff.

        O aviso de internet toca no maximo 1 vez a cada ``avisos.INTERVALO_INTERNET_S``; o
        tempo tocando conta como parte da espera.
        """
        kind = tipo_de_queda(error)
        cause = getattr(error, "exceptions", [error])[0]
        logger.error("sessao caiu (%s): %r", kind, cause)
        conectou, self._conectou_em = self._conectou_em, None
        if conectou is not None and self._clock() - conectou >= SESSAO_ESTAVEL_S:
            self.failures = 0  # a sessao estava boa: recomeca a espera curta
        self.failures += 1
        wait = min(2**self.failures, MAX_BACKOFF_S)
        self._reply_deadline = None
        self._notify_optional("on_state", "offline")
        self._reset_playback()
        self.voice.on_interrupted()
        spent = 0.0
        if kind == "rede":
            spent = await self._warn_internet()
        notice = self._disconnect_notice(kind, error).format(wait=wait)
        _print_safe(f"(Stark: {notice})")
        self._notify_optional("on_transcript", "sistema", notice)
        await asyncio.sleep(max(0.0, wait - spent))

    @staticmethod
    def _disconnect_notice(kind: str, error: BaseException) -> str:
        if kind == "cota":
            return QUOTA_NOTICE
        if kind == "audio":
            return MIC_NOTICE if dispositivo_do_erro(error) == "microfone" else SPEAKER_NOTICE
        return DISCONNECT_NOTICE

    async def _warn_internet(self) -> float:
        """Mostra e toca o aviso de internet (se ja pode de novo). Devolve os segundos gastos."""
        if not self._internet_notice.pode():
            logger.info("aviso de internet ja tocou ha pouco: so reconecto")
            return 0.0
        _print_safe(f"(Stark: {avisos.TEXTO_INTERNET})")
        self._notify_optional("on_transcript", "sistema", avisos.TEXTO_INTERNET)
        pcm = avisos.pcm_aviso("internet", self.settings.voice, self.avisos_dir)
        if pcm is None or self.audio is None:
            return 0.0
        started = self._clock()
        stop = threading.Event()
        try:
            await asyncio.wait_for(
                asyncio.to_thread(self._play_blocking, pcm, stop),
                timeout=avisos.duracao_s(pcm) + AVISO_FOLGA_S,
            )
        except TimeoutError:
            logger.warning("o alto-falante nao tocou o aviso a tempo; sigo reconectando")
        except Exception:  # noqa: BLE001 - sem som: o texto ja esta na tela
            logger.warning("nao consegui tocar o aviso de internet", exc_info=True)
        finally:
            stop.set()  # se a thread ainda estiver tocando, para na proxima fatia
            self._notify_optional("on_level", 0.0)
        return max(0.0, self._clock() - started)

    def _play_blocking(self, pcm: bytes, stop: threading.Event) -> None:
        """Toca um audio inteiro direto no alto-falante (em thread; a sessao esta fora)."""
        audio = self.audio
        if audio is None:
            return
        audio.open_speaker()
        try:
            for start in range(0, len(pcm), PLAYBACK_SLICE_BYTES):
                if stop.is_set():
                    break
                piece = pcm[start : start + PLAYBACK_SLICE_BYTES]
                self._notify_optional("on_level", pcm_level(piece))
                audio.write_speaker(piece)
        finally:
            # Desistimos de esperar (alto-falante preso): a sessao nova pode ja ter reaberto o
            # som; fechar agora tiraria o alto-falante dela. Quem reabre fecha o antigo.
            if not stop.is_set():
                audio.close_speaker()

    def _reset_playback(self) -> None:
        """Esvazia a fila de audio e libera o microfone."""
        self.speaking = False
        self._clear_queue()
        self._notify_optional("on_level", 0.0)

    def _clear_queue(self) -> None:
        while not self.audio_queue.empty():
            self.audio_queue.get_nowait()

    async def _session(self) -> None:
        """Uma sessao Live: conecta (com tempo maximo), avisa se voltou de queda e roda tudo."""
        self._reply_deadline, self._turn_answered = None, False
        async with contextlib.AsyncExitStack() as stack:
            session = await asyncio.wait_for(
                stack.enter_async_context(
                    self.client.aio.live.connect(model=self.settings.live_model, config=self.config)
                ),
                timeout=CONNECT_TIMEOUT_S,
            )
            if self.failures:  # voltou de uma queda: ele mesmo avisa, em voz
                await session.send_client_content(
                    turns=types.Content(role="user", parts=[types.Part(text=RECONNECT_NOTICE)]),
                    turn_complete=True,
                )
                self._arm_reply_deadline()  # texto enviado: espera a resposta dele
                logger.info("reconectado apos %d queda(s)", self.failures)
            else:
                _print_safe(
                    f"Stark ouvindo ({self.settings.live_model}, voz {self.voice_label}). "
                    "Fale! Ctrl+C para sair."
                )
                logger.info("sessao iniciada, voz: %s", self.voice_label)
            self._marcar_conectado()
            self._notify_optional("on_state", "listening")
            try:
                await self._run_tasks(session)
            finally:
                for task in list(self._tool_tasks):  # acoes da sessao que caiu
                    task.cancel()
                for task in list(self._tarefas_aviso):
                    task.cancel()

    def _marcar_conectado(self) -> None:
        """Conectou. O contador de quedas so zera quando a sessao se firma (veja a queda)."""
        self._conectou_em = self._clock()

    async def _run_tasks(self, session: Any) -> None:
        """Roda ouvir, receber, falar e a voz em paralelo ate a sessao cair."""
        async with asyncio.TaskGroup() as tasks:
            tasks.create_task(self._listen(session))
            tasks.create_task(self._receive(session))
            tasks.create_task(self._speak())
            tasks.create_task(self.voice.run())
            tasks.create_task(self._watch_reply())
            tasks.create_task(self._enviar_camera(session))
            tasks.create_task(self._avisar_mute(session))
            tasks.create_task(self._avisar_tradutor(session))
            tasks.create_task(self._avisar_ouvir_pc(session))
            tasks.create_task(self._enviar_textos(session))

    # ------------------------------------------------------- tempo limite de resposta
    def _arm_reply_deadline(self) -> None:
        """O senhor falou (ou mandamos texto): o modelo tem ``resposta_timeout_s`` para reagir."""
        self._reply_deadline = self._clock() + self.settings.resposta_timeout_s

    def _model_replied(self) -> None:
        """Chegou algo do modelo (audio, texto, acao, fim de turno): nao e silencio."""
        self._reply_deadline = None
        self._turn_answered = True

    def _tools_running(self) -> bool:
        return any(not task.done() for task in self._tool_tasks)

    async def _watch_reply(self) -> None:
        """Derruba a sessao (SemRespostaError) se o modelo ficar mudo depois da fala.

        Acao em andamento nao conta como silencio: enquanto ela roda, o prazo e empurrado.
        """
        step = max(0.01, min(WATCHDOG_STEP_S, self.settings.resposta_timeout_s / 4))
        while True:
            await asyncio.sleep(step)
            deadline = self._reply_deadline
            if deadline is None:
                continue
            now = self._clock()
            if self._tools_running():
                self._reply_deadline = now + self.settings.resposta_timeout_s
                continue
            if now >= deadline:
                logger.warning(
                    "o modelo nao respondeu em %.1f s: reconectando",
                    self.settings.resposta_timeout_s,
                )
                raise SemRespostaError("o modelo nao respondeu a tempo")

    def _agendar_aviso_sessao(
        self, session: Any, texto: str, *, turn_complete: bool = True
    ) -> None:
        async def _enviar() -> None:
            try:
                await session.send_client_content(
                    turns=types.Content(role="user", parts=[types.Part(text=texto)]),
                    turn_complete=turn_complete,
                )
            except Exception:  # noqa: BLE001 - sessao caindo: nao deixa erro solto na task
                logger.debug("nao consegui enviar aviso de sistema na sessao", exc_info=True)

        task = asyncio.create_task(_enviar())
        self._tarefas_aviso.add(task)
        task.add_done_callback(self._tarefas_aviso.discard)

    def _atualizar_confirmacao_critica(self, texto_norm: str) -> None:
        """Promove ou cancela confirmacao critica quando a fala e de um turno posterior."""
        pend = self._critico_pendente
        agora = self._clock()
        if self._critico_autorizado is not None and agora > self._critico_autorizado[1]:
            self._critico_autorizado = None
        if pend is None:
            return
        nome, expira_em, turno_criado = pend
        if agora > expira_em:
            self._critico_pendente = None
            return
        if self._turno_id <= turno_criado:
            return
        if _NEGACAO_CRITICA_RE.search(texto_norm):
            self._critico_pendente = None
            self._critico_autorizado = None
            logger.info("acao critica cancelada por voz: %s", nome)
            return
        if _CONFIRMA_CRITICA_RE.search(texto_norm):
            self._critico_pendente = None
            self._critico_autorizado = (nome, agora + CRITICO_CONFIRMA_S)
            logger.info("acao critica confirmada por voz: %s", nome)

    async def _enviar_camera(self, session: Any) -> None:
        """Envia os quadros da camera (~1/s) ou da tela (pausando em campos de senha).

        Sem camera nem tela ligadas, so espera: a voz segue igual. Ligar/desligar
        no meio da sessao avisa o modelo em silencio (sem disparar resposta), para
        ele saber se consegue ver ou nao. Erro ao enviar um quadro nao derruba a
        sessao: quem detecta a queda e o receber/ouvir.
        """
        from stark import visao_tela as modulo_tela

        modo_video = "nenhum"
        tela_pausada_segredo = False
        while True:
            fonte_cam = self._fonte_camera
            cam_ativa = bool(fonte_cam is not None and getattr(fonte_cam, "ativa", False))
            tela_ativa = bool(modulo_tela.fonte_tela.ativa)

            if cam_ativa:
                novo_modo = "camera"
                fonte_atual = fonte_cam
            elif tela_ativa:
                novo_modo = "tela"
                fonte_atual = modulo_tela.fonte_tela
            else:
                novo_modo = "nenhum"
                fonte_atual = None

            if novo_modo != modo_video:
                anterior = modo_video
                modo_video = novo_modo
                tela_pausada_segredo = False
                if novo_modo == "camera":
                    aviso = CAMERA_LIGADA_NOTICE
                elif novo_modo == "tela":
                    aviso = modulo_tela.TELA_LIGADA_NOTICE
                elif anterior == "tela":
                    aviso = modulo_tela.TELA_DESLIGADA_NOTICE
                else:
                    aviso = CAMERA_DESLIGADA_NOTICE
                try:
                    await session.send_client_content(
                        turns=types.Content(role="user", parts=[types.Part(text=aviso)]),
                        turn_complete=False,
                    )
                    logger.info("video na sessao: %s -> %s", anterior, novo_modo)
                except Exception:  # noqa: BLE001 - sessao caindo: as outras tarefas avisam
                    logger.debug("nao consegui avisar troca de video ao modelo", exc_info=True)

            if fonte_atual is not None:
                enviar = True
                if novo_modo == "tela":
                    tem_segredo = await asyncio.to_thread(_tela_tem_segredo)
                    if tem_segredo:
                        enviar = False
                        if not tela_pausada_segredo:
                            tela_pausada_segredo = True
                            logger.warning(
                                "visao da tela pausada: campo de senha ou segredo visivel"
                            )
                            self._notify_optional("on_transcript", "sistema", MSG_TELA_SEGREDO_UI)
                            try:
                                await session.send_client_content(
                                    turns=types.Content(
                                        role="user",
                                        parts=[types.Part(text=TELA_SEGREDO_PAUSADA_NOTICE)],
                                    ),
                                    turn_complete=False,
                                )
                            except Exception:  # noqa: BLE001
                                logger.debug(
                                    "nao consegui avisar pausa por segredo ao modelo",
                                    exc_info=True,
                                )
                    elif tela_pausada_segredo:
                        tela_pausada_segredo = False
                        logger.info("visao da tela retomada: campo sensivel nao esta mais visivel")
                        try:
                            await session.send_client_content(
                                turns=types.Content(
                                    role="user",
                                    parts=[types.Part(text=TELA_SEGREDO_RETOMADA_NOTICE)],
                                ),
                                turn_complete=False,
                            )
                        except Exception:  # noqa: BLE001
                            logger.debug(
                                "nao consegui avisar retomada da tela ao modelo", exc_info=True
                            )

                if enviar:
                    try:
                        if novo_modo == "tela":
                            jpeg = await asyncio.to_thread(fonte_atual.quadro_jpeg)
                        else:
                            jpeg = fonte_atual.quadro_jpeg()
                    except Exception:  # noqa: BLE001 - fonte com problema = sem quadro
                        jpeg = None
                    if jpeg:
                        try:
                            await session.send_realtime_input(
                                video=types.Blob(data=jpeg, mime_type="image/jpeg")
                            )
                        except Exception:  # noqa: BLE001 - quadro perdido nao derruba a voz
                            logger.debug("nao consegui enviar quadro de %s", novo_modo, exc_info=True)

            await asyncio.sleep(modulo_camera.INTERVALO_QUADRO_S)

    async def _avisar_mute(self, session: Any) -> None:
        """Avisa o modelo em silencio quando o microfone e mutado/desmutado.

        Sem o aviso, ele ficaria esperando resposta no silencio sem saber
        por que. ``turn_complete=False``: nao dispara resposta nenhuma.
        Se a sessao ja comeca mutada (voltou da bandeja mutado), avisa uma
        vez logo no inicio.
        """
        mutado = False
        while True:
            atual = self._mutado
            if atual != mutado:
                mutado = atual
                aviso = MUTE_LIGADO_NOTICE if atual else MUTE_DESLIGADO_NOTICE
                try:
                    await session.send_client_content(
                        turns=types.Content(role="user", parts=[types.Part(text=aviso)]),
                        turn_complete=False,
                    )
                    logger.info("microfone %s na sessao", "mutado" if atual else "aberto")
                except Exception:  # noqa: BLE001 - sessao caindo: as outras tarefas avisam
                    logger.debug("nao consegui avisar o mute ao modelo", exc_info=True)
            await asyncio.sleep(MUTE_POLL_S)

    async def _avisar_tradutor(self, session: Any) -> None:
        """Avisa o modelo quando o Modo Tradutor liga/desliga (botao, Ctrl+T ou voz).

        O estado vive em ``stark.tradutor.ESTADO`` (compartilhado com a janela
        e as ferramentas). Ligar dispara uma resposta curta de confirmacao ja
        no modo tradutor; desligar volta a conversa normal.
        """
        from stark import tradutor as modulo_tradutor

        ativo = False
        while True:
            estado = modulo_tradutor.ESTADO.estado()
            atual = bool(estado.get("tradutor_ativo"))
            if atual != ativo:
                ativo = atual
                if atual:
                    aviso = TRADUTOR_LIGADO_NOTICE.format(
                        de=estado.get("tradutor_de") or "português",
                        para=estado.get("tradutor_para") or "inglês",
                    )
                else:
                    aviso = TRADUTOR_DESLIGADO_NOTICE
                try:
                    await session.send_client_content(
                        turns=types.Content(role="user", parts=[types.Part(text=aviso)]),
                        turn_complete=True,
                    )
                    logger.info("modo tradutor %s na sessao", "ligado" if atual else "desligado")
                except Exception:  # noqa: BLE001 - sessao caindo: as outras tarefas avisam
                    logger.debug("nao consegui avisar o tradutor ao modelo", exc_info=True)
            await asyncio.sleep(MUTE_POLL_S)

    async def _avisar_ouvir_pc(self, session: Any) -> None:
        """Avisa o modelo em silencio quando Ouvir PC ao vivo liga/desliga."""
        ativo = False
        while True:
            atual = bool(self._pc_audio.ler_estado().get("ativo"))
            if atual != ativo:
                ativo = atual
                aviso = OUVIR_PC_LIGADO_NOTICE if atual else OUVIR_PC_DESLIGADO_NOTICE
                try:
                    await session.send_client_content(
                        turns=types.Content(role="user", parts=[types.Part(text=aviso)]),
                        turn_complete=False,
                    )
                    logger.info("ouvir pc ao vivo %s na sessao", "ligado" if atual else "desligado")
                except Exception:  # noqa: BLE001 - sessao caindo: as outras tarefas avisam
                    logger.debug("nao consegui avisar estado de ouvir pc ao modelo", exc_info=True)
            await asyncio.sleep(MUTE_POLL_S)

    async def _misturar_audio_pc(self, mic_data: bytes) -> bytes:
        """Mistura o loopback WASAPI ao vivo no microfone quando ativado (com anti-eco)."""
        try:
            estado = self._pc_audio.ler_estado()
            if not estado["ativo"]:
                if self._pc_audio.aberto:
                    await asyncio.to_thread(self._pc_audio.fechar)
                self._pc_estava_falando = False
                return mic_data

            if not self._pc_audio.aberto:
                if self._pc_audio.pode_tentar_abrir():
                    await asyncio.to_thread(self._pc_audio.garantir_aberto)
            elif self._pc_audio.precisa_verificar_dispositivo():
                await asyncio.to_thread(self._pc_audio.garantir_aberto)

            agora = self._clock()
            if self.speaking:
                self._pc_estava_falando = True
                self._pc_cooldown_ate = agora + PC_ECHO_COOLDOWN_S
                self._pc_audio.descartar_buffer()
                return mic_data

            if self._pc_estava_falando:
                self._pc_estava_falando = False
                self._pc_audio.descartar_buffer()
                return mic_data

            if agora < self._pc_cooldown_ate:
                self._pc_audio.descartar_buffer()
                return mic_data

            n_amostras = len(mic_data) // 2
            if n_amostras <= 0:
                return mic_data
            pc_data = self._pc_audio.ler_pcm16k(n_amostras)
            if not pc_data:
                return mic_data
            return modulo_pc_audio.mixar_pcm16(
                mic_data, pc_data, pc_gain=float(estado["volume_pc"])
            )
        except Exception:  # noqa: BLE001 - loopback nunca pode derrubar o microfone
            logger.debug("falha ao misturar audio do PC ao vivo", exc_info=True)
            return mic_data

    # ---------------------------------------------------------------- chat por texto
    def enfileirar_texto(self, texto: object) -> bool:
        """Enfileira uma mensagem digitada na janela para a sessao Live.

        Pode ser chamado de qualquer thread (a da janela). A mensagem vai na
        sessao ativa (ou na proxima, se estiver reconectando) como turno do
        usuario, igual ao aviso de reconexao; a resposta vem falada e em
        legenda, como na conversa por voz.

        Returns:
            True se entrou na fila; False se o texto for vazio/invalido ou a
            fila estiver cheia.
        """
        if not isinstance(texto, str):
            return False
        limpo = texto.strip()
        if not limpo:
            return False
        try:
            self._textos.put_nowait(limpo)
        except queue.Full:
            logger.warning("fila de textos cheia: mensagem nao enfileirada")
            return False
        return True

    async def _enviar_textos(self, session: Any) -> None:
        """Envia as mensagens digitadas na sessao ativa, uma de cada vez.

        Redige segredos antes de mandar para a nuvem e arma o prazo de resposta
        igual a fala ouvida. Se o envio falhar (sessao caindo), a mensagem
        volta para a fila e vai na proxima sessao.
        """
        while True:
            try:
                texto = self._textos.get_nowait()
            except queue.Empty:
                await asyncio.sleep(TEXTO_POLL_S)
                continue
            texto_seguro = _redact(texto)
            try:
                await session.send_client_content(
                    turns=types.Content(role="user", parts=[types.Part(text=texto_seguro)]),
                    turn_complete=True,
                )
            except Exception:  # noqa: BLE001 - sessao caindo: devolve e espera a proxima
                logger.warning(
                    "nao consegui enviar o texto agora; vai na proxima sessao", exc_info=True
                )
                try:
                    self._textos.put_nowait(texto)
                except queue.Full:
                    logger.warning("fila de textos cheia ao devolver a mensagem")
                return
            self._heard_at, self._answer_logged = time.monotonic(), False
            self._turn_answered = False
            self._arm_reply_deadline()  # texto enviado: espera a resposta dele
            logger.info("texto da janela enviado na sessao (%d caracteres)", len(texto_seguro))

    # --------------------------------------------------------------------- tarefas
    async def _listen(self, session: Any) -> None:
        """Le o microfone e envia ao modelo, exceto enquanto o Stark fala (anti-eco)."""
        assert self.audio is not None
        await self._mic_call(self.audio.open_mic)
        try:
            while True:
                data = await self._mic_call(self.audio.read_mic)
                if self._mutado:
                    # Mutado de verdade: o quadro e descartado, nada vai para
                    # a sessao. O microfone continua aberto so para desmutar
                    # voltar a ouvir na hora, sem reiniciar nada.
                    self._notify_optional("on_level", 0.0)
                    continue
                # Sem fone, enquanto ele fala o microfone manda SILENCIO no lugar da sua voz
                # (senao ele ouve a si mesmo). O fluxo nunca para: o detector de fala do
                # Gemini continua acompanhando e reconhece quando o senhor volta a falar.
                if not self.settings.headphones and self.speaking:
                    data = bytes(len(data))
                data = await self._misturar_audio_pc(data)
                if self.settings.headphones or not self.speaking:
                    self._notify_optional("on_level", pcm_level(data) * MIC_LEVEL_FACTOR)
                await session.send_realtime_input(
                    audio=types.Blob(data=data, mime_type=MIC_MIME_TYPE)
                )
        finally:
            try:
                self._pc_audio.fechar()
            except Exception:  # noqa: BLE001
                logger.debug("falha ao fechar o loopback do PC", exc_info=True)
            try:
                self.audio.close_mic()
            except Exception:  # noqa: BLE001 - fechar nunca esconde o erro de verdade
                logger.debug("falha ao fechar o microfone", exc_info=True)

    @staticmethod
    async def _mic_call(func: Any) -> Any:
        """Roda uma chamada do microfone numa thread; erro sai marcado como "microfone"."""
        try:
            return await asyncio.to_thread(func)
        except Exception as error:
            marcar_dispositivo(error, "microfone")
            raise

    async def _receive(self, session: Any) -> None:
        """Recebe audio, transcricoes e pedidos de ferramenta do modelo."""
        user_text, jarvis_text = "", ""
        pin_compacto = self._voice_pin.replace(" ", "")
        while True:
            async for message in session.receive():
                # Cede a vez ao loop: sem isso, mensagens que chegam em rajada seguram a voz
                # (ElevenLabs) e o alto-falante ate o Gemini terminar a resposta inteira.
                await asyncio.sleep(0)
                content = message.server_content
                if content and content.input_transcription and content.input_transcription.text:
                    user_text += content.input_transcription.text
                    texto_norm = _normalizar_voz(user_text)
                    texto_sem_espaco = texto_norm.replace(" ", "")
                    if self._detalhado:
                        logger.info("OUVIDO: %r", _curto(_redact(texto_norm)))

                    self._atualizar_confirmacao_critica(texto_norm)

                    if (
                        self._bloqueio_voz_ativo
                        and self._voice_pin
                        and self._desbloqueado
                        and (
                            "stark bloqueia" in texto_norm
                            or "stark bloquea" in texto_norm
                            or "stark bloquear" in texto_norm
                        )
                    ):
                        self._desbloqueado = False
                        self._tela_bloqueio.mostrar()
                        logger.info("Acesso bloqueado por voz.")
                        user_text = ""
                    elif (
                        not self._desbloqueado
                        and self._voice_pin
                        and (
                            self._voice_pin in texto_norm
                            or (pin_compacto and pin_compacto in texto_sem_espaco)
                        )
                    ):
                        self._desbloqueado = True
                        self._tela_bloqueio.fechar()
                        logger.info("Acesso desbloqueado por voz.")
                        if self._windows_pin:
                            asyncio.create_task(
                                asyncio.to_thread(_digitar_senha_e_enter, self._windows_pin)
                            )
                        self._agendar_aviso_sessao(
                            session,
                            "Senha correta. Diga em voz alta: Acesso desbloqueado. Em que posso ajudar, senhor?",
                            turn_complete=True,
                        )
                        user_text = ""
                    elif not self._desbloqueado and (
                        "stark" in texto_norm
                        or "desbloqueia" in texto_norm
                        or "desbloquea" in texto_norm
                        or "desbloquear" in texto_norm
                    ):
                        self._agendar_aviso_sessao(
                            session,
                            "Acesso bloqueado. Diga em voz alta: Por favor, informe a senha de autorização.",
                            turn_complete=True,
                        )
                        user_text = ""

                    self._heard_at, self._answer_logged = time.monotonic(), False
                    if content.input_transcription.text.strip() and not self._turn_answered:
                        self._arm_reply_deadline()

                if self._from_model(message):
                    self._model_replied()
                if message.data:
                    self.voice.on_model_audio(message.data)
                if message.tool_call:
                    self._notify_optional("on_state", "thinking")
                    # Nao espera a acao terminar: ele segue ouvindo e falando enquanto ela roda.
                    task = asyncio.create_task(self._handle_tool_call(session, message.tool_call))
                    self._tool_tasks.add(task)
                    task.add_done_callback(self._tool_tasks.discard)
                if not content:
                    continue
                if content.output_transcription and content.output_transcription.text:
                    jarvis_text += content.output_transcription.text
                    self.voice.on_model_text(content.output_transcription.text)
                    self._briefing_observar_texto(
                        content.output_transcription.text,
                        len(message.data) if message.data else 0,
                    )
                if content.interrupted:  # o senhor falou por cima: para de tocar
                    logger.info(
                        "interrompido pelo senhor (ouvido ate agora: %r)",
                        _curto(_redact(user_text)),
                    )
                    self._turn_answered = False  # a fala nova dele espera uma resposta nova
                    self._clear_queue()
                    self.voice.on_interrupted()
                    self._briefing_cancelar_sync()
                if content.turn_complete:
                    texto_norm_final = _normalizar_voz(user_text)
                    logger.info("turno completo (fila de audio: %d)", self.audio_queue.qsize())
                    if self._detalhado:
                        logger.info("voce disse: %r", _curto(_redact(user_text)))
                        logger.info("stark disse: %r", _curto(_redact(jarvis_text)))
                    if (
                        self._desbloqueado
                        and self._critico_pendente is None
                        and self._critico_autorizado is None
                        and _STARK_DESLIGAR_RE.match(texto_norm_final)
                    ):
                        self._critico_pendente = (
                            "desligar_pc",
                            self._clock() + CRITICO_CONFIRMA_S,
                            self._turno_id,
                        )
                        logger.info("pedido de desligamento por voz aguardando confirmacao")
                        self._agendar_aviso_sessao(
                            session, DESLIGAR_CONFIRMA_NOTICE, turn_complete=True
                        )
                    self._turno_id += 1
                    self._turn_answered = False
                    self.voice.on_turn_complete()
                    self._print_turn(user_text, jarvis_text)
                    self._notify_turn(user_text, jarvis_text)
                    user_text, jarvis_text = "", ""
            # Uma sessao estranha que termina o receive() sem mensagem nao pode girar sem
            # ceder a vez (congelaria o loop inteiro: microfone, voz e janela).
            await asyncio.sleep(0)

    @staticmethod
    def _from_model(message: Any) -> bool:
        """True se a mensagem e uma reacao do modelo (nao so a transcricao do senhor)."""
        if getattr(message, "tool_call", None) or getattr(message, "tool_call_cancellation", None):
            return True
        content = getattr(message, "server_content", None)
        if content is None:
            return False
        return bool(
            content.model_turn
            or content.output_transcription
            or content.turn_complete
            or content.interrupted
            or content.generation_complete
        )

    async def _speak(self) -> None:
        """Toca o audio da fila; mantem o microfone mudo ate a folga do eco passar."""
        assert self.audio is not None
        await self._speaker_call(self.audio.open_speaker)
        try:
            while True:
                data = await self.audio_queue.get()
                if not self.speaking:
                    self.speaking = True
                    self._notify_optional("on_state", "speaking")
                    self._log_latency()
                await self._play(data)
                if self.audio_queue.empty():
                    await asyncio.sleep(ECHO_GAP_S)
                    self.speaking = not self.audio_queue.empty()
                    if not self.speaking:
                        logger.info("terminou de falar: microfone liberado")
                        self._notify_optional("on_level", 0.0)
                        self._notify_optional("on_state", "listening")
                        self._briefing_ao_terminar_fala()
        finally:
            try:
                self.audio.close_speaker()
            except Exception:  # noqa: BLE001 - fechar nunca esconde o erro de verdade
                logger.debug("falha ao fechar o alto-falante", exc_info=True)

    @staticmethod
    async def _speaker_call(func: Any, *args: Any) -> Any:
        """Roda uma chamada do alto-falante numa thread; erro sai marcado como "alto-falante"."""
        try:
            return await asyncio.to_thread(func, *args)
        except Exception as error:
            marcar_dispositivo(error, "alto-falante")
            raise

    async def _play(self, data: bytes) -> None:
        """Toca um bloco em fatias pequenas, avisando o volume de cada fatia ao observador."""
        assert self.audio is not None
        for start in range(0, len(data), PLAYBACK_SLICE_BYTES):
            piece = data[start : start + PLAYBACK_SLICE_BYTES]
            self._notify_optional("on_level", pcm_level(piece))
            self._briefing_avancar_audio(len(piece))
            await self._speaker_call(self.audio.write_speaker, piece)

    # ---------------------------------------------------------------- ferramentas
    async def _handle_tool_call(self, session: Any, tool_call: types.LiveServerToolCall) -> None:
        """Executa cada acao pedida (em outra thread) e devolve o resultado ao modelo.

        Roda em segundo plano: o modelo ja disse "Um instante, senhor" e, quando o
        resultado chega (WHEN_IDLE), ele fala o resultado assim que terminar a frase atual.
        """
        responses: list[types.FunctionResponse] = []
        for indice, call in enumerate(tool_call.function_calls or []):
            name = call.name or ""
            if indice >= MAX_ACOES_POR_PEDIDO:
                logger.warning("acao %s ignorada: acoes demais no mesmo pedido", name)
                self._notify_tool(name, ok=False)
                result = MSG_ACOES_DEMAIS
            else:
                try:
                    result = await self._execute(name, call.args or {})
                except Exception as error:  # noqa: BLE001 - toda acao pedida recebe resposta
                    logger.exception("falha inesperada ao executar %s", name)
                    result = friendly_message(error)
            _print_safe(_linha_de_acao(name, call.args, result))
            payload_resp: dict[str, Any] = {"result": result}
            if (
                name in ("bom_dia", "rotina_bom_dia", "rotina_boa_noite", "rotina_boa_tarde")
                and not os.environ.get("PYTEST_CURRENT_TEST")
            ):
                self._briefing_log(f"tool={name} len={len(result) if isinstance(result, str) else 0} tem_1={isinstance(result, str) and ('1.' in result)}")
                self._briefing_iniciar_sync(result if isinstance(result, str) else "")
                if isinstance(result, str) and "1." in result:
                    payload_resp["instrucao_fala"] = (
                        "Sempre responda imediatamente em voz alta nesta ordem (mesmo se houver aviso sobre a musica): " "primeiro a saudacao e a hora; "
                        "depois o clima; depois diga 'Manchetes de hoje:' e leia em voz alta "
                        "de 3 a 4 manchetes reais listadas em 'result'; por ultimo, cite "
                        "brevemente os lembretes, se houver."
                    )
            elif (
                name in ("noticias", "manchetes_tecnologia")
                and not os.environ.get("PYTEST_CURRENT_TEST")
                and isinstance(result, str)
                and "1." in result
            ):
                payload_resp["instrucao_fala"] = (
                    "Leia em voz alta para o senhor de 3 a 5 manchetes reais listadas em 'result' "
                    "(fale o titulo de cada uma de forma clara e direta, sem dizer apenas 'essas sao as noticias')."
                )
            responses.append(
                types.FunctionResponse(
                    id=call.id,
                    name=name,
                    response=payload_resp,
                    scheduling=types.FunctionResponseScheduling.WHEN_IDLE,
                )
            )
        try:
            await session.send_tool_response(function_responses=responses)
        except Exception:  # noqa: BLE001 - sessao caiu no meio da acao: so registra
            logger.exception("nao consegui devolver o resultado da acao")

    async def _execute(self, name: str, args: dict[str, Any]) -> str:
        """Executa uma acao da lista fechada numa thread, com tempo maximo. Nunca trava.

        Depois de cada execucao avisa o observador (``on_tool``): ``ok`` e False quando a
        acao nao e permitida, bloqueada, estoura o tempo, levanta erro ou pede confirmacao.
        """
        if not self._desbloqueado:
            self._notify_tool(name, ok=False)
            return (
                "ACESSO BLOQUEADO. Não execute esta ação. "
                "Peça educadamente ao senhor a senha de autorização por voz."
            )
        if name in ACOES_CRITICAS_VOZ:
            agora = self._clock()
            autorizado = self._critico_autorizado
            if autorizado is not None and autorizado[0] == name and agora <= autorizado[1]:
                self._critico_autorizado = None
            else:
                self._critico_pendente = (name, agora + CRITICO_CONFIRMA_S, self._turno_id)
                self._notify_tool(name, ok=False)
                desc = ACOES_CRITICAS_VOZ[name]
                return (
                    f"Confirmação necessária: não executei '{name}' ainda. Pergunte ao senhor "
                    f"se confirma {desc} e só chame novamente depois que ele disser 'sim'."
                )
        try:
            func = self.registry.get(name)
        except Exception:  # noqa: BLE001 - registro com problema = acao recusada
            logger.exception("falha ao procurar a acao %s", name)
            func = None
        if func is None:
            logger.warning("acao nao permitida pedida pelo modelo: %s", name)
            self._notify_tool(name, ok=False)
            return "Ação não permitida."
        inicio = time.monotonic()
        try:
            args = dict(args)
            if self._detalhado:
                logger.info("acao pedida: %s %s", name, _curto(_redact(repr(args)), 200))
            result = await asyncio.wait_for(
                asyncio.to_thread(func, **args),
                timeout=self.registry.timeout_for(name, self.settings),
            )
        except TimeoutError:
            logger.error("acao %s passou do tempo maximo", name)
            self._notify_tool(name, ok=False)
            return friendly_message(TimeoutError())
        except Exception as error:  # noqa: BLE001 - erro vira frase simples para a IA
            logger.exception("acao %s falhou", name)
            self._notify_tool(name, ok=False)
            return friendly_message(error)
        seguro = _redact(result) if isinstance(result, str) else result
        if self._detalhado:
            logger.info(
                "acao %s terminou em %.2f s: %r",
                name,
                time.monotonic() - inicio,
                _curto(str(seguro)),
            )
        self._notify_tool(name, ok=_resultado_ok(seguro))
        return seguro

    @property
    def _detalhado(self) -> bool:
        return bool(getattr(self.settings, "log_detalhado", False))

    # ------------------------------------------------------------------- terminal
    @staticmethod
    def _print_turn(user_text: str, jarvis_text: str) -> None:
        if user_text.strip():
            _print_safe(f"Você: {_redact(user_text.strip())}")
        if jarvis_text.strip():
            _print_safe(f"Stark: {_redact(jarvis_text.strip())}")

    def _log_latency(self) -> None:
        """Registra no log quanto tempo levou da sua fala ate a primeira palavra dele."""
        if self._heard_at is None or self._answer_logged:
            return
        self._answer_logged = True
        delay = time.monotonic() - self._heard_at
        logger.info("atraso ate a resposta: %.2f s (voz: %s)", delay, self.voice_label)
        self._notify_optional("on_latency", delay)

    # ------------------------------------------------------------------ observador
    def _briefing_norm(self, texto: str) -> str:
        import unicodedata

        base = unicodedata.normalize("NFKD", str(texto or "").lower())
        return "".join(c for c in base if not unicodedata.combining(c))

    def _briefing_iniciar_sync(self, resultado: str = "") -> None:
        """Arma a sincronizacao dos cards Hora -> Clima -> Noticias com o audio tocado."""
        import re

        agora = self._clock()
        if (
            getattr(self, "_briefing_sync_ativo", False)
            and getattr(self, "_briefing_ordem_agendada", 0) >= 1
            and (agora - getattr(self, "_briefing_sync_inicio", 0.0)) < 15.0
        ):
            self._briefing_sync_ate = agora + 90.0
            return

        self._briefing_sync_ativo = True
        self._briefing_sync_inicio = agora
        self._briefing_sync_ate = agora + 90.0
        self._briefing_bytes_tocados = 0
        self._briefing_falou_chars = 0
        self._briefing_texto_acum = ""
        self._briefing_ordem_agendada = 0
        self._briefing_ordem_emitida = -1
        self._briefing_marcos: list[tuple[str, int]] = []

        # Extrai palavras-chave das manchetes reais para reconhecer mesmo sem a palavra 'noticias'
        stops = {
            "sobre", "contra", "entre", "depois", "antes", "para", "como", "mais",
            "menos", "agora", "hoje", "ontem", "amanha", "disse", "dizem", "pode",
            "podem", "pelos", "pelas", "nesse", "nessa", "neste", "nesta", "ainda",
            "apenas", "todos", "todas", "muito", "muita", "ponto", "brasil", "globo",
            "horas", "tempo", "chuva", "calor", "clima",
        }
        grupos: list[set[str]] = []
        for linha in str(resultado or "").splitlines():
            ln = linha.strip()
            if re.match(r"^\d+[\.\)]\s+", ln):
                ln_sem_num = re.sub(r"^\d+[\.\)]\s+", "", ln)
                ln_sem_fonte = re.sub(r"\([^)]{1,25}\)\s*$", "", ln_sem_num)
                toks = {
                    t for t in re.findall(r"[a-z0-9]{5,}", self._briefing_norm(ln_sem_fonte))
                    if t not in stops
                }
                if len(toks) >= 2:
                    grupos.append(toks)
        self._briefing_grupos_noticias = grupos

        self._briefing_cidade_norm = ""
        mat_cid = re.search(r"(?:^|\n|\.)\s*em\s+([A-Za-zÀ-ÿ ]{3,32})[,:]", str(resultado or ""), re.IGNORECASE)
        if mat_cid:
            cid = self._briefing_norm(mat_cid.group(1)).strip()
            if cid and cid not in ("voz alta", "instantes", "seguida", "breve"):
                self._briefing_cidade_norm = cid

        self._briefing_emitir("hora")

    def _briefing_cancelar_sync(self) -> None:
        self._briefing_sync_ativo = False
        self._briefing_marcos = []

    def _briefing_ao_terminar_fala(self) -> None:
        if not getattr(self, "_briefing_sync_ativo", False):
            return
        # Nao cancela se acabou de terminar um 'Um instante, senhor' antes de comecar Clima/Noticias
        ordem_ag = getattr(self, "_briefing_ordem_agendada", 0)
        falou = getattr(self, "_briefing_falou_chars", 0)
        decorrido = self._clock() - getattr(self, "_briefing_sync_inicio", 0.0)
        if ordem_ag >= 2 or (ordem_ag >= 1 and falou >= 120) or decorrido >= 22.0:
            self._briefing_sync_ativo = False
            self._briefing_marcos = []

    def _briefing_bytes_na_fila(self) -> int:
        fila = getattr(self, "audio_queue", None)
        buf = getattr(fila, "_queue", None)
        if buf is None:
            return 0
        try:
            return sum(len(x) for x in list(buf) if x)
        except Exception:
            return 0

    def _briefing_log(self, msg: str) -> None:
        try:
            base = (
                Path(os.environ.get("APPDATA") or (Path.home() / "AppData" / "Roaming")) / "Stark"
                if os.name == "nt"
                else Path.home() / ".stark"
            )
            base.mkdir(parents=True, exist_ok=True)
            arq = base / "briefing_sync.log"
            with arq.open("a", encoding="utf-8") as f:
                f.write(f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] {msg}\n")
        except Exception:
            pass

    def _briefing_emitir(self, etapa: str) -> None:
        ordem = {"hora": 0, "clima": 1, "noticias": 2}.get(etapa, -1)
        if ordem < 0 or ordem <= getattr(self, "_briefing_ordem_emitida", -1):
            return
        self._briefing_ordem_emitida = ordem
        try:
            from stark import holo_bridge
            self._briefing_log(f'emitir={etapa} tocados={getattr(self, "_briefing_bytes_tocados", 0)}')
            holo_bridge.publicar_briefing_card(etapa)
        except Exception:
            pass

    def _briefing_agendar(self, etapa: str, bytes_msg: int = 0) -> None:
        ordem = {"hora": 0, "clima": 1, "noticias": 2}.get(etapa, -1)
        if ordem <= getattr(self, "_briefing_ordem_agendada", -1):
            return
        self._briefing_ordem_agendada = ordem
        tocados = int(getattr(self, "_briefing_bytes_tocados", 0))
        pendentes = self._briefing_bytes_na_fila()
        # 24 kHz 16-bit mono = 48.000 bytes/s; antecipa levemente para o card abrir junto da palavra
        antecipacao = min(bytes_msg, 24_000) if bytes_msg > 0 else 14_400
        alvo = tocados + max(0, pendentes - antecipacao)
        self._briefing_log(f"agendar={etapa} tocados={tocados} pend={pendentes} bytes_msg={bytes_msg} alvo={alvo}")
        if alvo <= tocados:
            self._briefing_emitir(etapa)
            return
        marcos = list(getattr(self, "_briefing_marcos", []))
        marcos.append((etapa, alvo))
        marcos.sort(key=lambda item: item[1])
        self._briefing_marcos = marcos

    def _briefing_observar_texto(self, trecho: str, bytes_msg: int = 0) -> None:
        if not getattr(self, "_briefing_sync_ativo", False):
            return
        if self._clock() > getattr(self, "_briefing_sync_ate", 0.0):
            self._briefing_cancelar_sync()
            return
        if not trecho:
            return

        import re

        self._briefing_falou_chars = int(getattr(self, "_briefing_falou_chars", 0)) + len(trecho)
        acum = (getattr(self, "_briefing_texto_acum", "") + trecho)[-400:]
        self._briefing_texto_acum = acum
        janela = self._briefing_norm(acum[-180:])

        ordem_ag = getattr(self, "_briefing_ordem_agendada", 0)

        # 1) Deteccao de Noticias (maior prioridade; nunca volta para hora/clima)
        if ordem_ag < 2:
            achou_not = bool(
                re.search(
                    r"\b(manchete|manchetes|noticia|noticias|jornal|g1|destaque|destaques|"
                    r"principais acontecimentos|principais informacoes|resumo de noticias)\b",
                    janela,
                )
            )
            if not achou_not:
                for grupo in getattr(self, "_briefing_grupos_noticias", []):
                    hits = sum(1 for tok in grupo if re.search(rf"\b{re.escape(tok)}\b", janela))
                    if hits >= 2:
                        achou_not = True
                        break
            if achou_not and re.search(r"nao foi possivel.{0,30}(manchet|notici)", janela):
                achou_not = False
            if achou_not:
                self._briefing_agendar("noticias", bytes_msg)
                return

        # 2) Deteccao de Clima (somente antes de entrar em Noticias)
        if ordem_ag < 1:
            achou_clima = bool(
                re.search(
                    r"\b(clima|temperatura|graus|celsius|sensacao|termica|previsao|chuva|chover|"
                    r"chuvoso|umidade|vento|ventos|ceu|nublado|ensolarado|parcialmente|maxima|"
                    r"minima|abafado|pancadas|calor|frio|sol|o tempo|tempo agora|tempo em|tempo esta)\b",
                    janela,
                )
            )
            cid = getattr(self, "_briefing_cidade_norm", "")
            if not achou_clima and cid and f"em {cid}" in janela:
                achou_clima = True
            if achou_clima:
                self._briefing_agendar("clima", bytes_msg)

    def _briefing_avancar_audio(self, nbytes: int) -> None:
        if not getattr(self, "_briefing_sync_ativo", False) or nbytes <= 0:
            return
        if self._clock() > getattr(self, "_briefing_sync_ate", 0.0):
            self._briefing_cancelar_sync()
            return
        tocados = int(getattr(self, "_briefing_bytes_tocados", 0)) + int(nbytes)
        self._briefing_bytes_tocados = tocados
        marcos = getattr(self, "_briefing_marcos", [])
        while marcos and tocados >= marcos[0][1]:
            etapa, _ = marcos.pop(0)
            self._briefing_emitir(etapa)

    def _notify_tool(self, name: str, ok: bool) -> None:
        """Avisa o observador que uma acao terminou (com ou sem sucesso)."""
        self._notify_optional("on_tool", name, ok)

    def _notify_optional(self, method: str, *args: Any) -> None:
        """Chama um metodo opcional do observador sem nunca derrubar o assistente.

        Observadores antigos podem nao ter ``on_tool``/``on_latency``: nesse caso nada
        acontece. Se o observador levantar erro, ele so vai para o log.
        """
        callback = getattr(self.observer, method, None)
        if callback is None:
            return
        try:
            callback(*args)
        except Exception:  # noqa: BLE001 - a interface nunca pode derrubar o assistente
            logger.debug("observador falhou em %s", method, exc_info=True)

    def _notify_turn(self, user_text: str, jarvis_text: str) -> None:
        """Envia as falas do turno ao observador (ex.: legenda no orb)."""
        if user_text.strip():
            self._notify_optional("on_transcript", "voce", _redact(user_text.strip()))
        if jarvis_text.strip():
            self._notify_optional("on_transcript", "stark", _redact(jarvis_text.strip()))


def _linha_de_acao(name: str, args: Any, result: Any) -> str:
    """Linha curta da acao para o terminal (sem vazar segredos nem textos enormes)."""
    linha = _redact(f"  [ação] {name}({args or ''}) -> {result}")
    if len(linha) > TERMINAL_MAX_CHARS:
        linha = linha[:TERMINAL_MAX_CHARS] + " …(cortado)"
    return linha


def _print_safe(text: str) -> None:
    """``print`` que nunca levanta: console sem UTF-8 (emoji numa fala) ou sem console."""
    try:
        print(text)
    except Exception:  # noqa: BLE001 - o terminal nunca derruba o assistente
        logger.debug("nao consegui escrever no terminal", exc_info=True)


def _curto(texto: str, limite: int = 300) -> str:
    """Encurta um texto para o log (o log detalhado nunca guarda textos enormes)."""
    texto = " ".join(str(texto).split())
    return texto if len(texto) <= limite else texto[:limite] + "…"