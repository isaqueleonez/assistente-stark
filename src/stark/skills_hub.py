"""Central de integração das skills modulares e do tema do Stark (v2.0.25+)."""

from __future__ import annotations
import sys

import json
import os
from pathlib import Path
from typing import Any

from stark.skills import (
    big_data_fts,
    casa_inteligente,
    contexto_ativo,
    manutencao_sistema,
    memoria_neural,
    ouvir_pc,
    rotinas_proativas,
)

def _pasta_dados_stark() -> Path:
    env = os.getenv("STARK_DATA_DIR", "").strip()
    if env:
        return Path(env).expanduser()
    if os.name == "nt" and Path(r"E:\StarkData").exists():
        return Path(r"E:\StarkData")
    try:
        from stark.os_integration.base import pasta_dados_padrao

        return pasta_dados_padrao() / "StarkData"
    except Exception:
        if sys.platform == "darwin":
            return Path.home() / "Library" / "Application Support" / "Stark" / "StarkData"
        if os.name == "nt":
            base = os.getenv("APPDATA", "").strip()
            return (Path(base) if base else Path.home() / "AppData" / "Roaming") / "Stark" / "StarkData"
        xdg = os.getenv("XDG_CONFIG_HOME", "").strip()
        return (Path(xdg) if xdg else Path.home() / ".config") / "stark" / "StarkData"

DATA_DIR = _pasta_dados_stark()
TEMA_PATH = DATA_DIR / "tema_stark.json"

TEMA_PADRAO: dict[str, Any] = {
    "cor_primaria": "#00E5FF",
    "cor_fundo": "#071019",
    "fonte": "Segoe UI",
    "tamanho_fonte": 11,
}

NOMES_SKILLS: dict[str, str] = {
    "ouvir_pc": "Ouvir áudio do PC",
    "contexto_ativo": "Ler janela ativa do PC",
    "diagnostico_sistema": "Diagnóstico do sistema",
    "limpar_temporarios": "Limpar arquivos temporários",
    "listar_dispositivos": "Listar dispositivos inteligentes",
    "acionar_dispositivo": "Acionar dispositivo inteligente",
    "salvar_memoria": "Salvar memória neural",
    "lembrar": "Consultar memória neural",
    "humor": "Alterar modo de personalidade",
    "sugerir_rotina": "Sugerir rotinas",
    "indexar_arquivo": "Indexar arquivo grande (FTS5)",
    "buscar_fts": "Buscar nos arquivos indexados",
}


def carregar_tema() -> dict[str, Any]:
    """Lê tema_stark.json em DATA_DIR (aceita UTF-8 com ou sem BOM)."""
    tema = dict(TEMA_PADRAO)
    if TEMA_PATH.exists():
        try:
            lido = json.loads(TEMA_PATH.read_text(encoding="utf-8-sig"))
            if isinstance(lido, dict):
                tema.update({k: v for k, v in lido.items() if v is not None})
        except Exception:
            pass
    return tema


def gerar_qss_tema(tema: dict[str, Any] | None = None) -> str:
    """Gera folha de estilo PyQt6 baseada no tema_stark.json."""
    t = tema or carregar_tema()
    prim = str(t.get("cor_primaria", "#00E5FF"))
    fundo = str(t.get("cor_fundo", "#071019"))
    fonte = str(t.get("fonte", "Segoe UI")).replace('"', "")
    tam = int(t.get("tamanho_fonte", 11))
    return (
        f"QWidget {{ background-color: {fundo}; color: #E6F7FF; "
        f'font-family: "{fonte}"; font-size: {tam}pt; }}\n'
        f"QPushButton {{ border: 1px solid {prim}; color: {prim}; "
        "padding: 6px 10px; border-radius: 6px; }\n"
        f"QPushButton:hover {{ background-color: {prim}; color: {fundo}; }}\n"
        f"QLineEdit, QTextEdit, QPlainTextEdit {{ border: 1px solid {prim}; "
        "border-radius: 6px; padding: 4px; }"
    )


def aplicar_tema_qt(widget: Any) -> dict[str, Any]:
    """Aplica o tema atual em uma janela/widget PyQt6 e retorna o dict do tema."""
    tema = carregar_tema()
    try:
        widget.setStyleSheet(gerar_qss_tema(tema))
    except Exception:
        pass
    return tema


def _registrar(comando: str) -> None:
    try:
        rotinas_proativas.registrar_uso(comando)
    except Exception:
        pass


def executar_skill(nome: str, **kwargs: Any) -> dict[str, Any]:
    """Roteador único para acionar qualquer skill do Stark."""
    chave = nome.strip().lower()
    _registrar(chave)

    if chave == "ouvir_pc":
        segundos = int(kwargs.get("segundos", 8))
        return {"ok": True, "skill": chave, "resultado": ouvir_pc.ouvir_pc(segundos=segundos)}

    if chave == "contexto_ativo":
        pergunta = str(kwargs.get("pergunta", "")).strip()
        res: Any = (
            contexto_ativo.gerar_prompt_contexto(pergunta)
            if pergunta
            else contexto_ativo.janela_ativa()
        )
        return {"ok": True, "skill": chave, "resultado": res}

    if chave == "diagnostico_sistema":
        return {"ok": True, "skill": chave, "resultado": manutencao_sistema.diagnostico_sistema()}

    if chave == "limpar_temporarios":
        confirmado = bool(kwargs.get("confirmado", False))
        return {
            "ok": True,
            "skill": chave,
            "resultado": manutencao_sistema.limpar_temporarios(confirmado=confirmado),
        }

    if chave == "listar_dispositivos":
        return {"ok": True, "skill": chave, "resultado": casa_inteligente.listar_dispositivos()}

    if chave == "acionar_dispositivo":
        disp = str(kwargs.get("nome", ""))
        acao = str(kwargs.get("acao", "toggle"))
        return {
            "ok": True,
            "skill": chave,
            "resultado": casa_inteligente.acionar_dispositivo(disp, acao),
        }

    if chave == "salvar_memoria":
        texto = str(kwargs.get("texto", "")).strip()
        tag = str(kwargs.get("tag", "geral"))
        if not texto:
            return {"ok": False, "skill": chave, "erro": "Informe o texto para salvar."}
        memoria_neural.salvar_memoria(texto, tag=tag)
        return {"ok": True, "skill": chave, "resultado": f"Memória salva ({tag})."}

    if chave == "lembrar":
        consulta = str(kwargs.get("consulta", "")).strip()
        top_k = int(kwargs.get("top_k", 3))
        return {
            "ok": True,
            "skill": chave,
            "resultado": memoria_neural.lembrar(consulta, top_k=top_k),
        }

    if chave == "humor":
        modo = str(kwargs.get("modo", "foco"))
        return {"ok": True, "skill": chave, "resultado": memoria_neural.prompt_humor(modo)}

    if chave == "sugerir_rotina":
        limite = int(kwargs.get("limite", 3))
        return {
            "ok": True,
            "skill": chave,
            "resultado": rotinas_proativas.sugerir_rotina(limite=limite),
        }

    if chave == "indexar_arquivo":
        caminho = str(kwargs.get("caminho", ""))
        chunk_chars = int(kwargs.get("chunk_chars", 4000))
        total = big_data_fts.indexar_arquivo(caminho, chunk_chars=chunk_chars)
        return {"ok": True, "skill": chave, "resultado": f"{total} bloco(s) indexado(s)."}

    if chave == "buscar_fts":
        termo = str(kwargs.get("termo", ""))
        limite = int(kwargs.get("limite", 5))
        return {
            "ok": True,
            "skill": chave,
            "resultado": big_data_fts.buscar(termo, limite=limite),
        }

    return {"ok": False, "skill": chave, "erro": f"Skill desconhecida: {nome}"}