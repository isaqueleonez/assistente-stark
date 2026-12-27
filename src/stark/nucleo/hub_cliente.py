from __future__ import annotations

import json
import logging
import os
import threading
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from stark.nucleo.atualizador import VERSAO_ATUAL

log = logging.getLogger("stark.hub")

USER_AGENT = f"Stark-PC/{VERSAO_ATUAL}"

CONFIG_PADRAO: dict[str, Any] = {
    "ativo": False,
    "url_base": "",
    "token": "",
    "device_id": "pc-stark-win",
    "intervalo_poll_s": 3.0,
    "intervalo_heartbeat_s": 20.0,
    "rota_health": "/health",
    "rota_fila": "/api/v1/fila/pc",
    "rota_ack": "/api/v1/comandos/{id}/ack",
    "rota_heartbeat": "/api/v1/heartbeat",
}


def caminho_config_hub() -> Path:
    if os.name == "nt":
        base = Path(os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData" / "Local")) / "Stark"
    else:
        base = Path.home() / ".config" / "stark"
    base.mkdir(parents=True, exist_ok=True)
    return base / "hub_config.json"


def carregar_config_hub() -> dict[str, Any]:
    cfg = dict(CONFIG_PADRAO)
    arq = caminho_config_hub()
    if arq.exists():
        try:
            dados = json.loads(arq.read_text(encoding="utf-8"))
            if isinstance(dados, dict):
                cfg.update(dados)
        except (OSError, json.JSONDecodeError):
            pass

    url_env = os.environ.get("STARK_HUB_URL", "").strip()
    tok_env = os.environ.get("STARK_HUB_TOKEN", "").strip()
    if url_env:
        cfg["url_base"] = url_env
    if tok_env:
        cfg["token"] = tok_env
    return cfg


def salvar_config_hub(cfg: dict[str, Any]) -> Path:
    limpa = dict(CONFIG_PADRAO)
    limpa.update(cfg)
    limpa["url_base"] = str(limpa.get("url_base", "")).strip().rstrip("/")
    limpa["token"] = str(limpa.get("token", "")).strip()
    limpa["device_id"] = str(limpa.get("device_id", "pc-stark-win")).strip() or "pc-stark-win"
    limpa["ativo"] = bool(limpa.get("ativo", False))
    limpa["intervalo_poll_s"] = max(1.0, float(limpa.get("intervalo_poll_s", 3.0)))
    limpa["intervalo_heartbeat_s"] = max(5.0, float(limpa.get("intervalo_heartbeat_s", 20.0)))

    arq = caminho_config_hub()
    arq.write_text(json.dumps(limpa, ensure_ascii=False, indent=2), encoding="utf-8")
    return arq


def _montar_url(base: str, rota: str) -> str:
    b = base.strip().rstrip("/")
    r = "/" + rota.strip().lstrip("/")
    return b + r


def _http_json(
    metodo: str,
    url: str,
    token: str = "",
    device_id: str = "",
    corpo: dict[str, Any] | None = None,
    timeout: float = 6.0,
) -> Any:
    headers = {
        "User-Agent": USER_AGENT,
        "Accept": "application/json",
    }
    if token:
        headers["Authorization"] = f"Bearer {token}"
    if device_id:
        headers["X-Stark-Device"] = device_id
    data = None
    if corpo is not None:
        headers["Content-Type"] = "application/json"
        data = json.dumps(corpo, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers=headers, method=metodo)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        bruto = resp.read().decode("utf-8", errors="replace").strip()
        return json.loads(bruto) if bruto else {}


class ClienteHubStark:
    """Cliente polling JSON/ack para o stark-hub (TX3 mini-A / Tailscale)."""

    def __init__(
        self,
        ao_comando: Callable[[dict[str, Any]], tuple[bool, str]] | None = None,
        provedor_estado: Callable[[], dict[str, Any]] | None = None,
        ao_status: Callable[[str], None] | None = None,
    ) -> None:
        self._ao_comando = ao_comando
        self._provedor_estado = provedor_estado
        self._ao_status = ao_status

        self._lock = threading.Lock()
        self._parar = threading.Event()
        self._thread: threading.Thread | None = None
        self._cfg: dict[str, Any] = carregar_config_hub()
        self._status = "Desativado" if not self.configurado() else "Aguardando"
        self._cache_ack: dict[str, tuple[bool, str]] = {}

    def config(self) -> dict[str, Any]:
        with self._lock:
            return dict(self._cfg)

    def configurado(self) -> bool:
        with self._lock:
            return bool(self._cfg.get("ativo") and str(self._cfg.get("url_base", "")).strip())

    def status_atual(self) -> str:
        with self._lock:
            return self._status

    def _definir_status(self, txt: str) -> None:
        with self._lock:
            if self._status == txt:
                return
            self._status = txt
        if self._ao_status:
            self._ao_status(txt)

    def testar_conexao(self, cfg_override: dict[str, Any] | None = None) -> tuple[bool, str]:
        cfg = cfg_override if cfg_override is not None else self.config()
        url_base = str(cfg.get("url_base", "")).strip().rstrip("/")
        if not url_base:
            return False, "Informe a URL do stark-hub (ex.: http://IP-TAILSCALE:8000)."
        url = _montar_url(url_base, str(cfg.get("rota_health", "/health")))
        try:
            resp = _http_json(
                "GET",
                url,
                token=str(cfg.get("token", "")),
                device_id=str(cfg.get("device_id", "pc-stark-win")),
                timeout=5.0,
            )
            return True, f"Conectado ({url}) -> {json.dumps(resp, ensure_ascii=False)[:140]}"
        except urllib.error.HTTPError as exc:
            return False, f"HTTP {exc.code} ao consultar {url}"
        except Exception as exc:
            return False, f"Falha de conexão com {url}: {exc}"

    def iniciar(self) -> None:
        with self._lock:
            self._cfg = carregar_config_hub()
            if not (self._cfg.get("ativo") and str(self._cfg.get("url_base", "")).strip()):
                self._status = "Desativado (configure em Hub Remoto)"
                return
            if self._thread is not None and self._thread.is_alive():
                return
            self._parar.clear()
            self._thread = threading.Thread(target=self._loop, daemon=True, name="StarkHubClient")
            self._thread.start()

    def parar(self) -> None:
        self._parar.set()
        t = self._thread
        if t is not None and t.is_alive():
            t.join(timeout=1.5)
        self._thread = None

    def recarregar_config(self) -> None:
        self.parar()
        self.iniciar()

    def _enviar_heartbeat(self, cfg: dict[str, Any]) -> None:
        estado = self._provedor_estado() if self._provedor_estado else {}
        url = _montar_url(cfg["url_base"], cfg["rota_heartbeat"])
        payload = {
            "device_id": cfg["device_id"],
            "versao": VERSAO_ATUAL,
            "ts": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            **estado,
        }
        _http_json("POST", url, token=cfg["token"], device_id=cfg["device_id"], corpo=payload, timeout=5.0)

    def _enviar_ack(self, cfg: dict[str, Any], cmd_id: str, ok: bool, resposta: str) -> None:
        rota = str(cfg["rota_ack"]).replace("{id}", urllib.parse.quote(cmd_id, safe=""))
        url = _montar_url(cfg["url_base"], rota)
        payload = {
            "id": cmd_id,
            "status": "ok" if ok else "erro",
            "resposta": resposta,
            "device_id": cfg["device_id"],
            "versao": VERSAO_ATUAL,
            "ts": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        }
        _http_json("POST", url, token=cfg["token"], device_id=cfg["device_id"], corpo=payload, timeout=6.0)

    def _extrair_comandos(self, dados: Any) -> list[dict[str, Any]]:
        if isinstance(dados, list):
            return [c for c in dados if isinstance(c, dict)]
        if isinstance(dados, dict):
            for chave in ("comandos", "items", "fila", "messages"):
                val = dados.get(chave)
                if isinstance(val, list):
                    return [c for c in val if isinstance(c, dict)]
        return []

    def _processar_item(self, cfg: dict[str, Any], cmd: dict[str, Any]) -> None:
        cmd_id = str(cmd.get("id") or cmd.get("cmd_id") or "").strip()
        if not cmd_id:
            return
        if cmd_id in self._cache_ack:
            ok, resp_txt = self._cache_ack[cmd_id]
        else:
            if self._ao_comando is None:
                ok, resp_txt = False, "Nenhum manipulador registrado no PC."
            else:
                try:
                    ok, resp_txt = self._ao_comando(cmd)
                except Exception as exc:
                    ok, resp_txt = False, f"Erro no PC: {exc}"
            if len(self._cache_ack) >= 80:
                self._cache_ack.pop(next(iter(self._cache_ack)))
            self._cache_ack[cmd_id] = (ok, resp_txt)

        try:
            self._enviar_ack(cfg, cmd_id, ok, resp_txt)
        except Exception as exc:
            log.warning("Falha ao enviar ack do comando %s: %s", cmd_id, exc)

    def _loop(self) -> None:
        falhas = 0
        ultimo_hb = 0.0
        while not self._parar.is_set():
            cfg = self.config()
            poll_s = max(1.0, float(cfg.get("intervalo_poll_s", 3.0)))
            hb_s = max(5.0, float(cfg.get("intervalo_heartbeat_s", 20.0)))
            try:
                agora = datetime.now(timezone.utc).timestamp()
                if agora - ultimo_hb >= hb_s:
                    try:
                        self._enviar_heartbeat(cfg)
                        ultimo_hb = agora
                    except Exception:
                        pass

                dev_q = urllib.parse.quote(str(cfg["device_id"]), safe="")
                url_fila = _montar_url(cfg["url_base"], cfg["rota_fila"]) + f"?device_id={dev_q}"
                dados = _http_json("GET", url_fila, token=cfg["token"], device_id=cfg["device_id"], timeout=6.0)
                comandos = self._extrair_comandos(dados)
                falhas = 0
                self._definir_status("Online")
                for cmd in comandos:
                    if self._parar.is_set():
                        return
                    self._processar_item(cfg, cmd)
                self._parar.wait(poll_s)
            except urllib.error.HTTPError as exc:
                falhas += 1
                self._definir_status(f"Erro HTTP {exc.code}")
                espera = min(30.0, poll_s * (1.6 ** min(falhas, 6)))
                self._parar.wait(espera)
            except Exception as exc:
                falhas += 1
                self._definir_status(f"Offline ({type(exc).__name__})")
                espera = min(30.0, poll_s * (1.6 ** min(falhas, 6)))
                self._parar.wait(espera)