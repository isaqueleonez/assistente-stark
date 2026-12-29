param(
    [string]$CorPrimaria = "#00E5FF",
    [string]$CorFundo = "#071019",
    [string]$Fonte = "Segoe UI",
    [int]$TamanhoFonte = 11
)

$pasta = "E:\StarkData"
if (-not (Test-Path $pasta)) { New-Item -ItemType Directory -Force -Path $pasta | Out-Null }
$arq = Join-Path $pasta "tema_stark.json"

$tema = [ordered]@{
    cor_primaria  = $CorPrimaria
    cor_fundo     = $CorFundo
    fonte         = $Fonte
    tamanho_fonte = $TamanhoFonte
}

$tema | ConvertTo-Json | Set-Content -Path $arq -Encoding UTF8
Write-Host "Tema salvo em $arq!" -ForegroundColor Cyan
Get-Content $arq
