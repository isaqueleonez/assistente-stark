from __future__ import annotations

import os
import sys
from pathlib import Path

PASTA_PACOTE = Path(__file__).resolve().parent
PASTA_UI = PASTA_PACOTE / "ui"


def pasta_dados() -> Path:
    """Pasta persistente do usuário (memoria.db, preferencias.json, extensoes/)."""
    if sys.platform == "darwin":
        base = Path.home() / "Library" / "Application Support" / "Stark"
    elif sys.platform == "win32":
        base = Path(os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming")) / "Stark"
    else:
        base = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / "stark"
    base.mkdir(parents=True, exist_ok=True)
    return base


def pasta_cache() -> Path:
    """Pasta de cache e modelos pesados (fora do instalador)."""
    if sys.platform == "darwin":
        base = Path.home() / "Library" / "Caches" / "Stark"
    elif sys.platform == "win32":
        base = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local")) / "Stark"
    else:
        base = Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache")) / "stark"
    base.mkdir(parents=True, exist_ok=True)
    return base


def pasta_extensoes() -> Path:
    destino = pasta_dados() / "extensoes"
    destino.mkdir(parents=True, exist_ok=True)
    return destino