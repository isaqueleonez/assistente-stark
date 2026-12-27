from __future__ import annotations

import argparse
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent
SRC = RAIZ / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from PyQt6.QtWidgets import QApplication  # noqa: E402

from stark.olho_de_deus_ui import JanelaOlhoDeDeus  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description="Olho de Deus — Universo & Mundo ao Vivo")
    parser.add_argument("--tema", default="stark", choices=["stark", "sexta_feira"])
    parser.add_argument("--modo", default="universo", choices=["universo", "globo", "galaxia", "rede"])
    args = parser.parse_args()

    app = QApplication(sys.argv)
    app.setApplicationName("Stark Olho de Deus")
    janela = JanelaOlhoDeDeus(tema=args.tema, modo=args.modo)
    janela.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())