from __future__ import annotations

import shutil
import urllib.request
import zipfile
from pathlib import Path

PASTA_BASE = Path.home() / "AppData" / "Local" / "Programs" / "Stark"
PASTA_PENDING = PASTA_BASE / "_update_pending"


def baixar_atualizacao_em_segundo_plano(url_zip: str) -> bool:
    """Baixa e extrai a nova versão em _update_pending sem fechar o Stark."""
    zip_tmp = PASTA_BASE / "update_tmp.zip"
    try:
        PASTA_BASE.mkdir(parents=True, exist_ok=True)
        urllib.request.urlretrieve(url_zip, zip_tmp)

        if PASTA_PENDING.exists():
            shutil.rmtree(PASTA_PENDING)
        with zipfile.ZipFile(zip_tmp, "r") as zf:
            zf.extractall(PASTA_PENDING)

        zip_tmp.unlink(missing_ok=True)
        return True
    except Exception:
        return False


def aplicar_atualizacao_pendente() -> None:
    """No início do Stark (antes de travar ficheiros), aplica o que ficou pendente."""
    if not PASTA_PENDING.exists():
        return
    for item in PASTA_PENDING.iterdir():
        destino = PASTA_BASE / item.name
        if destino.is_dir():
            shutil.copytree(item, destino, dirs_exist_ok=True)
        else:
            try:
                shutil.move(str(item), str(destino))
            except PermissionError:
                pass
    shutil.rmtree(PASTA_PENDING, ignore_errors=True)