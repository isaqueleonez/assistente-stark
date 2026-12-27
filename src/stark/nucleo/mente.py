from __future__ import annotations

import ctypes
import json
import os
import re
import subprocess
import threading
import time
import urllib.parse
from typing import Any

from stark.nucleo.api_ia import ClienteIA, normalizar_persona
from stark.nucleo.apps import GerenciadorApps
from stark.nucleo.localizacao import LocalizacaoStark
from stark.nucleo.skills import GerenciadorSkills
from stark.nucleo.visao import analisar_tela

RE_ACAO_DUPLA = re.compile(r"\[\[\s*ACAO\s*:\s*(\{.*?\})\s*\]\]", re.IGNORECASE | re.DOTALL)
RE_ACAO_SIMPLES = re.compile(r"\[\s*ACAO\s*:\s*(\{.*?\})\s*\]", re.IGNORECASE | re.DOTALL)
RE_ACAO_RESTO = re.compile(r"\[{1,2}\s*ACAO\s*:.*?(?:\]{1,2}|$)", re.IGNORECASE | re.DOTALL)

RE_VISAO_TELA = re.compile(
    r"\b(?:o\s+que\s+(?:est[aá]|ta|t[aá]|tem|aparece|ha|h[aá])\s+na\s+(?:minha\s+)?tela|"
    r"olh[ae]\s+(?:a\s+)?(?:minha\s+)?tela|analis[ae]\s+(?:a\s+)?(?:minha\s+)?tela|"
    r"descrev[ae]\s+(?:a\s+)?(?:minha\s+)?tela|l[eê]\s+(?:a\s+)?(?:minha\s+)?tela|"
    r"v[eê]\s+(?:a\s+)?(?:minha\s+)?tela|erro\s+na\s+(?:minha\s+)?tela)\b",
    re.IGNORECASE,
)

RE_SPOTIFY = re.compile(
    r"^(?:ei\s+|oi\s+|por\s+favor\s+)?(toc[ae]r?|coloc[ae]r?|p[oõ]e|reproduz(?:ir)?|ouvir|busc[ae]r?|procur[ae]r?)\s+(.+?)\s+no\s+spotify[.!?]*$",
    re.IGNORECASE,
)

RE_PEDIDO_ACAO = re.compile(
    r"\b(?:abr[ae]|fech[ae]|toc[ae]|coloc[ae]|aument[ae]|diminu[ae]|mut[ae]|paus[ae]|bloque[ae]|trav[ae]|tir[ae]\s+(?:um\s+)?print)\b",
    re.IGNORECASE,
)

RE_AFIRMA_FEITO = re.compile(
    r"\b(?:abri(?:ndo)?|fechei|fechando|toquei|tocando|reproduzindo|aumentei|diminui|mutei|pausei|bloqueei|travei|tirei\s+o\s+print|pronto[,!]?\s+feito|executado)\b",
    re.IGNORECASE,
)

GUIA_ACOES_PROMPT = """Você É Stark (ou Sexta-Feira), rodando no Windows do usuário via API na nuvem, sem Ollama e sem memória local.
REGRAS:
1. NUNCA diga que executou uma ação no PC sem incluir [[ACAO: {"tipo": "NOME", "alvo": "opcional"}]] ao final.
2. Quando não puder executar, diga claramente que não executou.
Tipos permitidos: abrir_olho, fechar_olho, abrir_holograma_api, fechar_holograma_api, abrir_apps_skills, fechar_apps_skills, mostrar_localizacao, fechar_localizacao, bloquear_trava, fechar_tradutor, abrir_tradutor, abrir_hub, abrir_atualizacoes, mostrar_holograma, ocultar_holograma, centralizar_holograma, estado_holograma (alvo: ocioso|ouvindo|pensando|falando), tema (alvo: stark|sexta_feira), calar_voz, tirar_print, volume_mais, volume_menos, volume_mudo, media_play_pause, media_proxima, media_anterior, minimizar_tudo, minimizar_janela, maximizar_janela, fechar_janela, abrir_app (alvo), fechar_app (alvo), abrir_pasta (alvo), focar_janela (alvo), buscar_spotify (alvo), buscar_web (alvo)."""


def sanitizar_texto_acoes(texto: str) -> str:
    limpo = RE_ACAO_DUPLA.sub("", texto)
    limpo = RE_ACAO_SIMPLES.sub("", limpo)
    limpo = RE_ACAO_RESTO.sub("", limpo)
    return re.sub(r"[ \t]{2,}", " ", limpo).strip()


def _executar_spotify(alvo: str, dar_play: bool = True) -> dict[str, Any]:
    termo = re.sub(r"\s+", " ", alvo).strip()
    if not termo:
        return {"resposta": "Diga o nome da música ou artista para buscar no Spotify.", "skill": "spotify"}
    uri = f"spotify:search:{urllib.parse.quote(termo, safe='')}"
    try:
        if os.name == "nt":
            os.startfile(uri)  # type: ignore[attr-defined]
        else:
            subprocess.Popen(["xdg-open", uri])
    except Exception as exc:
        return {"resposta": f"Não consegui abrir o Spotify: {exc}", "skill": "spotify"}

    if dar_play and os.name == "nt":
        def _acionar_play() -> None:
            time.sleep(2.2)
            try:
                ps = "$ws = New-Object -ComObject WScript.Shell; $ws.AppActivate('Spotify') | Out-Null"
                subprocess.run(
                    ["powershell.exe", "-NoProfile", "-Command", ps],
                    capture_output=True,
                    timeout=4.0,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
            except Exception:
                pass
            time.sleep(0.35)
            try:
                ctypes.windll.user32.keybd_event(0xB3, 0, 0, 0)
                ctypes.windll.user32.keybd_event(0xB3, 0, 2, 0)
            except Exception:
                pass

        threading.Thread(target=_acionar_play, daemon=True, name="StarkSpotifyPlay").start()
        return {"resposta": f"Abri '{termo}' no Spotify e enviei o sinal Play.", "skill": "spotify"}
    return {"resposta": f"Busca aberta no Spotify para '{termo}'.", "skill": "spotify"}


def _comando_interno_direto(mensagem: str) -> dict[str, Any] | None:
    t = re.sub(r"[.!?]+$", "", re.sub(r"\s+", " ", mensagem.strip().lower())).strip()
    m_sp = RE_SPOTIFY.match(mensagem.strip())
    if m_sp:
        verbo = m_sp.group(1).lower()
        return _executar_spotify(m_sp.group(2).strip(), dar_play=not (verbo.startswith("busc") or verbo.startswith("procur")))
    if t in ("calar", "cala a boca", "silencio", "silêncio", "para de falar", "pare de falar"):
        return {"resposta": "Silenciando.", "skill": "interno", "acao_ui": "calar_voz"}
    if t in ("modo stark", "trocar para stark", "ativar stark", "muda para stark", "mudar para stark"):
        return {"resposta": "Tema Stark ativado.", "skill": "interno", "acao_ui": "tema", "dados_ui": "stark"}
    if t in (
        "modo sexta-feira", "modo sexta feira", "trocar para sexta-feira", "trocar para sexta feira",
        "ativar sexta-feira", "ativar sexta feira", "muda para sexta-feira", "mudar para sexta-feira",
    ):
        return {"resposta": "Tema Sexta-Feira ativado.", "skill": "interno", "acao_ui": "tema", "dados_ui": "sexta_feira"}
    if t in ("abrir api", "configurar api", "chaves api", "holograma api", "abrir holograma api", "configurar voz", "abrir menu", "abre o menu"):
        return {"resposta": "Abrindo Holograma API & Voz.", "skill": "interno", "acao_ui": "abrir_holograma_api"}
    if t in ("fechar api", "fechar holograma api"):
        return {"resposta": "Fechando Holograma API & Voz.", "skill": "interno", "acao_ui": "fechar_holograma_api"}
    if t in ("abrir olho de deus", "abre o olho de deus", "olho de deus"):
        return {"resposta": "Abrindo Olho de Deus.", "skill": "interno", "acao_ui": "abrir_olho"}
    if t in ("fechar olho de deus", "fecha o olho de deus"):
        return {"resposta": "Fechando Olho de Deus.", "skill": "interno", "acao_ui": "fechar_olho"}
    if t in ("abrir skills", "abre as skills", "quais skills estao ativas", "quais skills estão ativas"):
        return {"resposta": "Abrindo Apps & Skills.", "skill": "interno", "acao_ui": "abrir_apps_skills"}
    if t in ("bloquear pc", "bloqueia o pc", "travar tela", "trava a tela", "bloquear tela", "bloqueia a tela"):
        return {"resposta": "Ativando trava Stark.", "skill": "interno", "acao_ui": "bloquear_trava"}
    if t in ("tirar print", "tira print", "tira um print", "capturar tela", "captura a tela"):
        return {"resposta": "Capturando print da tela.", "skill": "interno", "acao_ui": "tirar_print"}
    if t in ("centralizar holograma", "centraliza o holograma"):
        return {"resposta": "Centralizando holograma.", "skill": "interno", "acao_ui": "centralizar_holograma"}
    return None


class MenteStark:
    def __init__(
        self,
        cliente_ia: ClienteIA | None = None,
        localizacao: LocalizacaoStark | None = None,
        gerenciador_apps: GerenciadorApps | None = None,
        gerenciador_skills: GerenciadorSkills | None = None,
    ) -> None:
        self.ia = cliente_ia or ClienteIA()
        self.localizacao = localizacao or LocalizacaoStark()
        self.apps = gerenciador_apps or GerenciadorApps()
        self.skills = gerenciador_skills or GerenciadorSkills(localizacao=self.localizacao, apps=self.apps)
        self._lock = threading.RLock()

    def _extrair_acao(self, texto: str) -> tuple[str, dict[str, Any] | None]:
        m = RE_ACAO_DUPLA.search(texto) or RE_ACAO_SIMPLES.search(texto)
        if not m:
            return sanitizar_texto_acoes(texto), None
        limpo = sanitizar_texto_acoes(texto)
        try:
            payload = json.loads(m.group(1))
            if isinstance(payload, dict):
                tipo = str(payload.get("tipo") or "").strip().lower()
                alvo = str(payload.get("alvo") or "").strip()
                if tipo == "buscar_spotify":
                    res_sp = _executar_spotify(alvo, dar_play=True)
                    return limpo or str(res_sp.get("resposta", "")), res_sp
                if tipo in ("abrir_central", "abrir_holograma_api"):
                    return limpo or "Abrindo Holograma API & Voz.", {"resposta": "Abrindo Holograma API & Voz.", "acao_ui": "abrir_holograma_api"}
                if tipo in ("fechar_central", "fechar_holograma_api"):
                    return limpo or "Fechando Holograma API & Voz.", {"resposta": "Fechando Holograma API & Voz.", "acao_ui": "fechar_holograma_api"}
                res = self.skills.executar_acao_estruturada(payload)
                if res is not None:
                    return limpo or str(res.get("resposta", "")), res
        except (json.JSONDecodeError, TypeError, ValueError):
            pass
        return limpo, None

    def conversar(self, mensagem: str, persona: str = "stark") -> dict[str, Any]:
        with self._lock:
            p = normalizar_persona(persona)

            if RE_VISAO_TELA.search(mensagem):
                vis = analisar_tela(mensagem, self.ia, persona=p)
                return {
                    "persona": p,
                    "resposta": sanitizar_texto_acoes(str(vis.get("resposta", ""))),
                    "skill": "visao_tela" if vis.get("ok") else "",
                    "acao_ui": "",
                    "dados_ui": None,
                }

            res_int = _comando_interno_direto(mensagem)
            if res_int is not None:
                return {
                    "persona": p,
                    "resposta": str(res_int.get("resposta", "")),
                    "skill": res_int.get("skill", "interno"),
                    "acao_ui": res_int.get("acao_ui", ""),
                    "dados_ui": res_int.get("dados_ui"),
                }

            res_skill = self.skills.tentar_executar(
                mensagem,
                contexto={"persona": p, "localizacao": self.localizacao.obter()},
            )
            if res_skill is not None:
                return {
                    "persona": p,
                    "resposta": sanitizar_texto_acoes(str(res_skill.get("resposta", ""))),
                    "skill": res_skill.get("skill", ""),
                    "acao_ui": res_skill.get("acao_ui", ""),
                    "dados_ui": res_skill.get("dados_ui"),
                }

            if not self.ia.servidor_online():
                return {
                    "persona": p,
                    "resposta": "Sem chave API ativa. Abra o Holograma API & Voz para configurar.",
                    "skill": "",
                    "acao_ui": "",
                    "dados_ui": None,
                }

            ctx_loc = self.localizacao.formatar_para_prompt()
            contexto = f"{GUIA_ACOES_PROMPT}\n\n{ctx_loc}" if ctx_loc else GUIA_ACOES_PROMPT
            bruto = str(self.ia.responder(mensagem=mensagem, persona=p, contexto_extra=contexto) or "").strip()
            resposta, res_acao = self._extrair_acao(bruto)

            if res_acao is None and RE_PEDIDO_ACAO.search(mensagem) and RE_AFIRMA_FEITO.search(resposta):
                resposta = f"{resposta}\n(Aviso: nenhuma ação real foi executada no Windows.)"

            return {
                "persona": p,
                "resposta": resposta or "Sem resposta válida da API.",
                "skill": res_acao.get("skill", "") if res_acao else "",
                "acao_ui": res_acao.get("acao_ui", "") if res_acao else "",
                "dados_ui": res_acao.get("dados_ui") if res_acao else None,
            }
