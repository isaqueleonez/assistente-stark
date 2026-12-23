@echo off
cd /d C:\Users\isaqu\Documents\jarvis-thx-main
set PYTHONPATH=src
start "STARK LOCAL" cmd /k "python -u stark_local.py"
