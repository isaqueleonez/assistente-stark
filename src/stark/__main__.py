"""Ponto de entrada oficial do Stark v2.0.23 (interface PyQt6 ilha_stark_v2)."""

from __future__ import annotations


_CLI_FLAGS = ('--modo', '--bandeja', '--criar-atalho', '-h', '--help', '-V', '--version')
if __name__ == '__main__' and any(
    _a in _CLI_FLAGS or _a.startswith('--modo=') for _a in __import__('sys').argv[1:]
):
    if not any(_a in ('-h', '--help', '-V', '--version') for _a in __import__('sys').argv[1:]):
        try:
            from stark.ui.preferencias import garantir_permissoes_iniciais

            garantir_permissoes_iniciais()
        except Exception:  # noqa: BLE001 - falha aqui nao pode impedir o Stark de abrir
            pass
    from stark.cli_legado import main as _cli_main

    raise SystemExit(_cli_main())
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