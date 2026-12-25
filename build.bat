@echo off
chcp 65001 >nul
cd /d "%~dp0"
for /f "tokens=3" %%i in ('findstr /r "^VERSAO_ATUAL =" ilha_stark_v2.py') do set "VERSAO=%%~i"
if "%VERSAO%"=="" (echo [ERRO] Nao foi possivel ler VERSAO_ATUAL em ilha_stark_v2.py! & pause & exit /b 1)
echo Verificando versao local (v%VERSAO%) contra o GitHub...
powershell -NoProfile -Command "try { $r = Invoke-RestMethod 'https://api.github.com/repos/isaqueleonez/assistente-stark/releases/latest' -Headers @{Accept='application/vnd.github+json'}; $gh = $r.tag_name.TrimStart('vV'); $loc = '%VERSAO%'.Trim(); Write-Host ('Ultima no GitHub: v' + $gh + ' | Local: v' + $loc); if ([version]$loc -le [version]$gh) { Write-Host '[AVISO] A versao local NAO e maior que a do GitHub!' -ForegroundColor Yellow; $resp = Read-Host 'Continuar mesmo assim? (S/N)'; if ($resp -notin 'S','s') { exit 2 } } } catch { Write-Host '[INFO] Nao foi possivel consultar o GitHub agora. Seguindo...' }"
if errorlevel 2 (echo Build cancelado. Atualize VERSAO_ATUAL em ilha_stark_v2.py e rode novamente. & pause & exit /b 0)
echo Compilando Stark v%VERSAO%...
pyinstaller --noconfirm --clean --onefile --windowed --name Stark --icon=logo_stark.ico --paths=src --add-data "imagem e icone;imagem e icone" --add-data "src\stark;src\stark" --collect-all stark --collect-all winsdk --collect-all pyaudio --collect-all httpx --collect-all httpcore --collect-all certifi --collect-all dotenv --hidden-import PIL --hidden-import PyQt6 --hidden-import argparse --hidden-import array --hidden-import ast --hidden-import asyncio --hidden-import audioop --hidden-import base64 --hidden-import calendar --hidden-import collections --hidden-import colorsys --hidden-import comtypes --hidden-import contextlib --hidden-import csv --hidden-import ctypes --hidden-import dataclasses --hidden-import datetime --hidden-import docx --hidden-import dotenv --hidden-import email --hidden-import functools --hidden-import google --hidden-import hashlib --hidden-import hmac --hidden-import html --hidden-import httpx --hidden-import imaplib --hidden-import inspect --hidden-import io --hidden-import ipaddress --hidden-import json --hidden-import logging --hidden-import math --hidden-import openpyxl --hidden-import os --hidden-import pathlib --hidden-import platform --hidden-import psutil --hidden-import pyaudio --hidden-import pyautogui --hidden-import pygrabber --hidden-import pypdf --hidden-import pystray --hidden-import queue --hidden-import random --hidden-import re --hidden-import requests --hidden-import runpy --hidden-import screen_brightness_control --hidden-import secrets --hidden-import send2trash --hidden-import shlex --hidden-import shutil --hidden-import socket --hidden-import stat --hidden-import string --hidden-import struct --hidden-import subprocess --hidden-import sys --hidden-import tarfile --hidden-import tempfile --hidden-import threading --hidden-import time --hidden-import tkinter --hidden-import types --hidden-import typing --hidden-import unicodedata --hidden-import urllib --hidden-import wave --hidden-import webbrowser --hidden-import websockets --hidden-import webview --hidden-import winreg --hidden-import winsdk --hidden-import winsound --hidden-import xml --hidden-import zipfile --hidden-import zoneinfo ilha_stark_v2.py
if errorlevel 1 (echo [ERRO] Falha no PyInstaller! & pause & exit /b 1)
set "ISCC=C:\Users\isaqu\AppData\Local\Programs\Inno Setup 7\ISCC.exe"
"%ISCC%" "packaging\stark_v2.iss"
if errorlevel 1 (echo [ERRO] Falha no Inno Setup! & pause & exit /b 1)
echo SUCESSO! Stark v%VERSAO% compilado! Instalador em dist\Instalar_Stark.exe
pause




