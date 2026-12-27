from __future__ import annotations

import argparse
import json
import logging
import os
import shutil
import subprocess
import threading
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from stark.nucleo.atualizador import VERSAO_ATUAL

log = logging.getLogger("stark.localizacao")

CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0
USER_AGENT = f"Stark-PC/{VERSAO_ATUAL}"

_PS_WINDOWS_GEO = r"""
$utf8 = [System.Text.UTF8Encoding]::new($false)
[Console]::OutputEncoding = $utf8
try {
    Add-Type -AssemblyName System.Device -ErrorAction Stop
} catch {
    Write-Output '{"ok":false,"erro":"System.Device indisponivel"}'
    exit 0
}
$watcher = New-Object System.Device.Location.GeoCoordinateWatcher([System.Device.Location.GeoPositionAccuracy]::Default)
[void]$watcher.TryStart($false, [TimeSpan]::FromSeconds(4))
$limite = [DateTime]::UtcNow.AddSeconds(5)
while ($watcher.Status -ne 'Ready' -and $watcher.Permission -ne 'Denied' -and [DateTime]::UtcNow -lt $limite) {
    Start-Sleep -Milliseconds 150
}
if ($watcher.Permission -eq 'Denied') {
    $watcher.Stop()
    $watcher.Dispose()
    Write-Output '{"ok":false,"erro":"Permissao de localizacao negada no Windows"}'
    exit 0
}
$coord = $watcher.Position.Location
$watcher.Stop()
$watcher.Dispose()
if (-not $coord -or $coord.IsUnknown) {
    Write-Output '{"ok":false,"erro":"Windows nao retornou coordenadas"}'
    exit 0
}
$prec = $null
if (-not [double]::IsNaN($coord.HorizontalAccuracy) -and -not [double]::IsInfinity($coord.HorizontalAccuracy)) {
    $prec = [math]::Round([double]$coord.HorizontalAccuracy, 1)
}
$obj = [PSCustomObject]@{
    ok = $true
    latitude = [math]::Round([double]$coord.Latitude, 6)
    longitude = [math]::Round([double]$coord.Longitude, 6)
    precisao_m = $prec
}
ConvertTo-Json -InputObject $obj -Compress
"""

CONFIG_PADRAO: dict[str, Any] = {
    "ativo": True,
    "modo": "auto",  # auto | manual | mobile
    "permitir_ip_fallback": True,
    "cidade": "",
    "estado": "",
    "pais": "",
    "latitude": None,
    "longitude": None,
    "precisao_m": None,
    "fuso": "",
    "fonte": "nao_definida",
    "atualizado_em": "",
}


def caminho_config_localizacao() -> Path:
    if os.name == "nt":
        base = Path(os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData" / "Local")) / "Stark"
    else:
        base = Path.home() / ".config" / "stark"
    base.mkdir(parents=True, exist_ok=True)
    return base / "localizacao_config.json"


def _parse_float_opcional(valor: Any, minimo: float, maximo: float) -> float | None:
    if valor is None:
        return None
    if isinstance(valor, str):
        limpo = valor.strip().replace(",", ".")
        if not limpo:
            return None
        num = float(limpo)
    else:
        num = float(valor)
    if not (minimo <= num <= maximo):
        raise ValueError(f"Valor fora da faixa ({minimo} a {maximo}): {num}")
    return round(num, 6)


def _powershell_exe() -> str | None:
    return shutil.which("powershell.exe") or shutil.which("powershell")


def _agora_utc_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class LocalizacaoStark:
    """Gerencia localização atual (Manual / Mobile / Windows / IP), salva fora do Git."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._dados: dict[str, Any] = self._carregar()

    def _carregar(self) -> dict[str, Any]:
        dados = dict(CONFIG_PADRAO)
        arq = caminho_config_localizacao()
        if arq.exists():
            try:
                bruto = json.loads(arq.read_text(encoding="utf-8"))
                if isinstance(bruto, dict):
                    dados.update(bruto)
            except (OSError, json.JSONDecodeError):
                pass
        return dados

    def _salvar(self) -> Path:
        arq = caminho_config_localizacao()
        arq.write_text(json.dumps(self._dados, ensure_ascii=False, indent=2), encoding="utf-8")
        return arq

    def obter(self) -> dict[str, Any]:
        with self._lock:
            return dict(self._dados)

    def configurar_flags(self, ativo: bool, permitir_ip_fallback: bool) -> dict[str, Any]:
        with self._lock:
            self._dados["ativo"] = bool(ativo)
            self._dados["permitir_ip_fallback"] = bool(permitir_ip_fallback)
            self._salvar()
            return dict(self._dados)

    def definir_manual(
        self,
        cidade: str = "",
        estado: str = "",
        pais: str = "",
        latitude: Any = None,
        longitude: Any = None,
        fuso: str = "",
        precisao_m: float | None = None,
        fonte: str = "manual",
        ativo: bool = True,
        permitir_ip_fallback: bool | None = None,
    ) -> dict[str, Any]:
        lat = _parse_float_opcional(latitude, -90.0, 90.0)
        lon = _parse_float_opcional(longitude, -180.0, 180.0)
        with self._lock:
            self._dados["ativo"] = bool(ativo)
            if permitir_ip_fallback is not None:
                self._dados["permitir_ip_fallback"] = bool(permitir_ip_fallback)
            self._dados["modo"] = "mobile" if fonte == "stark_mobile" else "manual"
            self._dados["cidade"] = str(cidade).strip()
            self._dados["estado"] = str(estado).strip()
            self._dados["pais"] = str(pais).strip()
            self._dados["latitude"] = lat
            self._dados["longitude"] = lon
            self._dados["precisao_m"] = float(precisao_m) if precisao_m is not None else None
            self._dados["fuso"] = str(fuso).strip()
            self._dados["fonte"] = fonte
            self._dados["atualizado_em"] = _agora_utc_iso()
            self._salvar()
            return dict(self._dados)

    def limpar_para_automatico(self) -> dict[str, Any]:
        with self._lock:
            ativo = bool(self._dados.get("ativo", True))
            ip_fb = bool(self._dados.get("permitir_ip_fallback", True))
            self._dados = dict(CONFIG_PADRAO)
            self._dados["ativo"] = ativo
            self._dados["permitir_ip_fallback"] = ip_fb
            self._salvar()
            return dict(self._dados)

    def _detectar_windows(self) -> tuple[dict[str, Any] | None, str]:
        ps = _powershell_exe() if os.name == "nt" else None
        if not ps:
            return None, "Localização nativa indisponível neste sistema."
        try:
            proc = subprocess.run(
                [ps, "-NoProfile", "-Command", _PS_WINDOWS_GEO],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=10.0,
                creationflags=CREATE_NO_WINDOW,
            )
            bruto = (proc.stdout or "").strip()
            if not bruto:
                return None, "Sem retorno do serviço de localização do Windows."
            resp = json.loads(bruto)
            if not resp.get("ok"):
                return None, str(resp.get("erro") or "Windows não informou coordenadas.")
            return {
                "latitude": resp.get("latitude"),
                "longitude": resp.get("longitude"),
                "precisao_m": resp.get("precisao_m"),
            }, ""
        except Exception as exc:
            return None, f"Falha ao consultar Windows Location: {exc}"

    def _detectar_ip(self) -> tuple[dict[str, Any] | None, str]:
        url = "https://ipwho.is/"
        req = urllib.request.Request(
            url,
            headers={"User-Agent": USER_AGENT, "Accept": "application/json"},
            method="GET",
        )
        try:
            with urllib.request.urlopen(req, timeout=5.0) as resp:
                dados = json.loads(resp.read().decode("utf-8", errors="replace"))
            if not isinstance(dados, dict) or dados.get("success") is False:
                return None, str(dados.get("message") or "Geolocalização por IP não retornou dados.")
            tz = dados.get("timezone")
            fuso = tz.get("id", "") if isinstance(tz, dict) else (str(tz) if tz else "")
            return {
                "cidade": str(dados.get("city") or "").strip(),
                "estado": str(dados.get("region") or "").strip(),
                "pais": str(dados.get("country") or "").strip(),
                "latitude": dados.get("latitude"),
                "longitude": dados.get("longitude"),
                "fuso": str(fuso).strip(),
            }, ""
        except Exception as exc:
            return None, f"Fallback por IP indisponível: {exc}"

    def atualizar_automatico(
        self,
        forcar: bool = False,
        permitir_ip_override: bool | None = None,
    ) -> tuple[bool, dict[str, Any], str]:
        with self._lock:
            ativo = bool(self._dados.get("ativo", True))
            modo = str(self._dados.get("modo", "auto"))
            permitir_ip = (
                bool(self._dados.get("permitir_ip_fallback", True))
                if permitir_ip_override is None
                else bool(permitir_ip_override)
            )
            if not ativo and not forcar:
                return False, dict(self._dados), "Localização desativada."
            if modo in ("manual", "mobile") and not forcar:
                return True, dict(self._dados), f"Usando localização fixada ({modo})."

        win_geo, erro_win = self._detectar_windows()
        ip_geo = None
        erro_ip = ""
        if permitir_ip:
            ip_geo, erro_ip = self._detectar_ip()

        if win_geo is None and ip_geo is None:
            detalhe = " | ".join(x for x in (erro_win, erro_ip) if x)
            return False, self.obter(), detalhe or "Não foi possível detectar a localização."

        with self._lock:
            self._dados["modo"] = "auto"
            if permitir_ip_override is not None:
                self._dados["permitir_ip_fallback"] = bool(permitir_ip_override)
            if win_geo is not None:
                self._dados["latitude"] = win_geo.get("latitude")
                self._dados["longitude"] = win_geo.get("longitude")
                self._dados["precisao_m"] = win_geo.get("precisao_m")
                self._dados["fonte"] = "windows_gps"
                if ip_geo is not None:
                    self._dados["cidade"] = ip_geo.get("cidade") or self._dados.get("cidade", "")
                    self._dados["estado"] = ip_geo.get("estado") or self._dados.get("estado", "")
                    self._dados["pais"] = ip_geo.get("pais") or self._dados.get("pais", "")
                    self._dados["fuso"] = ip_geo.get("fuso") or self._dados.get("fuso", "")
            else:
                assert ip_geo is not None
                self._dados["cidade"] = ip_geo.get("cidade", "")
                self._dados["estado"] = ip_geo.get("estado", "")
                self._dados["pais"] = ip_geo.get("pais", "")
                self._dados["latitude"] = ip_geo.get("latitude")
                self._dados["longitude"] = ip_geo.get("longitude")
                self._dados["precisao_m"] = None
                self._dados["fuso"] = ip_geo.get("fuso", "")
                self._dados["fonte"] = "ip_aproximada"
            self._dados["atualizado_em"] = _agora_utc_iso()
            self._salvar()
            copia = dict(self._dados)

        origem_msg = "GPS/Wi-Fi do Windows" if win_geo is not None else "IP aproximada"
        return True, copia, f"Localização atualizada via {origem_msg}."

    def iniciar_atualizacao_bg(
        self,
        ao_concluir: Callable[[dict[str, Any]], None] | None = None,
    ) -> None:
        def _tarefa() -> None:
            ok, dados, msg = self.atualizar_automatico(forcar=False)
            if ok:
                log.info("%s (%s)", msg, self.resumo_curto())
                if ao_concluir is not None:
                    ao_concluir(dados)
            else:
                log.debug("Atualização de localização não alterada: %s", msg)

        threading.Thread(target=_tarefa, daemon=True, name="StarkLocationBoot").start()

    def resumo_curto(self) -> str:
        d = self.obter()
        if not d.get("ativo", True):
            return "Desativada"
        partes_nome = [str(d.get(k) or "").strip() for k in ("cidade", "estado", "pais")]
        local_txt = ", ".join(p for p in partes_nome if p)
        lat, lon = d.get("latitude"), d.get("longitude")
        if lat is not None and lon is not None:
            coord_txt = f"{float(lat):.4f}, {float(lon):.4f}"
            return f"{local_txt} ({coord_txt})" if local_txt else coord_txt
        return local_txt or "Não definida"

    def resumo_para_hub(self) -> dict[str, Any] | None:
        d = self.obter()
        if not d.get("ativo", True):
            return None
        if not (d.get("cidade") or (d.get("latitude") is not None and d.get("longitude") is not None)):
            return None
        return {
            "cidade": d.get("cidade", ""),
            "estado": d.get("estado", ""),
            "pais": d.get("pais", ""),
            "latitude": d.get("latitude"),
            "longitude": d.get("longitude"),
            "precisao_m": d.get("precisao_m"),
            "fuso": d.get("fuso", ""),
            "fonte": d.get("fonte", ""),
            "atualizado_em": d.get("atualizado_em", ""),
        }

    def formatar_para_prompt(self) -> str:
        d = self.obter()
        agora_local = datetime.now().astimezone().strftime("%d/%m/%Y %H:%M (%Z)")
        if not d.get("ativo", True):
            return f"Data/hora local do PC: {agora_local}."
        resumo = self.resumo_curto()
        if resumo == "Não definida":
            return f"Data/hora local do PC: {agora_local}."
        fonte = str(d.get("fonte") or "desconhecida")
        return (
            f"Contexto de localização atual do usuário (use somente quando relevante, "
            f"sem expor coordenadas à toa): {resumo} [fonte: {fonte}]. "
            f"Data/hora local do PC: {agora_local}."
        )


def main() -> int:
    parser = argparse.ArgumentParser(description="Teste de localização atual do Stark")
    parser.add_argument("--detectar", action="store_true", help="Detecta via Windows / IP agora")
    parser.add_argument("--mostrar", action="store_true", help="Mostra o cache salvo")
    parser.add_argument("--sem-ip", action="store_true", help="Impede fallback por IP")
    args = parser.parse_args()

    loc = LocalizacaoStark()
    if args.detectar:
        ok, dados, msg = loc.atualizar_automatico(
            forcar=True,
            permitir_ip_override=False if args.sem_ip else None,
        )
        print("OK:", ok, "|", msg)
        print(json.dumps(dados, ensure_ascii=False, indent=2))
        print("Resumo:", loc.resumo_curto())
        return 0 if ok else 1

    print("Arquivo (fora do Git):", caminho_config_localizacao())
    print(json.dumps(loc.obter(), ensure_ascii=False, indent=2))
    print("Prompt:", loc.formatar_para_prompt())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())