"""Ferramentas do modo voz para ouvir o audio do PC (ao vivo e pontual via Whisper)."""

from __future__ import annotations

import logging

logger = logging.getLogger(__name__)


class OuvirPcTools:
    """Expoe escuta ao vivo (mixada no stream) e transcricao pontual (WASAPI loopback)."""

    TOOL_NAMES: tuple[str, ...] = ("ouvir_pc", "configurar_ouvir_pc_ao_vivo")

    def configurar_ouvir_pc_ao_vivo(self, ativo: bool, volume_pc: float = 0.5) -> str:
        """Liga ou desliga a escuta em tempo real do audio do PC misturado com o microfone.

        Use quando o usuario pedir para ouvir o PC ao vivo / junto com ele / ao mesmo tempo,
        ativar ou desativar o modo ouvir PC, ou ajustar o volume do som do PC ouvido.

        Args:
            ativo: True para ligar a escuta ao vivo do PC; False para desligar.
            volume_pc: peso do som do PC na mixagem (0.1 a 1.0, ou 10 a 100%). Padrao 0.5.
        """
        try:
            from stark import pc_audio

            estado = pc_audio.definir_estado(bool(ativo), volume_pc=volume_pc)
        except Exception as exc:  # noqa: BLE001
            logger.exception("falha ao configurar ouvir_pc ao vivo")
            return f"Não consegui alterar o modo ouvir PC ao vivo ({exc})."

        pct = int(round(float(estado["volume_pc"]) * 100))
        if estado["ativo"]:
            return (
                f"Modo ouvir PC ao vivo LIGADO (volume do PC em {pct}%). "
                "A partir de agora vou ouvir você e o som do computador ao mesmo tempo, "
                "silenciando o loopback enquanto eu falo para evitar eco."
            )
        return "Modo ouvir PC ao vivo DESLIGADO. Voltei a ouvir apenas o seu microfone."

    def ouvir_pc(self, segundos: int = 8) -> str:
        """Grava e transcreve localmente (Whisper) um trecho pontual do audio do PC.

        Use quando o usuario pedir especificamente para gravar ou transcrever um trecho
        do video/musica ou quando o modo ouvir PC ao vivo estiver desligado.

        Args:
            segundos: duracao da gravacao em segundos (padrao 8, entre 3 e 20).
        """
        try:
            dur = max(3, min(20, int(segundos)))
        except (TypeError, ValueError):
            dur = 8

        try:
            from stark.skills.ouvir_pc import ouvir_pc as _ouvir_pc

            res = _ouvir_pc(segundos=dur)
        except Exception as exc:  # noqa: BLE001
            logger.exception("falha ao executar ferramenta ouvir_pc")
            return f"Não consegui ouvir o áudio do PC agora ({exc})."

        janela = str(res.get("janela") or "").strip() or "desconhecida"
        disp = str(res.get("dispositivo") or "").strip() or "loopback WASAPI"
        transcricao = str(res.get("transcricao") or "").strip()
        return (
            f"Janela ativa: {janela}\n"
            f"Dispositivo: {disp}\n"
            f"Áudio ouvido do PC ({dur}s): {transcricao}"
        )
