"""Diagnostico rapido (doctor) e geracao de readiness.json para o Stark.

Uso via terminal:
    python -m stark doctor
    python -m stark doctor --ping
    python -m stark doctor --ping --ping-spec gemini:gemini-3.5-flash-lite
    python -m stark doctor --ping-spec ollama:qwen2.5:3b
    python -m stark doctor --json

Nunca grava nem imprime valores de chaves de API: apenas True/False de presenca.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit, urlunsplit

SCHEMA_VERSION = 1


def _pasta_dados() -> Path:
    try:
        from stark.armazenamento import pasta_usuario

        return Path(pasta_usuario())
    except Exception:  # noqa: BLE001
        from stark.os_integration.base import pasta_dados_padrao

        return pasta_dados_padrao()


def caminho_readiness() -> Path:
    """Caminho padrao do ``readiness.json`` na pasta de dados do usuario."""
    return _pasta_dados() / "readiness.json"


def _tem_modulo(nome: str) -> bool:
    try:
        return importlib.util.find_spec(nome) is not None
    except (ImportError, ValueError):
        return False


def _sanitizar_url(url: str) -> str:
    bruto = str(url or "").strip()
    if not bruto:
        return ""
    try:
        p = urlsplit(bruto)
        host = p.hostname or ""
        porta = f":{p.port}" if p.port else ""
        return urlunsplit((p.scheme, f"{host}{porta}", p.path, "", ""))
    except Exception:  # noqa: BLE001
        return ""


def _ler_env_arquivo(project_root: Path | None = None) -> dict[str, str]:
    """Le pares KEY=VAL do .env (somente leitura; nunca imprime valores)."""
    candidatos = [Path.cwd() / ".env", Path(__file__).resolve().parents[2] / ".env"]
    if project_root is not None:
        candidatos.insert(0, project_root / ".env")
    dados: dict[str, str] = {}
    vistos: set[Path] = set()
    for arq in candidatos:
        try:
            real = arq.resolve()
        except OSError:
            continue
        if real in vistos or not real.is_file():
            continue
        vistos.add(real)
        for linha in real.read_text(encoding="utf-8", errors="replace").splitlines():
            s = linha.strip()
            if not s or s.startswith("#") or "=" not in s:
                continue
            if s.startswith("export "):
                s = s[7:].strip()
            k, v = s.split("=", 1)
            k = k.strip()
            v = v.strip()
            if len(v) >= 2 and v[0] == v[-1] and v[0] in ("'", '"'):
                v = v[1:-1]
            if k and k not in dados:
                dados[k] = v
    return dados


def _carregar_settings(settings: Any = None) -> Any:
    if settings is not None:
        return settings
    try:
        from stark import config as _cfg

        for nome_fn in ("load_settings", "carregar_settings", "get_settings", "load_config", "carregar_config"):
            fn = getattr(_cfg, nome_fn, None)
            if callable(fn):
                try:
                    return fn(require_key=False)
                except TypeError:
                    try:
                        return fn()
                    except Exception:
                        continue
                except Exception:
                    continue
        cls_st = getattr(_cfg, "Settings", None)
        if cls_st is not None:
            for nome_m in ("from_env", "load", "carregar"):
                fn = getattr(cls_st, nome_m, None)
                if callable(fn):
                    try:
                        return fn(require_key=False)
                    except TypeError:
                        try:
                            return fn()
                        except Exception:
                            continue
                    except Exception:
                        continue
    except Exception:  # noqa: BLE001
        pass
    return None


def _ping_gemini(api_key: str, model: str) -> dict[str, Any]:
    alvo = str(model or "").strip()
    if not api_key:
        return {
            "spec": f"gemini:{alvo}",
            "ok": False,
            "status": "sem_chave",
            "latency_ms": None,
            "detail": "GEMINI_API_KEY nao configurada.",
        }
    t0 = time.monotonic()
    try:
        from google import genai
        from google.genai import types

        cliente = genai.Client(
            api_key=api_key,
            http_options=types.HttpOptions(
                timeout=15_000,
                retry_options=types.HttpRetryOptions(attempts=1),
            ),
        )
        resp = cliente.models.generate_content(
            model=alvo,
            contents="Responda apenas: OK",
            config=types.GenerateContentConfig(max_output_tokens=20, temperature=0.0),
        )
        ms = int(round((time.monotonic() - t0) * 1000))
        texto = str(getattr(resp, "text", "") or "").strip()
        if not texto:
            return {
                "spec": f"gemini:{alvo}",
                "ok": False,
                "status": "inconclusivo",
                "latency_ms": ms,
                "detail": (
                    "Resposta vazia dentro de 20 tokens (inconclusivo; modelos com "
                    "thinking podem esgotar o limite antes do texto)."
                ),
            }
        return {
            "spec": f"gemini:{alvo}",
            "ok": True,
            "status": "ok",
            "latency_ms": ms,
            "detail": f"Resposta recebida ({len(texto)} chars).",
        }
    except Exception as exc:  # noqa: BLE001
        ms = int(round((time.monotonic() - t0) * 1000))
        return {
            "spec": f"gemini:{alvo}",
            "ok": False,
            "status": "erro",
            "latency_ms": ms,
            "detail": f"{type(exc).__name__}: {exc}"[:220],
        }


def _ping_render(url: str) -> dict[str, Any]:
    limpa = _sanitizar_url(url)
    if not limpa:
        return {
            "spec": "render:",
            "ok": False,
            "status": "sem_url",
            "latency_ms": None,
            "detail": "STARK_RENDER_URL nao configurada.",
        }
    t0 = time.monotonic()
    try:
        import httpx

        resp = httpx.get(limpa, timeout=8.0, follow_redirects=True)
        ms = int(round((time.monotonic() - t0) * 1000))
        ok = resp.status_code < 500
        nota = " (HTTP normal em raiz de API)" if resp.status_code in (404, 405) else ""
        return {
            "spec": f"render:{limpa}",
            "ok": ok,
            "status": f"http_{resp.status_code}",
            "latency_ms": ms,
            "detail": f"Servidor respondeu HTTP {resp.status_code}{nota}.",
        }
    except Exception as exc:  # noqa: BLE001
        ms = int(round((time.monotonic() - t0) * 1000))
        return {
            "spec": f"render:{limpa}",
            "ok": False,
            "status": "erro",
            "latency_ms": ms,
            "detail": f"{type(exc).__name__}: {exc}"[:220],
        }


def _ping_ollama(model: str) -> dict[str, Any]:
    alvo = str(model or "").strip()
    t0 = time.monotonic()
    try:
        import httpx

        resp = httpx.get("http://127.0.0.1:11434/api/tags", timeout=3.0)
        ms = int(round((time.monotonic() - t0) * 1000))
        if resp.status_code != 200:
            return {
                "spec": f"ollama:{alvo}",
                "ok": False,
                "status": f"http_{resp.status_code}",
                "latency_ms": ms,
                "detail": f"Ollama respondeu HTTP {resp.status_code}.",
            }
        nomes = [str(m.get("name", "")) for m in (resp.json().get("models") or [])]
        achou = not alvo or any(n == alvo or n.startswith(f"{alvo}:") for n in nomes)
        return {
            "spec": f"ollama:{alvo}",
            "ok": achou,
            "status": "ok" if achou else "modelo_ausente",
            "latency_ms": ms,
            "detail": (
                f"Modelo '{alvo}' disponivel."
                if achou
                else f"Ollama online, mas '{alvo}' nao esta baixado (disponiveis: {', '.join(nomes[:6]) or 'nenhum'})."
            ),
        }
    except Exception as exc:  # noqa: BLE001
        ms = int(round((time.monotonic() - t0) * 1000))
        return {
            "spec": f"ollama:{alvo}",
            "ok": False,
            "status": "offline",
            "latency_ms": ms,
            "detail": f"Nao alcancei http://127.0.0.1:11434 ({type(exc).__name__}).",
        }


def _executar_ping_spec(spec: str, api_key: str) -> dict[str, Any]:
    if ":" not in spec:
        return {
            "spec": spec,
            "ok": False,
            "status": "spec_invalida",
            "latency_ms": None,
            "detail": "Use o formato provedor:valor (ex.: gemini:modelo, render:https://..., ollama:qwen2.5:3b).",
        }
    provedor, valor = spec.split(":", 1)
    prov = provedor.strip().lower()
    val = valor.strip()
    if prov == "gemini":
        return _ping_gemini(api_key, val)
    if prov == "render":
        return _ping_render(val)
    if prov == "ollama":
        return _ping_ollama(val)
    return {
        "spec": spec,
        "ok": False,
        "status": "nao_suportado",
        "latency_ms": None,
        "detail": f"Provedor '{prov}' nao suportado no doctor (use gemini, render ou ollama).",
    }


def executar_diagnostico(
    settings: Any = None,
    *,
    ping: bool = False,
    ping_spec: str | None = None,
    salvar: bool = True,
    destino: Path | None = None,
) -> dict[str, Any]:
    """Executa a bateria de checagens e opcionalmente salva ``readiness.json``."""
    st = _carregar_settings(settings)
    problems: list[str] = []
    warnings: list[str] = []

    project_root = Path(getattr(st, "project_root", Path.cwd()))
    dados_dir = _pasta_dados()
    _env_file = _ler_env_arquivo(project_root)
    def _get_env(nome: str) -> str:
        return (os.getenv(nome, "") or _env_file.get(nome, "")).strip()

    uses_render = bool(getattr(st, "uses_render", False)) or (
        _get_env("STARK_MODO_IA").lower() == "render"
    )
    render_url = str(getattr(st, "render_url", "") or _get_env("STARK_RENDER_URL")).strip()
    text_model = str(getattr(st, "text_model", "") or _get_env("GEMINI_TEXT_MODEL") or "gemini-3.5-flash-lite").strip()
    vision_model = _get_env("STARK_VISION_MODEL")
    dry_run_env = _get_env("STARK_DRY_RUN").lower() in {"1", "true", "sim", "on"}

    # Chaves (somente booleano!)
    api_key_gemini = str(getattr(st, "api_key", "") or _get_env("GEMINI_API_KEY")).strip()
    keys_present = {
        "GEMINI_API_KEY": bool(api_key_gemini),
        "ELEVENLABS_API_KEY": bool(str(getattr(st, "elevenlabs_api_key", "") or _get_env("ELEVENLABS_API_KEY")).strip()),
        "GROQ_API_KEY": bool(str(getattr(st, "groq_api_key", "") or _get_env("GROQ_API_KEY")).strip()),
        "OPENROUTER_API_KEY": bool(str(getattr(st, "openrouter_api_key", "") or _get_env("OPENROUTER_API_KEY")).strip()),
        "OPENAI_API_KEY": bool(str(getattr(st, "openai_api_key", "") or _get_env("OPENAI_API_KEY")).strip()),
        "ANTHROPIC_API_KEY": bool(str(getattr(st, "anthropic_api_key", "") or _get_env("ANTHROPIC_API_KEY")).strip()),
    }

    # Dependencias (checagem leve sem efeitos colaterais)
    deps_nomes = (
        "google.genai",
        "PIL",
        "PyQt6",
        "httpx",
        "screen_brightness_control",
        "pygrabber",
        "cv2",
        "psutil",
        "uiautomation",
    )
    dependencies = {nome: _tem_modulo(nome) for nome in deps_nomes}

    if not dependencies["PIL"]:
        problems.append("Pillow (PIL) nao encontrado: captura de tela e camera ficam indisponiveis.")
    if not uses_render and not dependencies["google.genai"]:
        problems.append("Pacote google-genai nao encontrado para o modo Gemini direto.")
    if uses_render and not render_url:
        problems.append("STARK_MODO_IA=render ativo, mas STARK_RENDER_URL nao esta definida.")
    if not uses_render and not keys_present["GEMINI_API_KEY"]:
        problems.append("GEMINI_API_KEY ausente (necessaria fora do modo Render).")
    elif uses_render and not keys_present["GEMINI_API_KEY"]:
        warnings.append(
            "GEMINI_API_KEY ausente no modo Render: chat na nuvem funciona, mas descrever_tela e apontar_na_tela locais ficam indisponiveis."
        )

    # Permissoes
    perms: dict[str, Any] = {}
    try:
        from stark.tools import permissoes
        from stark.ui import preferencias

        perms = permissoes.normalizar(preferencias.carregar_permissoes())
        if not perms.get("apps"):
            warnings.append("Permissao 'apps' esta desligada (apontar_na_tela, inclusive dry run, e controles de mouse/teclado ficam bloqueados).")
    except Exception:  # noqa: BLE001
        warnings.append("Nao consegui ler preferencias.json de permissoes.")

    # Tela / DPI
    screen_info: dict[str, Any] = {"imagegrab_size": None, "entrada_size": None, "dpi_mismatch": False}
    try:
        from PIL import ImageGrab
        from stark.os_integration import entrada as entrada_win

        g_sz = ImageGrab.grab().size
        t_sz = entrada_win.tamanho_tela()
        screen_info["imagegrab_size"] = list(g_sz) if g_sz else None
        screen_info["entrada_size"] = list(t_sz) if t_sz else None
        if g_sz and t_sz and tuple(g_sz) != tuple(t_sz):
            screen_info["dpi_mismatch"] = True
            warnings.append(
                f"Resolucao ImageGrab {list(g_sz)} difere de entrada.tamanho_tela() {list(t_sz)} (escala DPI do Windows pode deslocar cliques)."
            )
    except Exception as exc:  # noqa: BLE001
        warnings.append(f"Verificacao de tela/DPI indisponivel ({type(exc).__name__}).")

    # Visao / SDK
    vision_info: dict[str, Any] = {
        "text_model": text_model,
        "vision_model_override": vision_model or None,
        "media_resolution_field": False,
        "media_resolution_high": False,
        "dry_run_env": dry_run_env,
    }
    if dependencies["google.genai"]:
        try:
            from google.genai import types as gt

            fields = getattr(gt.GenerateContentConfig, "model_fields", {})
            mr = getattr(gt, "MediaResolution", None)
            vision_info["media_resolution_field"] = "media_resolution" in fields
            vision_info["media_resolution_high"] = hasattr(mr, "MEDIA_RESOLUTION_HIGH")
            if not vision_info["media_resolution_high"]:
                warnings.append("SDK google-genai atual nao expoe MEDIA_RESOLUTION_HIGH.")
        except Exception:  # noqa: BLE001
            warnings.append("Nao consegui inspecionar tipos de visao do google-genai.")

    # Olho de Deus
    env_v3 = os.getenv("STARK_V3_DIR", "").strip()
    bases_v3 = [
        Path(env_v3) if env_v3 else None,
        project_root,
        project_root.parent / "stark-v3",
        Path(__file__).resolve().parents[2],
        Path(__file__).resolve().parents[3] / "stark-v3",
        Path.home() / "Documents" / "stark-v3",
    ]
    olho_path: str | None = None
    for base in bases_v3:
        if base is None:
            continue
        cand = base / "src" / "stark" / "olho_de_deus_ui.py"
        if cand.is_file():
            olho_path = str(cand)
            break
    if not olho_path:
        warnings.append("src/stark/olho_de_deus_ui.py nao encontrado (defina STARK_V3_DIR se estiver em outra pasta).")

    # Recursos novos
    emerg_ativo = False
    try:
        from stark import emergencia

        emerg_ativo = emergencia.monitor_ativo()
    except Exception:  # noqa: BLE001
        pass

    features = {
        "emergencia_esc_2x": _tem_modulo("stark.emergencia"),
        "emergencia_monitor_ativo": emerg_ativo,
        "overlay_dryrun": _tem_modulo("stark.overlay_dryrun"),
        "render_tools": _tem_modulo("stark.render_tools"),
        "visao_sempre_ativa": bool(getattr(__import__("stark.visao_tela", fromlist=["INICIAR_LIGADA"]), "INICIAR_LIGADA", False)),
        "emergencia_desliga_visao": bool(getattr(__import__("stark.emergencia", fromlist=["DESLIGAR_VISAO_AO_ABORTAR"]), "DESLIGAR_VISAO_AO_ABORTAR", True)),
        "uiautomation_ativa": _tem_modulo("uiautomation") and _get_env("STARK_UIA").lower() not in {"0", "false", "nao", "off"},
    }

    # Pings de rede (apenas quando explicitamente solicitados)
    pings: list[dict[str, Any]] = []
    if ping_spec:
        pings.append(_executar_ping_spec(ping_spec, api_key_gemini))
    elif ping:
        if uses_render and render_url:
            pings.append(_ping_render(render_url))
        if api_key_gemini:
            pings.append(_ping_gemini(api_key_gemini, vision_model or text_model))
        if not pings:
            warnings.append("Nenhum provedor elegivel para --ping (sem GEMINI_API_KEY e sem STARK_RENDER_URL).")

    for p in pings:
        if not p.get("ok"):
            problems.append(f"Ping falhou ({p.get('spec')}): {p.get('detail')}")

    arquivo_saida = destino or caminho_readiness()
    resultado: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "ready": len(problems) == 0,
        "problems": problems,
        "warnings": warnings,
        "readiness_path": str(arquivo_saida),
        "runtime": {
            "python": sys.version.split()[0],
            "platform": sys.platform,
            "frozen": bool(getattr(sys, "frozen", False)),
            "project_root": str(project_root),
            "data_dir": str(dados_dir),
            "modo_ia": "render" if uses_render else "direto",
        },
        "dependencies": dependencies,
        "permissions": perms,
        "keys_present": keys_present,
        "env_config": {
            "STARK_MODO_IA": os.getenv("STARK_MODO_IA", "").strip() or None,
            "STARK_RENDER_URL": _sanitizar_url(render_url) or None,
            "STARK_VISION_MODEL": vision_model or None,
            "STARK_DRY_RUN": dry_run_env,
            "STARK_V3_DIR": env_v3 or None,
        },
        "screen": screen_info,
        "vision": vision_info,
        "olho_de_deus": {"encontrado": bool(olho_path), "path": olho_path},
        "features": features,
        "pings": pings,
    }

    if salvar:
        try:
            arquivo_saida.parent.mkdir(parents=True, exist_ok=True)
            tmp = arquivo_saida.with_suffix(".json.tmp")
            tmp.write_text(json.dumps(resultado, indent=2, ensure_ascii=False), encoding="utf-8")
            tmp.replace(arquivo_saida)
        except Exception as exc:  # noqa: BLE001
            warnings.append(f"Nao consegui gravar readiness.json ({type(exc).__name__}: {exc}).")

    return resultado


def formatar_relatorio(dados: dict[str, Any]) -> str:
    """Resumo curto e legivel em portugues."""
    status = "PRONTO" if dados.get("ready") else "PENDENCIAS"
    rt = dados.get("runtime") or {}
    vis = dados.get("vision") or {}
    perms = dados.get("permissions") or {}
    keys = [k for k, ok in (dados.get("keys_present") or {}).items() if ok]
    linhas = [
        f"Stark Doctor: [{status}] | modo={rt.get('modo_ia')} | Python {rt.get('python')} ({rt.get('platform')})",
        f"readiness.json: {dados.get('readiness_path')}",
        f"Chaves presentes: {', '.join(keys) if keys else 'nenhuma'}",
        f"Modelos: text={vis.get('text_model')} | vision_override={vis.get('vision_model_override') or '(padrao)'} | HIGH={vis.get('media_resolution_high')}",
        "Cadeia de visao: " + " -> ".join(__import__("stark.visao_modelo", fromlist=["cadeia_modelos"]).cadeia_modelos(str(vis.get("text_model") or ""))),
        f"Permissoes: arquivos={perms.get('arquivos', '?')}, apps={perms.get('apps')}, internet={perms.get('internet')}, email={perms.get('email')}",
        f"Tela: ImageGrab={(dados.get('screen') or {}).get('imagegrab_size')} | entrada={(dados.get('screen') or {}).get('entrada_size')}",
        f"Olho de Deus: {(dados.get('olho_de_deus') or {}).get('path') or 'nao encontrado'}",
        f"Visao/Seguranca: sempre_ativa={(dados.get('features') or {}).get('visao_sempre_ativa')} | "
        f"esc_desliga_visao={(dados.get('features') or {}).get('emergencia_desliga_visao')} | "
        f"uia={(dados.get('features') or {}).get('uiautomation_ativa')}",
    ]
    for p in dados.get("pings") or []:
        tag = "OK" if p.get("ok") else "FALHOU"
        ms = f" {p.get('latency_ms')}ms" if p.get("latency_ms") is not None else ""
        linhas.append(f"Ping [{tag}] {p.get('spec')} ({p.get('status')}{ms}): {p.get('detail')}")
    if dados.get("problems"):
        linhas.append("Problemas:")
        for item in dados["problems"]:
            linhas.append(f"  - {item}")
    if dados.get("warnings"):
        linhas.append("Avisos:")
        for item in dados["warnings"]:
            linhas.append(f"  - {item}")
    return "\n".join(linhas)


def cli(argv: list[str] | None = None) -> int:
    """Ponto de entrada CLI do doctor."""
    parser = argparse.ArgumentParser(prog="stark doctor", description="Diagnostico do assistente-stark.")
    parser.add_argument("--ping", action="store_true", help="Testa acesso real ao provedor configurado.")
    parser.add_argument(
        "--ping-spec",
        default=None,
        help="Testa um alvo especifico (gemini:MODELO, render:URL ou ollama:MODELO).",
    )
    parser.add_argument("--json", action="store_true", dest="em_json", help="Imprime JSON completo.")
    parser.add_argument("--no-save", action="store_true", help="Nao grava readiness.json.")
    parser.add_argument("--output", default=None, help="Caminho alternativo para o readiness.json.")
    args = parser.parse_args(argv)

    destino = Path(args.output) if args.output else None
    dados = executar_diagnostico(
        ping=bool(args.ping),
        ping_spec=args.ping_spec,
        salvar=not bool(args.no_save),
        destino=destino,
    )
    if args.em_json:
        print(json.dumps(dados, indent=2, ensure_ascii=False))
    else:
        print(formatar_relatorio(dados))
    return 0 if dados.get("ready") else 1


if __name__ == "__main__":
    raise SystemExit(cli())
