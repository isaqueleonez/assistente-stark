"""Stark 100% Local (Voz Natural + Multi-IA + Ações + Memória Obsidian + Ilha com Card)."""

from __future__ import annotations

import asyncio
import ctypes
import datetime
import os
import re
import subprocess
import threading
import time
import tkinter as tk
import urllib.parse
import webbrowser
from typing import Any

import edge_tts
import pyautogui
import pygame
import requests
import speech_recognition as sr
from cerebro_local import buscar_memorias_obsidian, salvar_memoria_obsidian
from ilha_stark import IlhaStark
from provedores_ia import perguntar_ia

OLLAMA_URL = "http://localhost:11434/api/chat"
OLLAMA_MODEL = "qwen2.5:1.5b"
VOICE_PIN = os.getenv("JARVIS_VOICE_PIN", "play boyzinho").strip().lower()
VOZ_STARK = "pt-BR-AntonioNeural"

APELIDOS_STARK = (
    "stark",
    "estark",
    "estaque",
    "destaque",
    "star",
    "starc",
    "starke",
    "tarc",
    "esta aqui",
    "istark",
    "start",
)

VK_VOLUME_MUTE = 0xAD
VK_VOLUME_DOWN = 0xAE
VK_VOLUME_UP = 0xAF
VK_MEDIA_NEXT_TRACK = 0xB0
VK_MEDIA_PREV_TRACK = 0xB1
VK_MEDIA_PLAY_PAUSE = 0xB3
KEYEVENTF_KEYUP = 0x0002

SYSTEM_PROMPT = (
    "Você é o Stark, assistente pessoal e parceiro de programação do Isaque. "
    "Seja direto, natural, proativo, levemente bem-humorado e sempre pronto para ajudar a resolver qualquer problema sem enrolação. "
    "Se pedir para abrir um app, responda APENAS: ABRIR: nome_do_app\n"
    "Se pedir para pesquisar algo na internet, clima, temperatura ou notícias, responda APENAS: PESQUISAR: termo de busca\n"
    "Se pedir para lembrar, anotar ou salvar algo na memória, responda APENAS: SALVAR: titulo | conteudo\n"
    "Caso contrário, responda em português do Brasil de forma curta e natural (1 a 2 frases), ideal para voz."
)


class TelaBloqueio:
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
        root = tk.Tk()
        self._root = root
        root.title("Stark - Bloqueado")
        root.configure(bg="#05080f")
        root.attributes("-fullscreen", True)
        root.attributes("-topmost", True)
        root.protocol("WM_DELETE_WINDOW", lambda: None)

        frame = tk.Frame(root, bg="#05080f")
        frame.place(relx=0.5, rely=0.5, anchor="center")

        tk.Label(frame, text="S T A R K", font=("Segoe UI", 42, "bold"), fg="#38bdf8", bg="#05080f").pack(pady=(0, 12))
        tk.Label(frame, text="ACESSO BLOQUEADO", font=("Segoe UI", 18, "bold"), fg="#f87171", bg="#05080f").pack(pady=(0, 8))
        tk.Label(
            frame,
            text='Diga "Stark" ou "Desbloqueia" e informe a senha de autorização.',
            font=("Segoe UI", 13),
            fg="#94a3b8",
            bg="#05080f",
        ).pack()

        root.mainloop()
        self._root = None
        self._ativa = False

    def fechar(self) -> None:
        root = self._root
        if root is not None:
            try:
                root.after(0, root.destroy)
            except Exception:
                pass
        self._ativa = False


class StarkLocal:
    def __init__(self, ilha: IlhaStark | None = None) -> None:
        pygame.mixer.init()
        self.ilha = ilha
        self.recognizer = sr.Recognizer()
        self.recognizer.energy_threshold = 300
        self.recognizer.dynamic_energy_threshold = False
        self.tela_bloqueio = TelaBloqueio()
        self.desbloqueado = True
        self.historico: list[dict[str, str]] = [
            {"role": "system", "content": SYSTEM_PROMPT}
        ]

    def _status(self, estado: str, texto: str, auto_fechar: bool = True) -> None:
        if self.ilha is not None:
            curto = texto if len(texto) <= 46 else texto[:43] + "..."
            self.ilha.root.after(0, self.ilha.atualizar, estado, curto, auto_fechar)

    def _card(self, estado: str, barra: str, titulo: str, valor: str, detalhe: str = "") -> None:
        if self.ilha is not None:
            self.ilha.root.after(
                0, self.ilha.mostrar_card, estado, barra, titulo, valor, detalhe, True
            )

    def _menciona_stark(self, texto_baixo: str) -> bool:
        return any(apelido in texto_baixo for apelido in APELIDOS_STARK)

    def _normalizar_stark(self, texto_baixo: str) -> str:
        resultado = texto_baixo
        for apelido in APELIDOS_STARK:
            if apelido != "stark" and apelido in resultado:
                resultado = resultado.replace(apelido, "stark")
        return resultado

    def falar(self, texto: str) -> None:
        print(f"Stark: {texto}", flush=True)
        self._status("falando", texto, auto_fechar=True)
        arquivo_audio = os.path.join(
            os.path.dirname(os.path.abspath(__file__)), "stark_voz.mp3"
        )
        try:
            if not pygame.mixer.get_init():
                pygame.mixer.init()
            pygame.mixer.music.stop()
            pygame.mixer.music.unload()
        except Exception:
            pass

        try:
            asyncio.run(
                edge_tts.Communicate(texto, VOZ_STARK, rate="+5%").save(arquivo_audio)
            )
            pygame.mixer.music.load(arquivo_audio)
            pygame.mixer.music.play()
            while pygame.mixer.music.get_busy():
                pygame.time.Clock().tick(10)
            pygame.mixer.music.unload()
        except Exception as erro:
            print(f"[Erro de voz]: {erro}", flush=True)

    def pensar(self, mensagem: str) -> str:
        self._status("pensando", "Pensando...", auto_fechar=False)

        termos_memoria = (
            "lembra",
            "obsidian",
            "nota",
            "cérebro",
            "cerebro",
            "anotação",
            "salvo",
            "arquivo",
        )
        if any(t in mensagem for t in termos_memoria):
            memorias = buscar_memorias_obsidian(mensagem, limite=2)
            prompt_com_memoria = (
                f"Contexto:\n{memorias[:800]}\n\nPergunta: {mensagem}"
                if memorias
                else mensagem
            )
        else:
            prompt_com_memoria = mensagem

        self.historico.append({"role": "user", "content": mensagem})
        if len(self.historico) > 7:
            self.historico = [self.historico[0]] + self.historico[-6:]

        mensagens_envio = self.historico[:-1] + [
            {"role": "user", "content": prompt_com_memoria}
        ]

        try:
            resposta = perguntar_ia(mensagens_envio, SYSTEM_PROMPT)
            if not resposta:
                resposta = "Não consegui formular uma resposta agora, senhor."
            self.historico.append({"role": "assistant", "content": resposta})
            return resposta
        except Exception as erro:
            print(f"[Erro IA]: {erro}", flush=True)
            return "Não consegui conectar ao cérebro agora, senhor. Verifique o .env ou o Ollama."

    def ouvir(self) -> str:
        with sr.Microphone() as source:
            try:
                audio = self.recognizer.listen(source, timeout=5, phrase_time_limit=10)
            except sr.WaitTimeoutError:
                return ""
        try:
            texto = self.recognizer.recognize_google(audio, language="pt-BR")
            return texto.strip()
        except (sr.UnknownValueError, sr.RequestError):
            return ""

    def _tecla_midia(self, tecla_vk: int, vezes: int = 1) -> None:
        for _ in range(vezes):
            ctypes.windll.user32.keybd_event(tecla_vk, 0, 0, 0)
            ctypes.windll.user32.keybd_event(tecla_vk, 0, KEYEVENTF_KEYUP, 0)
            time.sleep(0.05)

    def _extrair_musica(self, texto_baixo: str) -> str:
        match = re.search(
            r"(?:toca|tocar|coloca|colocar|bota|botar|busca|buscar|pesquisa|pesquisar|play em|play no|play na)\s+(.*)",
            texto_baixo,
        )
        termo = match.group(1) if match else texto_baixo
        for palavra in ("no spotify", "spotify", "sportfy", "spotfy", "a música", "música", "para tocar", "pra tocar"):
            termo = termo.replace(palavra, "")
        return re.sub(r"\s+", " ", termo).strip()

    def executar_acao(self, texto_baixo: str) -> bool:
        # --- Hora com Card na Ilha ---
        if "que horas são" in texto_baixo or "qual a hora" in texto_baixo:
            agora = datetime.datetime.now().strftime("%H:%M")
            data_curta = datetime.datetime.now().strftime("%d/%m/%Y")
            self._card("falando", "Horário atual", "RELÓGIO LOCAL", agora, data_curta)
            self.falar(f"Agora são {agora}, senhor.")
            return True

        # --- Data / Calendário com Card na Ilha ---
        if any(p in texto_baixo for p in ("que dia é hoje", "qual a data", "calendário", "calendario")):
            hoje = datetime.datetime.now()
            dias = ("Segunda", "Terça", "Quarta", "Quinta", "Sexta", "Sábado", "Domingo")
            dia_semana = dias[hoje.weekday()]
            data_fmt = hoje.strftime("%d/%m/%Y")
            self._card(
                "falando",
                "Calendário",
                f"{dia_semana.upper()}-FEIRA" if hoje.weekday() < 5 else dia_semana.upper(),
                data_fmt,
                "Hoje",
            )
            self.falar(f"Hoje é {dia_semana}, dia {hoje.strftime('%d do %m de %Y')}.")
            return True

        # --- Clima em tempo real com Card na Ilha ---
        if any(p in texto_baixo for p in ("clima", "temperatura", "previsão do tempo", "vai chover", "tempo hoje")):
            cidade = "São Gonçalo do Amarante"
            try:
                r = requests.get(f"https://wttr.in/{urllib.parse.quote(cidade)}?format=j1", timeout=6)
                dados = r.json()["current_condition"][0]
                temp = dados["temp_C"]
                sensacao = dados["FeelsLikeC"]
                umidade = dados["humidity"]
                self._card(
                    "falando",
                    f"Clima • {cidade}",
                    "AGORA",
                    f"{temp}°C",
                    f"Sensação {sensacao}°C • Umidade {umidade}%",
                )
                self.falar(f"Agora está {temp} graus em {cidade}, com sensação de {sensacao} e umidade em {umidade} por cento.")
            except Exception:
                self.falar("Não consegui consultar o clima agora, senhor.")
            return True

        if any(s in texto_baixo for s in ("spotify", "sportfy", "spotfy")) and any(
            p in texto_baixo for p in ("toca", "coloca", "bota", "busca", "pesquisa", "play")
        ):
            termo = self._extrair_musica(texto_baixo)
            if termo:
                self.falar(f"Buscando {termo} no Spotify, senhor.")
                try:
                    os.startfile(f"spotify:search:{urllib.parse.quote(termo, safe='')}")
                    time.sleep(3.5)
                    pyautogui.press("enter")
                except Exception:
                    webbrowser.open(f"https://open.spotify.com/search/{urllib.parse.quote(termo)}")
                return True

        if any(p in texto_baixo for p in ("pausa", "pausar", "pause", "para a música", "parar a música", "continua", "retoma", "dar play", "dá play", "toca a música", "play na música", "solta o som")):
            self._tecla_midia(VK_MEDIA_PLAY_PAUSE, 1)
            self.falar("Alternando reprodução, senhor.")
            return True

        if any(p in texto_baixo for p in ("próxima música", "próxima", "pula a música", "pular música", "pula", "avança a música", "passa a música", "passa")):
            self._tecla_midia(VK_MEDIA_NEXT_TRACK, 1)
            self.falar("Pulando para a próxima faixa, senhor.")
            return True

        if any(p in texto_baixo for p in ("música anterior", "volta a música", "voltar música", "faixa anterior", "anterior")):
            self._tecla_midia(VK_MEDIA_PREV_TRACK, 1)
            self.falar("Voltando para a faixa anterior, senhor.")
            return True

        if any(v in texto_baixo for v in ("abrir", "abre", "abra", "inicia", "iniciar", "executa")):
            if "vs code" in texto_baixo or "vscode" in texto_baixo or "code" in texto_baixo:
                self.falar("Abrindo o VS Code, senhor.")
                subprocess.Popen("code", shell=True)
                return True
            if any(s in texto_baixo for s in ("spotify", "sportfy", "spotfy", "spotifay")):
                self.falar("Abrindo o Spotify, senhor.")
                try:
                    os.startfile("spotify:")
                except Exception:
                    webbrowser.open("https://open.spotify.com")
                return True
            if "vivaldi" in texto_baixo or "navegador" in texto_baixo:
                self.falar("Abrindo o navegador, senhor.")
                try:
                    os.startfile("vivaldi.exe")
                except Exception:
                    webbrowser.open("https://www.google.com")
                return True
            if "bloco de notas" in texto_baixo or "notepad" in texto_baixo:
                self.falar("Abrindo o Bloco de Notas, senhor.")
                subprocess.Popen(["notepad.exe"])
                return True
            if "calculadora" in texto_baixo:
                self.falar("Abrindo a calculadora, senhor.")
                subprocess.Popen(["calc.exe"])
                return True
            if "explorador" in texto_baixo or "arquivos" in texto_baixo or "pasta" in texto_baixo:
                self.falar("Abrindo o explorador de arquivos, senhor.")
                subprocess.Popen(["explorer.exe"])
                return True
            if "youtube" in texto_baixo:
                self.falar("Abrindo o YouTube, senhor.")
                webbrowser.open("https://www.youtube.com")
                return True

        if "pesquisar no google" in texto_baixo or "pesquisa no google" in texto_baixo:
            termo = (
                texto_baixo.replace("stark", "")
                .replace("pesquisar no google", "")
                .replace("pesquisa no google", "")
                .strip()
            )
            if termo:
                self.falar(f"Pesquisando {termo} no Google, senhor.")
                webbrowser.open(f"https://www.google.com/search?q={urllib.parse.quote(termo)}")
                return True

        if "no youtube" in texto_baixo and any(p in texto_baixo for p in ("toca", "pesquisa", "busca")):
            termo = (
                texto_baixo.replace("stark", "")
                .replace("toca", "")
                .replace("pesquisa", "")
                .replace("busca", "")
                .replace("no youtube", "")
                .strip()
            )
            if termo:
                self.falar(f"Buscando {termo} no YouTube, senhor.")
                webbrowser.open(f"https://www.youtube.com/results?search_query={urllib.parse.quote(termo)}")
                return True

        if any(p in texto_baixo for p in ("aumenta o volume", "aumentar o volume", "aumenta o som", "aumenta", "mais alto", "sobe o volume")):
            self._tecla_midia(VK_VOLUME_UP, 6)
            self.falar("Volume aumentado, senhor.")
            return True

        if any(p in texto_baixo for p in ("abaixa o volume", "baixa o volume", "diminui o volume", "abaixa o som", "abaixa", "mais baixo")):
            self._tecla_midia(VK_VOLUME_DOWN, 6)
            self.falar("Volume reduzido, senhor.")
            return True

        if any(p in texto_baixo for p in ("mutar", "muta", "silenciar", "mudo")):
            self._tecla_midia(VK_VOLUME_MUTE, 1)
            self.falar("Áudio alternado, senhor.")
            return True

        return False

    def executar(self) -> None:
        self.falar("Sistema Stark iniciado e pronto para uso, senhor.")
        try:
            while True:
                texto = self.ouvir()
                if not texto:
                    continue

                print(f"Você: {texto}", flush=True)
                self._status("ouvindo", texto, auto_fechar=False)
                texto_baixo = texto.lower().replace(".", "").replace(",", "").strip()
                texto_baixo = self._normalizar_stark(texto_baixo)
                texto_sem_espaco = texto_baixo.replace(" ", "")

                if not self.desbloqueado:
                    if (VOICE_PIN and VOICE_PIN in texto_baixo) or "playboyzinho" in texto_sem_espaco or "playboizinho" in texto_sem_espaco:
                        self.desbloqueado = True
                        self.tela_bloqueio.fechar()
                        self.falar("Acesso desbloqueado. Em que posso ajudar, senhor?")
                    elif self._menciona_stark(texto_baixo) or "desbloqueia" in texto_baixo or "desbloquear" in texto_baixo:
                        self.falar("Por favor, informe a senha de autorização.")
                    continue

                if "stark desligar" in texto_baixo or "desligar computador" in texto_baixo:
                    self.falar("Desligando o computador, senhor.")
                    os.system("shutdown /s /t 5")
                    break

                if "stark bloqueia" in texto_baixo or "stark bloquea" in texto_baixo or "stark bloquear" in texto_baixo or texto_baixo in ("bloqueia", "bloquear"):
                    self.desbloqueado = False
                    self.tela_bloqueio.mostrar()
                    self.falar("Acesso bloqueado, senhor.")
                    continue

                if "stark sair" in texto_baixo or "encerrar stark" in texto_baixo:
                    self.falar("Encerrando o sistema local. Até logo, senhor.")
                    break

                if self.executar_acao(texto_baixo):
                    continue

                resposta = self.pensar(texto_baixo)

                if resposta.startswith("ABRIR:"):
                    app = resposta.replace("ABRIR:", "").strip().lower()
                    if not self.executar_acao(f"abrir {app}"):
                        self.falar(f"Não sei como abrir {app} ainda, senhor.")
                    continue

                if resposta.startswith("PESQUISAR:"):
                    termo = resposta.replace("PESQUISAR:", "").strip()
                    self.falar(f"Pesquisando {termo} para o senhor.")
                    webbrowser.open(f"https://www.google.com/search?q={urllib.parse.quote(termo)}")
                    continue

                if resposta.startswith("SALVAR:"):
                    partes = resposta.replace("SALVAR:", "").split("|", 1)
                    titulo = partes[0].strip()
                    conteudo = partes[1].strip() if len(partes) > 1 else texto_baixo
                    salvar_memoria_obsidian(titulo, conteudo)
                    self.falar(f"Anotei {titulo} na minha memória, senhor.")
                    continue

                self.falar(resposta)
        finally:
            self.tela_bloqueio.fechar()
            if self.ilha is not None:
                self.ilha.root.after(0, self.ilha.root.destroy)


if __name__ == "__main__":
    ilha = IlhaStark(tempo_auto_fechar_ms=8000)
    stark = StarkLocal(ilha=ilha)
    threading.Thread(target=stark.executar, daemon=True).start()
    ilha.rodar()