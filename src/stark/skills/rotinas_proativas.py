"""Item 2: Registro de padrões de uso e sugestão proativa de rotinas."""

from __future__ import annotations
import sys

import os
import sqlite3
from datetime import datetime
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

DB_PATH = _pasta_dados_stark() / "stark_habitos.db"


def _conectar() -> sqlite3.Connection:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(DB_PATH))
    conn.execute(
        "CREATE TABLE IF NOT EXISTS uso ("
        "id INTEGER PRIMARY KEY AUTOINCREMENT, "
        "comando TEXT NOT NULL, hora INTEGER NOT NULL, dia_semana INTEGER NOT NULL)"
    )
    return conn


def registrar_uso(comando: str) -> None:
    agora = datetime.now()
    with _conectar() as conn:
        conn.execute(
            "INSERT INTO uso (comando, hora, dia_semana) VALUES (?, ?, ?)",
            (comando.strip().lower(), agora.hour, agora.weekday()),
        )


def sugerir_rotina(limite: int = 3) -> list[str]:
    agora = datetime.now()
    with _conectar() as conn:
        cur = conn.execute(
            "SELECT comando, COUNT(*) AS freq FROM uso "
            "WHERE hora BETWEEN ? AND ? "
            "GROUP BY comando ORDER BY freq DESC LIMIT ?",
            (max(0, agora.hour - 1), min(23, agora.hour + 1), limite),
        )
        return [row[0] for row in cur.fetchall()]
