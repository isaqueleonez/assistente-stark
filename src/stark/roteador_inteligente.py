"""Interpretador local inteligente para comandos no modo Render.

Trata erros de digitacao comuns, comandos compostos ("abra X e coloque Y"),
variacoes de imperativo ("abra", "feche", "coloque", "toque"), fallback opcional
via Ollama local (qwen2.5:1.5b) com allowlist estrita e aviso quando o Render
finge ter executado uma acao no PC.
"""

from __future__ import annotations

import difflib
import json
import logging
import re
import unicodedata
import urllib.error
import urllib.request
from typing import Any

from stark.visao_modelo import env_visao

logger = logging.getLogger(__name__)

# Apps conhecidos para correcao leve de digitacao (cutoff >= 0.80, len >= 4).
_APP_ALVOS: tuple[str, ...] = (
    "spotify",
    "chrome",
    "firefox",
    "vivaldi",
    "edge",
    "vscode",
    "discord",
    "steam",
    "telegram",
    "whatsapp",
    "notepad",
    "calculadora",
    "explorer",
    "powershell",
    "paint",
    "word",
    "excel",
    "obs",
    "youtube",
    "gmail",
    "maps",
)

# Atalhos que mapeiam direto para ferramentas sem argumento do ToolRegistry.
_APP_ATALHOS_EXATOS: dict[str, str] = {
    "whatsapp": "abrir_whatsapp_web",
    "whatsapp web": "abrir_whatsapp_web",
    "gmail": "abrir_gmail",
    "maps": "abrir_maps",
    "google maps": "abrir_maps",
    "youtube studio": "abrir_youtube_studio",
    "meu canal": "abrir_meu_canal",
}

_NAO_E_APP = frozenset({
    "mente", "a mente", "sua mente", "coracao", "o coracao", "excecao",
    "mao", "a mao", "boca", "a boca", "porta", "a porta", "janela", "a janela",
    "olhos", "os olhos", "jogo comigo", "o jogo comigo", "conta", "a conta",
})

# Substituicoes de digitacao preservando texto fora do termo (case-insensitive).
_TYPOS: tuple[tuple[str, str], ...] = (
    (r"\b(?:sportfy|spotfy|spotiify|spotifay|spotifi|spotyfi|espotify|spottify|spoyify|spodify)\b", "spotify"),
    (r"\bhomen\b", "homem"),
    (r"\b(?:youtbe|yotube|youtobe|youtub|yutube)\b", "youtube"),
    (r"\b(?:chorme|crome)\b", "chrome"),
    (r"\b(?:whatssap|whatsap|wathsapp|wpp|whats|zap)\b", "whatsapp"),
    (r"\b(?:olho\s+d[ei]\s+deuz|olhode\s+deus|olho\s+de\s+deuz)\b", "olho de deus"),
    (r"\b(?:muscia|msica|muisca|mussica)\b", "musica"),
    (r"\b(?:vivald)\b", "vivaldi"),
    (r"\b(?:discor)\b", "discord"),
)

_VERBOS_RE = (
    r"(?:abr(?:ir|e|a)|fech(?:ar|a|e)|coloc(?:ar|a|o)|coloque|bot(?:ar|a|e)|"
    r"p[oõ]e|ponha|toc(?:ar|a)|toque|reproduz(?:ir|a)?|aument(?:ar|a|e)|"
    r"abaix(?:ar|a|e)|diminu(?:ir|i|a)|sub(?:ir|a)|sob[ae]|baix(?:ar|a|e)|"
    r"mut(?:ar|a|e)|desmut(?:ar|a|e)|silenci(?:ar|a|e)|paus(?:ar|a|e)|"
    r"continu(?:ar|a|e)|retom(?:ar|a|e)|pul(?:ar|a|e)|avan[cç](?:ar|a|e)|"
    r"volt(?:ar|a|e)|lig(?:ar|a)|ligue|ativ(?:ar|a|e)|deslig(?:ar|a)|desligue|"
    r"desativ(?:ar|a|e)|inici(?:ar|a|e)|execut(?:ar|a|e)|rod(?:ar|a|e)|"
    r"tir(?:ar|a|e)|descrev(?:er|e|a)|lei[ae]|otimiz(?:ar|a|e)|"
    r"diagnostic(?:ar|a)|diagnostique|bloque(?:ar|ia|ie)|tranc(?:ar|a)|tranque|"
    r"pesquis(?:ar|a|e)|busc(?:ar|a)|busque|mostr(?:ar|a|e))"
)

_SEP_COMPOSTO_RE = re.compile(
    r"\s*;\s*"
    r"|\s*,\s*(?:(?:e|depois|ent[aã]o)\s+)?(?=" + _VERBOS_RE + r"\b)"
    r"|\s+e\s+(?:(?:depois|j[aá]|tamb[eé]m|ent[aã]o)\s+)?(?=" + _VERBOS_RE + r"\b)"
    r"|\s+(?:depois|ent[aã]o)\s+(?=" + _VERBOS_RE + r"\b)",
    re.IGNORECASE,
)

# Prefixo de comandos de seguranca/meta/texto livre que nunca devem ser divididos.
_PREFIXOS_LEGADO = (
    "dry run ", "dryrun ", "simular clique ", "testar clique ",
    "ensaio ", "apontar ", "aponta ", "procure na tela ",
    "/cmd ", "executar comando ", "pesquisar ", "buscar na web ",
    "lembrar ", "lembra que ", "anotar na memoria ", "esquecer ",
    "adicionar tarefa ", "nova tarefa ", "concluir tarefa ",
    "apagar tarefa ", "remover tarefa ", "ler nota ", "acionar alexa ",
    "abrir site ", "calcular ", "quanto e ", "mudar visual ", "mudar tema ",
    "abrir aparelho ",
)

_EXATOS_LEGADO = frozenset({
    "parar", "stop", "abortar", "emergencia", "parada de emergencia",
    "retomar", "retomar stark", "destravar emergencia", "resetar emergencia",
    "doctor", "/doctor", "readiness", "/readiness", "checar sistema",
    "verificar sistema", "doctor ping", "/doctor --ping", "doctor --ping",
    "dry run", "status dry run", "dry run status", "dry run on",
    "ligar dry run", "ativar dry run", "modo dry run on",
    "dry run off", "desligar dry run", "desativar dry run", "modo dry run off",
    "menu", "/menu", "ajuda", "/ajuda", "comandos", "/comandos",
    "recursos", "o que voce faz",
    "bloquear stark", "trava stark", "travar stark", "ativar bloqueio", "modo bloqueio",
    "desbloquear stark", "destravar stark", "remover bloqueio", "tirar bloqueio",
})

# Allowlist estrita para o classificador Ollama local (qwen2.5:1.5b).
_OLLAMA_NO_ARG = frozenset({
    "olho_de_deus", "aumentar_volume", "abaixar_volume", "mutar_volume",
    "play_pause_musica", "proxima_musica", "musica_anterior", "tirar_print",
    "descrever_tela", "ligar_visao_tela", "desligar_visao_tela", "otimizar_pc",
    "diagnosticar_pc", "saude_do_pc", "bloquear_tela", "list_open_apps",
    "abrir_whatsapp_web", "abrir_gmail", "abrir_maps", "iniciar_pomodoro",
    "parar_pomodoro", "status_pomodoro", "listar_tarefas", "listar_lembretes",
    "current_time", "velocidade_internet", "endereco_ip_local", "uso_de_disco",
    "processos_pesados",
})
_OLLAMA_COM_ARG = frozenset({
    "open_app", "close_app", "tocar_spotify", "open_website", "web_search",
})
CRITICOS_MAP: dict[str, str] = {
    "desligar_pc": "desligar o PC",
    "reiniciar_pc": "reiniciar o PC",
    "suspender_pc": "suspender o PC",
}

_HINT_ACAO_RE = re.compile(
    r"\b(?:abr|fech|toc|toqu|coloc|coloqu|bot|poe|ponha|reproduz|ouvir|escut|"
    r"aument|abaix|diminu|mut|paus|pul|avanc|deslig|reinici|suspen|brilho|"
    r"tela|print|screenshot|volume|musica|som|spotify|olho\s+de\s+deus|chrome|"
    r"youtube|terminal|bloque|tranc|otimiz|diagnostic|visao)\w*",
    re.IGNORECASE,
)

_PERGUNTA_RE = re.compile(
    r"^(?:como|por\s+que|porque|o\s+que|qual|quais|quem|onde|quando|"
    r"explique|me\s+explique|resuma|traduza|defina|diferenca\s+entre)\b",
    re.IGNORECASE,
)

_FAKE_EXEC_RE = (
    re.compile(r"enviando\s+(?:a\s+linha\s+de\s+comando|os\s+comandos?|o\s+comando).*terminal"),
    re.compile(r"iniciando\s+o\s+protocolo\s+olho\s+de\s+deus"),
    re.compile(r"abrindo\s+o\s+(?:spotify|chrome|navegador|olho\s+de\s+deus|bloco\s+de\s+notas|terminal|vs\s*code|whatsapp|discord|youtube|calculadora)"),
    re.compile(r"colocando\s+.{1,70}\s+para\s+tocar"),
    re.compile(r"executando\s+.{1,70}\s+(?:no\s+(?:seu\s+)?pc|no\s+terminal|localmente)"),
)

_NEGACAO_RE = re.compile(
    r"nao\s+(?:consigo|tenho\s+acesso|posso|executo|abri|foi\s+possivel|tenho\s+como)|sem\s+acesso"
)


def _norm(texto: str) -> str:
    sem = "".join(c for c in unicodedata.normalize("NFKD", texto) if not unicodedata.combining(c))
    sem = re.sub(r"\s+", " ", sem.strip().lower())
    return re.sub(r"[?!.,;:]+$", "", sem).strip()


def _corrigir_typos(texto: str) -> str:
    s = texto
    for padrao, troca in _TYPOS:
        s = re.sub(padrao, troca, s, flags=re.IGNORECASE)
    return s


def _limpar_cortesias(texto: str) -> str:
    s = texto.strip().rstrip("?!.,;:")
    s = re.sub(
        r"^(?:(?:ei|oi|ola|stark|jarvis|sexta[- ]?feira)[\s,]+|por\s+favor[\s,]+|pfv[\s,]+)+",
        "",
        s,
        flags=re.IGNORECASE,
    ).strip()
    s2 = re.sub(
        r"(?:\s*,?\s*(?:por\s+favor|pfv|por\s+gentileza|agora\s+mesmo|agora|ai|pra\s+mim|senhor|stark))+$",
        "",
        s,
        flags=re.IGNORECASE,
    ).strip()
    return s2 or s


def _limpar_busca_musica(texto: str) -> str:
    s = _corrigir_typos(_limpar_cortesias(texto)).strip(" \"'")
    s = re.sub(r"\s+(?:no|na|pelo)\s+spotify$", "", s, flags=re.IGNORECASE).strip()
    s = re.sub(
        r"^(?:(?:a|uma|o|um)\s+)?(?:m[uú]sica|faixa|som|can[cç][aã]o|trilha(?:\s+sonora)?)\s+(?:(?:d[eo]s?|das?|sobre)\s+)?",
        "",
        s,
        flags=re.IGNORECASE,
    ).strip()
    return s.strip(" \"'?!.,;:")


def _corrigir_app(nome: str) -> str:
    limpo = _norm(_corrigir_typos(nome))
    limpo = re.sub(r"^(?:o|a|os|as|meu|minha|programa|aplicativo|app)\s+", "", limpo).strip()
    if limpo and " " not in limpo and len(limpo) >= 4:
        achados = difflib.get_close_matches(limpo, _APP_ALVOS, n=1, cutoff=0.80)
        if achados:
            return achados[0]
    return limpo


def parece_saida_terminal(texto: str) -> bool:
    """Detecta colagem acidental de saida do proprio terminal (ex.: [DRY RUN/UIA])."""
    return bool(re.match(r"^\[(?:DRY RUN|OK|ERRO|AVISO|INFO)(?:[ /:\]]|$)", texto.strip(), re.IGNORECASE))


def deve_ir_direto_legado(texto: str) -> bool:
    chave = _norm(texto)
    return chave in _EXATOS_LEGADO or any(chave.startswith(p) for p in _PREFIXOS_LEGADO)


def _interpretar_segmento(seg: str, ctx_app: str | None) -> tuple[str, str | None] | None:
    s = _limpar_cortesias(_corrigir_typos(seg))
    if not s:
        return None
    k = _norm(s)

    # 1) Olho de Deus (todas as variacoes)
    if re.match(
        r"^(?:(?:abr(?:ir|e|a)|ativ(?:ar|a|e)|inici(?:ar|a|e)|lig(?:ar|a)|ligue|"
        r"execut(?:ar|a|e)|rod(?:ar|a|e)|mostr(?:ar|a|e))\s+)?"
        r"(?:o\s+|a\s+|protocolo\s+)?olho\s+de\s+deus$",
        k,
    ):
        return ("olho_de_deus", None)

    # 2) Criticos (sempre passam por confirmacao em _executar_plano)
    if re.match(r"^deslig(?:ar|a|ue)\s+(?:o\s+)?(?:pc|computador)$", k):
        return ("desligar_pc", None)
    if re.match(r"^reinici(?:ar|a|e)\s+(?:o\s+)?(?:pc|computador)$", k):
        return ("reiniciar_pc", None)
    if re.match(r"^suspend(?:er|a|e)\s+(?:o\s+)?(?:pc|computador)$", k):
        return ("suspender_pc", None)

    # 3) Spotify / musica
    m_sp1 = re.match(
        r"^(?:toc(?:ar|a)|toque|coloc(?:ar|a)|coloque|bot(?:ar|a|e)|p[oõ]e|ponha|"
        r"reproduz(?:ir|a)?|(?:quero\s+)?(?:ouvir|escutar))\s+"
        r"(?:no\s+spotify\s+|na\s+spotify\s+|pelo\s+spotify\s+|spotify\s+)(.+)$",
        s,
        re.IGNORECASE,
    )
    if m_sp1:
        busca = _limpar_busca_musica(m_sp1.group(1))
        return ("tocar_spotify", busca) if busca else ("open_app", "spotify")

    m_sp2 = re.match(
        r"^(?:toc(?:ar|a)|toque|coloc(?:ar|a)|coloque|bot(?:ar|a|e)|p[oõ]e|ponha|"
        r"reproduz(?:ir|a)?|(?:quero\s+)?(?:ouvir|escutar))\s+(.+?)\s+(?:no|na|pelo)\s+spotify$",
        s,
        re.IGNORECASE,
    )
    if m_sp2:
        busca = _limpar_busca_musica(m_sp2.group(1))
        return ("tocar_spotify", busca) if busca else ("open_app", "spotify")

    m_mus = re.match(
        r"^(?:toc(?:ar|a)|toque|coloc(?:ar|a)|coloque|bot(?:ar|a|e)|p[oõ]e|ponha|"
        r"reproduz(?:ir|a)?|(?:quero\s+)?(?:ouvir|escutar))\s+"
        r"(?:(?:a|uma|o|um)\s+)?(?:m[uú]sica|faixa|can[cç][aã]o|trilha(?:\s+sonora)?)\s+(?:(?:d[eo]s?|das?|sobre)\s+)?(.+)$",
        s,
        re.IGNORECASE,
    )
    if m_mus:
        busca = _limpar_busca_musica(m_mus.group(1))
        if busca:
            return ("tocar_spotify", busca)

    if ctx_app == "spotify":
        m_ctx = re.match(
            r"^(?:toc(?:ar|a)|toque|coloc(?:ar|a)|coloque|bot(?:ar|a|e)|p[oõ]e|ponha|"
            r"reproduz(?:ir|a)?|ouvir|escutar)\s+(.+)$",
            s,
            re.IGNORECASE,
        )
        if m_ctx:
            busca = _limpar_busca_musica(m_ctx.group(1))
            if busca:
                return ("tocar_spotify", busca)

    # 4) Volume, midia e visao (imperativos flexiveis)
    if re.match(r"^(?:aument(?:ar|a|e)|sub(?:ir|a)|sobe)\s+(?:o\s+)?volume$", k):
        return ("aumentar_volume", None)
    if re.match(r"^(?:abaix(?:ar|a|e)|baix(?:ar|a|e)|diminu(?:ir|i|a))\s+(?:o\s+)?volume$", k):
        return ("abaixar_volume", None)
    if re.match(r"^(?:mut(?:ar|a|e)|desmut(?:ar|a|e)|silenci(?:ar|a|e))(?:\s+(?:o\s+)?(?:volume|som|audio))?$", k):
        return ("mutar_volume", None)
    if re.match(r"^(?:paus(?:ar|a|e)|continu(?:ar|a|e)|retom(?:ar|a|e))(?:\s+(?:a\s+|o\s+)?(?:musica|som|audio|faixa))?$", k):
        return ("play_pause_musica", None)
    if re.match(r"^(?:pul(?:ar|a|e)|avan[cç](?:ar|a|e))\s+(?:a\s+)?(?:musica|faixa)$", k):
        return ("proxima_musica", None)
    if re.match(r"^volt(?:ar|a|e)\s+(?:a\s+)?(?:musica|faixa)$", k):
        return ("musica_anterior", None)
    if re.match(r"^(?:lig(?:ar|a)|ligue|ativ(?:ar|a|e))\s+(?:a\s+)?visao(?:\s+da\s+tela)?$", k):
        return ("ligar_visao_tela", None)
    if re.match(r"^(?:deslig(?:ar|a)|desligue|desativ(?:ar|a|e))\s+(?:a\s+)?visao(?:\s+da\s+tela)?$", k):
        return ("desligar_visao_tela", None)
    if re.match(r"^tir(?:ar|a|e)\s+(?:um\s+)?(?:print|screenshot|captura(?:\s+da\s+tela)?)$", k):
        return ("tirar_print", None)
    if re.match(r"^(?:descrev(?:er|e|a)|lei[ae])\s+(?:a\s+|minha\s+)?tela$", k):
        return ("descrever_tela", None)
    if re.match(r"^(?:otimiz(?:ar|a|e))\s+(?:o\s+)?(?:pc|computador|sistema)$", k):
        return ("otimizar_pc", None)
    if re.match(r"^(?:diagnostic(?:ar|a)|diagnostique)\s+(?:o\s+)?(?:pc|computador)$", k):
        return ("diagnosticar_pc", None)
    if re.match(r"^(?:bloque(?:ar|ia|ie)|tranc(?:ar|a)|tranque)\s+(?:a\s+|o\s+)?(?:tela|pc|computador)$", k):
        return ("bloquear_tela", None)

    # 5) Fechar app
    m_fechar = re.match(r"^fech(?:ar|a|e)\s+(?:o\s+|a\s+)?(.+)$", s, re.IGNORECASE)
    if m_fechar:
        alvo_raw = _norm(m_fechar.group(1))
        if alvo_raw and alvo_raw not in _NAO_E_APP:
            return ("close_app", _corrigir_app(m_fechar.group(1)))

    # 6) Abrir app / atalho web conhecido / site
    m_abrir = re.match(r"^abr(?:ir|e|a)\s+(?:o\s+|a\s+|meu\s+|minha\s+)?(.+)$", s, re.IGNORECASE)
    if m_abrir:
        bruto_alvo = m_abrir.group(1).strip()
        alvo_k = _norm(bruto_alvo)
        if not alvo_k or alvo_k in _NAO_E_APP:
            return None
        if alvo_k == "olho de deus":
            return ("olho_de_deus", None)
        if alvo_k in _APP_ATALHOS_EXATOS:
            return (_APP_ATALHOS_EXATOS[alvo_k], None)
        if re.match(r"^(?:https?://)?[a-z0-9-]+(?:\.[a-z0-9-]+)+(?:/\S*)?$", alvo_k):
            return ("open_website", bruto_alvo)
        return ("open_app", _corrigir_app(bruto_alvo))

    return None


def _classificar_ollama(texto: str) -> list[tuple[str, str | None]]:
    if env_visao("STARK_OLLAMA_ROUTER", "1").lower() in {"0", "false", "nao", "off"}:
        return []
    k = _norm(texto)
    if not k or len(k) > 220:
        return []
    if _PERGUNTA_RE.search(k) or not _HINT_ACAO_RE.search(k):
        return []

    modelo = env_visao("STARK_OLLAMA_MODEL", "qwen2.5:1.5b")
    base_url = env_visao("STARK_OLLAMA_URL", "http://127.0.0.1:11434").rstrip("/")
    endpoint = base_url if base_url.endswith("/api/chat") else f"{base_url}/api/chat"

    permitidas = sorted(_OLLAMA_NO_ARG | _OLLAMA_COM_ARG | set(CRITICOS_MAP.keys()))
    prompt_sys = (
        "Classifique o comando do usuario em acoes locais do PC. "
        "Responda APENAS JSON: {\"acoes\": [{\"tool\": \"nome\", \"arg\": \"texto ou null\"}]}. "
        "Se for conversa, duvida ou nao houver comando claro, responda {\"acoes\": []}. "
        "Tools permitidas: " + ", ".join(permitidas) + ". "
        "Para musica no spotify use tool='tocar_spotify' com arg=nome limpo da musica/artista."
    )
    payload = json.dumps({
        "model": modelo,
        "stream": False,
        "format": "json",
        "keep_alive": "2m",
        "options": {"temperature": 0.0},
        "messages": [
            {"role": "system", "content": prompt_sys},
            {"role": "user", "content": _corrigir_typos(texto)},
        ],
    }).encode("utf-8")

    req = urllib.request.Request(
        endpoint,
        data=payload,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=6.0) as resp:
            bruto = json.loads(resp.read().decode("utf-8", errors="replace"))
        conteudo = str(((bruto.get("message") or {}).get("content")) or "").strip()
        obj = json.loads(conteudo)
        itens = obj.get("acoes") if isinstance(obj, dict) else None
        if not isinstance(itens, list):
            return []
        saida: list[tuple[str, str | None]] = []
        for item in itens[:4]:
            if not isinstance(item, dict):
                continue
            tool = str(item.get("tool") or "").strip()
            arg_raw = item.get("arg")
            arg = None if arg_raw is None else str(arg_raw).strip()
            if tool in _OLLAMA_NO_ARG or tool in CRITICOS_MAP:
                saida.append((tool, None))
            elif tool in _OLLAMA_COM_ARG and arg and len(arg) <= 120:
                if tool in ("open_app", "close_app"):
                    arg = _corrigir_app(arg)
                elif tool == "tocar_spotify":
                    arg = _limpar_busca_musica(arg)
                if arg:
                    saida.append((tool, arg))
        return saida
    except (urllib.error.URLError, TimeoutError, OSError, json.JSONDecodeError, ValueError):
        return []
    except Exception:  # noqa: BLE001
        logger.debug("classificador ollama falhou", exc_info=True)
        return []


def planejar_acoes(
    texto: str,
    *,
    permitir_ollama: bool = False,
    so_ollama: bool = False,
) -> tuple[list[tuple[str, str | None]], str]:
    """Devolve (lista_de_acoes, trecho_nao_reconhecido)."""
    if so_ollama:
        return (_classificar_ollama(texto), "") if permitir_ollama else ([], "")

    limpo = _limpar_cortesias(_corrigir_typos(texto))
    partes = [p.strip() for p in _SEP_COMPOSTO_RE.split(limpo) if p.strip()]
    if not partes:
        return ([], "")

    acoes: list[tuple[str, str | None]] = []
    nao_reconhecidas: list[str] = []
    ctx_app: str | None = None

    for parte in partes[:4]:
        item = _interpretar_segmento(parte, ctx_app)
        if item is not None:
            acoes.append(item)
            if item[0] == "open_app" and item[1] == "spotify":
                ctx_app = "spotify"
            elif item[0] == "tocar_spotify":
                ctx_app = "spotify"
        else:
            nao_reconhecidas.append(parte)

    # Em frases unicas que nao bateram, retorna vazio para deixar o legado e o Render agirem.
    if not acoes:
        if permitir_ollama:
            return (_classificar_ollama(texto), "")
        return ([], "")

    return (acoes, "; ".join(nao_reconhecidas))


def filtrar_resposta_render(resposta: str) -> str:
    """Avisa o usuario se o Render alegar ter executado acoes locais no PC."""
    if not resposta:
        return resposta
    norm = _norm(resposta)
    if _NEGACAO_RE.search(norm):
        return resposta
    if any(pad.search(norm) for pad in _FAKE_EXEC_RE):
        return (
            resposta
            + "\n\n[Aviso local: o servidor Render nao tem acesso ao seu PC — essa acao NAO foi executada.]"
        )
    return resposta
