from __future__ import annotations

import logging
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent
SRC = RAIZ / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from PyQt6.QtWidgets import QApplication  # noqa: E402

from stark.integrador import IntegradorStark  # noqa: E402
from stark.janela import JanelaStark  # noqa: E402


def main() -> int:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )
    app = QApplication(sys.argv)
    app.setApplicationName("Stark")
    app.setQuitOnLastWindowClosed(False)

    janela = JanelaStark(app)
    # Mantém referência viva durante toda a execução do app
    app._integrador_stark = IntegradorStark(app, janela, RAIZ)  # type: ignore[attr-defined]
    janela.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())