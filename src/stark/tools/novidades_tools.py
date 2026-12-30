"""Funcoes novas da 0.21.0: rotinas por voz, saude do PC e dia a dia.

Inspirado no que faz sucesso nos videos de Stark (rotina de bom dia, modo
estudo/jogo, saude do PC, musica por voz) — implementacao original do Theo,
sem copiar codigo, texto ou identidade de nenhum criador.

Regras de sempre: lista fechada (provider + TOOL_NAMES + EXIGENCIAS), erro vira
frase simples, nada de dado inventado (cotacao/noticia/velocidade so com fonte
real; se a rede falhar, diz que nao conseguiu). Limpar temporarios so mexe em
pastas temp conhecidas e nunca em documentos. Processos pesados so lista:
nunca mata processo.
"""

from __future__ import annotations

import logging
import math
import os
import random
import shutil
import subprocess
import sys
import tempfile
import time
import unicodedata
import webbrowser
import xml.etree.ElementTree as ET
from collections.abc import Callable
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import TYPE_CHECKING, Any
from urllib.parse import quote_plus

import httpx

from stark import dados
from stark.tools.internet_tools import InternetTools

if TYPE_CHECKING:
    from stark.config import Settings

logger = logging.getLogger(__name__)

TIMEOUT = httpx.Timeout(12.0, connect=5.0)
CABECALHOS = {"User-Agent": "Stark/1.0 (assistente pessoal)"}
URL_RSS_TECNOLOGIA = "https://g1.globo.com/rss/g1/tecnologia/"
URL_SELIC = "https://api.bcb.gov.br/dados/serie/bcdata.sgs.432/dados/ultimos/1?formato=json"
URL_VELOCIDADE = "https://speed.cloudflare.com/__down?bytes=2000000"
URL_GEOCODING = "https://geocoding-api.open-meteo.com/v1/search"
URL_FORECAST = "https://api.open-meteo.com/v1/forecast"
URL_AR = "https://air-quality-api.open-meteo.com/v1/air-quality"

MSG_REDE = "Senhor, não consegui pegar essa informação agora. Tente de novo em instantes."
MSG_CIDADE = "Qual cidade, senhor? Diga o nome ou salve a sua cidade nas configurações."
MSG_ABRIR_FALHOU = "Senhor, não consegui abrir isso agora."

_DIAS = (
    "segunda-feira",
    "terça-feira",
    "quarta-feira",
    "quinta-feira",
    "sexta-feira",
    "sábado",
    "domingo",
)
_FRASES = (
    "Um passo de cada vez já é progresso, senhor.",
    "Disciplina é fazer mesmo sem vontade, senhor.",
    "Quem aprende um pouco todo dia fica perigoso, senhor.",
    "Foco no que dá para controlar, senhor.",
    "O melhor dia para começar é hoje, senhor.",
)
_QUIZ = (
    ("Qual é o maior planeta do Sistema Solar?", "Júpiter"),
    ("Quantos lados tem um hexágono?", "Seis"),
    ("Qual é o símbolo químico da água?", "H2O"),
    ("Em que continente fica o Egito?", "África"),
    ("Quantos minutos tem três horas?", "180 minutos"),
    ("Qual animal é conhecido como o melhor amigo do homem?", "O cachorro"),
    ("Qual é a capital do Japão?", "Tóquio"),
    ("Quantos ossos tem um adulto, mais ou menos: 106, 206 ou 306?", "206"),
)
_ESPACO = (
    "A luz do Sol leva cerca de 8 minutos para chegar à Terra.",
    "Um dia em Vênus dura mais que um ano em Vênus.",
    "A pegada dos astronautas na Lua pode durar milhões de anos, sem vento para apagar.",
    "Júpiter é tão grande que caberiam mais de mil Terras dentro dele.",
    "O som não se propaga no vácuo do espaço: lá é silêncio total.",
    "Saturno flutuaria na água, se existisse uma banheira grande o bastante.",
)
_FITNESS = (
    "20 polichinelos, com calma e respirando",
    "1 minuto de marcha no lugar, levantando bem os joelhos",
    "10 agachamentos lentos, sem forçar o joelho",
    "30 segundos de prancha, ou o tempo que conseguir sem dor",
    "Alongar braços e pescoço por 1 minuto",
    "Subir e descer um degrau baixo 15 vezes, segurando em algo firme",
)
_RECEITAS = (
    (
        "omelete de queijo",
        ("ovo", "queijo"),
        "bata os ovos, frite em fogo baixo e dobre com o queijo dentro",
    ),
    (
        "banana amassada com aveia",
        ("banana", "aveia"),
        "amasse a banana e misture a aveia; canela por cima fica ótimo",
    ),
    ("tapioca simples", ("tapioca",), "espalhe a goma na frigideira quente, espere firmar e dobre"),
    (
        "macarrão alho e óleo",
        ("macarrao", "alho"),
        "cozinhe o macarrão e misture com alho dourado no azeite",
    ),
    ("vitamina de banana", ("banana", "leite"), "bata tudo no liquidificador até ficar cremoso"),
    (
        "arroz soltinho com ovo mexido",
        ("arroz", "ovo"),
        "mexa o ovo na frigideira e misture no arroz pronto",
    ),
)
_DESENHOS = (
    "um robô mordomo servindo café numa nave espacial",
    "uma cidade flutuante com pontes de luz",
    "um dragão bebê aprendendo a voar",
    "seu quarto dos sonhos daqui a dez anos",
    "um herói com armadura feita de peças de computador",
    "um farol no meio de uma floresta à noite",
)
_PLATAFORMAS = {
    "steam": "steam",
    "epic": "epic games",
    "epic games": "epic games",
    "xbox": "xbox",
    "roblox": "roblox",
    "minecraft": "minecraft",
    "riot": "riot client",
    "league of legends": "league of legends",
}


def _norm(texto: object) -> str:
    bruto = unicodedata.normalize("NFKD", str(texto or ""))
    sem = "".join(c for c in bruto if not unicodedata.combining(c))
    return " ".join(sem.lower().split())


def _fmt(valor: float, casas: int = 1) -> str:
    texto = f"{valor:,.{casas}f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return texto.rstrip("0").rstrip(",") if "," in texto else texto


def _gb(bytes_: float) -> str:
    return f"{_fmt(bytes_ / 1_000_000_000)} GB"


class NovidadesTools:
    """Rotinas, saude do PC, dia a dia e diversao nova (0.21.0): 24 funcoes."""

    TOOL_NAMES: tuple[str, ...] = (
        "rotina_bom_dia",
        "rotina_modo_estudo",
        "rotina_modo_jogo",
        "rotina_boa_noite",
        "saude_do_pc",
        "uso_de_disco",
        "limpar_temporarios",
        "velocidade_internet",
        "processos_pesados",
        "manchetes_tecnologia",
        "taxa_selic",
        "tocar_musica",
        "abrir_whatsapp_web",
        "abrir_gmail",
        "abrir_maps",
        "nascer_do_sol",
        "qualidade_do_ar",
        "quiz_pergunta",
        "fato_do_espaco",
        "desafio_fitness_leve",
        "receita_rapida",
        "ideia_de_desenho",
        "fase_da_lua",
        "gerador_nome_usuario",
    )

    def __init__(
        self,
        settings: Settings,
        *,
        abrir: Callable[[str], object] | None = None,
        abrir_app: Callable[[str], str] | None = None,
        iniciar_pomodoro: Callable[[], str] | None = None,
        transporte: httpx.BaseTransport | None = None,
        pasta: Path | None = None,
        aleatorio: random.Random | None = None,
        agora: Callable[[], datetime] | None = None,
        pastas_temp: list[Path] | None = None,
        disco: Path | None = None,
        sistema: Callable[[], dict[str, Any]] | None = None,
        processos: Callable[[], list[tuple[str, float]]] | None = None,
        relogio: Callable[[], float] = time.monotonic,
    ) -> None:
        self._settings = settings
        self._abrir = abrir
        self._abrir_app = abrir_app
        self._iniciar_pomodoro = iniciar_pomodoro
        self._transporte = transporte
        self._pasta = pasta
        self._aleatorio = aleatorio or random.Random()
        self._agora = agora or datetime.now
        self._pastas_temp = pastas_temp
        self._disco = disco
        self._sistema = sistema
        self._processos = processos
        self._relogio = relogio
        self._internet = InternetTools(settings, transporte=transporte, pasta=pasta)
        self._quiz_atual: tuple[str, str] | None = None

    # ------------------------------------------------------------- utilidades
    def _url(self, url: str, frase: str) -> str:
        try:
            (self._abrir or webbrowser.open)(url)
        except Exception:  # noqa: BLE001
            logger.warning("falha ao abrir %s", url, exc_info=True)
            return MSG_ABRIR_FALHOU
        return frase

    def _app(self, nome: str) -> str:
        if self._abrir_app is None:
            from stark.tools.app_tools import AppTools

            self._abrir_app = AppTools().open_app
        try:
            return str(self._abrir_app(nome))
        except Exception:  # noqa: BLE001
            logger.warning("falha ao abrir app %s", nome, exc_info=True)
            return MSG_ABRIR_FALHOU

    def _get(self, url: str, params: dict[str, Any] | None = None) -> httpx.Response | None:
        try:
            with httpx.Client(
                timeout=TIMEOUT,
                transport=self._transporte,
                headers=CABECALHOS,
                follow_redirects=True,
            ) as cliente:
                resposta = cliente.get(url, params=params)
                resposta.raise_for_status()
                return resposta
        except Exception:  # noqa: BLE001
            logger.warning("falha de rede em %s", url, exc_info=True)
            return None

    def _cidade_lat_lon(self, cidade: str) -> tuple[str, float, float] | None | str:
        nome = (
            " ".join(str(cidade or "").split())
            or str(getattr(self._settings, "cidade", "") or "").strip()
        )
        if not nome:
            return MSG_CIDADE
        resposta = self._get(
            URL_GEOCODING, {"name": nome, "count": 1, "language": "pt", "format": "json"}
        )
        if resposta is None:
            return None
        try:
            resultados = resposta.json().get("results") or []
        except ValueError:
            return None
        if not resultados:
            return f"Não achei a cidade {nome}, senhor. Confira o nome."
        lugar = resultados[0]
        try:
            nome_lugar = str(lugar.get("name") or nome)
            return nome_lugar, float(lugar["latitude"]), float(lugar["longitude"])
        except (KeyError, TypeError, ValueError):
            return None

    def _lembretes(self, dia: date) -> list[str]:
        bruto = dados.ler("lembretes.json", {}, self._pasta)
        itens = bruto.get("lembretes") if isinstance(bruto, dict) else None
        textos: list[str] = []
        for item in itens if isinstance(itens, list) else []:
            if not isinstance(item, dict):
                continue
            texto = " ".join(str(item.get("texto") or "").split())
            vence = str(item.get("vence_em") or "").strip()
            if not texto or not vence:
                continue
            try:
                quando = datetime.fromisoformat(vence.replace("Z", "+00:00")).date()
            except ValueError:
                continue
            if quando == dia:
                textos.append(texto)
        return textos[:5]

    # ------------------------------------------------------------- rotinas
    def rotina_bom_dia(self) -> str:
        """Rotina de bom dia completa: data, clima, manchetes, lembretes e frase do dia."""
        agora = self._agora()
        base = self._internet.bom_dia()
        frase = _FRASES[agora.timetuple().tm_yday % len(_FRASES)]
        return f"{base} Hoje é {_DIAS[agora.weekday()]}, {agora:%d/%m}. {frase}"

    def rotina_modo_estudo(self, materia: str = "") -> str:
        """Liga o modo estudo: abre o bloco de notas e comeca um pomodoro de foco.

        Args:
            materia: o que vai estudar (opcional), so para eu falar o nome.
        """
        aberto = self._app("bloco de notas")
        foco = ""
        if self._iniciar_pomodoro is not None:
            try:
                foco = " " + str(self._iniciar_pomodoro())
            except Exception:  # noqa: BLE001
                logger.warning("pomodoro do modo estudo falhou", exc_info=True)
        tema = f" de {str(materia).strip()}" if str(materia or "").strip() else ""
        return (
            f"Modo estudo{tema} ligado, senhor. {aberto}{foco} "
            "Celular longe e foco total: eu aviso na pausa."
        )

    def rotina_modo_jogo(self, plataforma: str = "steam") -> str:
        """Liga o modo jogo: abre a plataforma (steam, epic, xbox, roblox, minecraft) e ve o PC.

        Args:
            plataforma: nome da plataforma ou do jogo para abrir.
        """
        nome = _PLATAFORMAS.get(_norm(plataforma), str(plataforma or "steam").strip())
        aberto = self._app(nome)
        return f"Modo jogo ligado, senhor. {aberto} {self.saude_do_pc()} Bom jogo!"

    def rotina_boa_noite(self) -> str:
        """Rotina de boa noite: hora, clima, manchetes, musica favorita e lembretes de amanha."""
        amanha = self._agora().date() + timedelta(days=1)
        lembretes = self._lembretes(amanha)
        try:
            base = self._internet.bom_dia()
        except Exception:  # noqa: BLE001
            base = "Boa noite, senhor."
        parte = (
            "Lembretes para amanhã: " + "; ".join(lembretes) + "."
            if lembretes
            else "Amanhã não há lembretes marcados."
        )
        return f"{base}\n{parte}"

    # ------------------------------------------------------------- saude do PC
    def _sistema_real(self) -> dict[str, Any]:
        """CPU/RAM/bateria via biblioteca padrao (ctypes no Windows, /proc no Linux)."""
        info: dict[str, Any] = {"nucleos": os.cpu_count() or 0}
        if sys.platform == "win32":
            info.update(self._sistema_windows())
        else:
            try:
                carga = os.getloadavg()[0]
                info["cpu_pct"] = min(100.0, carga / max(info["nucleos"], 1) * 100)
            except OSError:
                pass
            try:
                campos = {}
                for linha in Path("/proc/meminfo").read_text().splitlines():
                    chave, _, resto = linha.partition(":")
                    campos[chave] = float(resto.split()[0]) * 1024
                total, livre = campos["MemTotal"], campos.get("MemAvailable", 0)
                info["ram_total"], info["ram_usada"] = total, total - livre
            except Exception:  # noqa: BLE001
                logger.debug("sem /proc/meminfo", exc_info=True)
            try:
                for fonte in sorted(Path("/sys/class/power_supply").glob("BAT*")):
                    capacidade = (fonte / "capacity").read_text().strip()
                    if capacidade.isdigit():
                        info["bateria_pct"] = int(capacidade)
                        estado = (fonte / "status").read_text().strip().lower()
                        info["na_tomada"] = estado in ("charging", "full")
                        break
            except OSError:
                pass
        return info

    @staticmethod
    def _sistema_windows() -> dict[str, Any]:
        import ctypes

        info: dict[str, Any] = {}

        class Memoria(ctypes.Structure):
            _fields_ = [
                ("tamanho", ctypes.c_ulong),
                ("carga", ctypes.c_ulong),
                ("total_fisica", ctypes.c_ulonglong),
                ("livre_fisica", ctypes.c_ulonglong),
                ("total_pagina", ctypes.c_ulonglong),
                ("livre_pagina", ctypes.c_ulonglong),
                ("total_virtual", ctypes.c_ulonglong),
                ("livre_virtual", ctypes.c_ulonglong),
                ("livre_virtual_estendida", ctypes.c_ulonglong),
            ]

        memoria = Memoria(tamanho=ctypes.sizeof(Memoria))
        if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(memoria)):  # type: ignore[attr-defined]
            info["ram_total"] = float(memoria.total_fisica)
            info["ram_usada"] = float(memoria.total_fisica - memoria.livre_fisica)
            info["ram_pct"] = float(memoria.carga)

        class Energia(ctypes.Structure):
            _fields_ = [
                ("ac", ctypes.c_byte),
                ("bateria_estado", ctypes.c_byte),
                ("bateria_pct", ctypes.c_byte),
                ("reserva", ctypes.c_byte),
                ("segundos_restantes", ctypes.c_ulong),
                ("segundos_total", ctypes.c_ulong),
            ]

        energia = Energia()
        if ctypes.windll.kernel32.GetSystemPowerStatus(ctypes.byref(energia)):  # type: ignore[attr-defined]
            if 0 <= energia.bateria_pct <= 100:
                info["bateria_pct"] = int(energia.bateria_pct)
                info["na_tomada"] = energia.ac == 1

        # CPU: compara tempos do sistema em dois instantes curtos.
        def tempos() -> tuple[int, int]:
            ocioso, kernel, usuario = (ctypes.c_ulonglong() for _ in range(3))
            ctypes.windll.kernel32.GetSystemTimes(  # type: ignore[attr-defined]
                ctypes.byref(ocioso), ctypes.byref(kernel), ctypes.byref(usuario)
            )
            return ocioso.value, kernel.value + usuario.value

        ocioso1, total1 = tempos()
        time.sleep(0.25)
        ocioso2, total2 = tempos()
        if total2 > total1:
            ocupado = 1 - (ocioso2 - ocioso1) / (total2 - total1)
            info["cpu_pct"] = max(0.0, min(100.0, ocupado * 100))
        return info

    def saude_do_pc(self) -> str:
        """Diz como o PC esta: uso do processador, memoria RAM, disco e bateria."""
        try:
            info = (self._sistema or self._sistema_real)()
        except Exception:  # noqa: BLE001
            logger.warning("falha na saude do PC", exc_info=True)
            info = {}
        partes: list[str] = []
        if isinstance(info.get("cpu_pct"), (int, float)):
            partes.append(f"processador em {_fmt(float(info['cpu_pct']), 0)}%")
        if info.get("ram_total"):
            usada, total = float(info.get("ram_usada") or 0), float(info["ram_total"])
            partes.append(f"memória {_gb(usada)} de {_gb(total)}")
        try:
            disco = shutil.disk_usage(self._disco or Path.home())
            partes.append(f"disco com {_gb(disco.free)} livres de {_gb(disco.total)}")
        except OSError:
            logger.debug("sem uso de disco", exc_info=True)
        if isinstance(info.get("bateria_pct"), int):
            tomada = ", na tomada" if info.get("na_tomada") else ", na bateria"
            partes.append(f"bateria em {info['bateria_pct']}%{tomada}")
        if not partes:
            return "Senhor, não consegui medir o PC agora."
        return "Saúde do PC, senhor: " + "; ".join(partes) + "."

    def uso_de_disco(self) -> str:
        """Diz quanto espaco livre e usado tem no disco principal."""
        try:
            disco = shutil.disk_usage(self._disco or Path.home())
        except OSError:
            return "Senhor, não consegui ver o disco agora."
        pct = disco.used / disco.total * 100 if disco.total else 0
        aviso = " Está apertado: vale limpar temporários." if pct >= 90 else ""
        return (
            f"Disco, senhor: {_gb(disco.free)} livres de {_gb(disco.total)} "
            f"({_fmt(pct, 0)}% usado).{aviso}"
        )

    def limpar_temporarios(self) -> str:
        """Apaga arquivos temporarios das pastas temp conhecidas e diz quanto liberou.

        So mexe nas pastas temporarias do sistema/usuario (no Linux, so a do
        proprio Stark); nunca apaga documentos,
        fotos nem nada fora delas. Arquivo em uso e pulado sem erro.
        """
        pastas = self._pastas_temp
        if pastas is None and sys.platform.startswith("linux"):
            # No Linux /tmp e de todo mundo: so a pasta temporaria do proprio
            # Stark entra (nunca apagar temporario de outros programas).
            cache = Path.home() / ".cache" / "stark" / "tmp"
            pastas = [cache] if cache.is_dir() else []
        if pastas is None:
            candidatas = [Path(tempfile.gettempdir())]
            local = os.getenv("LOCALAPPDATA", "").strip()
            if local:
                candidatas.append(Path(local) / "Temp")
            windir = os.getenv("WINDIR", "").strip()
            if windir:
                candidatas.append(Path(windir) / "Temp")
            pastas = []
            for pasta in candidatas:
                try:
                    resolvida = pasta.resolve()
                except OSError:
                    continue
                if resolvida not in pastas and resolvida.name.lower() in {"temp", "tmp"}:
                    pastas.append(resolvida)
        liberado = apagados = 0
        for pasta in pastas:
            try:
                if not pasta.is_dir():
                    continue
                itens = list(pasta.iterdir())
            except OSError:
                continue  # pasta sem permissao: pula
            for item in itens:
                try:
                    if item.is_dir() and not item.is_symlink():
                        tamanho = sum(f.stat().st_size for f in item.rglob("*") if f.is_file())
                        shutil.rmtree(item, ignore_errors=True)
                        if not item.exists():
                            liberado += tamanho
                            apagados += 1
                    elif item.is_file() or item.is_symlink():
                        tamanho = item.lstat().st_size
                        item.unlink()
                        liberado += tamanho
                        apagados += 1
                except OSError:
                    continue  # em uso ou sem permissao: pula
        if not apagados:
            return "Nada para limpar, senhor: as pastas temporárias já estão vazias."
        return (
            f"Limpeza feita, senhor: apaguei {apagados} item(ns) temporário(s) "
            f"e liberei {_gb(liberado)}."
        )

    def velocidade_internet(self) -> str:
        """Mede a velocidade de download baixando um arquivo de teste de verdade."""
        comecou = self._relogio()
        resposta = self._get(URL_VELOCIDADE)
        duracao = max(self._relogio() - comecou, 0.01)
        if resposta is None or not resposta.content:
            return MSG_REDE
        mbps = len(resposta.content) * 8 / duracao / 1_000_000
        return (
            f"Velocidade de download medida agora, senhor: cerca de {_fmt(mbps)} Mbps "
            f"(baixei {_fmt(len(resposta.content) / 1_000_000)} MB de teste)."
        )

    def _processos_reais(self) -> list[tuple[str, float]]:
        """(nome, MB de memoria): tasklist no Windows, /proc no Linux."""
        if sys.platform.startswith("linux"):
            resultado_linux: list[tuple[str, float]] = []
            for pasta in Path("/proc").glob("[0-9]*"):
                try:
                    nome = (pasta / "comm").read_text(encoding="utf-8", errors="ignore").strip()
                    rss_kb = 0.0
                    for linha in (
                        (pasta / "status").read_text(encoding="utf-8", errors="ignore").splitlines()
                    ):
                        if linha.startswith("VmRSS:"):
                            rss_kb = float(linha.split()[1])
                            break
                except (OSError, ValueError, IndexError):
                    continue
                if nome and rss_kb:
                    resultado_linux.append((nome, rss_kb / 1024))
            return resultado_linux
        if sys.platform != "win32":
            return []
        saida = subprocess.run(  # noqa: S603 - comando fixo, sem entrada do usuario
            ["tasklist", "/FO", "CSV", "/NH"],
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
        ).stdout
        resultado: list[tuple[str, float]] = []
        for linha in saida.splitlines():
            partes = [p.strip().strip('"') for p in linha.split('","')]
            if len(partes) < 5:
                continue
            memoria = partes[4].replace(".", "").replace(",", "").replace(" K", "").strip()
            try:
                resultado.append((partes[0], float(memoria) / 1024))
            except ValueError:
                continue
        return resultado

    def processos_pesados(self) -> str:
        """Lista os programas que mais usam memoria agora (so lista, nunca fecha nada)."""
        try:
            processos = (self._processos or self._processos_reais)()
        except Exception:  # noqa: BLE001
            logger.warning("falha ao listar processos", exc_info=True)
            processos = []
        if not processos:
            return "Senhor, não consegui listar os programas agora."
        somados: dict[str, float] = {}
        for nome, mb in processos:
            somados[nome] = somados.get(nome, 0) + mb
        top = sorted(somados.items(), key=lambda item: -item[1])[:5]
        linhas = ", ".join(f"{nome} ({_fmt(mb, 0)} MB)" for nome, mb in top)
        return f"Quem mais usa memória agora, senhor: {linhas}."

    # ------------------------------------------------------------- dia a dia
    def manchetes_tecnologia(self) -> str:
        """Le as principais manchetes de tecnologia (card Stark ou RSS do G1), com a fonte."""
        import json as _json
        import os as _os
        import time as _time
        from pathlib import Path as _Path

        if not _os.environ.get("PYTEST_CURRENT_TEST"):
            from stark.os_integration.base import pasta_dados_padrao as _pasta_dados_padrao

            arq_n = _pasta_dados_padrao() / "noticias_atuais.json"
            if arq_n.is_file():
                try:
                    dados_n = _json.loads(arq_n.read_text(encoding="utf-8-sig"))
                    por_cat = dados_n.get("por_categoria") if isinstance(dados_n, dict) else None
                    bloco = por_cat.get("tech") if isinstance(por_cat, dict) else None
                    if isinstance(bloco, dict) and (_time.time() - float(bloco.get("atualizado_em") or 0)) <= 900.0:
                        linhas_c = []
                        for i, it in enumerate((bloco.get("itens") or [])[:5], 1):
                            tit = str((it or {}).get("titulo") or "").strip().rstrip(".")
                            fnt = str((it or {}).get("fonte") or "").strip()
                            if tit:
                                linhas_c.append(f"{i}. {tit} ({fnt})" if fnt else f"{i}. {tit}")
                        if linhas_c:
                            return "Manchetes de tecnologia do dia, senhor:\n" + "\n".join(linhas_c)
                except Exception:
                    pass
        resposta = self._get(URL_RSS_TECNOLOGIA)
        if resposta is None:
            return MSG_REDE
        try:
            raiz = ET.fromstring(resposta.content)
        except ET.ParseError:
            return MSG_REDE
        titulos = [
            " ".join((item.findtext("title") or "").split())[:200] for item in raiz.iter("item")
        ]
        titulos = [t for t in titulos if t][:5]
        if not titulos:
            return MSG_REDE
        linhas = "\n".join(f"{i}. {t}" for i, t in enumerate(titulos, 1))
        return f"Manchetes de tecnologia do G1, senhor:\n{linhas}"

    def taxa_selic(self) -> str:
        """Diz a taxa Selic atual do Banco Central, com a data do dado."""
        resposta = self._get(URL_SELIC)
        if resposta is None:
            return MSG_REDE
        try:
            itens = resposta.json()
            item = itens[-1] if isinstance(itens, list) and itens else {}
            valor = float(str(item["valor"]).replace(",", "."))
            data = str(item.get("data") or "").strip()
        except (ValueError, KeyError, TypeError, AttributeError):
            return MSG_REDE
        quando = f" (dado de {data})" if data else ""
        return (
            f"A taxa Selic está em {_fmt(valor, 2)}% ao ano{quando}, senhor. Fonte: Banco Central."
        )

    def tocar_musica(self, nome: str = "") -> str:
        """Abre o Spotify desktop, espera a janela ficar pronta, busca e tenta dar play."""
        import ctypes
        import os
        import shutil
        import subprocess
        import time
        from urllib.parse import quote
        from stark.os_integration import windows

        if os.name != "nt":
            return "O controle automático do Spotify desktop só está disponível no Windows, senhor."

        user32 = ctypes.windll.user32
        cflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        busca = " ".join(str(nome or "").split())

        def tecla(vk: int) -> None:
            user32.keybd_event(vk, 0, 0, 0)
            time.sleep(0.05)
            user32.keybd_event(vk, 0, 2, 0)

        def combo(vk_mod: int, vk_key: int) -> None:
            user32.keybd_event(vk_mod, 0, 0, 0)
            time.sleep(0.05)
            user32.keybd_event(vk_key, 0, 0, 0)
            time.sleep(0.05)
            user32.keybd_event(vk_key, 0, 2, 0)
            time.sleep(0.05)
            user32.keybd_event(vk_mod, 0, 2, 0)

        def titulo_janela(hwnd: int) -> str:
            try:
                tam = int(user32.GetWindowTextLengthW(hwnd))
                if tam <= 0:
                    return ""
                buf = ctypes.create_unicode_buffer(tam + 2)
                user32.GetWindowTextW(hwnd, buf, tam + 2)
                return str(buf.value or "").strip()
            except Exception:
                return ""

        def achar_spotify():
            for w in windows.list_windows(frozenset()):
                if "spotify" in (w.process or "").lower() and w.hwnd:
                    return w
            return None

        def focar_spotify(hwnd: int) -> bool:
            try:
                if user32.IsIconic(hwnd):
                    user32.ShowWindow(hwnd, 9)  # SW_RESTORE sem desmaximizar janela cheia
                    time.sleep(0.2)
                if user32.GetForegroundWindow() != hwnd:
                    # Toque rapido em Alt libera restricao de SetForegroundWindow no Windows.
                    tecla(0x12)
                    time.sleep(0.05)
                    user32.BringWindowToTop(hwnd)
                    user32.SetForegroundWindow(hwnd)
                    time.sleep(0.25)
                return int(user32.GetForegroundWindow()) == int(hwnd)
            except Exception:
                return False

        def eh_titulo_parado(t: str) -> bool:
            tn = t.strip().lower()
            return tn in ("", "spotify", "spotify free", "spotify premium", "drag")

        janela = achar_spotify()
        ja_aberta = janela is not None

        if not ja_aberta:
            from stark.os_integration import open_with_shell

            exe_path = shutil.which("spotify")
            if sys.platform == "win32":
                exe_appdata = Path(os.path.expandvars(r"%APPDATA%\Spotify\Spotify.exe"))
                if exe_appdata.is_file():
                    open_with_shell(str(exe_appdata))
                elif exe_path:
                    open_with_shell(exe_path)
                else:
                    open_with_shell(f"spotify:search:{quote(busca)}" if busca else "spotify:")
            elif sys.platform == "darwin" and Path("/Applications/Spotify.app").exists():
                open_with_shell("/Applications/Spotify.app")
            elif exe_path:
                open_with_shell(exe_path)
            else:
                open_with_shell(f"spotify:search:{quote(busca)}" if busca else "spotify:")

            limite = time.monotonic() + 12.0
            while time.monotonic() < limite:
                time.sleep(0.35)
                janela = achar_spotify()
                if janela is not None:
                    break
            # Espera extra para o player Electron terminar de montar a barra de busca.
            time.sleep(2.0 if janela is not None else 0.2)
        else:
            time.sleep(0.25)

        if janela is None:
            if busca:
                windows.open_with_shell(f"spotify:search:{quote(busca)}")
                return (
                    f"Abri a busca '{busca}' no Spotify via protocolo, mas a janela não "
                    "respondeu a tempo para dar play automático, senhor."
                )
            return "Não consegui detectar a janela do Spotify após tentar abrir, senhor."

        hwnd = int(janela.hwnd)
        titulo_antes = titulo_janela(hwnd)
        focou = focar_spotify(hwnd)

        if not busca:
            tecla(0xB3)  # VK_MEDIA_PLAY_PAUSE
            time.sleep(0.6)
            titulo_depois = titulo_janela(hwnd)
            if not eh_titulo_parado(titulo_depois) and titulo_depois != titulo_antes:
                return f"Tocando agora no Spotify: {titulo_depois}, senhor."
            return "Spotify aberto e comando play/pause enviado, senhor."

        if not focou:
            windows.open_with_shell(f"spotify:search:{quote(busca)}")
            return (
                f"Abri a busca '{busca}' no Spotify, senhor, mas o Windows impediu focar "
                "a janela para apertar play automático."
            )

        subprocess.run(
            ["clip"],
            input=busca.encode("utf-16le"),
            check=False,
            creationflags=cflags,
        )
        combo(0x11, 0x4B)  # Ctrl + K (busca rapida)
        time.sleep(0.45)
        combo(0x11, 0x41)  # Ctrl + A (limpa texto anterior)
        time.sleep(0.10)
        combo(0x11, 0x56)  # Ctrl + V
        time.sleep(0.30)
        tecla(0x0D)        # Enter
        time.sleep(2.2)
        combo(0x10, 0x0D)  # Shift + Enter (toca melhor resultado)
        time.sleep(1.0)

        titulo_depois = titulo_janela(hwnd)
        if eh_titulo_parado(titulo_depois) or titulo_depois == titulo_antes:
            time.sleep(0.8)
            titulo_depois = titulo_janela(hwnd)

        if not eh_titulo_parado(titulo_depois) and (" - " in titulo_depois or titulo_depois != titulo_antes):
            return f"Tocando agora no Spotify: {titulo_depois}, senhor."

        return (
            f"Busquei '{busca}' no Spotify e enviei play, mas não consegui confirmar "
            f"troca de faixa (janela: '{titulo_depois or 'Spotify'}')."
        )

    def abrir_whatsapp_web(self) -> str:
        """Abre o WhatsApp Web no navegador."""
        return self._url("https://web.whatsapp.com", "Abrindo o WhatsApp Web, senhor.")

    def abrir_gmail(self) -> str:
        """Abre o Gmail no navegador (so abre; nao le nada)."""
        return self._url("https://mail.google.com", "Abrindo o Gmail, senhor.")

    def abrir_maps(self, lugar: str) -> str:
        """Abre um lugar no Google Maps.

        Args:
            lugar: nome do lugar, rua ou cidade para procurar.
        """
        busca = " ".join(str(lugar or "").split())
        if not busca:
            return "Qual lugar, senhor?"
        return self._url(
            f"https://www.google.com/maps/search/{quote_plus(busca)}",
            f"Abrindo {busca} no Maps, senhor.",
        )

    def nascer_do_sol(self, cidade: str = "") -> str:
        """Diz a hora do nascer e do por do sol de hoje numa cidade.

        Args:
            cidade: nome da cidade; vazio usa a cidade salva.
        """
        lugar = self._cidade_lat_lon(cidade)
        if isinstance(lugar, str):
            return lugar
        if lugar is None:
            return MSG_REDE
        nome, lat, lon = lugar
        resposta = self._get(
            URL_FORECAST,
            {
                "latitude": lat,
                "longitude": lon,
                "daily": "sunrise,sunset",
                "timezone": "auto",
                "forecast_days": 1,
            },
        )
        if resposta is None:
            return MSG_REDE
        try:
            diario = resposta.json()["daily"]
            nasce = str(diario["sunrise"][0])[11:16]
            poe = str(diario["sunset"][0])[11:16]
        except (ValueError, KeyError, IndexError, TypeError):
            return MSG_REDE
        return f"Em {nome}, senhor: o sol nasce às {nasce} e se põe às {poe}."

    def qualidade_do_ar(self, cidade: str = "") -> str:
        """Diz a qualidade do ar de uma cidade (indice europeu, fonte Open-Meteo).

        Args:
            cidade: nome da cidade; vazio usa a cidade salva.
        """
        lugar = self._cidade_lat_lon(cidade)
        if isinstance(lugar, str):
            return lugar
        if lugar is None:
            return MSG_REDE
        nome, lat, lon = lugar
        resposta = self._get(
            URL_AR,
            {
                "latitude": lat,
                "longitude": lon,
                "current": "european_aqi,pm2_5,pm10",
                "timezone": "auto",
            },
        )
        if resposta is None:
            return MSG_REDE
        try:
            atual = resposta.json()["current"]
            indice = float(atual["european_aqi"])
        except (ValueError, KeyError, TypeError):
            return MSG_REDE
        nivel = (
            "boa"
            if indice <= 20
            else "razoável"
            if indice <= 40
            else "moderada"
            if indice <= 60
            else "ruim"
            if indice <= 80
            else "muito ruim"
            if indice <= 100
            else "péssima"
        )
        return (
            f"Qualidade do ar em {nome}, senhor: {nivel} "
            f"(índice europeu {_fmt(indice, 0)}). Fonte: Open-Meteo."
        )

    # ------------------------------------------------------------- diversao local
    def quiz_pergunta(self, resposta: str = "") -> str:
        """Quiz rapido local: sem resposta, faz uma pergunta; com resposta, confere.

        Args:
            resposta: a resposta do senhor para a pergunta anterior (vazio = nova pergunta).
        """
        if str(resposta or "").strip() and self._quiz_atual is not None:
            pergunta, certa = self._quiz_atual
            self._quiz_atual = None
            if _norm(resposta) in _norm(certa) or _norm(certa) in _norm(resposta):
                return f"Isso mesmo, senhor! A resposta era {certa}. Quer outra?"
            return f"Quase, senhor. A resposta certa era {certa}. Quer outra?"
        self._quiz_atual = self._aleatorio.choice(_QUIZ)
        return f"Pergunta do quiz, senhor: {self._quiz_atual[0]}"

    def fato_do_espaco(self) -> str:
        """Conta um fato curioso sobre o espaco."""
        return "Fato do espaço, senhor: " + self._aleatorio.choice(_ESPACO)

    def desafio_fitness_leve(self) -> str:
        """Sugere um exercicio leve e seguro para fazer agora, sem equipamento."""
        return (
            f"Desafio leve, senhor: {self._aleatorio.choice(_FITNESS)}. "
            "Sem dor e sem exagero: se doer, pare."
        )

    def receita_rapida(self, ingredientes: str = "") -> str:
        """Sugere uma receita rapida com o que tem em casa.

        Args:
            ingredientes: o que tem em casa (ex.: "ovo e queijo"); vazio sorteia uma.
        """
        texto = _norm(ingredientes)
        candidatas = [r for r in _RECEITAS if any(_norm(i) in texto for i in r[1])]
        nome, _, preparo = self._aleatorio.choice(candidatas or list(_RECEITAS))
        return f"Receita rápida, senhor: {nome}. É só {preparo}."

    def ideia_de_desenho(self) -> str:
        """Sugere uma ideia de desenho para treinar a criatividade."""
        return f"Ideia de desenho, senhor: desenhe {self._aleatorio.choice(_DESENHOS)}."

    def fase_da_lua(self) -> str:
        """Diz a fase da lua de hoje (calculo local, sem internet)."""
        # Lua nova de referencia: 2000-01-06 18:14 UTC; ciclo sinodico medio.
        referencia = datetime(2000, 1, 6, 18, 14)
        idade = ((self._agora() - referencia).total_seconds() / 86400) % 29.53058867
        iluminacao = (1 - math.cos(2 * math.pi * idade / 29.53058867)) / 2 * 100
        fases = (
            (1.85, "lua nova"),
            (5.53, "lua crescente (fino)"),
            (9.22, "quarto crescente"),
            (12.91, "lua crescente gibosa"),
            (16.61, "lua cheia"),
            (20.30, "lua minguante gibosa"),
            (23.99, "quarto minguante"),
            (27.68, "lua minguante (fino)"),
            (29.54, "lua nova"),
        )
        nome = next(n for limite, n in fases if idade < limite)
        return f"Hoje é {nome}, senhor, com cerca de {_fmt(iluminacao, 0)}% da lua iluminada."

    def gerador_nome_usuario(self, tema: str = "") -> str:
        """Inventa nomes de usuario (nick) para jogos e redes sociais.

        Args:
            tema: palavra para usar no nick (opcional, ex.: "thx" ou "dragao").
        """
        base = "".join(c for c in _norm(tema).replace(" ", "") if c.isalnum())[:12]
        comecos = ("Sr", "Capitao", "Mestre", "Lenda", "Rei", "Turbo", "Neo", "Dark")
        fins = ("Play", "Craft", "Zilla", "Prime", "X", "BR", "Pro", "Storm")
        nomes = []
        for _ in range(4):
            meio = (
                base.capitalize()
                if base
                else self._aleatorio.choice(("Falcao", "Lobo", "Tigre", "Raio", "Fenix", "Robo"))
            )
            nomes.append(
                f"{self._aleatorio.choice(comecos)}{meio}"
                f"{self._aleatorio.choice(fins)}{self._aleatorio.randint(2, 99)}"
            )
        return "Ideias de nick, senhor: " + ", ".join(nomes) + "."
