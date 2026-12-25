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
    return []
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

    TOOL_NAMES: tuple[str, ...] = ('otimizar_pc', 'diagnosticar_pc')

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

    def diagnosticar_pc(self) -> str:
        """Verifica a saude geral do PC (sistema, CPU, RAM, GPU, bateria, discos, SMART, integridade do Windows, Defender, Firewall, drivers, erros das ultimas 24h, rede, processos, inicializacao e temporarios) usando apenas recursos nativos, sem abrir janelas."""
        import json
        import subprocess
        import time
        from pathlib import Path

        arq_json = Path(r"C:\ProgramData\StarkOtimizar\diagnostico.json")
        mtime_antes = arq_json.stat().st_mtime_ns if arq_json.exists() else 0

        try:
            res = subprocess.run(
                ["schtasks", "/run", "/tn", "StarkDiagnosticar"],
                creationflags=0x08000000,
                capture_output=True,
                text=True,
                check=False,
            )
            if res.returncode != 0:
                return f"Nao consegui iniciar a tarefa StarkDiagnosticar (codigo {res.returncode})."
        except Exception as exc:
            return f"Erro ao acionar StarkDiagnosticar: {exc}"

        dados = None
        limite = time.monotonic() + 30.0
        while time.monotonic() < limite:
            if arq_json.exists():
                try:
                    if arq_json.stat().st_mtime_ns > mtime_antes:
                        dados = json.loads(arq_json.read_text(encoding="utf-8-sig"))
                        break
                except (OSError, ValueError):
                    pass
            time.sleep(0.5)

        if not isinstance(dados, dict):
            if arq_json.exists():
                try:
                    dados = json.loads(arq_json.read_text(encoding="utf-8-sig"))
                    prefixo = "A nova verificacao ainda esta rodando; resumo do ultimo diagnostico salvo:"
                except (OSError, ValueError):
                    return "O diagnostico geral ainda esta rodando em segundo plano. Pergunte novamente em alguns segundos."
            else:
                return "O diagnostico geral ainda esta rodando em segundo plano. Pergunte novamente em alguns segundos."
        else:
            prefixo = f"Diagnostico geral concluido ({dados.get('gerado_em', '')}):"

        partes = [prefixo]
        alertas = dados.get("alertas") or []
        if alertas:
            partes.append("Alertas: " + "; ".join(str(a) for a in alertas))
        else:
            partes.append("Alertas: nenhum problema critico detectado.")

        sis = dados.get("sistema") or {}
        if sis:
            partes.append(
                f"Sistema: {sis.get('windows', '?')} | Uptime: {sis.get('uptime_horas', '?')} h | "
                f"Integridade: {sis.get('integridade_windows', '?')}"
            )
            partes.append(
                f"CPU: {sis.get('cpu_nome', '?')} (uso {sis.get('cpu_uso_pct', '?')}%) | "
                f"RAM: {sis.get('ram_uso_pct', '?')}% usada ({sis.get('ram_livre_gb', '?')} GB livres de {sis.get('ram_total_gb', '?')} GB)"
            )
            gpus = sis.get("gpus") or []
            if gpus:
                partes.append("GPU: " + ", ".join(f"{g.get('nome', '?')} (driver {g.get('driver', '?')})" for g in gpus))
            bat = sis.get("bateria")
            if isinstance(bat, dict) and bat.get("carga_pct") is not None:
                partes.append(f"Bateria: {bat.get('carga_pct')}% (status {bat.get('status', '?')})")
            ult = sis.get("ultima_atualizacao")
            if isinstance(ult, dict):
                partes.append(f"Ultima atualizacao Windows: {ult.get('id', '?')} em {ult.get('data', '?')}")

        d_log = dados.get("discos_logicos") or []
        if d_log:
            txt_log = ", ".join(
                f"{d.get('unidade', '?')} {d.get('livre_gb', '?')} GB livres ({d.get('livre_pct', '?')}% de {d.get('total_gb', '?')} GB)"
                for d in d_log
            )
            partes.append("Espaco em disco: " + txt_log)

        d_fis = dados.get("discos_fisicos") or []
        if d_fis:
            txt_fis = ", ".join(
                f"{d.get('nome', '?')} ({d.get('tipo', '?')}, saude: {d.get('saude', '?')})"
                for d in d_fis
            )
            partes.append("Saude fisica dos discos: " + txt_fis)

        seg = dados.get("seguranca") or {}
        dfd = seg.get("defender") or {}
        if dfd.get("erro"):
            partes.append(f"Defender: erro ({dfd['erro']})")
        elif dfd:
            partes.append(
                f"Defender: antivirus={dfd.get('antivirus_ativo')}, tempo_real={dfd.get('tempo_real')}, "
                f"assinaturas={dfd.get('ultima_assinatura', '?')}"
            )
        fws = seg.get("firewall") or []
        if fws:
            fw_off = [str(f.get("perfil")) for f in fws if not f.get("ativo")]
            partes.append("Firewall: todos os perfis ativos." if not fw_off else "Firewall desligado em: " + ", ".join(fw_off))

        rede = dados.get("rede") or {}
        if rede:
            partes.append(
                f"Rede: IP {rede.get('ip_local', '?')}, internet={rede.get('internet_ok')}, ping={rede.get('ping_ms', '?')} ms"
            )

        drv = dados.get("drivers_com_erro") or []
        if drv:
            nomes_drv = ", ".join(str(x.get("nome") or x.get("classe") or "?") for x in drv[:5])
            partes.append(f"Drivers com erro ({len(drv)}): {nomes_drv}")
        else:
            partes.append("Drivers: nenhum dispositivo com erro.")

        erros = dados.get("erros_24h") or []
        if erros:
            resumo_e = "; ".join(f"{e.get('origem', '?')} ({e.get('id', '?')})" for e in erros[:3])
            partes.append(f"Erros criticos nas ultimas 24h: {len(erros)} (ex.: {resumo_e})")
        else:
            partes.append("Erros criticos nas ultimas 24h: nenhum.")

        top_ram = dados.get("top_ram") or []
        if top_ram:
            partes.append("Top RAM: " + ", ".join(f"{p.get('nome', '?')} ({p.get('ram_mb', '?')} MB)" for p in top_ram[:5]))
        top_cpu = dados.get("top_cpu") or []
        if top_cpu:
            partes.append("Top CPU: " + ", ".join(f"{p.get('nome', '?')} ({p.get('cpu_s', '?')} s)" for p in top_cpu[:3]))

        ini = dados.get("inicializacao") or []
        partes.append(f"Inicializacao: {len(ini)} item(ns) | Temporarios: {dados.get('temporarios_mb', 0)} MB")
        return "\n".join(partes)
