"""Ferramenta de otimizacao do Windows via executavel externo (optimizerDuck).

Mantem o binario, o perfil e o log em ``pasta_usuario()/ferramentas`` (fora do instalador),
cria um ponto de restauracao e executa com uma unica elevacao UAC em segundo plano.
"""

from __future__ import annotations
import subprocess

import ctypes
import json
import logging
import platform
import sys
import threading
import urllib.request
from pathlib import Path
from typing import Any

from stark.armazenamento import pasta_usuario

logger = logging.getLogger(__name__)

# Preencher com os dados confirmados da release oficial e do README antes de ativar o auto-download.
GITHUB_REPO = "itsfatduck/optimizerDuck"
EXE_NOME = "optimizerDuck.exe"
VERSAO_FILE = "optimizerDuck.version"


def _obter_release_github(repo: str) -> tuple[str, str]:
    """Retorna (tag_versao, url_download) da release mais recente."""
    url_api = f"https://api.github.com/repos/{repo}/releases/latest"
    req = urllib.request.Request(
        url_api,
        headers={
            "Accept": "application/vnd.github+json",
            "User-Agent": "Stark-Assistant",
        },
    )
    with urllib.request.urlopen(req, timeout=20) as resp:
        dados = json.loads(resp.read().decode("utf-8"))

    tag = str(dados.get("tag_name", "")).strip()
    filtro = _filtro_asset_arquitetura()
    asset = next(
        (
            a
            for a in (dados.get("assets") or [])
            if filtro in (nome := str(a.get("name", "")).lower()) and nome.endswith(".exe")
        ),
        None,
    )
    if not asset or not asset.get("browser_download_url"):
        raise RuntimeError(f"Asset '{filtro}*.exe' nao encontrado em {repo}.")
    return tag, str(asset["browser_download_url"])


def atualizar_ferramentas_stark() -> list[str]:
    """Verifica e baixa novas versoes das ferramentas externas conectadas ao Stark."""
    pasta = _pasta_ferramentas()
    atualizadas: list[str] = []

    ferramentas = [
        (GITHUB_REPO, pasta / EXE_NOME, pasta / VERSAO_FILE),
    ]

    for repo, destino, arq_versao in ferramentas:
        try:
            tag_nova, url_bin = _obter_release_github(repo)
            tag_atual = arq_versao.read_text(encoding="utf-8").strip() if arq_versao.exists() else ""

            if not destino.exists() or (tag_nova and tag_nova != tag_atual):
                req_bin = urllib.request.Request(
                    url_bin, headers={"User-Agent": "Stark-Assistant"}
                )
                tmp = destino.with_suffix(".tmp")
                with urllib.request.urlopen(req_bin, timeout=60) as resp, tmp.open("wb") as arq:
                    while bloco := resp.read(65536):
                        arq.write(bloco)
                tmp.replace(destino)
                arq_versao.write_text(tag_nova, encoding="utf-8")
                logger.info("Ferramenta atualizada: %s -> %s", destino.name, tag_nova)
                atualizadas.append(f"{destino.name} ({tag_nova})")
        except Exception:  # noqa: BLE001
            logger.exception("Falha ao checar atualizacao de %s", repo)

    return atualizadas
CONFIG_NOME = "optimizer_stark.json"

# Flags de linha de comando e perfil JSON confirmados na versao escolhida.
ARGS_AUTO: tuple[str, ...] = ()
USAR_CONFIG_PADRAO = False
FLAG_CONFIG = ""
PERFIL_SEGURO: dict[str, Any] = {}


def _filtro_asset_arquitetura() -> str:
    if "arm64" in platform.machine().lower():
        return "windows-arm64-"
    return "windows-x64-"


def _pasta_ferramentas() -> Path:
    pasta = pasta_usuario() / "ferramentas"
    pasta.mkdir(parents=True, exist_ok=True)
    return pasta


def _baixar_release_github(destino: Path) -> Path:
    if not GITHUB_REPO:
        raise RuntimeError(
            "Repositorio do optimizerDuck ainda nao configurado em otimizacao_tools.py."
        )
    url_api = f"https://api.github.com/repos/{GITHUB_REPO}/releases/latest"
    req = urllib.request.Request(
        url_api,
        headers={
            "Accept": "application/vnd.github+json",
            "User-Agent": "Stark-Assistant",
        },
    )
    with urllib.request.urlopen(req, timeout=20) as resp:
        dados = json.loads(resp.read().decode("utf-8"))

    filtro = _filtro_asset_arquitetura()
    asset = next(
        (
            a
            for a in (dados.get("assets") or [])
            if filtro in (nome := str(a.get("name", "")).lower()) and nome.endswith(".exe")
        ),
        None,
    )
    if not asset or not asset.get("browser_download_url"):
        raise RuntimeError(
            f"Nao encontrei arquivo '{filtro}*.exe' na release mais recente de {GITHUB_REPO}."
        )

    req_bin = urllib.request.Request(
        str(asset["browser_download_url"]),
        headers={"User-Agent": "Stark-Assistant"},
    )
    tmp = destino.with_suffix(".tmp")
    with urllib.request.urlopen(req_bin, timeout=60) as resp, tmp.open("wb") as arq:
        while bloco := resp.read(65536):
            arq.write(bloco)
    tmp.replace(destino)
    return destino


def _garantir_perfil(pasta: Path) -> Path | None:
    if not USAR_CONFIG_PADRAO or not PERFIL_SEGURO:
        return None
    caminho = pasta / CONFIG_NOME
    if not caminho.exists():
        caminho.write_text(
            json.dumps(PERFIL_SEGURO, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
    return caminho


def _gerar_script_ps1(pasta: Path, exe: Path, args: list[str], log_path: Path) -> Path:
    def _ps_quote(valor: str) -> str:
        return "'" + valor.replace("'", "''") + "'"

    exe_q = _ps_quote(str(exe))
    log_q = _ps_quote(str(log_path))
    if args:
        args_literal = "@(" + ", ".join(_ps_quote(a) for a in args) + ")"
        exec_linha = (
            f"    $proc = Start-Process -FilePath {exe_q} "
            f"-ArgumentList {args_literal} -Wait -PassThru"
        )
    else:
        exec_linha = f"    $proc = Start-Process -FilePath {exe_q} -Wait -PassThru"

    conteudo = "\n".join(
        [
            "$ErrorActionPreference = 'Continue'",
            f"$log = {log_q}",
            "function Registrar($msg) {",
            "    $linha = \"[$(Get-Date -Format 'yyyy-MM-dd HH:mm:ss')] $msg\"",
            "    Write-Host $linha",
            "    Add-Content -Path $log -Value $linha -Encoding UTF8",
            "}",
            "Registrar 'Iniciando preparacao de otimizacao pelo Stark...'",
            "try {",
            "    Enable-ComputerRestore -Drive ($env:SystemDrive + '\\') -ErrorAction SilentlyContinue",
            "    Checkpoint-Computer -Description 'Stark - Antes de otimizar' -RestorePointType 'MODIFY_SETTINGS' -ErrorAction SilentlyContinue",
            "    Registrar 'Etapa de ponto de restauracao concluida.'",
            "} catch {",
            "    Registrar \"Aviso ao criar ponto de restauracao: $($_.Exception.Message)\"",
            "}",
            "try {",
            "    Registrar 'Executando optimizerDuck...'",
            exec_linha,
            "    Registrar \"optimizerDuck finalizado (codigo $($proc.ExitCode)).\"",
            "} catch {",
            "    Registrar \"Erro ao executar optimizerDuck: $($_.Exception.Message)\"",
            "}",
            "",
        ]
    )
    script = pasta / "executar_otimizacao.ps1"
    # BOM (utf-8-sig) evita erro de leitura de acentos no PowerShell 5.1.
    script.write_text(conteudo, encoding="utf-8-sig")
    return script


class OtimizacaoTools:
    """Executa ferramentas externas de otimizacao do Windows."""

    TOOL_NAMES: tuple[str, ...] = ("otimizar_pc",)

    def __init__(self) -> None:
        self._rodando = threading.Lock()

    def _executar_em_segundo_plano(self) -> None:
        try:
            pasta = _pasta_ferramentas()
            exe = pasta / EXE_NOME
            log_path = pasta / "otimizacao.log"
            if not exe.exists():
                _baixar_release_github(exe)

            args = list(ARGS_AUTO)
            perfil = _garantir_perfil(pasta)
            if perfil and FLAG_CONFIG:
                args.append(f"{FLAG_CONFIG}{perfil}")

            script = _gerar_script_ps1(pasta, exe, args, log_path)
            ps_args = f'-NoProfile -ExecutionPolicy Bypass -File "{script}"'
            retorno = subprocess.run(
                ["schtasks", "/run", "/tn", "StarkOtimizar"],
                creationflags=0x08000000,
                check=False,
            ).returncode
            if retorno != 0:
                logger.warning("Tarefa StarkOtimizar retornou codigo %s", retorno)
        except Exception:  # noqa: BLE001
            logger.exception("Falha ao iniciar otimizacao do PC")
        finally:
            self._rodando.release()

    def otimizar_pc(self) -> str:
        """Otimiza o computador executando o optimizerDuck com ponto de restauracao previo.

        Use quando o usuario pedir "otimizar", "otimizar o PC", "otimizar o Windows"
        ou rodar o optimizerDuck.
        """
        if sys.platform != "win32":
            return "A otimizacao automatica so funciona no Windows, senhor."

        if not self._rodando.acquire(blocking=False):
            return "Ja existe uma otimizacao em andamento, senhor."

        pasta = _pasta_ferramentas()
        exe = pasta / EXE_NOME
        if not exe.exists() and not GITHUB_REPO:
            self._rodando.release()
            return (
                "O optimizerDuck ainda nao esta configurado nem baixado em "
                f"{pasta}, senhor."
            )

        threading.Thread(target=self._executar_em_segundo_plano, daemon=True).start()
        return (
            "Iniciando a otimizacao do sistema, senhor. "
            "Confirme a janela de permissao do Windows se ela aparecer."
        )