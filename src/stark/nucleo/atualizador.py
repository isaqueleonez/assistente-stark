from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import threading
import urllib.error
import urllib.request
import zipfile
from datetime import datetime
from pathlib import Path
from typing import Callable

from stark.caminhos import pasta_cache

REPO_GITHUB = "isaqueleonez/assistente-stark"
VERSAO_ATUAL = "3.0.0"
USER_AGENT = "Stark-Updater/3.0"


def _pasta_updates() -> Path:
    p = pasta_cache() / "updates"
    p.mkdir(parents=True, exist_ok=True)
    return p


def _arquivo_pendente() -> Path:
    return _pasta_updates() / "pendente.json"


def _versao_tupla(tag: str) -> tuple[int, ...]:
    limpa = tag.strip().lower().lstrip("v")
    partes = []
    for item in limpa.split("."):
        num = "".join(ch for ch in item if ch.isdigit())
        partes.append(int(num) if num else 0)
    return tuple(partes)


def _sha256_arquivo(caminho: Path) -> str:
    h = hashlib.sha256()
    with caminho.open("rb") as f:
        for bloco in iter(lambda: f.read(1024 * 1024), b""):
            h.update(bloco)
    return h.hexdigest().lower()


def _baixar_sha256_sidecar(url: str, timeout: float = 8.0) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            texto = resp.read().decode("utf-8", errors="ignore")
    except (urllib.error.URLError, TimeoutError, OSError):
        return ""
    m = re.search(r"\b([a-fA-F0-9]{64})\b", texto)
    return m.group(1).lower() if m else ""


def verificar_atualizacao(timeout: float = 8.0) -> dict | None:
    """Consulta a última release no GitHub sem interromper a interface."""
    url = f"https://api.github.com/repos/{REPO_GITHUB}/releases/latest"
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            dados = json.loads(resp.read().decode("utf-8"))
    except (urllib.error.URLError, TimeoutError, OSError, json.JSONDecodeError):
        return None

    tag = str(dados.get("tag_name", "")).strip()
    if not tag or _versao_tupla(tag) <= _versao_tupla(VERSAO_ATUAL):
        return None

    assets = dados.get("assets") or []
    url_asset = ""
    nome_asset = ""
    sha_esperado = ""

    # Prefere pacote .zip (troca limpa por usuário sem UAC); fallback para .exe
    escolhido = None
    for ext in (".zip", ".exe"):
        for a in assets:
            nome = str(a.get("name", ""))
            if nome.lower().endswith(ext):
                escolhido = a
                break
        if escolhido:
            break

    if escolhido:
        nome_asset = str(escolhido.get("name", ""))
        url_asset = str(escolhido.get("browser_download_url", ""))
        digest = str(escolhido.get("digest", "")).strip().lower()
        if digest.startswith("sha256:") and len(digest) == 71:
            sha_esperado = digest.split(":", 1)[1]
        else:
            for a in assets:
                n = str(a.get("name", "")).lower()
                if n in (f"{nome_asset.lower()}.sha256", f"{nome_asset.lower()}.sha256.txt"):
                    sha_esperado = str(a.get("browser_download_url", ""))
                    break

    return {
        "versao": tag,
        "notas": str(dados.get("body", "")),
        "url_download": url_asset,
        "nome_arquivo": nome_asset,
        "sha256": sha_esperado,
    }


def _extrair_zip_seguro(zip_path: Path, destino: Path) -> Path:
    if destino.exists():
        shutil.rmtree(destino, ignore_errors=True)
    destino.mkdir(parents=True, exist_ok=True)
    raiz_res = destino.resolve()

    with zipfile.ZipFile(zip_path, "r") as zf:
        corrompido = zf.testzip()
        if corrompido is not None:
            raise ValueError(f"Arquivo corrompido dentro do pacote: {corrompido}")
        for membro in zf.infolist():
            alvo = (destino / membro.filename).resolve()
            alvo.relative_to(raiz_res)  # Bloqueia zip-slip
            if membro.is_dir():
                alvo.mkdir(parents=True, exist_ok=True)
            else:
                alvo.parent.mkdir(parents=True, exist_ok=True)
                with zf.open(membro, "r") as src, alvo.open("wb") as dst:
                    shutil.copyfileobj(src, dst)
    return destino


def baixar_silencioso(
    info: dict,
    ao_concluir: Callable[[Path], None] | None = None,
) -> Path | None:
    """Baixa de forma atômica (.part), valida integridade e prepara staging sem UAC."""
    url = str(info.get("url_download", "")).strip()
    nome = str(info.get("nome_arquivo", "")).strip()
    versao = str(info.get("versao", "nova")).strip().lstrip("/")
    if not url or not nome:
        return None

    pasta = _pasta_updates()
    destino = pasta / nome
    temp = pasta / f"{nome}.part"

    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=60.0) as resp, temp.open("wb") as out:
        shutil.copyfileobj(resp, out)

    sha_info = str(info.get("sha256", "")).strip()
    if sha_info.startswith("http"):
        sha_esperado = _baixar_sha256_sidecar(sha_info)
    else:
        sha_esperado = sha_info.lower()

    sha_calculado = _sha256_arquivo(temp)
    if sha_esperado and sha_calculado != sha_esperado:
        temp.unlink(missing_ok=True)
        raise ValueError(
            f"Hash SHA-256 inválido para {nome} (esperado {sha_esperado[:12]}..., obtido {sha_calculado[:12]}...)"
        )

    os.replace(temp, destino)

    pasta_staging: Path | None = None
    if destino.suffix.lower() == ".zip":
        pasta_staging = _extrair_zip_seguro(destino, pasta / "staging" / versao)

    registro = {
        "versao": str(info.get("versao", "")),
        "nome_arquivo": nome,
        "caminho_pacote": str(destino),
        "pasta_staging": str(pasta_staging) if pasta_staging else "",
        "sha256": sha_calculado,
        "validado_sha256": bool(sha_esperado),
        "notas": str(info.get("notas", "")),
        "preparado_em": datetime.now().isoformat(timespec="seconds"),
        "status": "pronto_para_aplicar",
    }
    _arquivo_pendente().write_text(
        json.dumps(registro, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    if ao_concluir:
        ao_concluir(destino)
    return destino


def obter_update_pendente() -> dict | None:
    arq = _arquivo_pendente()
    if not arq.exists():
        return None
    try:
        dados = json.loads(arq.read_text(encoding="utf-8"))
        if isinstance(dados, dict) and dados.get("status") == "pronto_para_aplicar":
            return dados
    except (OSError, json.JSONDecodeError):
        return None
    return None


def aplicar_staging_em_usuario(pasta_destino: Path) -> bool:
    """Aplica arquivos Python do staging em pasta de usuário com backup automático."""
    pendente = obter_update_pendente()
    if not pendente or not pendente.get("pasta_staging"):
        return False
    staging = Path(pendente["pasta_staging"])
    if not staging.exists():
        return False

    backup = _pasta_updates() / "backup_anterior"
    if backup.exists():
        shutil.rmtree(backup, ignore_errors=True)
    backup.mkdir(parents=True, exist_ok=True)

    for src in staging.rglob("*"):
        if src.is_dir():
            continue
        rel = src.relative_to(staging)
        dst = pasta_destino / rel
        if dst.exists():
            bkp = backup / rel
            bkp.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(dst, bkp)
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)

    pendente["status"] = "aplicado"
    pendente["aplicado_em"] = datetime.now().isoformat(timespec="seconds")
    _arquivo_pendente().write_text(
        json.dumps(pendente, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return True


def iniciar_monitor_atualizacao(
    ao_encontrar: Callable[[dict, Path | None], None] | None = None,
) -> threading.Thread:
    """Roda em background ao iniciar o Stark, mantendo o holograma sempre no topo."""
    def _tarefa() -> None:
        try:
            info = verificar_atualizacao()
            if not info:
                return
            arquivo = baixar_silencioso(info)
            if ao_encontrar:
                ao_encontrar(info, arquivo)
        except Exception:
            return

    t = threading.Thread(target=_tarefa, daemon=True, name="StarkUpdater")
    t.start()
    return t