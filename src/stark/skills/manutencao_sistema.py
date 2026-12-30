"""Item 4: Checagem de saúde (CPU/RAM/Disco E:) e manutenção segura."""

from __future__ import annotations
import os

import shutil
import tempfile
from pathlib import Path

import psutil


def diagnostico_sistema() -> str:
    cpu = psutil.cpu_percent(interval=0.4)
    ram = psutil.virtual_memory()
    disco_e = psutil.disk_usage("E:\\") if os.name == "nt" and Path("E:\\").exists() else None
    pesados = sorted(
        ((p.info["memory_percent"] or 0.0, p.info["name"] or "?") for p in psutil.process_iter(["name", "memory_percent"])),
        reverse=True,
    )[:3]
    top_txt = ", ".join(f"{n} ({m:.1f}%)" for m, n in pesados)
    disco_txt = f"E: {disco_e.percent:.0f}% usado ({disco_e.free // (1024**3)} GB livres)" if disco_e else "E: indisponível"
    return f"CPU: {cpu:.0f}% | RAM: {ram.percent:.0f}% | {disco_txt} | Top RAM: {top_txt}"


def limpar_temporarios(confirmado: bool = False) -> str:
    if not confirmado:
        return "Confirme a limpeza de temporários passando confirmado=True."
    temp = Path(tempfile.gettempdir())
    removidos = 0
    for item in temp.iterdir():
        try:
            if item.is_file():
                item.unlink()
                removidos += 1
            elif item.is_dir():
                shutil.rmtree(item, ignore_errors=True)
                removidos += 1
        except Exception:
            continue
    return f"Limpeza concluída: {removidos} item(ns) temporário(s) removido(s)."
