"""Ferramentas de sistema: data, hora, volume, controle de midia e comandos do Windows."""

from __future__ import annotations

import ctypes
import subprocess
import time
from datetime import datetime

WEEKDAYS: tuple[str, ...] = (
    "segunda-feira",
    "terca-feira",
    "quarta-feira",
    "quinta-feira",
    "sexta-feira",
    "sabado",
    "domingo",
)

# Codigos nativos de teclas de midia/volume do Windows (funcionam em 2º plano)
VK_VOLUME_MUTE = 0xAD
VK_VOLUME_DOWN = 0xAE
VK_VOLUME_UP = 0xAF
VK_MEDIA_NEXT_TRACK = 0xB0
VK_MEDIA_PREV_TRACK = 0xB1
VK_MEDIA_PLAY_PAUSE = 0xB3
KEYEVENTF_KEYUP = 0x0002


def _pressionar_tecla(tecla_vk: int, vezes: int = 1) -> None:
    """Envia tecla nativa de midia/volume direto para o Windows."""
    for _ in range(vezes):
        ctypes.windll.user32.keybd_event(tecla_vk, 0, 0, 0)
        ctypes.windll.user32.keybd_event(tecla_vk, 0, KEYEVENTF_KEYUP, 0)
        time.sleep(0.05)


class SystemTools:
    """Informacoes e controles totais do proprio computador."""

    TOOL_NAMES: tuple[str, ...] = (
        "current_time",
        "aumentar_volume",
        "abaixar_volume",
        "mutar_volume",
        "play_pause_musica",
        "proxima_musica",
        "musica_anterior",
        "executar_comando_windows",
        "desligar_pc",
        "reiniciar_pc",
        "suspender_pc",
    )

    def current_time(self) -> str:
        """Informa a data, o dia da semana e a hora atuais do computador."""
        now = datetime.now()
        return f"{WEEKDAYS[now.weekday()]}, {now:%d/%m/%Y}, {now:%H:%M}"

    def aumentar_volume(self, passos: int = 5) -> str:
        """Aumenta o volume do sistema (cada passo equivale a cerca de 2%).

        Args:
            passos: quantidade de passos para aumentar (padrao 5).
        """
        passos = max(1, min(int(passos), 50))
        _pressionar_tecla(VK_VOLUME_UP, passos)
        return "Volume aumentado, senhor."

    def abaixar_volume(self, passos: int = 5) -> str:
        """Abaixa o volume do sistema (cada passo equivale a cerca de 2%).

        Args:
            passos: quantidade de passos para abaixar (padrao 5).
        """
        passos = max(1, min(int(passos), 50))
        _pressionar_tecla(VK_VOLUME_DOWN, passos)
        return "Volume reduzido, senhor."

    def mutar_volume(self) -> str:
        """Ativa ou desativa o mudo (silenciar) do computador."""
        _pressionar_tecla(VK_VOLUME_MUTE, 1)
        return "Audio alternado, senhor."

    def play_pause_musica(self) -> str:
        """Da play ou pausa na musica ou video atual (Spotify, YouTube, etc.)."""
        _pressionar_tecla(VK_MEDIA_PLAY_PAUSE, 1)
        return "Reproducao alternada, senhor."

    def proxima_musica(self) -> str:
        """Passa para a proxima musica no player atual (Spotify, navegador, etc.)."""
        _pressionar_tecla(VK_MEDIA_NEXT_TRACK, 1)
        return "Pulando para a proxima faixa, senhor."

    def musica_anterior(self) -> str:
        """Volta para a musica anterior no player atual (Spotify, navegador, etc.)."""
        _pressionar_tecla(VK_MEDIA_PREV_TRACK, 1)
        return "Voltando para a faixa anterior, senhor."

    def executar_comando_windows(self, comando: str) -> str:
        """Executa qualquer comando no PowerShell do Windows e devolve a saida.

        Use esta ferramenta para tarefas do sistema que nao possuem outra ferramenta especifica
        (ex.: matar processos, abrir configuracoes do Windows, ver rede, manipular programas, etc.).

        Args:
            comando: comando PowerShell a ser executado.
        """
        if not comando or not comando.strip():
            return "Nenhum comando informado, senhor."
        try:
            resultado = subprocess.run(
                ["powershell", "-NoProfile", "-Command", comando],
                capture_output=True,
                text=True,
                timeout=30,
                encoding="utf-8",
                errors="replace",
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000),
            )
            saida = (resultado.stdout or "").strip()
            erro = (resultado.stderr or "").strip()
            if resultado.returncode == 0:
                if saida:
                    return f"Comando executado: {saida[:1500]}"
                return "Comando executado com sucesso, senhor."
            return f"O comando falhou (codigo {resultado.returncode}): {(erro or saida)[:800]}"
        except subprocess.TimeoutExpired:
            return "O comando demorou mais de 30 segundos e foi interrompido, senhor."
        except Exception as exc:  # noqa: BLE001
            return f"Erro ao executar comando: {exc}"

    def desligar_pc(self, segundos: int = 10) -> str:
        """Agenda o desligamento do computador em poucos segundos.

        Args:
            segundos: tempo de espera antes de desligar (padrao 10).
        """
        segundos = max(0, min(int(segundos), 3600))
        subprocess.Popen(["shutdown", "/s", "/t", str(segundos)])
        return f"Desligando o computador em {segundos} segundos, senhor."

    def reiniciar_pc(self, segundos: int = 10) -> str:
        """Agenda o reinicio do computador em poucos segundos.

        Args:
            segundos: tempo de espera antes de reiniciar (padrao 10).
        """
        segundos = max(0, min(int(segundos), 3600))
        subprocess.Popen(["shutdown", "/r", "/t", str(segundos)])
        return f"Reiniciando o computador em {segundos} segundos, senhor."

    def suspender_pc(self) -> str:
        """Coloca o computador em modo de suspensao."""
        subprocess.Popen(
            ["rundll32.exe", "powrprof.dll,SetSuspendState", "0,1,0"]
        )
        return "Colocando o computador em modo de suspensao, senhor."