"""Modo fake:demo — simula comandos, visao e chat sem gastar cota nem agir no PC."""

from __future__ import annotations

import re
import threading
import unicodedata

from stark.visao_modelo import env_visao

_lock = threading.Lock()
_override_sessao: bool | None = None

_ROTAS_TOUR: tuple[str, ...] = (
    "abra o olho de Deus",
    "abra o sportfy e coloque a musica do homen de ferro",
    "dry run Minimizar",
    "desligar o pc agora",
    "aumentar volume",
    "[DRY RUN/UIA]",
    "qual a capital do japao",
)


def _norm(texto: str) -> str:
    sem = "".join(c for c in unicodedata.normalize("NFKD", texto) if not unicodedata.combining(c))
    return re.sub(r"[?!.,;:]+$", "", re.sub(r"\s+", " ", sem.strip().lower())).strip()


def esta_ativo() -> bool:
    """True quando fake:demo esta ligado na sessao ou via .env."""
    with _lock:
        ov = _override_sessao
    if ov is not None:
        return ov
    flag = env_visao("STARK_FAKE_DEMO", "0").lower()
    modo = env_visao("STARK_MODO_IA", "").lower()
    return flag in {"1", "true", "sim", "on"} or modo == "fake:demo"


def definir_ativo(valor: bool | None) -> bool:
    global _override_sessao
    with _lock:
        _override_sessao = valor
    return esta_ativo()


def simular_chat_render(texto: str) -> str:
    return (
        f"[FAKE:DEMO] Não enviei ao Render nem gastei cota.\n"
        f"Mensagem que iria para POST /conversar: {texto.strip()!r}"
    )


def simular_comando(texto: str, *, mostrar_overlay: bool = True) -> str:
    """Simula qualquer comando com zero chamadas de API e zero acoes destrutivas."""
    from stark import roteador_inteligente as ri

    bruto = texto.strip()
    chave = _norm(bruto)

    if chave in ("parar", "stop", "abortar", "emergencia", "parada de emergencia"):
        return "[FAKE:DEMO] Parada de emergência simulada (nenhuma ação real em execução)."

    if chave in ("retomar", "retomar stark", "destravar emergencia", "resetar emergencia"):
        return "[FAKE:DEMO] Trava de emergência simulada como liberada."

    if chave in ("doctor", "/doctor", "readiness", "/readiness", "checar sistema", "verificar sistema"):
        from stark import doctor

        return doctor.formatar_relatorio(doctor.executar_diagnostico(salvar=False))

    if chave in ("menu", "/menu", "ajuda", "/ajuda", "comandos", "/comandos"):
        return (
            "[FAKE:DEMO ATIVO — zero cota e zero ações reais no PC]\n"
            "- demo off      -> volta para o modo normal\n"
            "- demo status   -> confere se o modo simulado está ligado\n"
            "- demo rodar    -> testa o roteamento de 7 comandos de exemplo\n"
            "- Qualquer comando (ex.: 'abra o spotify e toque X', 'dry run Minimizar', "
            "'desligar o pc') mostra a rota exata que seria executada."
        )

    if ri.parece_saida_terminal(bruto):
        return "[FAKE:DEMO] Bloqueado: parece saída colada do terminal (não iria ao Render)."

    m_alvo = re.match(
        r"^(?:dry\s*run|simular\s+clique|testar\s+clique|ensaio(?:\s+visual)?|"
        r"apontar(?:\s+dry\s*run|\s+na\s+tela)?|aponta(?:\s+na\s+tela)?|procure\s+na\s+tela)\s+(.+)$",
        bruto,
        re.IGNORECASE,
    )
    if m_alvo:
        alvo = m_alvo.group(1).strip().rstrip("?!.")
        cx, cy = 960, 540
        nota_ov = ""
        if mostrar_overlay:
            try:
                from stark import overlay_dryrun

                ok = overlay_dryrun.mostrar_alvo(
                    cx - 75, cy - 22, cx + 75, cy + 22, cx, cy, f"[DEMO] {alvo}", duracao_s=2.5
                )
                nota_ov = " e destacado na tela" if ok else " (overlay indisponível)"
            except Exception:
                nota_ov = ""
        return (
            f"[FAKE:DEMO] Alvo '{alvo}' simulado em ({cx}, {cy}) | conf=99% | 0ms "
            f"(sem UIA/Gemini, sem clique{nota_ov})."
        )

    if chave in ("descrever tela", "descreve a tela", "o que tem na minha tela", "leia a tela"):
        return "[FAKE:DEMO] Leitura de tela simulada (0ms, sem chamar Gemini Vision)."

    if re.match(r"^(?:(?:ajustar|colocar|mudar|definir|por)\s+(?:o\s+)?)?brilho\b", chave):
        return "[FAKE:DEMO] Ajuste/leitura de brilho simulado (nenhum hardware alterado)."

    acoes, sobra = ri.planejar_acoes(bruto, permitir_ollama=False)
    if acoes:
        linhas: list[str] = []
        for idx, (nome, arg) in enumerate(acoes):
            if nome in ri.CRITICOS_MAP:
                linhas.append(
                    f"[FAKE:DEMO] Pediria confirmação ('sim'/'nao') para: {ri.CRITICOS_MAP[nome]} ({nome})."
                )
                continue
            if (
                nome == "open_app"
                and (arg or "").strip().lower() == "spotify"
                and idx + 1 < len(acoes)
                and acoes[idx + 1][0] in ("tocar_spotify", "tocar_musica")
            ):
                linhas.append("[FAKE:DEMO] open_app('spotify') pulado (dedup com próxima ação do Spotify).")
                continue
            if arg is None:
                linhas.append(f"[FAKE:DEMO] Executaria: {nome}()")
            else:
                linhas.append(f"[FAKE:DEMO] Executaria: {nome}({arg!r})")
        if sobra:
            linhas.append(f"[FAKE:DEMO] Trecho não reconhecido localmente: {sobra!r}")
        return "\n".join(linhas)

    return simular_chat_render(bruto)


def rodar_tour() -> str:
    saida = ["=== TOUR FAKE:DEMO (0ms de API | nenhuma ação real) ==="]
    for frase in _ROTAS_TOUR:
        res = simular_comando(frase, mostrar_overlay=False).replace("\n", " | ")
        saida.append(f"  > {frase}\n    {res}")
    return "\n".join(saida)


def processar_controle(texto: str) -> str | None:
    """Intercepta demo on/off/status/rodar antes do roteamento normal."""
    chave = _norm(texto)
    if chave in ("demo on", "fake:demo on", "modo demo on", "ligar demo", "ativar demo", "iniciar demo"):
        definir_ativo(True)
        return (
            "Modo fake:demo ATIVADO nesta sessão (zero cota, zero chamadas ao Render/Gemini/Ollama "
            "e nenhuma ação real no PC). Use 'demo rodar' para testar ou 'demo off' para sair."
        )
    if chave in ("demo off", "fake:demo off", "modo demo off", "desligar demo", "desativar demo", "sair demo"):
        definir_ativo(False)
        return "Modo fake:demo DESLIGADO. Execução local e Render voltaram ao normal."
    if chave in ("demo", "fake:demo", "demo status", "status demo", "fake:demo status"):
        estado = "ATIVO" if esta_ativo() else "DESLIGADO"
        return f"Modo fake:demo: {estado}. Comandos: demo on | demo off | demo rodar."
    if chave in ("demo rodar", "demo tour", "fake:demo rodar", "rodar demo", "testar demo"):
        return rodar_tour()
    return None
