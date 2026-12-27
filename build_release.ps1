param(
    [string]$Versao = "3.0.0",
    [switch]$PularPyInstaller
)

$ErrorActionPreference = "Stop"
$raiz = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $raiz

$saida = Join-Path $raiz "dist_release"
New-Item -ItemType Directory -Force -Path $saida | Out-Null

# Fecha qualquer instancia de Stark aberta a partir desta pasta
Get-Process -Name "Stark" -ErrorAction SilentlyContinue |
    Where-Object { $_.Path -and $_.Path.StartsWith($raiz, [System.StringComparison]::OrdinalIgnoreCase) } |
    Stop-Process -Force -ErrorAction SilentlyContinue
Start-Sleep -Seconds 1

if (-not $PularPyInstaller) {
    Write-Host "[1/4] Gerando executavel com PyInstaller..."
    python -m PyInstaller --noconfirm --clean "packaging\stark_v3.spec"
    if ($LASTEXITCODE -ne 0) {
        throw "Falha no PyInstaller."
    }
    # Margem para o antivirus libertar os ficheiros acabados de criar
    Start-Sleep -Seconds 3
} else {
    Write-Host "[1/4] PyInstaller ignorado (-PularPyInstaller); a usar dist\Stark existente..."
    if (-not (Test-Path "dist\Stark\Stark.exe")) {
        throw "dist\Stark\Stark.exe nao encontrado. Execute sem -PularPyInstaller."
    }
}

Write-Host "[2/4] Empacotando Stark-v$Versao-win64.zip..."
$zipPath = Join-Path $saida "Stark-v$Versao-win64.zip"
$zipOk = $false
for ($tentativa = 1; $tentativa -le 5; $tentativa++) {
    try {
        if (Test-Path $zipPath) {
            Remove-Item $zipPath -Force -ErrorAction Stop
        }
        Compress-Archive -Path "dist\Stark\*" -DestinationPath $zipPath -Force -ErrorAction Stop
        $zipOk = $true
        break
    } catch {
        if ($tentativa -ge 5) { throw }
        Write-Warning "Ficheiro ocupado (tentativa $tentativa/5). A aguardar 3s..."
        Start-Sleep -Seconds 3
    }
}
if (-not $zipOk) {
    throw "Nao foi possivel criar $zipPath."
}
$hashZip = (Get-FileHash -Path $zipPath -Algorithm SHA256).Hash.ToLower()
"$hashZip  $(Split-Path $zipPath -Leaf)" | Set-Content -Path "$zipPath.sha256" -Encoding ascii

Write-Host "[3/4] Procurando Inno Setup (ISCC.exe)..."
$candidatos = @(
    (Get-Command "ISCC.exe" -ErrorAction SilentlyContinue | Select-Object -ExpandProperty Source -ErrorAction SilentlyContinue),
    "C:\Program Files (x86)\Inno Setup 7\ISCC.exe",
    "C:\Program Files\Inno Setup 7\ISCC.exe",
    (Join-Path $env:LOCALAPPDATA "Programs\Inno Setup 7\ISCC.exe"),
    "C:\Program Files (x86)\Inno Setup 6\ISCC.exe",
    "C:\Program Files\Inno Setup 6\ISCC.exe"
) | Where-Object { $_ -and (Test-Path $_) }

$iscc = $candidatos | Select-Object -First 1
if (-not $iscc) {
    Write-Warning "ISCC.exe nao encontrado. O pacote ZIP + SHA-256 foi criado em dist_release\."
    exit 0
}

Write-Host "[4/4] Compilando Instalar_Stark.exe com $iscc..."
& $iscc "/DVersaoApp=$Versao" "packaging\stark_v3.iss"
if ($LASTEXITCODE -ne 0) {
    throw "Falha no Inno Setup."
}

$exePath = Join-Path $saida "Instalar_Stark.exe"
if (Test-Path $exePath) {
    $hashExe = (Get-FileHash -Path $exePath -Algorithm SHA256).Hash.ToLower()
    "$hashExe  Instalar_Stark.exe" | Set-Content -Path "$exePath.sha256" -Encoding ascii
}

Write-Host "Build finalizado em: $saida"
Get-ChildItem $saida | Select-Object Name, Length