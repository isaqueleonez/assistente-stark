@echo off
cd /d "%~dp0"
if exist ".venv\Scripts\pythonw.exe" (
    start "" ".venv\Scripts\pythonw.exe" ilha_stark_v2.py
) else (
    start "" pythonw ilha_stark_v2.py
)
