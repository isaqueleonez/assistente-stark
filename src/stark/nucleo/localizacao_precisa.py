from __future__ import annotations

import json
import os
import subprocess
import urllib.error
import urllib.request
from datetime import datetime
from typing import Any

CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0


def detectar_geowatcher_windows(timeout_s: float = 10.0) -> dict[str, Any] | None:
    """Usa System.Device.Location.GeoCoordinateWatcher (.NET) — independente do app Mapas."""
    if os.name != "nt":
        return None
    ps = (
        "Add-Type -AssemblyName System.Device; "
        "$w = New-Object System.Device.Location.GeoCoordinateWatcher([System.Device.Location.GeoPositionAccuracy]::High); "
        "$null = $w.TryStart($false, [TimeSpan]::FromMilliseconds(2000)); "
        "$fim = (Get-Date).AddSeconds(6); "
        "while (($w.Status -ne 'Ready' -or $w.Position.Location.IsUnknown) -and (Get-Date) -lt $fim) { Start-Sleep -Milliseconds 250 }; "
        "if ($w.Permission -eq 'Denied') { Write-Output 'DENIED'; exit 2 }; "
        "if (-not $w.Position.Location.IsUnknown) { "
        "  $loc = $w.Position.Location; "
        "  @{lat=$loc.Latitude; lon=$loc.Longitude; acc=$loc.HorizontalAccuracy} | ConvertTo-Json -Compress "
        "} else { Write-Output 'UNKNOWN'; exit 3 }; "
        "$w.Stop(); $w.Dispose()"
    )
    try:
        res = subprocess.run(
            ["powershell", "-NoProfile", "-Command", ps],
            capture_output=True,
            text=True,
            timeout=timeout_s,
            creationflags=CREATE_NO_WINDOW,
        )
        out = (res.stdout or "").strip()
        if res.returncode == 0 and out.startswith("{"):
            d = json.loads(out)
            lat = float(d["lat"])
            lon = float(d["lon"])
            acc = float(d.get("acc") or 0)
            cidade, estado, pais = reverse_geocode_osm(lat, lon)
            return {
                "cidade": cidade,
                "estado": estado,
                "pais": pais,
                "latitude": round(lat, 6),
                "longitude": round(lon, 6),
                "precisao_m": round(acc, 1) if acc > 0 else None,
                "fonte": "windows_gps_wifi",
                "atualizado_em": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            }
    except Exception:
        pass
    return None


def reverse_geocode_osm(lat: float, lon: float) -> tuple[str, str, str]:
    url = f"https://nominatim.openstreetmap.org/reverse?format=jsonv2&lat={lat:.6f}&lon={lon:.6f}&accept-language=pt-BR"
    req = urllib.request.Request(url, headers={"User-Agent": "StarkAssistant/3.0"})
    try:
        with urllib.request.urlopen(req, timeout=6.0) as resp:
            d = json.loads(resp.read().decode("utf-8"))
            addr = d.get("address", {}) or {}
            cidade = (
                addr.get("city")
                or addr.get("town")
                or addr.get("municipality")
                or addr.get("village")
                or ""
            )
            estado = addr.get("state") or ""
            pais = addr.get("country") or "Brasil"
            return str(cidade), str(estado), str(pais)
    except (OSError, ValueError, urllib.error.URLError):
        return "", "", "Brasil"


def detectar_por_ipwho() -> dict[str, Any] | None:
    req = urllib.request.Request(
        "https://ipwho.is/?lang=pt-BR", headers={"User-Agent": "StarkAssistant/3.0"}
    )
    try:
        with urllib.request.urlopen(req, timeout=6.0) as resp:
            d = json.loads(resp.read().decode("utf-8"))
            if not d.get("success"):
                return None
            return {
                "cidade": str(d.get("city") or ""),
                "estado": str(d.get("region") or ""),
                "pais": str(d.get("country") or "Brasil"),
                "latitude": round(float(d["latitude"]), 5) if d.get("latitude") is not None else None,
                "longitude": round(float(d["longitude"]), 5) if d.get("longitude") is not None else None,
                "fuso": str((d.get("timezone") or {}).get("id") or ""),
                "fonte": "ip_aproximada",
                "atualizado_em": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            }
    except (OSError, ValueError, KeyError, urllib.error.URLError):
        return None


def detectar_melhor_localizacao(permitir_ip: bool = True) -> tuple[bool, dict[str, Any] | None, str]:
    gw = detectar_geowatcher_windows()
    if gw is not None:
        return True, gw, "Localização obtida pelo Serviço de Localização do Windows (sem app Mapas)."
    if permitir_ip:
        ipd = detectar_por_ipwho()
        if ipd is not None:
            return (
                True,
                ipd,
                "Windows bloqueou/não forneceu GPS; usando IP aproximado (pode cair na capital vizinha). Ative Localização para apps de área de trabalho ou fixe sua cidade manualmente.",
            )
    return (
        False,
        None,
        "Não foi possível obter localização automática. Ative em Configurações > Privacidade e segurança > Localização.",
    )