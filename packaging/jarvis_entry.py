"""Ponto de entrada do executavel do Stark (PyInstaller).

O PyInstaller precisa de um script "solto"; ele so chama a mesma CLI do comando `stark`.
Sem argumentos, abre a janela (modo orb).
"""

from __future__ import annotations

import multiprocessing
import sys

from stark.__main__ import main

if __name__ == "__main__":
    multiprocessing.freeze_support()
    sys.exit(main())
