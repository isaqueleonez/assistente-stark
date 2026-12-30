"""Itens 3 e 10: Controle de dispositivos inteligentes (Alexa / Home Assistant / Webhooks)."""

from __future__ import annotations
import sys

import json
import os
import urllib.request
from pathlib import Path

def _pasta_dados_stark() -> Path:
    env = os.getenv("STARK_DATA_DIR", "").strip()
    if env:
        return Path(env).expanduser()
    if os.name == "nt" and Path(r"E:\StarkData").exists():
        return Path(r"E:\StarkData")
    try:
        from stark.os_integration.base import pasta_dados_padrao

        return pasta_dados_padrao() / "StarkData"
    except Exception:
        if sys.platform == "darwin":
            return Path.home() / "Library" / "Application Support" / "Stark" / "StarkData"
        if os.name == "nt":
            base = os.getenv("APPDATA", "").strip()
            return (Path(base) if base else Path.home() / "AppData" / "Roaming") / "Stark" / "StarkData"
        xdg = os.getenv("XDG_CONFIG_HOME", "").strip()
        return (Path(xdg) if xdg else Path.home() / ".config") / "stark" / "StarkData"

CONFIG_PATH = _pasta_dados_stark() / "dispositivos.json"


def listar_dispositivos() -> dict[str, str]:
    if not CONFIG_PATH.exists():
        exemplo = {
            "luz_quarto": "http://homeassistant.local:8123/api/webhook/luz_quarto",
            "ventilador": "http://homeassistant.local:8123/api/webhook/ventilador",
            "tv_sala": "http://homeassistant.local:8123/api/webhook/tv_sala",
        }
        CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
        CONFIG_PATH.write_text(json.dumps(exemplo, indent=2, ensure_ascii=False), encoding="utf-8")
        return exemplo
    return json.loads(CONFIG_PATH.read_text(encoding="utf-8"))


def acionar_dispositivo(nome: str, acao: str = "toggle") -> str:
    dispositivos = listar_dispositivos()
    chave = nome.strip().lower().replace(" ", "_")
    url = dispositivos.get(chave)
    if not url:
        return f"Dispositivo '{nome}' não cadastrado em {CONFIG_PATH}."
    payload = json.dumps({"dispositivo": chave, "acao": acao}).encode("utf-8")
    req = urllib.request.Request(url, data=payload, headers={"Content-Type": "application/json"}, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=5) as resp:
            return f"{nome} acionado ({acao}) — HTTP {resp.status}."
    except Exception as exc:
        return f"Falha ao acionar {nome}: {exc}"
