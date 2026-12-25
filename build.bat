@echo off
chcp 65001 >nul
cd /d "%~dp0"
for /f "tokens=3" %%i in ('findstr /r "^VERSAO_ATUAL =" ilha_stark_v2.py') do set "VERSAO=%%~i"
if "%VERSAO%"=="" (echo [ERRO] Nao foi possivel ler VERSAO_ATUAL em ilha_stark_v2.py! & pause & exit /b 1)
echo Verificando versao local (v%VERSAO%) contra o GitHub...
powershell -NoProfile -Command "try { $r = Invoke-RestMethod 'https://api.github.com/repos/isaqueleonez/assistente-stark/releases/latest' -Headers @{Accept='application/vnd.github+json'}; $gh = $r.tag_name.TrimStart('vV'); $loc = '%VERSAO%'.Trim(); Write-Host ('Ultima no GitHub: v' + $gh + ' | Local: v' + $loc); if ([version]$loc -le [version]$gh) { Write-Host '[AVISO] A versao local NAO e maior que a do GitHub!' -ForegroundColor Yellow; $resp = Read-Host 'Continuar mesmo assim? (S/N)'; if ($resp -notin 'S','s') { exit 2 } } } catch { Write-Host '[INFO] Nao foi possivel consultar o GitHub agora. Seguindo...' }"
if errorlevel 2 (echo Build cancelado. Atualize VERSAO_ATUAL em ilha_stark_v2.py e rode novamente. & pause & exit /b 0)
echo Compilando Stark v%VERSAO%...
pyinstaller --noconfirm --clean --onefile --windowed --name Stark --icon=logo_stark.ico --paths=src --add-data "imagem e icone;imagem e icone" --add-data "src\stark;src\stark" --collect-all stark --collect-all winsdk --collect-all pyaudio --hidden-import pyaudio --hidden-import wave --hidden-import imaplib --hidden-import email --hidden-import smtplib --hidden-import ssl --collect-all httpx --hidden-import httpx --collect-all httpcore --collect-all certifi --collect-all dotenv --hidden-import dotenv --hidden-import logging.handlers ilha_stark_v2.py
if errorlevel 1 (echo [ERRO] Falha no PyInstaller! & pause & exit /b 1)
set "ISCC=C:\Users\isaqu\AppData\Local\Programs\Inno Setup 7\ISCC.exe"
"%ISCC%" "packaging\stark_v2.iss"
if errorlevel 1 (echo [ERRO] Falha no Inno Setup! & pause & exit /b 1)
echo SUCESSO! Stark v%VERSAO% compilado! Instalador em dist\Instalar_Stark.exe
pause




