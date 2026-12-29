"""Item 1: Processamento de grandes volumes de dados em chunks + SQLite FTS5."""

from __future__ import annotations

import os
import sqlite3
from pathlib import Path

DB_PATH = Path(os.getenv("STARK_DATA_DIR", r"E:\StarkData")) / "stark_fts.db"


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
