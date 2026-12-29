"""Ponto de entrada oficial do Stark v2.0.23 (interface PyQt6 ilha_stark_v2)."""

from __future__ import annotations

import runpy
import sys
from pathlib import Path


def main() -> None:
    raiz = Path(__file__).resolve().parents[2]
    alvo = raiz / "ilha_stark_v2.py"
    if not alvo.exists():
        raise FileNotFoundError(f"Interface v2.0.23 não encontrada em: {alvo}")
    src = str(raiz / "src")
    if src not in sys.path:
        sys.path.insert(0, src)
    runpy.run_path(str(alvo), run_name="__main__")


if __name__ == "__main__":
    main()