"""Persistencia e reproducao em segundo plano da musica/playlist preferida (Spotify/YouTube)."""

from __future__ import annotations

import collections
import ctypes
import json
import math
import os
import re
import shutil
import struct
import subprocess
import threading
import time
from ctypes import wintypes as wt
from pathlib import Path
from typing import Any
from urllib.parse import quote, quote_plus

_EXEC_LOCK = threading.Lock()
_TITULOS_SPOTIFY_IDLE = {
    "",
    "spotify",
    "spotify free",
    "spotify premium",
    "drag",
    "gdi+ window",
    "default ime",
    "msctfime ui",
    "nvidia geforce overlay",
}

if os.name == "nt":
    _user32 = ctypes.WinDLL("user32", use_last_error=True)
    _gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)
    _kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

    class _BITMAPINFOHEADER(ctypes.Structure):
        _fields_ = [
            ("biSize", wt.DWORD),
            ("biWidth", wt.LONG),
            ("biHeight", wt.LONG),
            ("biPlanes", wt.WORD),
            ("biBitCount", wt.WORD),
            ("biCompression", wt.DWORD),
            ("biSizeImage", wt.DWORD),
            ("biXPelsPerMeter", wt.LONG),
            ("biYPelsPerMeter", wt.LONG),
            ("biClrUsed", wt.DWORD),
            ("biClrImportant", wt.DWORD),
        ]

    _user32.GetWindowDC.argtypes = [wt.HWND]
    _user32.GetWindowDC.restype = wt.HDC
    _user32.GetDC.argtypes = [wt.HWND]
    _user32.GetDC.restype = wt.HDC
    _user32.ReleaseDC.argtypes = [wt.HWND, wt.HDC]
    _user32.ReleaseDC.restype = ctypes.c_int
    _user32.PrintWindow.argtypes = [wt.HWND, wt.HDC, wt.UINT]
    _user32.PrintWindow.restype = wt.BOOL
    _user32.WindowFromPoint.argtypes = [wt.POINT]
    _user32.WindowFromPoint.restype = wt.HWND
    _user32.GetAncestor.argtypes = [wt.HWND, wt.UINT]
    _user32.GetAncestor.restype = wt.HWND
    _user32.AttachThreadInput.argtypes = [wt.DWORD, wt.DWORD, wt.BOOL]
    _user32.AttachThreadInput.restype = wt.BOOL
    _user32.BringWindowToTop.argtypes = [wt.HWND]
    _user32.BringWindowToTop.restype = wt.BOOL
    _user32.SetForegroundWindow.argtypes = [wt.HWND]
    _user32.SetForegroundWindow.restype = wt.BOOL
    _kernel32.GetCurrentThreadId.argtypes = []
    _kernel32.GetCurrentThreadId.restype = wt.DWORD

    _gdi32.CreateCompatibleDC.argtypes = [wt.HDC]
    _gdi32.CreateCompatibleDC.restype = wt.HDC
    _gdi32.CreateCompatibleBitmap.argtypes = [wt.HDC, ctypes.c_int, ctypes.c_int]
    _gdi32.CreateCompatibleBitmap.restype = wt.HBITMAP
    _gdi32.SelectObject.argtypes = [wt.HDC, wt.HGDIOBJ]
    _gdi32.SelectObject.restype = wt.HGDIOBJ
    _gdi32.DeleteObject.argtypes = [wt.HGDIOBJ]
    _gdi32.DeleteObject.restype = wt.BOOL
    _gdi32.DeleteDC.argtypes = [wt.HDC]
    _gdi32.DeleteDC.restype = wt.BOOL
    _gdi32.GetDIBits.argtypes = [
        wt.HDC,
        wt.HBITMAP,
        wt.UINT,
        wt.UINT,
        ctypes.c_void_p,
        ctypes.c_void_p,
        wt.UINT,
    ]
    _gdi32.GetDIBits.restype = ctypes.c_int
    _gdi32.BitBlt.argtypes = [
        wt.HDC,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
        wt.HDC,
        ctypes.c_int,
        ctypes.c_int,
        wt.DWORD,
    ]
    _gdi32.BitBlt.restype = wt.BOOL


def caminho_config() -> Path:
    from stark.os_integration.base import pasta_dados_padrao

    return pasta_dados_padrao() / "musica_preferida.json"


def _log(msg: str) -> None:
    try:
        arq = caminho_config().parent / "musica_pref.log"
        arq.parent.mkdir(parents=True, exist_ok=True)
        ts = time.strftime("%Y-%m-%d %H:%M:%S")
        with arq.open("a", encoding="utf-8") as f:
            f.write(f"[{ts}] {msg}\n")
    except Exception:
        pass


def carregar_preferida() -> dict[str, Any]:
    arq = caminho_config()
    padrao = {"musica": "", "plataforma": "spotify", "volume_baixo_passos": 25}
    if not arq.is_file():
        return padrao
    try:
        dados = json.loads(arq.read_text(encoding="utf-8-sig"))
        if not isinstance(dados, dict):
            return padrao
        plat = str(dados.get("plataforma") or "spotify").strip().lower()
        if plat not in ("spotify", "youtube"):
            plat = "spotify"
        return {
            "musica": str(dados.get("musica") or "").strip(),
            "plataforma": plat,
            "volume_baixo_passos": max(4, min(30, int(dados.get("volume_baixo_passos") or 25))),
        }
    except Exception:
        return padrao


def salvar_preferida(musica: str, plataforma: str = "spotify", volume_baixo_passos: int = 25) -> dict[str, Any]:
    plat = str(plataforma or "spotify").strip().lower()
    if plat not in ("spotify", "youtube"):
        plat = "spotify"
    dados = {
        "musica": " ".join(str(musica or "").split()),
        "plataforma": plat,
        "volume_baixo_passos": max(4, min(30, int(volume_baixo_passos or 25))),
        "atualizado_em": time.time(),
    }
    arq = caminho_config()
    arq.parent.mkdir(parents=True, exist_ok=True)
    tmp = arq.with_suffix(".tmp")
    tmp.write_text(json.dumps(dados, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, arq)
    return dados


def _pressionar_vk(vk: int, vezes: int = 1) -> None:
    if os.name != "nt":
        return
    try:
        user32 = ctypes.windll.user32
        for _ in range(max(1, int(vezes))):
            user32.keybd_event(vk, 0, 0, 0)
            time.sleep(0.03)
            user32.keybd_event(vk, 0, 2, 0)
            time.sleep(0.03)
    except Exception:
        pass


def ajustar_volume_relativo(passos: int) -> None:
    """Mantido por compatibilidade; nao e chamado automaticamente no briefing."""
    if passos == 0:
        return
    vk = 0xAF if passos > 0 else 0xAE
    _pressionar_vk(vk, abs(int(passos)))


def _eh_link_spotify(musica: str) -> bool:
    return bool(re.match(r"^(?:spotify:|https?://open\.spotify\.com/|open\.spotify\.com/)", musica.strip(), re.I))


def _url_youtube(musica: str) -> str:
    m = musica.strip()
    if re.match(r"^(?:www\.|m\.|music\.)?(?:youtube\.com|youtu\.be)/", m, re.I):
        m = f"https://{m}"
    if m.startswith(("http://", "https://")):
        return m
    return f"https://www.youtube.com/results?search_query={quote_plus(m)}"


def _buscar_primeiro_video_youtube(termo: str) -> str | None:
    import urllib.request

    url_busca = f"https://www.youtube.com/results?search_query={quote_plus(termo)}"
    req = urllib.request.Request(
        url_busca,
        headers={
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/124.0.0.0 Safari/537.36"
            ),
            "Accept-Language": "pt-BR,pt;q=0.9,en;q=0.8",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=4.5) as resp:
            html = resp.read().decode("utf-8", errors="ignore")
        mat = re.search(r'"videoRenderer":\{.{0,120}?"videoId":"([A-Za-z0-9_-]{11})"', html)
        if mat:
            return f"https://www.youtube.com/watch?v={mat.group(1)}"
    except Exception as exc:
        _log(f"youtube busca direta falhou ({termo!r}): {exc}")
    return None


def _resolver_url_youtube(musica: str) -> str:
    from urllib.parse import parse_qs, urlparse

    url = _url_youtube(musica)
    parsed = urlparse(url)
    host = parsed.netloc.lower()
    if "youtube.com" in host and parsed.path.rstrip("/") == "/results":
        termo = (parse_qs(parsed.query).get("search_query") or [""])[0].strip()
        if termo:
            direto = _buscar_primeiro_video_youtube(termo)
            if direto:
                return direto
    return url


def _abrir_youtube(url: str) -> tuple[bool, str]:
    import webbrowser

    if os.name != "nt":
        ok = bool(webbrowser.open(url, new=2, autoraise=True))
        return ok, "webbrowser.open"

    # 1) ShellExecuteW com SW_SHOWNORMAL (1): abre visivel no navegador padrao e valida retorno > 32
    try:
        shell32 = ctypes.WinDLL("shell32", use_last_error=True)
        shell32.ShellExecuteW.argtypes = [wt.HWND, wt.LPCWSTR, wt.LPCWSTR, wt.LPCWSTR, wt.LPCWSTR, ctypes.c_int]
        shell32.ShellExecuteW.restype = ctypes.c_void_p
        rc = int(shell32.ShellExecuteW(None, "open", url, None, None, 1) or 0)
        if rc > 32:
            return True, f"ShellExecuteW(rc={rc})"
        _log(f"ShellExecuteW falhou para YouTube: rc={rc} url={url}")
    except Exception as exc:
        _log(f"erro ShellExecuteW YouTube: {exc}")

    # 2) os.startfile
    try:
        os.startfile(url)  # type: ignore[attr-defined]
        return True, "os.startfile"
    except Exception as exc:
        _log(f"erro os.startfile YouTube: {exc}")

    # 3) webbrowser.open
    try:
        if webbrowser.open(url, new=2, autoraise=True):
            return True, "webbrowser.open"
    except Exception as exc:
        _log(f"erro webbrowser.open YouTube: {exc}")

    # 4) Executavel de navegador (PATH + caminhos padrao do Windows) em janela normal
    candidatos = (
        shutil.which("vivaldi"),
        os.path.expandvars(r"%LOCALAPPDATA%\Vivaldi\Application\vivaldi.exe"),
        shutil.which("chrome"),
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
        os.path.expandvars(r"%LOCALAPPDATA%\Google\Chrome\Application\chrome.exe"),
        shutil.which("brave"),
        r"C:\Program Files\BraveSoftware\Brave-Browser\Application\brave.exe",
        os.path.expandvars(r"%LOCALAPPDATA%\BraveSoftware\Brave-Browser\Application\brave.exe"),
        shutil.which("msedge"),
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
        shutil.which("firefox"),
        r"C:\Program Files\Mozilla Firefox\firefox.exe",
    )
    vistos: set[str] = set()
    si = subprocess.STARTUPINFO()
    si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    si.wShowWindow = 1  # SW_SHOWNORMAL
    for exe in candidatos:
        if not exe:
            continue
        exe_norm = os.path.normcase(exe)
        if exe_norm in vistos or not Path(exe).is_file():
            continue
        vistos.add(exe_norm)
        try:
            subprocess.Popen(
                [exe, url],
                startupinfo=si,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            return True, f"Popen({Path(exe).name})"
        except Exception as exc:
            _log(f"erro Popen({exe}) YouTube: {exc}")

    return False, "nenhum metodo abriu o navegador"

_NAVEGADORES_PROC = {
    "chrome.exe",
    "msedge.exe",
    "vivaldi.exe",
    "brave.exe",
    "opera.exe",
    "opera_gx.exe",
    "firefox.exe",
    "librewolf.exe",
    "zen.exe",
}

_PS_SKIP_YT_AD = r"""
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
Add-Type -AssemblyName UIAutomationClient
Add-Type -AssemblyName UIAutomationTypes

$inv = [System.Globalization.CultureInfo]::InvariantCulture
$hwndVal = [long]$env:STARK_YT_HWND
$maxWait = [double]::Parse($env:STARK_YT_MAX_S, $inv)
$noAdWait = [double]::Parse($env:STARK_YT_NOAD_S, $inv)

$root = [System.Windows.Automation.AutomationElement]::FromHandle([IntPtr]$hwndVal)
if ($null -eq $root) {
    Write-Output 'NO_ROOT'
    exit 0
}

$winRect = $root.Current.BoundingRectangle
if ($winRect.IsEmpty -or [double]::IsNaN($winRect.Width) -or [double]::IsInfinity($winRect.Width) -or $winRect.Width -lt 200 -or $winRect.Height -lt 200) {
    Write-Output 'INVALID_RECT'
    exit 0
}

$winLeft = [double]$winRect.Left
$winTop = [double]$winRect.Top
$winW = [double]$winRect.Width
$winH = [double]$winRect.Height

$btnCond = New-Object System.Windows.Automation.PropertyCondition(
    [System.Windows.Automation.AutomationElement]::ControlTypeProperty,
    [System.Windows.Automation.ControlType]::Button
)
$textCond = New-Object System.Windows.Automation.PropertyCondition(
    [System.Windows.Automation.AutomationElement]::ControlTypeProperty,
    [System.Windows.Automation.ControlType]::Text
)
$docCond = New-Object System.Windows.Automation.PropertyCondition(
    [System.Windows.Automation.AutomationElement]::ControlTypeProperty,
    [System.Windows.Automation.ControlType]::Document
)
$playerCond = New-Object System.Windows.Automation.PropertyCondition(
    [System.Windows.Automation.AutomationElement]::AutomationIdProperty,
    'movie_player'
)

$skipNames = @(
    'Pular',
    'Pular anúncio',
    'Pular anuncio',
    'Pular anúncios',
    'Pular anuncios',
    'Pular este anúncio',
    'Pular este anuncio',
    'Skip',
    'Skip Ad',
    'Skip Ads'
)
[System.Windows.Automation.Condition[]]$skipConds = @()
foreach ($sn in $skipNames) {
    $skipConds += New-Object System.Windows.Automation.PropertyCondition(
        [System.Windows.Automation.AutomationElement]::NameProperty,
        $sn,
        [System.Windows.Automation.PropertyConditionFlags]::IgnoreCase
    )
}
$orSkip = New-Object System.Windows.Automation.OrCondition($skipConds)
$exactSkipCond = New-Object System.Windows.Automation.AndCondition(
    [System.Windows.Automation.Condition[]]@($btnCond, $orSkip)
)

$adNames = @(
    'Patrocinado',
    'Sponsored',
    'Visitar anunciante',
    'Visit advertiser',
    'O vídeo começa após o anúncio',
    'O video comeca apos o anuncio',
    'Seu vídeo começará após o anúncio',
    'Your video will play after ad',
    'Informações sobre o anúncio',
    'Por que este anúncio?',
    'Ad info',
    'Why this ad?'
)
[System.Windows.Automation.Condition[]]$adConds = @()
foreach ($an in $adNames) {
    $adConds += New-Object System.Windows.Automation.PropertyCondition(
        [System.Windows.Automation.AutomationElement]::NameProperty,
        $an,
        [System.Windows.Automation.PropertyConditionFlags]::IgnoreCase
    )
}
$adExactCond = New-Object System.Windows.Automation.OrCondition($adConds)

$reSkip = '(?i)^(pular|skip)(\s+(an[uú]ncios?|este\s+an[uú]ncio|ads?))?$'
$reSkipBan = '(?i)(conte[uú]do|navega[cç]|navigation|content|pr[oó]xim|next|anterior|previous|voltar|avan[cç]ar|backward|forward|\b\d+\s*s\b)'
$reSkipCountdown = '(?i)(pular|skip)\s+(em|in)\s+\d+'
$reAdText = '(?i)(patrocinado|sponsored|an[uú]ncio\s+\d|o\s+v[ií]deo\s+come[cç]|seu\s+v[ií]deo\s+come[cç]|video\s+will\s+play|pular\s+em\s+\d|skip\s+in\s+\d|visitar\s+anunciante|visit\s+advertiser|informa[cç][oõ]es\s+sobre\s+o\s+an[uú]ncio|por\s+que\s+este\s+an[uú]ncio|ad\s+info|why\s+this\s+ad)'

function Get-YtScope {
    try {
        $docs = $root.FindAll([System.Windows.Automation.TreeScope]::Descendants, $docCond)
        $docAlvo = $null
        $melhorArea = -1.0
        foreach ($d in $docs) {
            try {
                $dn = [string]$d.Current.Name
                $dr = $d.Current.BoundingRectangle
                if ($dr.IsEmpty -or [double]::IsNaN($dr.Width)) { continue }
                $area = [double]($dr.Width * $dr.Height)
                if ($dn -match '(?i)youtube') {
                    $docAlvo = $d
                    break
                }
                if ($area -gt $melhorArea) {
                    $melhorArea = $area
                    $docAlvo = $d
                }
            } catch {}
        }
        if ($null -ne $docAlvo) {
            $pl = $docAlvo.FindFirst([System.Windows.Automation.TreeScope]::Descendants, $playerCond)
            if ($null -ne $pl) {
                return @{ El = $pl; Kind = 'PLAYER' }
            }
            return @{ El = $docAlvo; Kind = 'DOC' }
        }
    } catch {}
    return @{ El = $root; Kind = 'ROOT' }
}

function Find-SkipBtn($scopeEl, $scopeKind) {
    $cands = $null
    try {
        $cands = $scopeEl.FindAll([System.Windows.Automation.TreeScope]::Descendants, $exactSkipCond)
    } catch {}

    if ($null -eq $cands -or $cands.Count -eq 0) {
        if ($scopeKind -eq 'PLAYER' -or $scopeKind -eq 'DOC') {
            try {
                $cands = $scopeEl.FindAll([System.Windows.Automation.TreeScope]::Descendants, $btnCond)
            } catch {}
        }
    }
    if ($null -eq $cands) { return $null }

    foreach ($b in $cands) {
        try {
            $nome = ([string]$b.Current.Name).Trim()
            $aid = [string]$b.Current.AutomationId
            if ([string]::IsNullOrWhiteSpace($nome) -and [string]::IsNullOrWhiteSpace($aid)) { continue }
            if ($nome -and $nome -match $reSkipBan) { continue }

            $ehCountdown = ($nome -and $nome -match $reSkipCountdown)
            $ehSkipNome = ($nome -and $nome -match $reSkip)
            $ehSkipAid = ($aid -and $aid -match '(?i)(skip-?ad|ytp-skip-ad)')
            if (-not ($ehCountdown -or $ehSkipNome -or $ehSkipAid)) { continue }

            if ($b.Current.IsOffscreen) { continue }
            $r = $b.Current.BoundingRectangle
            if ($r.IsEmpty -or [double]::IsNaN($r.Width) -or [double]::IsInfinity($r.Width)) { continue }
            if ($r.Width -lt 28 -or $r.Width -gt 380 -or $r.Height -lt 18 -or $r.Height -gt 120) { continue }
            if ($r.Left -lt ($winLeft + $winW * 0.25) -or $r.Right -gt ($winLeft + $winW + 12)) { continue }
            if ($r.Top -lt ($winTop + $winH * 0.14) -or $r.Bottom -gt ($winTop + $winH + 12)) { continue }

            if ($ehCountdown -or (-not $b.Current.IsEnabled)) {
                return @{ El = $b; Disabled = $true; Name = $nome }
            }
            $px = [int][Math]::Round($r.Left + ($r.Width / 2.0))
            $py = [int][Math]::Round($r.Top + ($r.Height / 2.0))
            return @{ El = $b; Disabled = $false; Name = $nome; X = $px; Y = $py }
        } catch {}
    }
    return $null
}

function Test-AdActive($scopeEl, $scopeKind) {
    try {
        $hit = $scopeEl.FindFirst([System.Windows.Automation.TreeScope]::Descendants, $adExactCond)
        if ($null -ne $hit) {
            return ([string]$hit.Current.Name).Trim()
        }
    } catch {}
    try {
        $txts = $scopeEl.FindAll([System.Windows.Automation.TreeScope]::Descendants, $textCond)
        $lim = [Math]::Min(250, $txts.Count)
        for ($i = 0; $i -lt $lim; $i++) {
            try {
                $nm = ([string]$txts[$i].Current.Name).Trim()
                if ($nm -and $nm -match $reAdText) {
                    return $nm
                }
            } catch {}
        }
    } catch {}
    return ''
}

$t0 = [DateTime]::UtcNow
$adVisto = $false
$scopeLogado = ''
$waitLogado = $false
$tentInv = 0
$ultimoLogCountdown = ''

while (([DateTime]::UtcNow - $t0).TotalSeconds -lt $maxWait) {
    $elapsed = ([DateTime]::UtcNow - $t0).TotalSeconds
    $sc = Get-YtScope
    if ($sc.Kind -ne $scopeLogado) {
        $scopeLogado = $sc.Kind
        Write-Output "SCOPE:$scopeLogado"
    }

    $skip = Find-SkipBtn $sc.El $sc.Kind
    if ($null -ne $skip) {
        $adVisto = $true
        if ($skip.Disabled) {
            $nmWait = $skip.Name -replace '[:|;\r\n]+', ' '
            if ($nmWait -ne $ultimoLogCountdown) {
                $ultimoLogCountdown = $nmWait
                Write-Output "SKIP_WAIT:$nmWait"
            }
            Start-Sleep -Milliseconds 450
            continue
        }
        $nomeLimpo = $skip.Name -replace '[:|;\r\n]+', ' '
        $invokou = $false
        $pat = $null
        try {
            if ($skip.El.TryGetCurrentPattern([System.Windows.Automation.InvokePattern]::Pattern, [ref]$pat)) {
                $pat.Invoke()
                $invokou = $true
                $tentInv++
            }
        } catch {}

        if (-not $invokou) {
            Write-Output "NEED_CLICK:$($skip.X):$($skip.Y):$nomeLimpo"
            exit 0
        }

        Start-Sleep -Milliseconds 700
        $scPos = Get-YtScope
        $skipPos = Find-SkipBtn $scPos.El $scPos.Kind
        if ($null -eq $skipPos -or $skipPos.Disabled) {
            Write-Output "INVOKED_OK:$nomeLimpo"
            exit 0
        }
        if ($tentInv -ge 1) {
            $px2 = if ($skipPos.X) { $skipPos.X } else { $skip.X }
            $py2 = if ($skipPos.Y) { $skipPos.Y } else { $skip.Y }
            Write-Output "NEED_CLICK:${px2}:${py2}:$nomeLimpo"
            exit 0
        }
    }

    if (-not $adVisto) {
        $adLbl = Test-AdActive $sc.El $sc.Kind
        if ($adLbl) {
            $adVisto = $true
            $lblLimpo = $adLbl -replace '[:|;\r\n]+', ' '
            if ($lblLimpo.Length -gt 50) { $lblLimpo = $lblLimpo.Substring(0, 50) }
            Write-Output "AD_SEEN:$lblLimpo"
        } elseif ($elapsed -ge $noAdWait) {
            Write-Output "NO_AD:$scopeLogado"
            exit 0
        } elseif ((-not $waitLogado) -and $elapsed -ge 6.0) {
            $waitLogado = $true
            Write-Output ("WAIT_POLL:{0:0.0}s" -f $elapsed)
        }
    }

    Start-Sleep -Milliseconds 450
}

if ($adVisto) {
    Write-Output "AD_TIMEOUT:$scopeLogado"
} else {
    Write-Output "NO_AD:$scopeLogado"
}
"""


def _achar_hwnd_youtube() -> tuple[int, set[int], bool]:
    if os.name != "nt":
        return 0, set(), False
    try:
        import psutil
        import win32gui
        import win32process
    except Exception:
        return 0, set(), False

    pids_nav: dict[str, set[int]] = {}
    pid_nome: dict[int, str] = {}
    for proc in psutil.process_iter(["pid", "name"]):
        try:
            nm = (proc.info.get("name") or "").lower()
            if nm in _NAVEGADORES_PROC:
                pid = int(proc.info["pid"])
                pid_nome[pid] = nm
                pids_nav.setdefault(nm, set()).add(pid)
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            pass

    if not pid_nome:
        return 0, set(), False

    fg = int(_user32.GetForegroundWindow() or 0)
    cands: list[tuple[int, int, str, bool]] = []

    def _cb(hwnd, _):
        if not win32gui.IsWindowVisible(hwnd):
            return True
        tit = (win32gui.GetWindowText(hwnd) or "").strip()
        if not tit:
            return True
        cls = (win32gui.GetClassName(hwnd) or "").strip()
        if not (cls.startswith("Chrome_WidgetWin_") or cls == "MozillaWindowClass"):
            return True
        _, pid = win32process.GetWindowThreadProcessId(hwnd)
        if pid not in pid_nome:
            return True
        tl = tit.lower()
        tem_yt = "youtube" in tl
        eh_fg = int(hwnd) == fg
        score = (10 if tem_yt else 0) + (5 if eh_fg else 0)
        if score > 0:
            cands.append((score, int(hwnd), pid_nome[pid], tem_yt))
        return True

    win32gui.EnumWindows(_cb, None)
    if not cands:
        return 0, set(), False
    cands.sort(key=lambda t: t[0], reverse=True)
    _, hwnd_best, nm_best, tem_yt_best = cands[0]
    return hwnd_best, pids_nav.get(nm_best, set()), tem_yt_best


def _clicar_ponto_seguro(hwnd: int, px: int, py: int, pids: set[int]) -> bool:
    if os.name != "nt" or not hwnd:
        return False
    try:
        import win32gui

        pt_old = wt.POINT()
        teve_cursor = bool(_user32.GetCursorPos(ctypes.byref(pt_old)))

        if win32gui.IsIconic(hwnd):
            win32gui.ShowWindow(hwnd, 9)
            time.sleep(0.25)

        if not _hwnd_no_ponto_eh_spotify(px, py, hwnd, pids):
            _focar_janela_sem_alt(hwnd)
            time.sleep(0.22)

        if not _hwnd_no_ponto_eh_spotify(px, py, hwnd, pids):
            _log(f"yt click abortado: ponto ({px},{py}) fora da janela do navegador")
            return False

        _user32.SetCursorPos(int(px), int(py))
        time.sleep(0.05)
        _user32.mouse_event(0x0002, 0, 0, 0, 0)
        time.sleep(0.05)
        _user32.mouse_event(0x0004, 0, 0, 0, 0)
        time.sleep(0.05)

        if teve_cursor:
            _user32.SetCursorPos(pt_old.x, pt_old.y)
        return True
    except Exception as exc:
        _log(f"erro _clicar_ponto_seguro YouTube: {exc}")
        return False


def _executar_ps_skip_yt(hwnd: int, max_wait_s: float, no_ad_wait_s: float) -> tuple[str, list[str]]:
    if os.name != "nt":
        return "NO_PS", []

    import base64

    ps = shutil.which("powershell") or r"C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe"
    if not Path(ps).is_file():
        return "NO_PS", []
    enc = base64.b64encode(_PS_SKIP_YT_AD.encode("utf-16le")).decode("ascii")
    env = os.environ.copy()
    env["STARK_YT_HWND"] = str(int(hwnd))
    env["STARK_YT_MAX_S"] = f"{max(2.0, float(max_wait_s)):.1f}"
    env["STARK_YT_NOAD_S"] = f"{max(1.5, float(no_ad_wait_s)):.1f}"
    si = subprocess.STARTUPINFO()
    si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    si.wShowWindow = 0
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    try:
        r = subprocess.run(
            [ps, "-NoProfile", "-NonInteractive", "-STA", "-EncodedCommand", enc],
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            startupinfo=si,
            creationflags=flags,
            timeout=max(6.0, float(max_wait_s) + 4.5),
        )
        linhas = [ln.strip() for ln in (r.stdout or "").splitlines() if ln.strip()]
        if linhas:
            return linhas[-1], linhas[:-1]
        err = (r.stderr or "").strip().replace("\n", " ")[:140]
        return f"ERR:{err or r.returncode}", []
    except subprocess.TimeoutExpired:
        return "PS_TIMEOUT", []
    except Exception as exc:
        return f"PS_ERR:{exc}", []


def _pular_anuncio_youtube(timeout_s: float = 28.0) -> str:
    """Aguarda a aba do YouTube abrir (ate ~13,5s mesmo sem sinal de anuncio) e clica em 'Pular'."""
    if os.name != "nt":
        return "UNSUPPORTED"

    deadline = time.monotonic() + max(14.0, float(timeout_s))
    hwnd = 0
    pids_nav: set[int] = set()
    tem_yt = False

    limite_janela = min(deadline - 12.0, time.monotonic() + 6.0)
    while time.monotonic() < limite_janela:
        hwnd, pids_nav, tem_yt = _achar_hwnd_youtube()
        if hwnd and tem_yt:
            break
        time.sleep(0.30)

    if not hwnd:
        _log("yt skip: janela do navegador nao localizada")
        return "NO_WINDOW"

    _log(f"yt skip: monitorando hwnd={hwnd} tem_yt_titulo={tem_yt}")
    pulou = 0
    ultimo_resp = "NO_AD"
    for rodada in range(1, 3):
        restante = deadline - time.monotonic()
        if restante < 2.5:
            break
        if rodada == 1:
            no_ad_w = min(13.5, max(5.5, restante - 2.0))
            max_w = min(restante, 22.0)
        else:
            no_ad_w = min(3.5, max(2.0, restante - 1.0))
            max_w = min(restante, 12.0)

        resp, trace = _executar_ps_skip_yt(hwnd, max_wait_s=max_w, no_ad_wait_s=no_ad_w)
        ultimo_resp = resp
        if trace:
            _log(f"yt skip rodada {rodada} trace: {' | '.join(trace[-8:])}")
        _log(f"yt skip rodada {rodada} resp: {resp}")

        if resp.startswith("INVOKED_OK:"):
            pulou += 1
            time.sleep(0.75)
            continue

        if resp.startswith("NEED_CLICK:"):
            partes = resp.split(":", 3)
            if len(partes) >= 3:
                try:
                    px, py = int(partes[1]), int(partes[2])
                    ok_clk = _clicar_ponto_seguro(hwnd, px, py, pids_nav)
                    _log(f"yt skip click({px},{py}) -> ok={ok_clk}")
                    if ok_clk:
                        pulou += 1
                        time.sleep(0.75)
                        continue
                except Exception as exc:
                    _log(f"yt skip erro parse NEED_CLICK ({resp}): {exc}")
            break

        break

    return f"PULADO_{pulou}" if pulou > 0 else ultimo_resp


def _url_spotify(musica: str) -> str:
    m = musica.strip()
    if m.startswith("spotify:"):
        return m
    mat = re.search(
        r"open\.spotify\.com/(?:intl-[a-zA-Z-]+/)?(playlist|track|album|artist|show|episode)/([A-Za-z0-9]+)",
        m,
    )
    if mat:
        return f"spotify:{mat.group(1).lower()}:{mat.group(2)}"
    if m.startswith(("http://", "https://")):
        return m
    return f"spotify:search:{quote(m)}"


def _exe_spotify() -> str | None:
    if os.name != "nt":
        return None
    candidatos = (
        Path(os.path.expandvars(r"%APPDATA%\Spotify\Spotify.exe")),
        Path(os.path.expandvars(r"%LOCALAPPDATA%\Microsoft\WindowsApps\Spotify.exe")),
    )
    for c in candidatos:
        if c.is_file():
            return str(c)
    return shutil.which("spotify")


def _ler_comando_registro_spotify() -> str | None:
    if os.name != "nt":
        return None
    try:
        import winreg
        for hive, sub in (
            (winreg.HKEY_CURRENT_USER, r"Software\Classes\spotify\shell\open\command"),
            (winreg.HKEY_CLASSES_ROOT, r"spotify\shell\open\command"),
        ):
            try:
                with winreg.OpenKey(hive, sub) as key:
                    val, _ = winreg.QueryValueEx(key, "")
                    if isinstance(val, str) and "%1" in val:
                        return val
            except OSError:
                continue
    except Exception:
        pass
    return None


def _pids_spotify() -> set[int]:
    pids: set[int] = set()
    alvos = {"spotify.exe"} if os.name == "nt" else {"spotify"}
    try:
        import psutil
        for proc in psutil.process_iter(["pid", "name"]):
            if (proc.info.get("name") or "").lower() in alvos:
                pids.add(int(proc.info["pid"]))
    except Exception:
        pass
    return pids


def _listar_hwnds_spotify(pids: set[int]) -> list[tuple[int, str, str]]:
    if os.name != "nt":
        return []
    achados: list[tuple[int, str, str]] = []
    try:
        import win32gui
        import win32process

        def _cb(hwnd, _):
            if not win32gui.IsWindowVisible(hwnd):
                return True
            titulo = (win32gui.GetWindowText(hwnd) or "").strip()
            if not titulo:
                return True
            cls = (win32gui.GetClassName(hwnd) or "").strip()
            _, pid = win32process.GetWindowThreadProcessId(hwnd)
            if pids and pid in pids:
                if cls.startswith("Chrome_WidgetWin_") or "spotify" in titulo.lower():
                    achados.append((int(hwnd), titulo, cls))
            elif (not pids) and cls.startswith("Chrome_WidgetWin_") and "spotify" in titulo.lower():
                achados.append((int(hwnd), titulo, cls))
            return True

        win32gui.EnumWindows(_cb, None)
        achados.sort(key=lambda x: (1 if x[2].startswith("Chrome_WidgetWin_") else 0, len(x[1])), reverse=True)
    except Exception:
        pass
    return achados


def _achar_hwnd_spotify(pids: set[int]) -> tuple[int, str]:
    lista = _listar_hwnds_spotify(pids)
    if lista:
        return lista[0][0], lista[0][1]
    return 0, ""


def _titulo_spotify_parado(titulo: str) -> bool:
    tn = (titulo or "").strip().lower()
    if tn in _TITULOS_SPOTIFY_IDLE:
        return True
    if tn.startswith("spotify ") and " - " not in tn and " – " not in tn and " — " not in tn:
        return True
    return False


def _spotify_esta_tocando(pids: set[int]) -> tuple[bool, str]:
    lista = _listar_hwnds_spotify(pids)
    for _, titulo, cls in lista:
        if cls.startswith("Chrome_WidgetWin_") and not _titulo_spotify_parado(titulo):
            return True, titulo
    if lista:
        return False, lista[0][1]
    return False, ""


def _focar_janela_sem_alt(hwnd: int) -> None:
    """Traz a janela para frente usando AttachThreadInput (NUNCA aperta Alt)."""
    if os.name != "nt" or not hwnd:
        return
    try:
        import win32gui
        import win32process

        fg = int(_user32.GetForegroundWindow() or 0)
        if fg == int(hwnd):
            return
        cur_tid = int(_kernel32.GetCurrentThreadId())
        fg_tid = int(win32process.GetWindowThreadProcessId(fg)[0]) if fg else 0
        tgt_tid = int(win32process.GetWindowThreadProcessId(int(hwnd))[0])
        att_fg = False
        att_tgt = False
        try:
            if fg_tid and fg_tid != cur_tid:
                att_fg = bool(_user32.AttachThreadInput(cur_tid, fg_tid, True))
            if tgt_tid and tgt_tid != cur_tid:
                att_tgt = bool(_user32.AttachThreadInput(cur_tid, tgt_tid, True))
            if win32gui.IsIconic(hwnd):
                win32gui.ShowWindow(hwnd, 9)  # SW_RESTORE
            else:
                win32gui.ShowWindow(hwnd, 5)  # SW_SHOW (preserva maximizado)
            _user32.BringWindowToTop(hwnd)
            _user32.SetForegroundWindow(hwnd)
        finally:
            if att_tgt:
                _user32.AttachThreadInput(cur_tid, tgt_tid, False)
            if att_fg:
                _user32.AttachThreadInput(cur_tid, fg_tid, False)
    except Exception as exc:
        _log(f"erro _focar_janela_sem_alt: {exc}")


def _abrir_url_em_segundo_plano(url: str, exe_sp: str | None = None, sw_mode: int = 4) -> bool:
    if os.name != "nt":
        import webbrowser
        return bool(webbrowser.open(url))
    try:
        if url.startswith("spotify:") and '"' not in url:
            tpl = _ler_comando_registro_spotify()
            if tpl:
                cmd_str = tpl.replace("%1", url)
                si = subprocess.STARTUPINFO()
                si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
                si.wShowWindow = sw_mode
                subprocess.Popen(
                    cmd_str,
                    startupinfo=si,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
                _log(f"uri via registro: {cmd_str}")
                return True
            if exe_sp:
                si = subprocess.STARTUPINFO()
                si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
                si.wShowWindow = sw_mode
                subprocess.Popen(
                    [exe_sp, f"--uri={url}"],
                    startupinfo=si,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
                _log(f"uri via exe --uri=: {exe_sp} --uri={url}")
                return True
            ctypes.windll.shell32.ShellExecuteW(None, "open", url, None, None, sw_mode)
            _log(f"uri via ShellExecuteW: {url}")
            return True

        si = subprocess.STARTUPINFO()
        si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        si.wShowWindow = 7  # SW_SHOWMINNOACTIVE
        navegadores = (
            shutil.which("msedge"),
            shutil.which("chrome"),
            shutil.which("brave"),
            shutil.which("vivaldi"),
        )
        for nav in navegadores:
            if nav:
                subprocess.Popen(
                    [nav, f"--app={url}"],
                    startupinfo=si,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
                return True

        ctypes.windll.shell32.ShellExecuteW(None, "open", url, None, None, 7)
        return True
    except Exception as exc:
        _log(f"erro _abrir_url_em_segundo_plano({url}): {exc}")
        return False


def _salvar_bmp(path: Path, raw: bytes, w: int, h: int) -> None:
    try:
        stride = w * 4
        img_size = stride * h
        hdr = struct.pack("<2sIHHI", b"BM", 54 + img_size, 0, 0, 54)
        dib = struct.pack("<IiiHHIIiiII", 40, w, -h, 1, 32, 0, img_size, 0, 0, 0, 0)
        path.write_bytes(hdr + dib + raw)
    except Exception as exc:
        _log(f"erro _salvar_bmp: {exc}")


def _eh_verde_spotify(r: int, g: int, b: int) -> bool:
    return g >= 145 and r <= 105 and b <= 155 and (g - r) >= 80 and (g - b) >= 50


def _eh_icone_dentro(r: int, g: int, b: int) -> bool:
    return (g < 120 and r < 100 and b < 100) or (r >= 200 and g >= 200 and b >= 200)


def _frame_valido(raw: bytes, w: int, h: int) -> bool:
    if not raw or w < 200 or h < 200 or len(raw) < w * h * 4:
        return False
    cores: set[tuple[int, int, int]] = set()
    nao_pretos = 0
    passo_x = max(1, w // 16)
    passo_y = max(1, h // 12)
    for y in range(passo_y // 2, h, passo_y):
        linha = y * w * 4
        for x in range(passo_x // 2, w, passo_x):
            idx = linha + x * 4
            b, g, r = raw[idx], raw[idx + 1], raw[idx + 2]
            if r > 6 or g > 6 or b > 6:
                nao_pretos += 1
            cores.add((r >> 4, g >> 4, b >> 4))
            if len(cores) >= 4 and nao_pretos >= 12:
                return True
    return False


def _capturar_janela_bgra(hwnd: int, *, usar_tela: bool = False) -> tuple[bytes, int, int] | None:
    if os.name != "nt":
        return None
    import win32gui

    try:
        left, top, right, bottom = win32gui.GetWindowRect(hwnd)
        w = int(right - left)
        h = int(bottom - top)
        if w < 200 or h < 200:
            return None
    except Exception:
        return None

    hdc_src = None
    hdc_mem = None
    hbmp = None
    old_obj = None
    try:
        hdc_src = _user32.GetDC(None) if usar_tela else _user32.GetWindowDC(hwnd)
        if not hdc_src:
            return None
        hdc_mem = _gdi32.CreateCompatibleDC(hdc_src)
        if not hdc_mem:
            return None
        hbmp = _gdi32.CreateCompatibleBitmap(hdc_src, w, h)
        if not hbmp:
            return None
        old_obj = _gdi32.SelectObject(hdc_mem, hbmp)

        if usar_tela:
            ok = bool(_gdi32.BitBlt(hdc_mem, 0, 0, w, h, hdc_src, left, top, 0x00CC0020))
        else:
            ok = bool(_user32.PrintWindow(hwnd, hdc_mem, 2))
            if not ok:
                ok = bool(_user32.PrintWindow(hwnd, hdc_mem, 0))
        if not ok:
            return None

        bmi = _BITMAPINFOHEADER()
        bmi.biSize = ctypes.sizeof(_BITMAPINFOHEADER)
        bmi.biWidth = w
        bmi.biHeight = -h
        bmi.biPlanes = 1
        bmi.biBitCount = 32
        bmi.biCompression = 0

        buf = ctypes.create_string_buffer(w * h * 4)
        linhas = _gdi32.GetDIBits(hdc_mem, hbmp, 0, h, buf, ctypes.byref(bmi), 0)
        if linhas == 0:
            return None
        return buf.raw, w, h
    except Exception as exc:
        _log(f"erro _capturar_janela_bgra(usar_tela={usar_tela}): {exc}")
        return None
    finally:
        if hdc_mem and old_obj:
            _gdi32.SelectObject(hdc_mem, old_obj)
        if hbmp:
            _gdi32.DeleteObject(hbmp)
        if hdc_mem:
            _gdi32.DeleteDC(hdc_mem)
        if hdc_src:
            _user32.ReleaseDC(None if usar_tela else hwnd, hdc_src)


def _detectar_botao_play_verde(raw: bytes, w: int, h: int) -> dict[str, Any] | None:
    """Encontra o botao circular verde Play/Pause do cabecalho da playlist (ignora barra inferior)."""
    if not raw or w < 250 or h < 250 or len(raw) < w * h * 4:
        return None

    y_min = 50
    y_max = h - max(95, int(h * 0.14))
    if y_max <= y_min + 40:
        return None

    step = 4
    verdes: set[tuple[int, int]] = set()
    stride = w * 4
    for y in range(y_min, y_max, step):
        row = y * stride
        for x in range(8, w - 8, step):
            idx = row + x * 4
            g = raw[idx + 1]
            if g >= 145:
                b = raw[idx]
                r = raw[idx + 2]
                if r <= 105 and b <= 155 and (g - r) >= 80 and (g - b) >= 50:
                    verdes.add((x, y))

    if not verdes:
        return None

    visitados: set[tuple[int, int]] = set()
    candidatos: list[dict[str, Any]] = []

    for ponto in verdes:
        if ponto in visitados:
            continue
        fila = collections.deque([ponto])
        visitados.add(ponto)
        gx0 = gx1 = ponto[0]
        gy0 = gy1 = ponto[1]
        npts = 0
        while fila:
            px, py = fila.popleft()
            npts += 1
            if px < gx0:
                gx0 = px
            elif px > gx1:
                gx1 = px
            if py < gy0:
                gy0 = py
            elif py > gy1:
                gy1 = py
            for dx, dy in ((step, 0), (-step, 0), (0, step), (0, -step)):
                viz = (px + dx, py + dy)
                if viz in verdes and viz not in visitados:
                    visitados.add(viz)
                    fila.append(viz)

        if npts < 14:
            continue
        bw_est = gx1 - gx0 + step
        bh_est = gy1 - gy0 + step
        if not (32 <= bw_est <= 120 and 32 <= bh_est <= 120):
            continue
        asp_est = bw_est / max(1.0, float(bh_est))
        if not (0.72 <= asp_est <= 1.38):
            continue

        rx0_lim = max(0, gx0 - 6)
        rx1_lim = min(w - 1, gx1 + 6)
        ry0_lim = max(y_min - 4, gy0 - 6)
        ry1_lim = min(y_max + 4, gy1 + 6)
        x0, x1, y0, y1 = w, -1, h, -1
        qtd_verde = 0
        for yy in range(ry0_lim, ry1_lim + 1):
            row = yy * stride
            for xx in range(rx0_lim, rx1_lim + 1):
                idx = row + xx * 4
                g = raw[idx + 1]
                if g >= 145:
                    b = raw[idx]
                    r = raw[idx + 2]
                    if r <= 105 and b <= 155 and (g - r) >= 80 and (g - b) >= 50:
                        qtd_verde += 1
                        if xx < x0:
                            x0 = xx
                        if xx > x1:
                            x1 = xx
                        if yy < y0:
                            y0 = yy
                        if yy > y1:
                            y1 = yy

        if x1 <= x0 or y1 <= y0:
            continue
        bw = x1 - x0 + 1
        bh = y1 - y0 + 1
        if not (36 <= bw <= 112 and 36 <= bh <= 112):
            continue
        asp = bw / float(bh)
        if not (0.80 <= asp <= 1.25):
            continue
        fill = qtd_verde / float(bw * bh)
        if not (0.48 <= fill <= 0.88):
            continue

        cx = (x0 + x1) / 2.0
        cy = (y0 + y1) / 2.0
        rad = min(bw, bh) / 2.0

        anel_tot = anel_verde = 0
        ext_tot = ext_verde = 0
        ox0 = max(0, int(cx - 1.32 * rad))
        ox1 = min(w - 1, int(cx + 1.32 * rad))
        oy0 = max(0, int(cy - 1.32 * rad))
        oy1 = min(h - 1, int(cy + 1.32 * rad))
        for yy in range(oy0, oy1 + 1, 2):
            dy = yy - cy
            row = yy * stride
            for xx in range(ox0, ox1 + 1, 2):
                dx = xx - cx
                dist = math.hypot(dx, dy)
                if 0.60 * rad <= dist <= 0.90 * rad:
                    anel_tot += 1
                    idx = row + xx * 4
                    if _eh_verde_spotify(raw[idx + 2], raw[idx + 1], raw[idx]):
                        anel_verde += 1
                elif 1.08 * rad <= dist <= 1.28 * rad:
                    ext_tot += 1
                    idx = row + xx * 4
                    if _eh_verde_spotify(raw[idx + 2], raw[idx + 1], raw[idx]):
                        ext_verde += 1

        anel_ratio = (anel_verde / float(anel_tot)) if anel_tot > 0 else 0.0
        ext_ratio = (ext_verde / float(ext_tot)) if ext_tot > 0 else 0.0
        if anel_ratio < 0.74 or ext_ratio >= 0.65:
            continue

        mid_tol = max(1.0, 0.045 * bw)
        l_lo, l_hi = cx - 0.24 * bw, cx - 0.06 * bw
        r_lo, r_hi = cx + 0.06 * bw, cx + 0.24 * bw
        y_lo = max(y0, int(round(cy - 0.22 * bh)))
        y_hi = min(y1, int(round(cy + 0.22 * bh)))
        m_tot = m_ico = l_tot = l_ico = r_tot = r_ico = 0
        for yy in range(y_lo, y_hi + 1):
            row = yy * stride
            for xx in range(max(x0, int(cx - 0.26 * bw)), min(x1, int(cx + 0.26 * bw)) + 1):
                idx = row + xx * 4
                ico = _eh_icone_dentro(raw[idx + 2], raw[idx + 1], raw[idx])
                if abs(xx - cx) <= mid_tol:
                    m_tot += 1
                    if ico:
                        m_ico += 1
                elif l_lo <= xx <= l_hi:
                    l_tot += 1
                    if ico:
                        l_ico += 1
                elif r_lo <= xx <= r_hi:
                    r_tot += 1
                    if ico:
                        r_ico += 1

        m_rat = (m_ico / float(m_tot)) if m_tot else 0.0
        l_rat = (l_ico / float(l_tot)) if l_tot else 0.0
        r_rat = (r_ico / float(r_tot)) if r_tot else 0.0

        if m_rat < 0.24 and l_rat >= 0.34 and r_rat >= 0.34:
            icone = "PAUSE"
        elif m_rat >= 0.38:
            icone = "PLAY"
        else:
            continue

        score = bw * bh
        if cy <= h * 0.65:
            score += 2500
        if cx <= w * 0.65:
            score += 1200

        candidatos.append(
            {
                "cx": cx,
                "cy": cy,
                "rx": cx / float(w),
                "ry": cy / float(h),
                "bw": bw,
                "bh": bh,
                "fill": round(fill, 2),
                "ring": round(anel_ratio, 2),
                "ext": round(ext_ratio, 2),
                "icon": icone,
                "m_rat": round(m_rat, 2),
                "l_rat": round(l_rat, 2),
                "r_rat": round(r_rat, 2),
                "score": score,
            }
        )

    if not candidatos:
        return None
    candidatos.sort(key=lambda c: c["score"], reverse=True)
    return candidatos[0]


def _hwnd_no_ponto_eh_spotify(px: int, py: int, hwnd_alvo: int, pids: set[int]) -> bool:
    if os.name != "nt":
        return False
    try:
        import win32process
        h_pt = _user32.WindowFromPoint(wt.POINT(int(px), int(py)))
        if not h_pt:
            return False
        root_pt = _user32.GetAncestor(h_pt, 2)
        if int(root_pt or 0) == int(hwnd_alvo):
            return True
        _, pid_pt = win32process.GetWindowThreadProcessId(int(h_pt))
        return bool(pids and pid_pt in pids)
    except Exception:
        return False


def _clicar_relativo_seguro(hwnd: int, rx: float, ry: float, pids: set[int]) -> bool:
    if os.name != "nt" or not (0.02 <= rx <= 0.98 and 0.02 <= ry <= 0.98):
        return False
    try:
        import win32gui

        user32 = ctypes.windll.user32
        pt_old = wt.POINT()
        teve_cursor = bool(user32.GetCursorPos(ctypes.byref(pt_old)))

        if win32gui.IsIconic(hwnd):
            win32gui.ShowWindow(hwnd, 9)
            time.sleep(0.25)

        left, top, right, bottom = win32gui.GetWindowRect(hwnd)
        px = int(round(left + (right - left) * rx))
        py = int(round(top + (bottom - top) * ry))

        if not _hwnd_no_ponto_eh_spotify(px, py, hwnd, pids):
            _focar_janela_sem_alt(hwnd)
            time.sleep(0.28)

        left, top, right, bottom = win32gui.GetWindowRect(hwnd)
        px = int(round(left + (right - left) * rx))
        py = int(round(top + (bottom - top) * ry))
        if not _hwnd_no_ponto_eh_spotify(px, py, hwnd, pids):
            _log(f"click abortado: ponto ({px},{py}) nao pertence ao Spotify")
            return False

        user32.SetCursorPos(px, py)
        time.sleep(0.05)
        user32.mouse_event(0x0002, 0, 0, 0, 0)
        time.sleep(0.05)
        user32.mouse_event(0x0004, 0, 0, 0, 0)
        time.sleep(0.05)

        if teve_cursor:
            user32.SetCursorPos(pt_old.x, pt_old.y)
        return True
    except Exception as exc:
        _log(f"erro _clicar_relativo_seguro: {exc}")
        return False


def _executar_preferida_sync(timeout_s: float = 22.0, *, ignorar_cooldown: bool = False) -> tuple[bool, str, bool]:
    """Abre a playlist favorita via protocolo/CLI (--uri=) e clica SOMENTE no circulo verde Play dela."""
    cfg = carregar_preferida()
    musica = cfg["musica"]
    plat = cfg["plataforma"]
    if plat == "youtube":
        timeout_s = max(34.0, float(timeout_s))

    if not musica:
        return False, "Nenhuma música preferida configurada no card de Mídia.", False

    with _EXEC_LOCK:
        arq_cd = caminho_config().parent / ".ultimo_play_pref"
        agora = time.time()
        if not ignorar_cooldown:
            try:
                if arq_cd.is_file() and (agora - float(arq_cd.read_text(encoding="utf-8").strip() or 0)) < 6.0:
                    pids_cd = _pids_spotify()
                    toc_cd, tit_cd = _spotify_esta_tocando(pids_cd) if plat == "spotify" else (True, "youtube")
                    _log(f"ignorado por cooldown (<6s) | tocando={toc_cd} titulo={tit_cd!r}")
                    return True, "Música preferida já acionada.", toc_cd
            except Exception:
                pass
        try:
            arq_cd.parent.mkdir(parents=True, exist_ok=True)
            arq_cd.write_text(str(agora), encoding="utf-8")
        except Exception:
            pass

        deadline = time.monotonic() + max(10.0, float(timeout_s))
        if plat == "youtube":
            if _eh_link_spotify(musica):
                _log(f"youtube selecionado, mas link salvo e do Spotify: {musica}")
                return (
                    False,
                    "Você escolheu YouTube, mas o link salvo é do Spotify. Cole um link do YouTube ou digite o nome da música.",
                    False,
                )
            url = _resolver_url_youtube(musica)
            _log(f"abrindo YouTube (visivel): entrada={musica!r} -> url={url}")
            ok_yt, metodo_yt = _abrir_youtube(url)
            _log(f"resultado YouTube: ok={ok_yt} metodo={metodo_yt}")
            if ok_yt:
                restante_yt = max(16.0, min(28.0, deadline - time.monotonic() - 1.0))
                status_ad = _pular_anuncio_youtube(timeout_s=restante_yt)
                _log(f"yt skip status final: {status_ad}")
                if status_ad.startswith("PULADO_"):
                    return True, "YouTube aberto e anúncio pulado.", True
                if status_ad.startswith("AD_TIMEOUT:"):
                    return True, "YouTube aberto (anúncio não pulável ou botão não liberado).", True
                return True, "YouTube aberto com sua música favorita.", True
            return False, f"Não consegui abrir o YouTube ({metodo_yt}).", False

        uri = _url_spotify(musica)
        exe_sp = _exe_spotify()
        _log(f"iniciando playlist favorita (uri+visual): uri={uri} | exe={exe_sp} | timeout={timeout_s:.1f}s")

        if not (uri.startswith("spotify:") and exe_sp):
            ok_fb = _abrir_url_em_segundo_plano(uri, exe_sp)
            return ok_fb, "Link aberto no navegador.", False

        try:
            import win32gui
        except Exception:
            win32gui = None

        prev_hwnd = int(ctypes.windll.user32.GetForegroundWindow() or 0)
        restaurou_janela = False
        pids = _pids_spotify()
        iniciou_frio = not bool(pids)
        hwnd = 0
        titulo_antes = ""

        def _minimizar_de_volta() -> None:
            if win32gui is not None and hwnd:
                try:
                    if prev_hwnd and prev_hwnd != hwnd:
                        _focar_janela_sem_alt(prev_hwnd)
                except Exception:
                    pass
                if restaurou_janela or iniciou_frio:
                    try:
                        win32gui.ShowWindow(hwnd, 6)  # SW_MINIMIZE
                    except Exception:
                        pass

        if iniciou_frio:
            _abrir_url_em_segundo_plano(uri, exe_sp, sw_mode=4)
            limite_boot = min(deadline - 6.0, time.monotonic() + 9.5)
            while time.monotonic() < limite_boot:
                time.sleep(0.30)
                pids = _pids_spotify()
                hwnd, titulo_antes = _achar_hwnd_spotify(pids)
                if hwnd:
                    break
            _log(f"boot frio concluido: hwnd={hwnd} titulo={titulo_antes!r}")
            # Aguarda o titulo sair de 'Spotify' generico para o renderer carregar
            t_tit = time.monotonic()
            while hwnd and (titulo_antes.strip().lower() in ("", "spotify")) and (time.monotonic() - t_tit) < 3.0:
                time.sleep(0.30)
                pids = _pids_spotify() or pids
                hwnd, titulo_antes = _achar_hwnd_spotify(pids)
            time.sleep(1.8)
        else:
            hwnd, titulo_antes = _achar_hwnd_spotify(pids)
            if win32gui is not None and hwnd and win32gui.IsIconic(hwnd):
                win32gui.ShowWindow(hwnd, 4)
                restaurou_janela = True
                time.sleep(0.35)
            _abrir_url_em_segundo_plano(uri, exe_sp, sw_mode=4)
            time.sleep(1.8)

        pids = _pids_spotify()
        hwnd, titulo_pos_uri = _achar_hwnd_spotify(pids)
        _log(f"apos URI inicial: hwnd={hwnd} titulo_antes={titulo_antes!r} titulo_pos_uri={titulo_pos_uri!r}")
        if not hwnd:
            return True, "Spotify aberto, mas não encontrei a janela principal.", False

        if win32gui is not None and win32gui.IsIconic(hwnd):
            win32gui.ShowWindow(hwnd, 4)
            restaurou_janela = True
            time.sleep(0.35)

        btn = None
        usou_tela = False
        ultimo_cap = None
        reenvios = 0
        t_nav = time.monotonic()
        tent = 0

        while time.monotonic() < deadline - 1.5:
            tent += 1
            elapsed_nav = time.monotonic() - t_nav
            pids = _pids_spotify() or pids
            hwnd_now, _ = _achar_hwnd_spotify(pids)
            if hwnd_now:
                hwnd = hwnd_now

            # Reenvia a URI se Spotify ignorou durante o carregamento inicial
            if elapsed_nav >= 3.5 and reenvios == 0:
                reenvios = 1
                _log("reenvio 1 da URI (botao verde ainda nao apareceu)")
                _abrir_url_em_segundo_plano(uri, exe_sp, sw_mode=4)
                time.sleep(1.2)
            elif elapsed_nav >= 8.0 and reenvios == 1:
                reenvios = 2
                _log("reenvio 2 da URI (com foco sem Alt)")
                _focar_janela_sem_alt(hwnd)
                restaurou_janela = True
                time.sleep(0.25)
                _abrir_url_em_segundo_plano(uri, exe_sp, sw_mode=5)
                time.sleep(1.4)

            cap = _capturar_janela_bgra(hwnd, usar_tela=False)
            if cap is None or not _frame_valido(cap[0], cap[1], cap[2]):
                _focar_janela_sem_alt(hwnd)
                restaurou_janela = True
                time.sleep(0.25)
                cap = _capturar_janela_bgra(hwnd, usar_tela=True)
                usou_tela = True
            else:
                usou_tela = False

            if cap is not None:
                ultimo_cap = cap
                raw, cw, ch = cap
                btn = _detectar_botao_play_verde(raw, cw, ch)
                if btn is not None:
                    _log(f"botao verde achado na poll {tent} (tela={usou_tela} {cw}x{ch}): {btn}")
                    break
            if tent in (1, 5, 10):
                _log(f"poll {tent} (t={elapsed_nav:.1f}s): botao verde nao encontrado (tela={usou_tela})")
            time.sleep(0.45)

        if btn is None:
            if ultimo_cap is not None:
                dbg = Path(os.environ.get("TEMP", ".")) / "spotify_playlist_debug.bmp"
                _salvar_bmp(dbg, ultimo_cap[0], ultimo_cap[1], ultimo_cap[2])
                _log(f"screenshot salvo para diagnostico: {dbg}")
            _minimizar_de_volta()
            _log("nao detectei o botao verde Play da playlist dentro do prazo")
            return True, "Abri sua playlist favorita no Spotify, mas não localizei o botão Play verde.", False

        if btn["icon"] == "PAUSE":
            _minimizar_de_volta()
            _log("playlist favorita ja esta em estado PAUSE (tocando)")
            return True, "Sua playlist favorita já está tocando no Spotify.", True

        restaurou_janela = True
        ok_clk = _clicar_relativo_seguro(hwnd, btn["rx"], btn["ry"], pids)
        _log(f"clique botao verde: ok={ok_clk} rx={btn['rx']:.4f} ry={btn['ry']:.4f}")
        if not ok_clk:
            _minimizar_de_volta()
            return True, "Abri sua playlist favorita, mas não consegui clicar no botão Play.", False

        titulo_ref = titulo_pos_uri or titulo_antes
        estava_tocando = bool(titulo_ref and not _titulo_spotify_parado(titulo_ref))
        confirmou = False
        tit_final = titulo_ref
        fim_conf = min(deadline, time.monotonic() + 2.4)
        while time.monotonic() < fim_conf:
            time.sleep(0.35)
            toc_now, tit_now = _spotify_esta_tocando(_pids_spotify() or pids)
            if tit_now:
                tit_final = tit_now
            if toc_now and ((not estava_tocando) or (tit_now != titulo_ref)):
                confirmou = True
                break
            cap_v = _capturar_janela_bgra(hwnd, usar_tela=usou_tela)
            if cap_v is not None and _frame_valido(cap_v[0], cap_v[1], cap_v[2]):
                b_v = _detectar_botao_play_verde(cap_v[0], cap_v[1], cap_v[2])
                if b_v is not None and b_v["icon"] == "PAUSE":
                    confirmou = True
                    break

        _minimizar_de_volta()
        _log(f"confirmacao pos-clique: confirmou={confirmou} titulo={tit_final!r}")
        if confirmou:
            time.sleep(0.4)
            return True, f"Tocando playlist favorita no Spotify: {tit_final}", True
        return True, "Cliquei no Play da playlist favorita no Spotify.", True


def tocar_preferida_e_aguardar(timeout_s: float = 22.0, *, ignorar_cooldown: bool = False) -> tuple[bool, str, bool]:
    """Executa de forma sincrona: tenta abrir e tocar a playlist favorita."""
    try:
        return _executar_preferida_sync(timeout_s=timeout_s, ignorar_cooldown=ignorar_cooldown)
    except Exception as exc:
        _log(f"erro tocar_preferida_e_aguardar: {exc}")
        return False, f"Falha ao iniciar música preferida: {exc}", False


def tocar_preferida_em_segundo_plano(*, abaixar_volume: bool = False, ignorar_cooldown: bool = False) -> tuple[bool, str]:
    """Abre e inicia a musica favorita em segundo plano (usado pelo botao manual do Card de Midia)."""
    cfg = carregar_preferida()
    if not cfg["musica"]:
        return False, "Nenhuma música preferida configurada no card de Mídia."
    threading.Thread(
        target=_executar_preferida_sync,
        kwargs={"timeout_s": 22.0, "ignorar_cooldown": ignorar_cooldown},
        daemon=True,
        name="StarkMusicaPreferida",
    ).start()
    rotulo_plat = "YouTube" if cfg["plataforma"] == "youtube" else "Spotify"
    return True, f"Iniciando favorita no {rotulo_plat} em segundo plano."
