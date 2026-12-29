"""Itens 7 e 8: Personalidade/humor contextual e memória semântica local no E:."""

from __future__ import annotations

import json
import math
import os
import re
from collections import Counter
from pathlib import Path

MEM_PATH = Path(os.getenv("STARK_DATA_DIR", r"E:\StarkData")) / "memoria_neural.json"
ESTADOS_HUMOR = {
    "foco": "Direto, técnico e objetivo.",
    "amigavel": "Caloroso, bem-humorado e encorajador.",
    "professor": "Didático, explica passo a passo com exemplos.",
}


def _vetorizar(texto: str) -> Counter[str]:
    palavras = re.findall(r"[a-zA-ZÀ-ÿ0-9]{3,}", texto.lower())
    return Counter(palavras)


def _cosseno(a: Counter[str], b: Counter[str]) -> float:
    comuns = set(a) & set(b)
    num = sum(a[k] * b[k] for k in comuns)
    den = math.sqrt(sum(v * v for v in a.values())) * math.sqrt(sum(v * v for v in b.values()))
    return (num / den) if den else 0.0


def salvar_memoria(texto: str, tag: str = "geral") -> None:
    MEM_PATH.parent.mkdir(parents=True, exist_ok=True)
    dados = json.loads(MEM_PATH.read_text(encoding="utf-8")) if MEM_PATH.exists() else []
    dados.append({"tag": tag, "texto": texto})
    MEM_PATH.write_text(json.dumps(dados, indent=2, ensure_ascii=False), encoding="utf-8")


def lembrar(consulta: str, top_k: int = 3) -> list[str]:
    if not MEM_PATH.exists():
        return []
    dados = json.loads(MEM_PATH.read_text(encoding="utf-8"))
    vq = _vetorizar(consulta)
    ranqueados = sorted(
        ((_cosseno(vq, _vetorizar(item["texto"])), item["texto"]) for item in dados),
        key=lambda x: x[0],
        reverse=True,
    )
    return [t for score, t in ranqueados[:top_k] if score > 0]


def prompt_humor(modo: str = "foco") -> str:
    return ESTADOS_HUMOR.get(modo.lower(), ESTADOS_HUMOR["foco"])
