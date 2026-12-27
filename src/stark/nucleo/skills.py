from __future__ import annotations

import importlib.util
import json
import os
import re
import shutil
import threading
import unicodedata
import urllib.parse
import webbrowser
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

from stark.nucleo.apps import GerenciadorApps
from stark.nucleo.localizacao import LocalizacaoStark
from stark.nucleo.pc_controle import ControlePC


def _pasta_base() -> Path:
    if os.name == "nt":
        base = Path(os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData" / "Local")) / "Stark"
    else:
        base = Path.home() / ".config" / "stark"
    base.mkdir(parents=True, exist_ok=True)
    return base


def caminho_config_skills() -> Path:
    return _pasta_base() / "skills_config.json"


def pasta_skills_extras() -> Path:
    p = _pasta_base() / "skills_extras"
    p.mkdir(parents=True, exist_ok=True)
    return p


def caminho_notas() -> Path:
    return _pasta_base() / "notas.json"


def _normalizar(texto: str) -> str:
    limpo = unicodedata.normalize("NFKD", texto or "").encode("ascii", "ignore").decode("ascii")
    limpo = re.sub(r"[^a-z0-9\s:.,!?/-]+", " ", limpo.lower())
    return re.sub(r"\s+", " ", limpo).strip()


WAKE_STT_REGEX = (
    r"(?:stark|spar|stak|start|starque|estaque|istark|estark|destaque|"
    r"esta\s+que|extrato|escape|sexta[\s\-]?feira|jarvis)"
)


def _limpar_prefixo_stt(norm: str) -> str:
    padrao = (
        r"^(?:(?:ei|oi|ola|ok|eh|ei\s+ai|por\s+favor|pfv|pf|entao|agora|me|voce\s+pode|pode)\s+)*"
        + rf"(?:{WAKE_STT_REGEX}\s*[,.:;!?-]*\s*)*"
        + r"(?:(?:por\s+favor|pode|consegue|me|faz\s+favor\s+de)\s+)*"
    )
    return re.sub(padrao, "", norm).strip()


def _tem_negacao(norm: str, pos: int) -> bool:
    antes = norm[max(0, pos - 16):pos]
    return bool(re.search(r"\b(?:nao|nunca|jamais|sem)\s+$", antes))


def _ler_notas() -> list[dict[str, str]]:
    arq = caminho_notas()
    if not arq.exists():
        return []
    try:
        dados = json.loads(arq.read_text(encoding="utf-8"))
        return [x for x in dados if isinstance(x, dict)] if isinstance(dados, list) else []
    except (OSError, json.JSONDecodeError):
        return []


def _salvar_notas(notas: list[dict[str, str]]) -> None:
    caminho_notas().write_text(json.dumps(notas, ensure_ascii=False, indent=2), encoding="utf-8")


ACOES_SISTEMA_PERMITIDAS = {
    "abrir_olho", "fechar_olho", "abrir_central", "fechar_central",
    "abrir_apps_skills", "fechar_apps_skills",
    "abrir_chat", "fechar_chat",
    "mostrar_localizacao", "fechar_localizacao", "abrir_localizacao", "fechar_tradutor", "abrir_tradutor",
    "abrir_hub", "abrir_atualizacoes",
    "bloquear_trava", "mostrar_holograma", "ocultar_holograma", "centralizar_holograma",
    "estado_holograma", "tema", "calar_voz", "preset_voz", "tirar_print",
}


class GerenciadorSkills:
    def __init__(
        self,
        localizacao: LocalizacaoStark | None = None,
        apps: GerenciadorApps | None = None,
        pc: ControlePC | None = None,
    ) -> None:
        self.localizacao = localizacao or LocalizacaoStark()
        self.apps = apps or GerenciadorApps()
        self.pc = pc or ControlePC()
        self._lock = threading.RLock()
        self._estado: dict[str, bool] = self._carregar_estado()
        self._skills: list[dict[str, Any]] = []
        self.recarregar()

    def _carregar_estado(self) -> dict[str, bool]:
        arq = caminho_config_skills()
        if not arq.exists():
            return {}
        try:
            dados = json.loads(arq.read_text(encoding="utf-8"))
            if isinstance(dados, dict) and isinstance(dados.get("ativas"), dict):
                return {str(k): bool(v) for k, v in dados["ativas"].items()}
        except (OSError, json.JSONDecodeError):
            pass
        return {}

    def _salvar_estado(self) -> None:
        caminho_config_skills().write_text(
            json.dumps({"ativas": self._estado}, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    def _esta_ativa(self, skill_id: str) -> bool:
        return self._estado.get(skill_id, True)

    def definir_ativo(self, skill_id: str, ativo: bool) -> None:
        with self._lock:
            self._estado[skill_id] = bool(ativo)
            self._salvar_estado()
            for s in self._skills:
                if s["id"] == skill_id:
                    s["ativo"] = bool(ativo)

    def _skill_sistema_stark(self, _texto: str, norm: str, _ctx: dict[str, Any], forcar: bool = False) -> dict[str, Any] | None:
        if forcar:
            return {"resposta": "Sistema Stark ativo.", "skill": "sistema_stark"}
        norm = _limpar_prefixo_stt(norm)
        verbo_abrir = r"\b(?:abr[aei]\w*|mostr\w*|exib\w*|ativ\w*|lig\w*|inici\w*|pux\w*|chama\w*|entra\w*)\b"
        verbo_fechar = r"\b(?:fech\w*|ocult\w*|escond\w*|desativ\w*|deslig\w*|encerr\w*|sumi\w*|tira\w*)\b"

        def _acao(ent_re: str, ac_abrir: str, ac_fechar: str, m_abrir: str, m_fechar: str) -> dict[str, Any] | None:
            if not re.search(ent_re, norm):
                return None
            mf = re.search(verbo_fechar, norm)
            if mf and not _tem_negacao(norm, mf.start()):
                return {"resposta": m_fechar, "skill": "sistema_stark", "acao_ui": ac_fechar}
            ma = re.search(verbo_abrir, norm)
            if ma and not _tem_negacao(norm, ma.start()):
                return {"resposta": m_abrir, "skill": "sistema_stark", "acao_ui": ac_abrir}
            return None

        if re.search(r"\b(?:cala(?:r|\s+a\s+boca)?|para\s+de\s+falar|fica\s+quieto|silencia(?:r)?\s+(?:a\s+)?voz)\b", norm):
            return {"resposta": "Voz silenciada.", "skill": "sistema_stark", "acao_ui": "calar_voz"}
        if re.search(r"\b(?:troca|trocar|muda|mudar|altera|alterar|ativa|ativar|vira|virar|volta|voltar|modo|coloca|colocar)\b", norm):
            if re.search(r"\bsexta[\s\-]?feira\b", norm):
                return {"resposta": "Trocando identidade para Sexta-Feira.", "skill": "sistema_stark", "acao_ui": "tema", "dados_ui": "sexta_feira"}
            if re.search(r"\b(?:stark|spar)\b", norm) and re.search(r"\b(?:modo|identidade|persona|para\s+o|pro|para)\b", norm):
                return {"resposta": "Trocando identidade para Stark.", "skill": "sistema_stark", "acao_ui": "tema", "dados_ui": "stark"}
        if re.search(r"\b(?:desbloque\w*|destrav\w*)\b", norm):
            return {
                "resposta": "Para desbloquear a tela Stark, informe o PIN/voz na trava ou use o Hub Remoto.",
                "skill": "sistema_stark",
            }
        m_bloq = re.search(
            r"^(?:bloquei?[ae]?r?|trava(?:r)?|tranca(?:r)?)(?:\s+(?:o\s+)?(?:sistema|stark|pc|computador|tela|windows|estacao|trava))?[.!?]*$"
            r"|\b(?:trava(?:\s+de\s+bloqueio)?|bloquear\s+(?:o\s+)?(?:stark|sistema)|(?:usa|use|usar|ativa|ative|ativar|liga|ligar|coloca|colocar)\s+o\s+bloqueio(?:\s+do\s+(?:seu\s+)?sistema)?)\b",
            norm,
        )
        if m_bloq and not _tem_negacao(norm, m_bloq.start()) and not re.search(r"\b(?:desbloque\w*|destrav\w*)\b", norm):
            return {"resposta": "Ativando trava de bloqueio Stark.", "skill": "sistema_stark", "acao_ui": "bloquear_trava"}
        if re.search(r"\b(?:animacao|estado|modo)\b", norm):
            for st, pat in (("ouvindo", r"\b(?:ouvindo|escutando|escuta)\b"), ("pensando", r"\b(?:pensando|processando)\b"), ("falando", r"\bfalando\b"), ("ocioso", r"\b(?:ocioso|repouso|normal|parado|idle)\b")):
                if re.search(pat, norm):
                    return {"resposta": f"Animação do holograma: {st}.", "skill": "sistema_stark", "acao_ui": "estado_holograma", "dados_ui": st}
        for args in (
            (r"\bolho\s+de\s+deus\b", "abrir_olho", "fechar_olho", "Abrindo o Olho de Deus.", "Fechando o Olho de Deus."),
            (r"\b(?:menu\s+holografico|central(?:\s+de\s+controle)?)\b", "abrir_central", "fechar_central", "Abrindo o Menu Holográfico.", "Fechando o Menu Holográfico."),
            (r"\b(?:apps?\s*(?:e\s*)?skills?|skills?\s+de\s+agentes?|painel\s+de\s+skills?|minhas\s+skills?)\b", "abrir_apps_skills", "fechar_apps_skills", "Abrindo aba de Skills.", "Fechando aba de Skills."),
            (r"\bchat(?:\s+local)?\b", "abrir_chat", "fechar_chat", "Abrindo o Chat Local.", "Ocultando o Chat Local."),
        ):
            r = _acao(*args)
            if r:
                return r
        if re.search(r"\bholograma\b", norm) and not re.search(r"localiz|mapa|seta", norm):
            if re.search(r"\bcentraliz\w*\b", norm):
                return {"resposta": "Holograma centralizado no topo.", "skill": "sistema_stark", "acao_ui": "centralizar_holograma"}
            if re.search(verbo_fechar, norm):
                return {"resposta": "Ocultando o holograma principal.", "skill": "sistema_stark", "acao_ui": "ocultar_holograma"}
            if re.search(verbo_abrir, norm):
                return {"resposta": "Exibindo o holograma principal.", "skill": "sistema_stark", "acao_ui": "mostrar_holograma"}
        if re.search(r"\b(?:hub(?:\s+remoto)?|tx3)\b", norm) and re.search(verbo_abrir + r"|\bconfig\w*", norm):
            return {"resposta": "Abrindo Hub Remoto.", "skill": "sistema_stark", "acao_ui": "abrir_hub"}
        if re.search(r"\b(?:atualizac\w*|update)\b", norm) and re.search(verbo_abrir + r"|\bverific\w*|\bchec\w*|\bstatus\b", norm):
            return {"resposta": "Verificando atualizações.", "skill": "sistema_stark", "acao_ui": "abrir_atualizacoes"}
        return None

    def _skill_localizacao(self, _texto: str, norm: str, _ctx: dict[str, Any], forcar: bool = False) -> dict[str, Any] | None:
        if re.search(r"\b(?:fech\w*|ocult\w*|escond\w*)\b", norm) and re.search(r"localiz|mapa|seta", norm):
            return {"resposta": "Fechando o holograma da localização.", "skill": "localizacao_holograma", "acao_ui": "fechar_localizacao"}
        padrao = r"(?:onde (?:eu )?(?:estou|to)|qual (?:a |e )?(?:minha )?localiz|minha localiz|localizacao atual|mostr\w*.*(?:localiz|mapa)|holograma.*(?:local|mapa)|meu local|meu gps|em que cidade|config\w* localiz)"
        if not forcar and not re.search(padrao, norm):
            return None
        if re.search(r"\bconfig\w*", norm):
            return {"resposta": "Abrindo configuração de localização.", "skill": "localizacao_holograma", "acao_ui": "abrir_localizacao"}
        dados = self.localizacao.obter()
        return {"resposta": f"Localização atual: {self.localizacao.resumo_curto()}. Exibindo globo.", "skill": "localizacao_holograma", "acao_ui": "mostrar_localizacao", "dados_ui": dados}

    def _skill_tradutor(self, texto: str, norm: str, _ctx: dict[str, Any], forcar: bool = False) -> dict[str, Any] | None:
        if re.search(r"\b(?:fech\w*|ocult\w*)\b", norm) and "tradut" in norm:
            return {"resposta": "Fechando o tradutor.", "skill": "tradutor_google", "acao_ui": "fechar_tradutor"}
        if re.search(r"\b(?:abr\w*|mostr\w*)\b", norm) and "tradut" in norm:
            return {"resposta": "Abrindo o tradutor com detec\u00e7\u00e3o autom\u00e1tica.", "skill": "tradutor_google", "acao_ui": "abrir_tradutor", "dados_ui": {"texto": "", "destino": "en", "auto": False}}
        if not forcar and not re.search(r"\btraduz\w*\b", norm):
            return None
        mapa_dest = {
            "portugues": "pt", "pt": "pt", "pt-br": "pt",
            "ingles": "en", "english": "en", "en": "en",
            "espanhol": "es", "spanish": "es", "es": "es",
            "frances": "fr", "french": "fr", "fr": "fr",
            "alemao": "de", "german": "de", "de": "de",
            "italiano": "it", "italian": "it", "it": "it",
            "japones": "ja", "ja": "ja", "chines": "zh-CN", "zh": "zh-CN",
        }
        destino = "en"
        m_para = re.search(r"\b(?:para|pro|em)\s+(portugues|pt-br|pt|ingles|english|en|espanhol|spanish|es|frances|french|fr|alemao|german|de|italiano|italian|it|japones|ja|chines|zh)\b", norm)
        if m_para:
            destino = mapa_dest.get(m_para.group(1), "en")
        limpo = re.sub(r"^(?:ei\s+stark[,\s]+)?traduz(?:ir|a|e)?\s*", "", texto.strip(), flags=re.IGNORECASE)
        limpo = re.sub("\\b(?:para|pro|em)\\s+(?:o\\s+)?(?:portugu[e\u00ea]s|pt-br|pt|ingl[e\u00ea]s|english|en|espanhol|spanish|es|franc[e\u00ea]s|french|fr|alem[a\u00e3]o|german|de|italiano|italian|it|japon[e\u00ea]s|ja|chin[e\u00ea]s|zh)[:\\s]*", "", limpo, flags=re.IGNORECASE).strip(" :-\"'")
        return {
            "resposta": "Detectando idioma e traduzindo no painel hologr\u00e1fico.",
            "skill": "tradutor_google",
            "acao_ui": "abrir_tradutor",
            "dados_ui": {"texto": limpo, "destino": destino, "auto": bool(limpo)},
        }

    def _skill_pc_controle(self, _texto: str, norm: str, _ctx: dict[str, Any], forcar: bool = False) -> dict[str, Any] | None:
        if forcar:
            return {"resposta": "Controle do PC ativo.", "skill": "controle_pc"}
        limpo = _limpar_prefixo_stt(norm)
        if re.search(r"\b(?:tir\w*\s+(?:um\s+)?print|captur\w*\s+(?:a\s+)?tela|screenshot|print\s+da\s+tela)\b", limpo):
            return {"resposta": "Capturando a tela agora.", "skill": "controle_pc", "acao_ui": "tirar_print"}
        m_num = re.search(r"\b(\d{1,3})\s*(?:%|por\s*cento)?\b", limpo)
        passos = max(1, min(int(m_num.group(1)) // 2, 50)) if m_num else 5
        m_vm = re.search(r"\b(?:aument\w*|sob[ei]\w*|elev\w*|mais\s+alto|mais)\s+(?:o\s+)?(?:volume|som|audio)\b|\bvolume\s+(?:mais|alto|acima)\b", limpo)
        if m_vm and not _tem_negacao(limpo, m_vm.start()):
            return {"resposta": self.pc.volume_mais(passos)[1], "skill": "controle_pc"}
        m_vmn = re.search(r"\b(?:abaix\w*|diminu\w*|baix\w*|reduz\w*|menos)\s+(?:o\s+)?(?:volume|som|audio)\b|\bvolume\s+(?:menos|baixo|abaixo)\b", limpo)
        if m_vmn and not _tem_negacao(limpo, m_vmn.start()):
            return {"resposta": self.pc.volume_menos(passos)[1], "skill": "controle_pc"}
        m_mu = re.search(r"\b(?:mut\w*|desmut\w*|deixa\w*\s+no\s+mudo|tira\w*\s+do\s+mudo|silenci\w*\s+(?:o\s+)?(?:pc|computador|som|audio))\b", limpo)
        if m_mu and not _tem_negacao(limpo, m_mu.start()):
            return {"resposta": self.pc.volume_mudo()[1], "skill": "controle_pc"}
        if re.search(r"\b(?:paus\w*|despaus\w*|play\s+pause|toca\w*\s+a\s+musica|continu\w*\s+a\s+musica)\b", limpo) or limpo in ("play", "pause", "pausa"):
            return {"resposta": self.pc.media_play_pause()[1], "skill": "controle_pc"}
        if re.search(r"\b(?:proxima\s+musica|proxima\s+faixa|passa\w*\s+(?:a\s+)?musica|pula\w*\s+(?:a\s+)?musica)\b", limpo):
            return {"resposta": self.pc.media_proxima()[1], "skill": "controle_pc"}
        if re.search(r"\b(?:musica\s+anterior|faixa\s+anterior|volta\w*\s+(?:a\s+)?musica)\b", limpo):
            return {"resposta": self.pc.media_anterior()[1], "skill": "controle_pc"}
        m_mt = re.search(r"\b(?:minimiz\w*\s+tudo|mostr\w*\s+(?:a\s+area\s+de\s+trabalho|o\s+desktop)|ir\s+para\s+o\s+desktop)\b", limpo)
        if m_mt and not _tem_negacao(limpo, m_mt.start()):
            return {"resposta": self.pc.minimizar_tudo()[1], "skill": "controle_pc"}
        if re.search(r"\b(?:altern\w*\s+(?:de\s+)?janela|alt\s+tab|troca\w*\s+(?:de\s+)?janela)\b", limpo):
            return {"resposta": self.pc.alternar_janela()[1], "skill": "controle_pc"}
        if re.search(r"\bminimiz\w*\s+(?:essa|esta|a)?\s*janela\b", limpo):
            return {"resposta": self.pc.minimizar_janela_ativa()[1], "skill": "controle_pc"}
        if re.search(r"\bmaximiz\w*\s+(?:essa|esta|a)?\s*janela\b", limpo):
            return {"resposta": self.pc.maximizar_janela_ativa()[1], "skill": "controle_pc"}
        if re.search(r"\bfech\w*\s+(?:essa|esta|a)?\s*janela\b", limpo):
            return {"resposta": self.pc.fechar_janela_ativa()[1], "skill": "controle_pc"}
        m_bpc = re.search(r"\b(?:bloque\w*|tranc\w*|trav\w*)\s+(?:o\s+)?(?:pc|computador|tela|windows|estacao)\b", limpo)
        if m_bpc and not _tem_negacao(limpo, m_bpc.start()) and not re.search(r"\b(?:desbloque\w*|destrav\w*)\b", limpo):
            return {"resposta": "Ativando trava de bloqueio Stark.", "skill": "sistema_stark", "acao_ui": "bloquear_trava"}
        m_pasta = re.search(r"\babr\w*\s+(?:a\s+|meus?\s+|minhas?\s+)?(?:pasta\s+(?:de\s+|d[eo]\s+)?)?(downloads?|documentos|documents|area\s+de\s+trabalho|desktop|imagens|fotos|prints|videos|musicas|pasta\s+do\s+stark|projeto)\b", limpo)
        if m_pasta and not _tem_negacao(limpo, m_pasta.start()):
            return {"resposta": self.pc.abrir_pasta(m_pasta.group(1))[1], "skill": "controle_pc"}
        return None

    def _abrir_busca_spotify(self, termo: str) -> tuple[bool, str]:
        q = (termo or "").strip(" .!?,\"'")
        if not q:
            return self.apps.abrir("spotify")
        uri = "spotify:search:" + urllib.parse.quote(q, safe="")
        url_web = "https://open.spotify.com/search/" + urllib.parse.quote_plus(q)
        if os.name == "nt":
            try:
                os.startfile(uri)
                return True, f"Abrindo o Spotify e pesquisando por '{q}'."
            except OSError:
                pass
        webbrowser.open(url_web)
        return True, f"Pesquisando '{q}' no Spotify Web."

    def _skill_spotify(self, texto: str, norm: str, _ctx: dict[str, Any], forcar: bool = False) -> dict[str, Any] | None:
        if forcar:
            return {"resposta": self._abrir_busca_spotify(texto)[1], "skill": "spotify_busca"}
        limpo = _limpar_prefixo_stt(norm)
        padroes = (
            r"\b(?:abr[aei]\w*|inici\w*|entra\w*\s+no)\s+(?:o\s+)?spotify\s+(?:e\s+)?(?:pesquis\w*|busc\w*|procur\w*|toc\w*|coloc\w*)\s+(?:(?:por|a\s+musica|a\s+faixa|musica|o\s+som|o\s+artista|o\s+album)\b\s*)?(.+?)(?:\s+por\s+favor)?[.!?]*$",
            r"\bspotify\s+(?:e\s+)?(?:pesquis\w*|busc\w*|procur\w*|com\s+a\s+musica|musica)\s+(?:(?:por|de|sobre)\b\s*)?(.+?)(?:\s+por\s+favor)?[.!?]*$",
            r"\b(?:pesquis\w*|busc\w*|procur\w*|toc\w*|coloc\w*)\s+(?:(?:por|a\s+musica)\b\s*)?(.+?)\s+no\s+spotify(?:\s+por\s+favor)?[.!?]*$",
        )
        for pat in padroes:
            m = re.search(pat, limpo)
            if m and not _tem_negacao(limpo, m.start()):
                termo = m.group(1).strip()
                if termo:
                    return {"resposta": self._abrir_busca_spotify(termo)[1], "skill": "spotify_busca"}
        return None

    def _skill_apps(self, texto: str, norm: str, _ctx: dict[str, Any], forcar: bool = False) -> dict[str, Any] | None:
        if forcar:
            alvo = texto.strip()
            return {"resposta": self.apps.abrir(alvo)[1], "skill": "controle_apps"} if alvo else {"resposta": f"Apps: {len(self.apps.listar())}", "skill": "controle_apps"}
        limpo = _limpar_prefixo_stt(norm)
        m_abrir = re.search(r"\b(?:abre|abrir|abra|inicia|iniciar|executa|executar)\s+(?:o|a|os|as)?\s*(.+?)(?:\s+por\s+favor)?[.!?]*$", limpo)
        if m_abrir and not _tem_negacao(limpo, m_abrir.start()):
            alvo = m_abrir.group(1).strip()
            if alvo and len(alvo.split()) <= 5:
                return {"resposta": self.apps.abrir(alvo)[1], "skill": "controle_apps"}
        m_fechar = re.search(r"\b(?:fecha|fechar|feche|encerra|encerrar)\s+(?:o|a)?\s*(.+?)(?:\s+por\s+favor)?[.!?]*$", limpo)
        if m_fechar and not _tem_negacao(limpo, m_fechar.start()):
            alvo = m_fechar.group(1).strip()
            if alvo and len(alvo.split()) <= 5:
                return {"resposta": self.apps.fechar(alvo)[1], "skill": "controle_apps"}
        return None

    def _skill_hora_data(self, _t: str, norm: str, _c: dict[str, Any], forcar: bool = False) -> dict[str, Any] | None:
        limpo = _limpar_prefixo_stt(norm)
        padrao = (
            r"\b(?:que\s+horas?(?:\s+(?:e|sao|agora))?|qual\s+(?:e\s+)?a\s+hora|hora\s+atual|"
            r"(?:me\s+)?(?:diz|fala|informa|passa)\s+(?:a|as)\s+horas?|"
            r"que\s+dia\s+(?:e|eh)\s+hoje|qual\s+(?:e\s+)?a\s+data|data\s+de\s+hoje)\b"
        )
        if not forcar and not re.search(padrao, limpo):
            return None
        dias = ["segunda-feira", "terça-feira", "quarta-feira", "quinta-feira", "sexta-feira", "sábado", "domingo"]
        agora = datetime.now().astimezone()
        return {"resposta": f"Agora são {agora.strftime('%H:%M')} de {dias[agora.weekday()]}, {agora.strftime('%d/%m/%Y')}.", "skill": "hora_data"}

    def _skill_diagnostico_pc(self, _t: str, norm: str, _c: dict[str, Any], forcar: bool = False) -> dict[str, Any] | None:
        if not forcar and not re.search(r"(?:status do pc|diagnostico do pc|uso de cpu|uso de ram|espaco em disco)", norm):
            return None
        partes: list[str] = []
        try:
            import psutil
            mem = psutil.virtual_memory()
            partes.append(f"CPU: {psutil.cpu_percent(interval=0.1):.0f}%")
            partes.append(f"RAM: {mem.percent:.0f}%")
        except Exception:
            partes.append(f"CPU núcleos: {os.cpu_count() or '?'}")
        uso = shutil.disk_usage("C:\\" if os.name == "nt" else "/")
        partes.append(f"Disco livre: {uso.free / (1024**3):.1f} GB")
        return {"resposta": "Diagnóstico — " + " | ".join(partes) + ".", "skill": "diagnostico_pc"}

    def _skill_notas(self, texto: str, norm: str, _c: dict[str, Any], forcar: bool = False) -> dict[str, Any] | None:
        m_add = re.match(r"^(?:ei\s+stark[, ]+)?(?:anota|anotar|anote|lembrete|nova nota)[:\s]+(.+)$", texto.strip(), flags=re.IGNORECASE)
        if m_add or (forcar and texto.strip()):
            conteudo = m_add.group(1).strip() if m_add else texto.strip()
            notas = _ler_notas()
            notas.append({"texto": conteudo, "em": datetime.now().strftime("%d/%m %H:%M")})
            _salvar_notas(notas)
            return {"resposta": f"Anotado (#{len(notas)}): {conteudo}.", "skill": "notas_lembretes"}
        if forcar or re.search(r"(?:minhas notas|listar? notas|meus lembretes)", norm):
            notas = _ler_notas()
            if not notas:
                return {"resposta": "Nenhuma nota salva.", "skill": "notas_lembretes"}
            return {"resposta": "; ".join(f"{i+1}) {n['texto']}" for i, n in enumerate(notas[-6:])), "skill": "notas_lembretes"}
        return None

    def _skill_buscar_web(self, texto: str, norm: str, _c: dict[str, Any], forcar: bool = False) -> dict[str, Any] | None:
        termo = texto.strip() if forcar else ""
        if not termo:
            m = re.search(r"\b(?:pesquis\w*|busc\w*|procur\w*)\s+(?:na internet|no google|na web)\s*(?:por|sobre)?\s*(.+)$", _limpar_prefixo_stt(norm))
            termo = m.group(1).strip() if m else ""
        if not termo:
            return None
        webbrowser.open("https://www.google.com/search?q=" + urllib.parse.quote_plus(termo))
        return {"resposta": f"Pesquisando '{termo}' no navegador.", "skill": "buscar_web"}

    def executar_acao_estruturada(self, acao: dict[str, Any]) -> dict[str, Any] | None:
        tipo = str(acao.get("tipo") or "").strip().lower()
        alvo = str(acao.get("alvo") or acao.get("valor") or "").strip()
        passos = int(acao.get("passos") or 5) if str(acao.get("passos") or "").isdigit() else 5
        if tipo in ACOES_SISTEMA_PERMITIDAS:
            return {"resposta": f"Executando: {tipo}.", "skill": f"acao_ia:{tipo}", "acao_ui": tipo, "dados_ui": alvo or None}
        mapa_pc: dict[str, Callable[[], tuple[bool, str]]] = {
            "volume_mais": lambda: self.pc.volume_mais(passos),
            "volume_menos": lambda: self.pc.volume_menos(passos),
            "volume_mudo": self.pc.volume_mudo,
            "media_play_pause": self.pc.media_play_pause,
            "media_proxima": self.pc.media_proxima,
            "media_anterior": self.pc.media_anterior,
            "minimizar_tudo": self.pc.minimizar_tudo,
            "minimizar_janela": self.pc.minimizar_janela_ativa,
            "maximizar_janela": self.pc.maximizar_janela_ativa,
            "fechar_janela": self.pc.fechar_janela_ativa,
        }
        if tipo == "bloquear_pc":
            return {"resposta": "Ativando trava de bloqueio Stark.", "skill": "acao_ia:bloquear_trava", "acao_ui": "bloquear_trava"}
        if tipo in mapa_pc:
            return {"resposta": mapa_pc[tipo]()[1], "skill": f"acao_ia:{tipo}"}
        if tipo == "buscar_spotify" and alvo:
            return {"resposta": self._abrir_busca_spotify(alvo)[1], "skill": "acao_ia:buscar_spotify"}
        if tipo == "abrir_app" and alvo:
            return {"resposta": self.apps.abrir(alvo)[1], "skill": "acao_ia:abrir_app"}
        if tipo == "fechar_app" and alvo:
            return {"resposta": self.apps.fechar(alvo)[1], "skill": "acao_ia:fechar_app"}
        if tipo == "abrir_pasta" and alvo:
            return {"resposta": self.pc.abrir_pasta(alvo)[1], "skill": "acao_ia:abrir_pasta"}
        if tipo == "focar_janela" and alvo:
            return {"resposta": self.pc.focar_janela(alvo)[1], "skill": "acao_ia:focar_janela"}
        if tipo == "buscar_web" and alvo:
            webbrowser.open("https://www.google.com/search?q=" + urllib.parse.quote_plus(alvo))
            return {"resposta": f"Pesquisando '{alvo}'.", "skill": "acao_ia:buscar_web"}
        return None

    def _carregar_extras(self) -> list[dict[str, Any]]:
        extras: list[dict[str, Any]] = []
        for arq in sorted(pasta_skills_extras().glob("*.json")):
            try:
                cfg = json.loads(arq.read_text(encoding="utf-8"))
                sid = str(cfg.get("id") or arq.stem).strip()
                gats = [_normalizar(str(g)) for g in cfg.get("gatilhos", []) if str(g).strip()]
                if gats:
                    def _mk(c: dict[str, Any], s: str, gs: list[str]) -> Callable[..., dict[str, Any] | None]:
                        def _r(_t: str, n: str, _x: dict[str, Any], forcar: bool = False) -> dict[str, Any] | None:
                            if not forcar and not any(g in n for g in gs):
                                return None
                            if c.get("abrir_app"):
                                self.apps.abrir(str(c["abrir_app"]))
                            if c.get("abrir_url"):
                                webbrowser.open(str(c["abrir_url"]))
                            return {"resposta": str(c.get("resposta") or "Skill executada."), "skill": s}
                        return _r
                    extras.append({"id": sid, "nome": str(cfg.get("nome") or sid), "descricao": str(cfg.get("descricao") or "Skill JSON"), "exemplo": gats[0], "origem": f"json:{arq.name}", "ativo": self._esta_ativa(sid), "handler": _mk(cfg, sid, gats)})
            except Exception:
                continue
        for arq in sorted(pasta_skills_extras().glob("*.py")):
            if arq.name.startswith("_"):
                continue
            try:
                spec = importlib.util.spec_from_file_location(f"stark_skill_{arq.stem}", arq)
                if spec and spec.loader:
                    mod = importlib.util.module_from_spec(spec)
                    spec.loader.exec_module(mod)
                    fn = getattr(mod, "executar", None)
                    info = getattr(mod, "SKILL_INFO", {}) or {}
                    if callable(fn):
                        sid = str(info.get("id") or arq.stem).strip()
                        extras.append({"id": sid, "nome": str(info.get("nome") or sid), "descricao": str(info.get("descricao") or "Skill Python"), "exemplo": str(info.get("exemplo") or ""), "origem": f"py:{arq.name}", "ativo": self._esta_ativa(sid), "handler": lambda t, _n, c, f=fn, s=sid, forcar=False: (r := f(t, {**c, "forcar": forcar})) and isinstance(r, dict) and r.get("resposta") and {**r, "skill": r.get("skill", s)} or None})
            except Exception:
                continue
        return extras

    def recarregar(self) -> int:
        nativas = [
            {"id": "sistema_stark", "nome": "Controle do Sistema Stark", "descricao": "Olho, Menu, Chat, Holograma e Tema.", "exemplo": "abre o olho de Deus", "origem": "nativa", "ativo": self._esta_ativa("sistema_stark"), "handler": self._skill_sistema_stark},
            {"id": "tradutor_google", "nome": "Tradutor Rápido (AUTO Google)", "descricao": "Identifica idioma automaticamente e traduz no card 10s.", "exemplo": "traduz sistema online para inglês", "origem": "nativa", "ativo": self._esta_ativa("tradutor_google"), "handler": self._skill_tradutor},
            {"id": "localizacao_holograma", "nome": "Localização (Globo Zoom)", "descricao": "Mostra globo, zoom no Brasil e seta.", "exemplo": "onde eu estou?", "origem": "nativa", "ativo": self._esta_ativa("localizacao_holograma"), "handler": self._skill_localizacao},
            {"id": "controle_pc", "nome": "Controle do PC (Windows)", "descricao": "Volume, mídia, print, janelas, pastas e bloqueio.", "exemplo": "aumenta o volume", "origem": "nativa", "ativo": self._esta_ativa("controle_pc"), "handler": self._skill_pc_controle},
            {"id": "spotify_busca", "nome": "Spotify (Busca Direta)", "descricao": "Abre o Spotify já pesquisando música ou artista.", "exemplo": "abra o spotify e pesquise homem de ferro", "origem": "nativa", "ativo": self._esta_ativa("spotify_busca"), "handler": self._skill_spotify},
            {"id": "controle_apps", "nome": "Controle de Apps", "descricao": "Abre/fecha apps no Windows.", "exemplo": "abrir calculadora", "origem": "nativa", "ativo": self._esta_ativa("controle_apps"), "handler": self._skill_apps},
            {"id": "diagnostico_pc", "nome": "Diagnóstico do PC", "descricao": "CPU, RAM e disco.", "exemplo": "status do pc", "origem": "nativa", "ativo": self._esta_ativa("diagnostico_pc"), "handler": self._skill_diagnostico_pc},
            {"id": "hora_data", "nome": "Hora e Data", "descricao": "Hora e data local.", "exemplo": "que horas são?", "origem": "nativa", "ativo": self._esta_ativa("hora_data"), "handler": self._skill_hora_data},
            {"id": "notas_lembretes", "nome": "Notas e Lembretes", "descricao": "Notas locais.", "exemplo": "anota revisar código", "origem": "nativa", "ativo": self._esta_ativa("notas_lembretes"), "handler": self._skill_notas},
            {"id": "buscar_web", "nome": "Busca na Web", "descricao": "Pesquisa no navegador.", "exemplo": "pesquisar na internet qt", "origem": "nativa", "ativo": self._esta_ativa("buscar_web"), "handler": self._skill_buscar_web},
        ]
        with self._lock:
            self._skills = nativas + self._carregar_extras()
            return len(self._skills)

    def listar(self) -> list[dict[str, Any]]:
        with self._lock:
            return [{k: v for k, v in s.items() if k != "handler"} for s in self._skills]

    def tentar_executar(self, mensagem: str, contexto: dict[str, Any] | None = None) -> dict[str, Any] | None:
        norm = _normalizar(mensagem)
        if not norm:
            return None
        with self._lock:
            ativas = [s for s in self._skills if s.get("ativo", True)]
        for skill in ativas:
            try:
                res = skill["handler"](mensagem, norm, contexto or {}, forcar=False)
                if isinstance(res, dict) and res.get("resposta"):
                    return res
            except Exception as exc:
                return {"resposta": f"Erro na skill '{skill['nome']}': {exc}", "skill": skill["id"]}
        return None

    def executar_por_id(self, skill_id: str, argumento: str = "", contexto: dict[str, Any] | None = None) -> dict[str, Any]:
        with self._lock:
            alvo = next((s for s in self._skills if s["id"] == skill_id), None)
        if alvo is None:
            return {"resposta": f"Skill '{skill_id}' não encontrada.", "skill": skill_id}
        res = alvo["handler"](argumento, _normalizar(argumento), contexto or {}, forcar=True)
        return res if isinstance(res, dict) and res.get("resposta") else {"resposta": f"Skill '{alvo['nome']}' executada.", "skill": skill_id}