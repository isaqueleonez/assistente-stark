"""Pacote modular de skills do Stark (v2.0.25+)."""

from __future__ import annotations

import importlib
import pkgutil
from pathlib import Path
from typing import Any


def listar_skills() -> list[str]:
    pasta = Path(__file__).parent
    return sorted(
        m.name for m in pkgutil.iter_modules([str(pasta)])
        if not m.name.startswith("_")
    )


def carregar_skills() -> dict[str, Any]:
    skills: dict[str, Any] = {}
    for nome in listar_skills():
        skills[nome] = importlib.import_module(f"stark.skills.{nome}")
    return skills
