@echo off
chcp 65001 >nul
setlocal
set "ROOT=%~dp0"
if "%ROOT:~-1%"=="\" set "ROOT=%ROOT:~0,-1%"
cd /d "%ROOT%"

set "PYTHON=%ROOT%\venv\Scripts\python.exe"
if not exist "%PYTHON%" set "PYTHON=python"

set "PYTHONPATH=%ROOT%\src"
set "PYTHONUTF8=1"

:: Travar leitura de cofre/disco apenas no E: (mais rapido)
if exist "E:\Cérebro" set "STARK_OBSIDIAN_VAULT=E:\Cérebro"
:: set "STARK_ALLOWED_DRIVES=E:"  (desativado para nao travar outros PCs; defina no .env se quiser)
:: Fallback offline local via Ollama
set "STARK_PILOT_PROVIDER=ollama"
set "OLLAMA_HOST=http://localhost:11434"
set "OLLAMA_MODEL=qwen2.5:3b"

"%PYTHON%" "%ROOT%\ilha_stark_v2.py" %*
if errorlevel 1 (
    echo.
    echo [ERRO] O Stark encerrou com falha. Veja a mensagem acima.
)
pause