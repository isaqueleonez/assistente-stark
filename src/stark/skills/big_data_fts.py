"""Item 1: Processamento de grandes volumes de dados em chunks + SQLite FTS5."""

from __future__ import annotations
import sys

import os
import sqlite3
from pathlib import Path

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

DB_PATH = _pasta_dados_stark() / "stark_fts.db"


def _conectar() -> sqlite3.Connection:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(DB_PATH))
    conn.execute(
        "CREATE VIRTUAL TABLE IF NOT EXISTS docs_fts USING fts5(caminho, trecho);"
    )
    return conn


def indexar_arquivo(caminho: str, chunk_chars: int = 4000) -> int:
    """Lê um arquivo grande em blocos e indexa no SQLite FTS5 sem estourar a RAM."""
    alvo = Path(caminho)
    if not alvo.exists() or not alvo.is_file():
        raise FileNotFoundError(f"Arquivo não encontrado: {alvo}")
    total = 0
    with _conectar() as conn:
        conn.execute("DELETE FROM docs_fts WHERE caminho = ?", (str(alvo),))
        with alvo.open("r", encoding="utf-8", errors="ignore") as f:
            while bloco := f.read(chunk_chars):
                conn.execute(
                    "INSERT INTO docs_fts (caminho, trecho) VALUES (?, ?)",
                    (str(alvo), bloco),
                )
                total += 1
    return total


def buscar(termo: str, limite: int = 5) -> list[tuple[str, str]]:
    """Busca rápida usando FTS5."""
    with _conectar() as conn:
        cur = conn.execute(
            "SELECT caminho, snippet(docs_fts, 1, '[', ']', '...', 18) "
            "FROM docs_fts WHERE docs_fts MATCH ? LIMIT ?",
            (termo, limite),
        )
        return cur.fetchall()
