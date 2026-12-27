from __future__ import annotations

import ctypes
import hashlib
import hmac
import json
import os
import re
import secrets
import unicodedata
from pathlib import Path
from typing import Any

if os.name == "nt":
    import winreg


def pasta_dados_stark() -> Path:
    if os.name == "nt":
        base = Path(os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData" / "Local")) / "Stark"
    else:
        base = Path.home() / ".config" / "stark"
    base.mkdir(parents=True, exist_ok=True)
    return base


def caminho_seguranca() -> Path:
    return pasta_dados_stark() / "seguranca.json"


def caminho_permissoes() -> Path:
    return pasta_dados_stark() / "permissoes.json"


def caminho_geral() -> Path:
    return pasta_dados_stark() / "geral_config.json"


def caminho_casa() -> Path:
    return pasta_dados_stark() / "casa_config.json"


def _normalizar_senha_voz(texto: str) -> str:
    limpo = unicodedata.normalize("NFKD", texto or "").encode("ascii", "ignore").decode("ascii")
    return re.sub(r"[^a-z0-9]+", "", limpo.lower())


def carregar_geral() -> dict[str, Any]:
    padrao = {
        "navegador_padrao": "padrao",
        "reconhecimento_voz": True,
        "reconhecimento_camera": False,
        "acesso_total_mobile": False,
        "meu_site_url": "https://github.com/isaqueleonez/assistente-stark",
    }
    arq = caminho_geral()
    if arq.exists():
        try:
            lido = json.loads(arq.read_text(encoding="utf-8"))
            if isinstance(lido, dict):
                padrao.update(lido)
        except (OSError, json.JSONDecodeError):
            pass
    return padrao


def salvar_geral(cfg: dict[str, Any]) -> None:
    caminho_geral().write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")


def carregar_casa() -> list[dict[str, Any]]:
    arq = caminho_casa()
    if arq.exists():
        try:
            lido = json.loads(arq.read_text(encoding="utf-8"))
            if isinstance(lido, list) and lido:
                return lido
        except (OSError, json.JSONDecodeError):
            pass
    padrao = [
        {"id": "tv", "nome": "Smart TV", "estado": "Online", "ativo": True, "webhook": ""},
        {"id": "luz_sala", "nome": "Luz Sala", "estado": "ON", "ativo": True, "webhook": ""},
        {"id": "ar", "nome": "Ar-condicionado", "estado": "21°C", "ativo": True, "webhook": ""},
    ]
    arq.write_text(json.dumps(padrao, ensure_ascii=False, indent=2), encoding="utf-8")
    return padrao


def salvar_casa(itens: list[dict[str, Any]]) -> None:
    caminho_casa().write_text(json.dumps(itens, ensure_ascii=False, indent=2), encoding="utf-8")


# ---------------- Hash seguro da Trava de Bloqueio Stark ----------------
def senha_trava_definida() -> bool:
    arq = caminho_seguranca()
    if not arq.exists():
        return False
    try:
        d = json.loads(arq.read_text(encoding="utf-8"))
        return bool(d.get("salt") and d.get("hash"))
    except (OSError, json.JSONDecodeError):
        return False


def definir_senha_trava(senha: str) -> None:
    limpa = (senha or "").strip()
    if len(limpa) < 4:
        raise ValueError("Use pelo menos 4 caracteres ou palavras na senha da trava.")
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", limpa.encode("utf-8"), salt, 120000)
    digest_voz = hashlib.pbkdf2_hmac(
        "sha256", _normalizar_senha_voz(limpa).encode("utf-8"), salt, 120000
    )
    payload = {
        "alg": "pbkdf2_sha256",
        "iter": 120000,
        "salt": salt.hex(),
        "hash": digest.hex(),
        "hash_voz": digest_voz.hex(),
    }
    caminho_seguranca().write_text(json.dumps(payload, indent=2), encoding="utf-8")


def verificar_senha_trava(entrada: str, por_voz: bool = False) -> bool:
    arq = caminho_seguranca()
    if not arq.exists():
        return True
    try:
        d = json.loads(arq.read_text(encoding="utf-8"))
        salt = bytes.fromhex(d["salt"])
        iters = int(d.get("iter", 120000))
        if por_voz and d.get("hash_voz"):
            cand = hashlib.pbkdf2_hmac(
                "sha256", _normalizar_senha_voz(entrada).encode("utf-8"), salt, iters
            ).hex()
            if hmac.compare_digest(cand, str(d["hash_voz"])):
                return True
        cand_exato = hashlib.pbkdf2_hmac(
            "sha256", (entrada or "").strip().encode("utf-8"), salt, iters
        ).hex()
        return hmac.compare_digest(cand_exato, str(d["hash"]))
    except (OSError, KeyError, ValueError, json.JSONDecodeError):
        return False


def remover_senha_trava() -> None:
    arq = caminho_seguranca()
    if arq.exists():
        arq.unlink()


# ---------------- permissoes.json + UAC sob demanda ----------------
def carregar_permissoes() -> dict[str, Any]:
    arq = caminho_permissoes()
    padrao = {
        "exigir_confirmacao_admin": True,
        "sempre_permitir": [
            "aumentar_volume",
            "abaixar_volume",
            "mutar_volume",
            "play_pause_musica",
            "proxima_musica",
            "musica_anterior",
        ],
        "bloquear": ["format ", "diskpart", "bcdedit", "rm -rf /"],
    }
    if arq.exists():
        try:
            lido = json.loads(arq.read_text(encoding="utf-8"))
            if isinstance(lido, dict):
                padrao.update(lido)
        except (OSError, json.JSONDecodeError):
            pass
    else:
        arq.write_text(json.dumps(padrao, ensure_ascii=False, indent=2), encoding="utf-8")
    return padrao


def salvar_permissoes(dados: dict[str, Any]) -> None:
    caminho_permissoes().write_text(json.dumps(dados, ensure_ascii=False, indent=2), encoding="utf-8")


def comando_bloqueado(cmd: str) -> bool:
    baixo = (cmd or "").lower()
    for pad in carregar_permissoes().get("bloquear", []):
        if str(pad).lower() in baixo:
            return True
    return False


def executar_comando_uac(comando: str) -> tuple[bool, str]:
    """Eleva via UAC nativo do Windows APENAS após autorização explícita no painel."""
    cmd = (comando or "").strip()
    if not cmd:
        return False, "Comando vazio."
    if comando_bloqueado(cmd):
        return False, "Comando bloqueado pelas regras de permissoes.json."
    if os.name != "nt":
        return False, "Elevação UAC disponível apenas no Windows."
    try:
        parametros = f'-NoExit -NoProfile -ExecutionPolicy Bypass -Command "{cmd}"'
        ret = ctypes.windll.shell32.ShellExecuteW(
            None, "runas", "powershell.exe", parametros, None, 1
        )
        if ret > 32:
            return True, "Elevação UAC solicitada ao Windows."
        return False, f"UAC cancelado ou recusado (código {ret})."
    except Exception as exc:
        return False, f"Erro ao solicitar elevação UAC: {exc}"


# ---------------- Iniciar com o Windows (HKCU Run) ----------------
_REG_PATH = r"Software\Microsoft\Windows\CurrentVersion\Run"
_REG_NOME = "StarkAssistente"


def inicio_windows_ativo() -> bool:
    if os.name != "nt":
        return False
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _REG_PATH, 0, winreg.KEY_READ) as k:
            val, _ = winreg.QueryValueEx(k, _REG_NOME)
            return bool(val)
    except OSError:
        return False


def definir_inicio_windows(ativar: bool, raiz_projeto: Path) -> tuple[bool, str]:
    if os.name != "nt":
        return False, "Disponível apenas no Windows."
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _REG_PATH, 0, winreg.KEY_SET_VALUE) as k:
            if ativar:
                py_venv = raiz_projeto / ".venv" / "Scripts" / "pythonw.exe"
                exe = str(py_venv) if py_venv.exists() else "pythonw.exe"
                main_py = raiz_projeto / "main.py"
                comando = f'"{exe}" "{main_py}"'
                winreg.SetValueEx(k, _REG_NOME, 0, winreg.REG_SZ, comando)
                return True, "Stark configurado para iniciar com o Windows."
            try:
                winreg.DeleteValue(k, _REG_NOME)
            except FileNotFoundError:
                pass
            return True, "Inicialização automática removida."
    except OSError as exc:
        return False, f"Erro no Registro do Windows: {exc}"