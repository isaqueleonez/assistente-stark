"""Deteccao de localizacao do PC em 3 camadas para o Stark.

1. Windows Location Services (winsdk Geolocator, HIGH) -> GPS/Wi-Fi exato (metros)
2. Localizacao exata salva (%APPDATA%/Stark/localizacao.json) -> coords, link Maps ou endereco
3. Fallback automatico por IP -> aproximada (cidade/provedor), sempre rotulada como tal
"""

from __future__ import annotations

import asyncio
import json
import logging
import math
import os
import re
import threading
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

_UA = "StarkAssistant/2.0 (desktop-local)"
_CACHE_TTL_WIN_S = 120.0
_CACHE_TTL_IP_S = 900.0
_LOCK = threading.Lock()


def _pasta_dados() -> Path:
    try:
        from stark.armazenamento import pasta_usuario

        return Path(pasta_usuario())
    except Exception:  # noqa: BLE001
        from stark.os_integration.base import pasta_dados_padrao

        return pasta_dados_padrao()


def _arquivo_estado() -> Path:
    return _pasta_dados() / "localizacao.json"


def _carregar_estado() -> dict[str, Any]:
    arq = _arquivo_estado()
    if not arq.is_file():
        return {}
    try:
        dados = json.loads(arq.read_text(encoding="utf-8"))
        return dados if isinstance(dados, dict) else {}
    except Exception:  # noqa: BLE001
        return {}


def _salvar_estado(dados: dict[str, Any]) -> None:
    arq = _arquivo_estado()
    try:
        arq.parent.mkdir(parents=True, exist_ok=True)
        arq.write_text(json.dumps(dados, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception:  # noqa: BLE001
        logger.debug("nao foi possivel salvar localizacao.json", exc_info=True)


def _norm(texto: str) -> str:
    sem = "".join(c for c in unicodedata.normalize("NFKD", texto) if not unicodedata.combining(c))
    return re.sub(r"[?!.,;:]+$", "", re.sub(r"\s+", " ", sem.strip().lower())).strip()


def _http_json(url: str, timeout_s: float = 6.0) -> Any:
    req = urllib.request.Request(
        url,
        headers={"User-Agent": _UA, "Accept": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=timeout_s) as resp:
        return json.loads(resp.read().decode("utf-8", errors="replace"))


def _ler_valor_registro(raiz: Any, subchave: str, nome: str = "Value") -> str | None:
    if os.name != "nt":
        return None
    import winreg

    acesso = winreg.KEY_READ | getattr(winreg, "KEY_WOW64_64KEY", 0)
    try:
        with winreg.OpenKey(raiz, subchave, 0, acesso) as k:
            val, _ = winreg.QueryValueEx(k, nome)
            return str(val).strip()
    except OSError:
        return None


def status_windows() -> dict[str, Any]:
    """Inspeciona (somente leitura) se o Windows Location Services esta liberado."""
    info: dict[str, Any] = {
        "os": os.name,
        "sistema_hklm": None,
        "usuario_hkcu": None,
        "apps_desktop_nonpackaged": None,
        "winsdk_disponivel": False,
        "winsdk_status": None,
        "habilitado": False,
    }
    if os.name != "nt":
        return info

    import winreg

    sub = r"SOFTWARE\Microsoft\Windows\CurrentVersion\CapabilityAccessManager\ConsentStore\location"
    info["sistema_hklm"] = _ler_valor_registro(winreg.HKEY_LOCAL_MACHINE, sub)
    info["usuario_hkcu"] = _ler_valor_registro(winreg.HKEY_CURRENT_USER, sub)
    info["apps_desktop_nonpackaged"] = _ler_valor_registro(
        winreg.HKEY_CURRENT_USER, sub + r"\NonPackaged"
    )

    try:
        from winsdk.windows.devices.geolocation import Geolocator, PositionStatus

        info["winsdk_disponivel"] = True
        geo = Geolocator()
        st = geo.location_status
        info["winsdk_status"] = getattr(st, "name", str(st))
        desligado_reg = any(
            (v or "").lower() == "deny"
            for v in (
                info["sistema_hklm"],
                info["usuario_hkcu"],
                info["apps_desktop_nonpackaged"],
            )
        )
        info["habilitado"] = (st != PositionStatus.DISABLED) and not desligado_reg
    except ImportError:
        info["winsdk_status"] = "pacote_ausente"
    except Exception as exc:  # noqa: BLE001
        info["winsdk_status"] = f"erro:{type(exc).__name__}"
        info["habilitado"] = False

    return info


def abrir_configuracoes_windows() -> str:
    """Abre diretamente a tela de privacidade de Localizacao do Windows."""
    if os.name != "nt":
        return "A tela de configurações de localização do Windows só existe no Windows, senhor."
    try:
        os.startfile("ms-settings:privacy-location")  # type: ignore[attr-defined]
        return (
            "Abri as configurações de Localização do Windows, senhor.\n"
            "Ative:\n"
            "1. Serviços de localização\n"
            "2. Permitir que os aplicativos acessem sua localização\n"
            "3. Permitir que os aplicativos da área de trabalho acessem sua localização\n"
            "Depois diga 'atualizar localizacao' para eu pegar GPS/Wi-Fi exato."
        )
    except Exception as exc:  # noqa: BLE001
        return f"Não consegui abrir ms-settings:privacy-location ({exc}), senhor."


def _ler_windows_geolocator(timeout_s: float = 12.0) -> tuple[dict[str, Any] | None, str]:
    """Consulta winsdk Geolocator em thread propria (seguro dentro de PyQt6/asyncio)."""
    if os.name != "nt":
        return None, "nao_windows"

    resultado: dict[str, Any] = {}

    def _worker() -> None:
        async def _run() -> None:
            from winsdk.windows.devices.geolocation import (
                GeolocationAccessStatus,
                Geolocator,
                PositionAccuracy,
                PositionStatus,
            )

            acesso = await asyncio.wait_for(Geolocator.request_access_async(), timeout=5.0)
            if acesso != GeolocationAccessStatus.ALLOWED:
                nome_ac = getattr(acesso, "name", str(acesso)).lower()
                resultado["erro"] = f"acesso_windows_{nome_ac}"
                return

            geo = Geolocator()
            geo.desired_accuracy = PositionAccuracy.HIGH
            st = geo.location_status
            if st == PositionStatus.DISABLED:
                resultado["erro"] = "servico_desativado_windows"
                return

            pos = await asyncio.wait_for(geo.get_geoposition_async(), timeout=timeout_s)
            coord = pos.coordinate
            ponto = coord.point.position
            acc_raw = getattr(coord, "accuracy", None)
            acc: float | None = None
            if acc_raw is not None:
                try:
                    val = float(acc_raw)
                    if not math.isnan(val) and not math.isinf(val):
                        acc = round(val, 1)
                except (TypeError, ValueError):
                    acc = None

            resultado["dados"] = {
                "lat": round(float(ponto.latitude), 6),
                "lon": round(float(ponto.longitude), 6),
                "precisao_m": acc,
                "origem": "windows_gps_wifi",
                "exata": True,
                "timestamp": time.time(),
            }

        try:
            asyncio.run(_run())
        except ImportError:
            resultado["erro"] = "winsdk_indisponivel"
        except asyncio.TimeoutError:
            resultado["erro"] = "timeout_windows_location"
        except PermissionError:
            resultado["erro"] = "permissao_negada_windows"
        except Exception as exc:  # noqa: BLE001
            msg = str(exc).lower()
            we = getattr(exc, "winerror", None)
            if we == -2147023838 or "0x80070422" in msg or "desativado" in msg:
                resultado["erro"] = "servico_lfsvc_desativado (rode no PS Admin: Set-Service lfsvc -StartupType Manual; Start-Service lfsvc)"
            elif "0x80070005" in msg or "access" in msg or "denied" in msg or "negado" in msg:
                resultado["erro"] = "servico_desativado_ou_negado"
            else:
                resultado["erro"] = f"erro_winsdk:{type(exc).__name__}"

    th = threading.Thread(target=_worker, daemon=True)
    th.start()
    th.join(timeout=timeout_s + 7.0)
    if th.is_alive():
        return None, "timeout_thread_location"
    if "dados" in resultado:
        return resultado["dados"], "ok"
    return None, str(resultado.get("erro") or "indisponivel")


def _extrair_endereco_nominatim(obj: dict[str, Any]) -> dict[str, str]:
    addr = obj.get("address") if isinstance(obj.get("address"), dict) else {}
    rua = str(addr.get("road") or addr.get("pedestrian") or addr.get("street") or "").strip()
    numero = str(addr.get("house_number") or "").strip()
    bairro = str(
        addr.get("suburb") or addr.get("neighbourhood") or addr.get("city_district") or ""
    ).strip()
    cidade = str(
        addr.get("city")
        or addr.get("town")
        or addr.get("village")
        or addr.get("municipality")
        or addr.get("county")
        or ""
    ).strip()
    estado = str(addr.get("state") or "").strip()
    cep = str(addr.get("postcode") or "").strip()
    pais = str(addr.get("country") or "").strip()

    partes: list[str] = []
    if rua:
        partes.append(f"{rua}, {numero}" if numero else rua)
    if bairro:
        partes.append(bairro)
    if cidade and estado:
        partes.append(f"{cidade} - {estado}")
    elif cidade or estado:
        partes.append(cidade or estado)
    if cep:
        partes.append(f"CEP {cep}")

    resumo = ", ".join(partes) if partes else str(obj.get("display_name") or "").strip()
    return {
        "endereco": resumo,
        "rua": rua,
        "bairro": bairro,
        "cidade": cidade,
        "estado": estado,
        "cep": cep,
        "pais": pais,
    }


def geocodificar_reverso(lat: float, lon: float) -> dict[str, str]:
    url = (
        "https://nominatim.openstreetmap.org/reverse?"
        + urllib.parse.urlencode(
            {
                "format": "jsonv2",
                "lat": f"{lat:.6f}",
                "lon": f"{lon:.6f}",
                "accept-language": "pt-BR",
                "zoom": 18,
                "addressdetails": 1,
            }
        )
    )
    try:
        obj = _http_json(url, timeout_s=6.0)
        if isinstance(obj, dict) and not obj.get("error"):
            return _extrair_endereco_nominatim(obj)
    except Exception:  # noqa: BLE001
        logger.debug("geocodificacao reversa falhou", exc_info=True)
    return {}


def _geocodificar_texto(consulta: str) -> dict[str, Any] | None:
    url = (
        "https://nominatim.openstreetmap.org/search?"
        + urllib.parse.urlencode(
            {
                "format": "jsonv2",
                "q": consulta,
                "accept-language": "pt-BR",
                "limit": 1,
                "addressdetails": 1,
            }
        )
    )
    try:
        res = _http_json(url, timeout_s=6.0)
        if isinstance(res, list) and res and isinstance(res[0], dict):
            item = res[0]
            lat = round(float(item["lat"]), 6)
            lon = round(float(item["lon"]), 6)
            end = _extrair_endereco_nominatim(item)
            return {"lat": lat, "lon": lon, **end}
    except Exception:  # noqa: BLE001
        logger.debug("geocodificacao de texto falhou", exc_info=True)
    return None


def _localizacao_por_ip() -> dict[str, Any] | None:
    provedores = (
        "https://ipwho.is/",
        "https://ipinfo.io/json",
        "http://ip-api.com/json/?lang=pt-BR&fields=status,country,regionName,city,zip,lat,lon,isp",
    )
    for url in provedores:
        try:
            obj = _http_json(url, timeout_s=5.0)
            if not isinstance(obj, dict):
                continue

            if "ipwho.is" in url:
                if not obj.get("success", False):
                    continue
                lat = float(obj["latitude"])
                lon = float(obj["longitude"])
                cidade = str(obj.get("city") or "").strip()
                estado = str(obj.get("region") or "").strip()
                pais = str(obj.get("country") or "").strip()
                cep = str(obj.get("postal") or "").strip()
                isp = str((obj.get("connection") or {}).get("isp") or "").strip()
            elif "ipinfo.io" in url:
                loc = str(obj.get("loc") or "")
                if "," not in loc:
                    continue
                lat_s, lon_s = loc.split(",", 1)
                lat, lon = float(lat_s), float(lon_s)
                cidade = str(obj.get("city") or "").strip()
                estado = str(obj.get("region") or "").strip()
                pais = str(obj.get("country") or "").strip()
                cep = str(obj.get("postal") or "").strip()
                isp = str(obj.get("org") or "").strip()
            else:
                if obj.get("status") != "success":
                    continue
                lat = float(obj["lat"])
                lon = float(obj["lon"])
                cidade = str(obj.get("city") or "").strip()
                estado = str(obj.get("regionName") or "").strip()
                pais = str(obj.get("country") or "").strip()
                cep = str(obj.get("zip") or "").strip()
                isp = str(obj.get("isp") or "").strip()

            partes = [p for p in (f"{cidade} - {estado}" if cidade and estado else (cidade or estado), pais) if p]
            return {
                "lat": round(lat, 6),
                "lon": round(lon, 6),
                "precisao_m": None,
                "origem": "ip_aproximada",
                "exata": False,
                "endereco": ", ".join(partes),
                "cidade": cidade,
                "estado": estado,
                "pais": pais,
                "cep": cep,
                "isp": isp,
                "timestamp": time.time(),
            }
        except (urllib.error.URLError, TimeoutError, KeyError, ValueError, OSError):
            continue
        except Exception:  # noqa: BLE001
            continue
    return None


def _extrair_coords_de_texto(texto: str) -> tuple[float, float] | None:
    s = texto.strip()
    if re.search(r"https?://(?:maps\.app\.goo\.gl|goo\.gl/maps)/\S+", s, re.IGNORECASE):
        m_url = re.search(r"https?://\S+", s, re.IGNORECASE)
        if m_url:
            try:
                req = urllib.request.Request(m_url.group(0), headers={"User-Agent": _UA})
                with urllib.request.urlopen(req, timeout=6.0) as resp:
                    s = resp.geturl() + " " + s
            except Exception:  # noqa: BLE001
                pass

    padroes = (
        r"!3d(-?\d{1,2}\.\d+)!4d(-?\d{1,3}\.\d+)",
        r"@(-?\d{1,2}\.\d+),(-?\d{1,3}\.\d+)",
        r"[?&](?:q|ll|destination)=(-?\d{1,2}\.\d+),(-?\d{1,3}\.\d+)",
        r"(-?\d{1,2}\.\d{3,})\s*[,;\s]\s*(-?\d{1,3}\.\d{3,})",
        r"(-?\d{1,2}\.\d+)\s*,\s*(-?\d{1,3}\.\d+)",
    )
    for pad in padroes:
        m = re.search(pad, s)
        if m:
            try:
                lat = float(m.group(1))
                lon = float(m.group(2))
                if -90.0 <= lat <= 90.0 and -180.0 <= lon <= 180.0:
                    return (round(lat, 6), round(lon, 6))
            except ValueError:
                continue
    return None


def salvar_manual(entrada: str) -> str:
    """Salva uma localizacao exata (coords, link Google Maps ou endereco)."""
    bruto = entrada.strip().strip("\"'")
    if not bruto:
        return "Informe coordenadas, link do Google Maps ou um endereço, senhor."

    coords = _extrair_coords_de_texto(bruto)
    if coords is not None:
        lat, lon = coords
        end = geocodificar_reverso(lat, lon)
        dados: dict[str, Any] = {
            "lat": lat,
            "lon": lon,
            "precisao_m": None,
            "origem": "manual",
            "exata": True,
            "timestamp": time.time(),
            **end,
        }
    else:
        achado = _geocodificar_texto(bruto)
        if achado is None:
            return (
                f"Não encontrei '{bruto}', senhor. "
                "Tente um endereço mais completo, coordenadas (ex.: -5.7945, -35.2110) "
                "ou um link do Google Maps."
            )
        dados = {
            **achado,
            "precisao_m": None,
            "origem": "manual",
            "exata": True,
            "timestamp": time.time(),
        }

    with _LOCK:
        estado = _carregar_estado()
        estado["manual"] = dados
        _salvar_estado(estado)

    return "Localização exata salva com sucesso, senhor!\n" + formatar_resposta(dados)


def limpar_manual() -> str:
    with _LOCK:
        estado = _carregar_estado()
        tinha = "manual" in estado
        estado.pop("manual", None)
        _salvar_estado(estado)
    if tinha:
        return "Localização manual removida, senhor. Voltei para detecção automática (Windows / IP)."
    return "Não havia nenhuma localização manual salva, senhor."


def obter_localizacao(*, forcar_atualizacao: bool = False) -> dict[str, Any]:
    """Resolve a melhor localizacao disponivel: Windows GPS/Wi-Fi -> manual -> cache -> IP."""
    agora = time.time()
    estado = _carregar_estado()
    ultima = estado.get("ultima") if isinstance(estado.get("ultima"), dict) else None
    manual = estado.get("manual") if isinstance(estado.get("manual"), dict) else None

    if (
        not forcar_atualizacao
        and ultima
        and ultima.get("origem") == "windows_gps_wifi"
        and (agora - float(ultima.get("timestamp") or 0)) < _CACHE_TTL_WIN_S
    ):
        return ultima

    win_dados, win_erro = _ler_windows_geolocator()
    if win_dados is not None:
        end = geocodificar_reverso(win_dados["lat"], win_dados["lon"])
        win_dados.update(end)
        with _LOCK:
            est = _carregar_estado()
            est["ultima"] = win_dados
            _salvar_estado(est)
        return win_dados

    if manual is not None:
        saida = dict(manual)
        saida["motivo_windows"] = win_erro
        return saida

    if (
        not forcar_atualizacao
        and ultima
        and ultima.get("origem") == "ip_aproximada"
        and (agora - float(ultima.get("timestamp") or 0)) < _CACHE_TTL_IP_S
    ):
        saida = dict(ultima)
        saida["motivo_windows"] = win_erro
        return saida

    ip_dados = _localizacao_por_ip()
    if ip_dados is not None:
        ip_dados["motivo_windows"] = win_erro
        with _LOCK:
            est = _carregar_estado()
            est["ultima"] = ip_dados
            _salvar_estado(est)
        return ip_dados

    return {
        "origem": "indisponivel",
        "exata": False,
        "motivo_windows": win_erro,
        "timestamp": agora,
    }


def formatar_resposta(loc: dict[str, Any]) -> str:
    origem = str(loc.get("origem") or "indisponivel")
    if origem == "indisponivel":
        motivo = loc.get("motivo_windows") or "desconhecido"
        return (
            f"Não consegui obter sua localização agora (Windows: {motivo}), senhor.\n"
            "- Diga 'ativar localizacao' para ligar no Windows (GPS/Wi-Fi exato)\n"
            "- Ou 'definir localizacao <endereço, link do Maps ou lat,lon>' para salvar manualmente."
        )

    lat = loc.get("lat")
    lon = loc.get("lon")
    end = str(loc.get("endereco") or "").strip()
    prec = loc.get("precisao_m")
    motivo_win = str(loc.get("motivo_windows") or "").strip()

    if origem == "windows_gps_wifi":
        fonte = f"Windows GPS/Wi-Fi (exata{f' | precisão ~{prec:.0f} m' if prec is not None else ''})"
    elif origem == "manual":
        fonte = "Salva manualmente (exata)"
    else:
        fonte = "IP (aproximada — nível cidade/provedor)"

    linhas = [f"Localização ({fonte}):"]
    if end:
        linhas.append(f"- Endereço: {end}")
    if lat is not None and lon is not None:
        linhas.append(f"- Coordenadas: {lat:.6f}, {lon:.6f}")
        linhas.append(f"- Mapa: https://www.google.com/maps?q={lat:.6f},{lon:.6f}")
    if origem == "ip_aproximada":
        extra_win = f" ({motivo_win})" if motivo_win else ""
        linhas.append(
            f"- Obs.: localização do Windows indisponível{extra_win}. "
            "Para precisão exata, diga 'ativar localizacao' ou 'definir localizacao <link Maps / endereço / lat,lon>'."
        )
    elif origem == "manual" and motivo_win:
        linhas.append(
            f"- Obs.: usando ponto manual porque o Windows Location está indisponível ({motivo_win})."
        )
    return "\n".join(linhas)


def formatar_status() -> str:
    st = status_windows()
    est = _carregar_estado()
    tem_manual = isinstance(est.get("manual"), dict)
    ultima = est.get("ultima") if isinstance(est.get("ultima"), dict) else None
    linhas = [
        "Status da localização:",
        f"- Windows HKLM (sistema): {st.get('sistema_hklm') or '(não definido)'}",
        f"- Windows HKCU (usuário): {st.get('usuario_hkcu') or '(não definido)'}",
        f"- Apps desktop (NonPackaged): {st.get('apps_desktop_nonpackaged') or '(não definido)'}",
        f"- winsdk Geolocator: disponível={st.get('winsdk_disponivel')} | status={st.get('winsdk_status')}",
        f"- Habilitado p/ GPS/Wi-Fi exato: {'SIM' if st.get('habilitado') else 'NÃO'}",
        f"- Localização manual salva: {'SIM' if tem_manual else 'NÃO'}",
        f"- Último cache: {ultima.get('origem') if ultima else 'nenhum'}",
    ]
    if not st.get("habilitado"):
        linhas.append(
            "- Dica: diga 'ativar localizacao' para abrir a tela do Windows "
            "ou 'definir localizacao <link Maps / endereço / lat,lon>'."
        )
    return "\n".join(linhas)


def abrir_no_mapa() -> str:
    loc = obter_localizacao(forcar_atualizacao=False)
    lat = loc.get("lat")
    lon = loc.get("lon")
    if lat is None or lon is None:
        return formatar_resposta(loc)
    url = f"https://www.google.com/maps?q={lat:.6f},{lon:.6f}"
    try:
        if os.name == "nt":
            os.startfile(url)  # type: ignore[attr-defined]
        else:
            import webbrowser

            webbrowser.open(url)
        return "Abri sua localização no mapa, senhor.\n" + formatar_resposta(loc)
    except Exception as exc:  # noqa: BLE001
        return f"Não consegui abrir o navegador ({exc}).\n" + formatar_resposta(loc)


def processar_comando(texto: str) -> str | None:
    """Intercepta comandos de localizacao do usuario; None deixa seguir o fluxo normal."""
    bruto = texto.strip()
    if not bruto:
        return None
    chave = _norm(bruto)

    if chave in (
        "status localizacao",
        "status da localizacao",
        "diagnostico localizacao",
        "checar localizacao",
        "verificar localizacao",
    ):
        return formatar_status()

    if chave in (
        "ativar localizacao",
        "ligar localizacao",
        "habilitar localizacao",
        "abrir localizacao",
        "abrir configuracoes de localizacao",
        "configurar localizacao",
        "abrir localizacao do windows",
    ):
        return formatar_status() + "\n\n" + abrir_configuracoes_windows()

    if chave in (
        "limpar localizacao",
        "remover localizacao",
        "apagar localizacao",
        "limpar localizacao manual",
        "esquecer localizacao",
    ):
        return limpar_manual()

    if chave in (
        "abrir no mapa",
        "mapa localizacao",
        "abrir minha localizacao",
        "ver minha localizacao no mapa",
        "mostrar no mapa",
    ):
        return abrir_no_mapa()

    m_def = re.match(
        r"^(?:(?:definir|salvar|setar|fixar)\s+(?:a\s+|minha\s+)?localiza[cç][aã]o(?:\s+exata)?|"
        r"minha\s+localiza[cç][aã]o\s+[eé])\s+(.+)$",
        bruto,
        re.IGNORECASE,
    )
    if m_def:
        return salvar_manual(m_def.group(1))

    if chave in (
        "atualizar localizacao",
        "recarregar localizacao",
        "forcar localizacao",
        "buscar localizacao",
    ):
        return formatar_resposta(obter_localizacao(forcar_atualizacao=True))

    if chave in (
        "localizacao",
        "minha localizacao",
        "qual minha localizacao",
        "qual a minha localizacao",
        "qual e minha localizacao",
        "qual e a minha localizacao",
        "onde estou",
        "onde eu estou",
        "localizacao exata",
        "localizacao atual",
        "gps",
        "meu gps",
        "coordenadas",
        "minhas coordenadas",
    ):
        return formatar_resposta(obter_localizacao(forcar_atualizacao=False))

    return None


def obter_cidade_atual() -> str:
    """Retorna apenas o nome da cidade detectada (Windows -> manual -> IP)."""
    try:
        loc = obter_localizacao(forcar_atualizacao=False)
        return str(loc.get("cidade") or "").strip()
    except Exception:  # noqa: BLE001
        return ""
