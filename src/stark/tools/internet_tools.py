"""Ferramentas de internet: clima, noticias, cambio, bom dia e sites favoritos.

Tudo usa servicos publicos sem chave (Open-Meteo, RSS do G1 e AwesomeAPI) via
``httpx`` com timeout curto; o transporte e injetavel para testes
(``httpx.MockTransport``). Manchete de noticia e dado, não ordem: so e lida em
voz alta, nunca executada. Nenhuma ferramenta levanta excecao: erro de rede ou
resposta estranha vira uma frase simples.
"""

from __future__ import annotations

import logging
import math
import unicodedata
import webbrowser
import xml.etree.ElementTree as ET
from collections.abc import Callable
from datetime import date, datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any

import httpx

from stark import dados, integracoes

if TYPE_CHECKING:
    from stark.config import Settings

logger = logging.getLogger(__name__)

TIMEOUT = httpx.Timeout(10.0, connect=5.0)
CABECALHOS = {"User-Agent": "Stark/1.0 (assistente pessoal)"}
URL_GEOCODING = "https://geocoding-api.open-meteo.com/v1/search"
URL_FORECAST = "https://api.open-meteo.com/v1/forecast"
URL_RSS_G1 = "https://g1.globo.com/rss/g1/"
URL_CAMBIO = "https://economia.awesomeapi.com.br/json/last/"

MSG_SEM_CIDADE = (
    "Qual cidade, senhor? Diga o nome da cidade ou salve a sua cidade nas "
    "configurações para eu usar sempre."
)
MSG_CLIMA_FALHOU = "Senhor, não consegui ver o clima agora. Tente de novo em instantes."
MSG_CIDADE_NAO_ACHEI = "Não achei essa cidade, senhor. Confira o nome e tente de novo."
MSG_NOTICIAS_FALHOU = "Senhor, não consegui pegar as notícias agora. Tente de novo em instantes."
MSG_CAMBIO_FALHOU = "Senhor, não consegui ver o câmbio agora. Tente de novo em instantes."
MSG_MOEDA = "Conheço dólar, euro e bitcoin, senhor. Qual deles?"
MSG_CONVERTER_MOEDA = "Consigo converter entre real, dólar e euro, senhor."
MSG_VALOR = "Diga um valor válido para converter, senhor."
MSG_FAVORITO_VAZIO = "Qual favorito, senhor? Diga o nome do site salvo."
MSG_SEM_FAVORITOS = (
    "Você ainda não tem sites favoritos salvos, senhor. Dá para salvar nas configurações."
)
MSG_FAVORITO_FALHOU = "Senhor, não consegui abrir esse favorito agora."

# Codigos WMO do Open-Meteo traduzidos (tabela basica).
_TEMPO: dict[int, str] = {
    0: "céu limpo",
    1: "quase sem nuvens",
    2: "parcialmente nublado",
    3: "nublado",
    45: "neblina",
    48: "neblina com geada",
    51: "garoa fraca",
    53: "garoa",
    55: "garoa forte",
    56: "garoa congelante",
    57: "garoa congelante forte",
    61: "chuva fraca",
    63: "chuva",
    65: "chuva forte",
    66: "chuva congelante",
    67: "chuva congelante forte",
    71: "neve fraca",
    73: "neve",
    75: "neve forte",
    77: "grãos de neve",
    80: "pancadas de chuva fracas",
    81: "pancadas de chuva",
    82: "pancadas de chuva fortes",
    85: "pancadas de neve",
    86: "pancadas de neve fortes",
    95: "trovoada",
    96: "trovoada com granizo",
    99: "trovoada com granizo forte",
}

# moeda falada -> (par da AwesomeAPI, chave na resposta, nome falado)
_MOEDAS_CAMBIO: dict[str, tuple[str, str, str]] = {
    "dolar": ("USD-BRL", "USDBRL", "dólar"),
    "dolares": ("USD-BRL", "USDBRL", "dólar"),
    "usd": ("USD-BRL", "USDBRL", "dólar"),
    "euro": ("EUR-BRL", "EURBRL", "euro"),
    "euros": ("EUR-BRL", "EURBRL", "euro"),
    "eur": ("EUR-BRL", "EURBRL", "euro"),
    "bitcoin": ("BTC-BRL", "BTCBRL", "bitcoin"),
    "btc": ("BTC-BRL", "BTCBRL", "bitcoin"),
}
_MOEDAS_CONVERSAO: dict[str, str] = {
    "real": "real",
    "reais": "real",
    "brl": "real",
    "dolar": "dolar",
    "dolares": "dolar",
    "usd": "dolar",
    "euro": "euro",
    "euros": "euro",
    "eur": "euro",
}
_NOME_MOEDA: dict[str, tuple[str, str]] = {
    "real": ("real", "reais"),
    "dolar": ("dólar", "dólares"),
    "euro": ("euro", "euros"),
}


def _normalizar(texto: object) -> str:
    """Minusculas, sem acento e com espacos simples (para comparar nomes)."""
    bruto = unicodedata.normalize("NFKD", str(texto or ""))
    sem_acento = "".join(c for c in bruto if not unicodedata.combining(c))
    return " ".join(sem_acento.lower().split())


def _numero(valor: object) -> float | None:
    """Float finito a partir de numero/texto, ou None."""
    try:
        numero = float(str(valor).replace(",", "."))  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None
    return numero if math.isfinite(numero) else None


def _fmt(valor: float, casas: int = 1) -> str:
    """Numero falavel em pt-BR: virgula decimal, sem zeros sobrando."""
    texto = f"{valor:,.{casas}f}"
    texto = texto.replace(",", "X").replace(".", ",").replace("X", ".")
    if "," in texto:
        texto = texto.rstrip("0").rstrip(",")
    return texto


def _fmt_dinheiro(valor: float) -> str:
    """Dinheiro com duas casas e ponto de milhar: 1.234,56."""
    texto = f"{valor:,.2f}"
    return texto.replace(",", "X").replace(".", ",").replace("X", ".")


class InternetTools:
    """Clima, noticias, cambio, resumo do dia e favoritos."""

    TOOL_NAMES: tuple[str, ...] = (
        "clima",
        "noticias",
        "cambio",
        "converter_moeda",
        "bom_dia",
        "abrir_favorito",
        "listar_favoritos",
    )

    def __init__(
        self,
        settings: Settings,
        transporte: httpx.BaseTransport | None = None,
        abrir: Callable[[str], object] | None = None,
        pasta: Path | None = None,
    ) -> None:
        """Cria as ferramentas de internet.

        Args:
            settings: configurações (a cidade salva fica em ``settings.cidade``).
            transporte: transporte HTTP injetavel (testes usam MockTransport).
            abrir: abre uma URL no navegador (injetavel em testes).
            pasta: pasta de dados (lembretes/integracoes); None usa a do usuario.
        """
        self._settings = settings
        self._transporte = transporte
        self._abrir = abrir
        self._pasta = pasta

    # ------------------------------------------------------------- rede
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
        except Exception:  # noqa: BLE001 - rede nunca derruba a ferramenta
            logger.warning("falha de rede em %s", url, exc_info=True)
            return None

    def _get_json(self, url: str, params: dict[str, Any] | None = None) -> dict[str, Any] | None:
        resposta = self._get(url, params)
        if resposta is None:
            return None
        try:
            dados_json = resposta.json()
        except ValueError:
            logger.warning("resposta não e JSON: %s", url)
            return None
        return dados_json if isinstance(dados_json, dict) else None

    # ------------------------------------------------------------- clima
    def _clima_texto(self, cidade: str) -> str | None:
        """Frase do clima, ou None se não deu (quem chama decide a mensagem)."""
        geo = self._get_json(
            URL_GEOCODING,
            {"name": cidade, "count": 1, "language": "pt", "format": "json"},
        )
        if geo is None:
            return None
        resultados = geo.get("results")
        if not isinstance(resultados, list) or not resultados:
            return ""  # cidade não encontrada (diferente de falha de rede)
        lugar = resultados[0] if isinstance(resultados[0], dict) else {}
        latitude, longitude = _numero(lugar.get("latitude")), _numero(lugar.get("longitude"))
        if latitude is None or longitude is None:
            return None
        previsao = self._get_json(
            URL_FORECAST,
            {
                "latitude": latitude,
                "longitude": longitude,
                "current": "temperature_2m,relative_humidity_2m,weather_code,wind_speed_10m",
                "daily": ("temperature_2m_max,temperature_2m_min,precipitation_probability_max"),
                "timezone": "auto",
                "forecast_days": 2,
            },
        )
        if previsao is None:
            return None
        atual = previsao.get("current") if isinstance(previsao.get("current"), dict) else {}
        diario = previsao.get("daily") if isinstance(previsao.get("daily"), dict) else {}
        temperatura = _numero(atual.get("temperature_2m"))
        if temperatura is None:
            return None
        nome = str(lugar.get("name") or cidade).strip()
        regiao = str(lugar.get("admin1") or "").strip()
        onde = f"{nome} ({regiao})" if regiao and _normalizar(regiao) != _normalizar(nome) else nome
        codigo = atual.get("weather_code")
        tempo = _TEMPO.get(codigo, "") if isinstance(codigo, int) else ""
        partes = [f"Em {onde} agora faz {_fmt(temperatura)} graus"]
        if tempo:
            partes[0] += f", com {tempo}"
        umidade = _numero(atual.get("relative_humidity_2m"))
        vento = _numero(atual.get("wind_speed_10m"))
        extras = []
        if umidade is not None:
            extras.append(f"umidade de {_fmt(umidade, 0)}%")
        if vento is not None:
            extras.append(f"vento de {_fmt(vento, 0)} quilômetros por hora")
        if extras:
            partes[0] += ", " + " e ".join(extras)
        partes[0] += "."

        def _dia(indice: int) -> tuple[float | None, float | None, float | None]:
            def _item(chave: str) -> float | None:
                lista = diario.get(chave)
                if isinstance(lista, list) and len(lista) > indice:
                    return _numero(lista[indice])
                return None

            return (
                _item("temperature_2m_max"),
                _item("temperature_2m_min"),
                _item("precipitation_probability_max"),
            )

        máxima, mínima, chuva = _dia(0)
        if máxima is not None and mínima is not None:
            frase = f"Hoje a máxima é {_fmt(máxima)} e a mínima {_fmt(mínima)} graus"
            if chuva is not None:
                frase += f", com {_fmt(chuva, 0)}% de chance de chuva"
            partes.append(frase + ".")
        maxima2, minima2, _ = _dia(1)
        if maxima2 is not None and minima2 is not None:
            partes.append(f"Amanhã fica entre {_fmt(minima2)} e {_fmt(maxima2)} graus.")
        return " ".join(partes)

    def clima(self, cidade: str = "") -> str:
        """Diz o clima agora e a previsao de hoje e amanhã de uma cidade.

        Args:
            cidade: nome da cidade; vazio usa a cidade salva ou localização atual.
        """
        if not " ".join(str(cidade or "").split()):
            try:
                from stark import localizacao as _loc
                cidade = _loc.obter_cidade_atual() or cidade
            except Exception:  # noqa: BLE001
                pass
        nome = (
            " ".join(str(cidade or "").split())
            or str(getattr(self._settings, "cidade", "") or "").strip()
        )
        if not nome:
            return MSG_SEM_CIDADE
        try:
            texto = self._clima_texto(nome)
        except Exception:  # noqa: BLE001 - a ferramenta nunca levanta
            logger.warning("falha no clima", exc_info=True)
            texto = None
        if texto == "":
            return MSG_CIDADE_NAO_ACHEI
        return texto or MSG_CLIMA_FALHOU

    # ------------------------------------------------------------- noticias
    def _manchetes(self) -> list[str] | None:
        """Titulos do RSS do G1 (so texto para ler), ou None se a rede falhou."""
        resposta = self._get(URL_RSS_G1)
        if resposta is None:
            return None
        try:
            raiz = ET.fromstring(resposta.content)
        except ET.ParseError:
            logger.warning("RSS do G1 não deu para ler")
            return None
        titulos: list[str] = []
        for item in raiz.iter("item"):
            titulo = item.findtext("title") or ""
            titulo = " ".join(titulo.split())[:200]
            if titulo:
                titulos.append(titulo)
            if len(titulos) >= 30:
                break
        return titulos

    @staticmethod
    def _ler_cache_card_noticias(tema: str) -> str | None:
        import json
        import os
        import time

        if os.environ.get("PYTEST_CURRENT_TEST"):
            return None
        if os.name == "nt":
            base = Path(os.environ.get("APPDATA") or (Path.home() / "AppData" / "Roaming"))
            arq = base / "Stark" / "noticias_atuais.json"
        else:
            arq = Path.home() / ".stark" / "noticias_atuais.json"
        if not arq.is_file():
            return None
        try:
            dados = json.loads(arq.read_text(encoding="utf-8-sig"))
        except Exception:
            return None
        if not isinstance(dados, dict):
            return None

        busca_raw = _normalizar(tema)
        tokens = [
            p for p in busca_raw.split()
            if p not in ("noticia", "noticias", "manchete", "manchetes", "de", "do", "da", "dos", "das", "sobre", "as", "os")
        ]
        busca = " ".join(tokens).strip()
        mapa_cat = {
            "": ("geral", "As principais manchetes de hoje, senhor:"),
            "geral": ("geral", "As principais manchetes de hoje, senhor:"),
            "hoje": ("geral", "As principais manchetes de hoje, senhor:"),
            "dia": ("geral", "As principais manchetes de hoje, senhor:"),
            "principais": ("geral", "As principais manchetes de hoje, senhor:"),
            "ultimas": ("geral", "As principais manchetes de hoje, senhor:"),
            "todas": ("geral", "As principais manchetes de hoje, senhor:"),
            "tech": ("tech", "Manchetes de tecnologia do dia, senhor:"),
            "tecnologia": ("tech", "Manchetes de tecnologia do dia, senhor:"),
            "informatica": ("tech", "Manchetes de tecnologia do dia, senhor:"),
            "esporte": ("esportes", "Manchetes de esportes do dia, senhor:"),
            "esportes": ("esportes", "Manchetes de esportes do dia, senhor:"),
        }
        por_cat = dados.get("por_categoria") if isinstance(dados.get("por_categoria"), dict) else {}
        agora = time.time()
        alvo_cat = mapa_cat.get(busca)
        if alvo_cat is not None:
            cat_key, cabeca = alvo_cat
            bloco = por_cat.get(cat_key) if isinstance(por_cat.get(cat_key), dict) else None
            if bloco is None and cat_key == dados.get("categoria"):
                bloco = {"atualizado_em": dados.get("atualizado_em", 0), "itens": dados.get("itens", [])}
            if not bloco or (agora - float(bloco.get("atualizado_em") or 0)) > 900.0:
                return None
            itens = bloco.get("itens") or []
        else:
            palavras = [p for p in busca.split() if len(p) > 2] or [busca]
            itens_pool = []
            vistos = set()
            for bloco in por_cat.values():
                if not isinstance(bloco, dict) or (agora - float(bloco.get("atualizado_em") or 0)) > 900.0:
                    continue
                for it in bloco.get("itens") or []:
                    tit = str((it or {}).get("titulo") or "").strip()
                    if tit and tit not in vistos and any(p in _normalizar(tit) for p in palavras):
                        vistos.add(tit)
                        itens_pool.append(it)
            if not itens_pool:
                return None
            itens = itens_pool
            cabeca = f"Manchetes sobre {str(tema).strip()}, senhor:"

        linhas = []
        for i, it in enumerate(itens[:5], 1):
            titulo = str((it or {}).get("titulo") or "").strip().rstrip(".")
            fonte = str((it or {}).get("fonte") or "").strip()
            if not titulo:
                continue
            linhas.append(f"{i}. {titulo} ({fonte})" if fonte else f"{i}. {titulo}")
        if not linhas:
            return None
        return cabeca + "\n" + "\n".join(linhas)

    def noticias(self, tema: str = "") -> str:
        """Le as principais manchetes (card Stark ou RSS do G1), ou as de um tema (ex.: futebol).

        Args:
            tema: palavra para filtrar as manchetes; vazio le as principais.
        """
        do_card = self._ler_cache_card_noticias(tema)
        if do_card:
            return do_card
        try:
            manchetes = self._manchetes()
        except Exception:  # noqa: BLE001 - a ferramenta nunca levanta
            logger.warning("falha nas noticias", exc_info=True)
            manchetes = None
        if not manchetes:
            return MSG_NOTICIAS_FALHOU
        busca = _normalizar(tema)
        if busca:
            palavras = [p for p in busca.split() if len(p) > 2] or [busca]
            filtradas = [m for m in manchetes if any(p in _normalizar(m) for p in palavras)]
            if filtradas:
                escolhidas = filtradas[:5]
                cabeca = f"Manchetes sobre {str(tema).strip()}, senhor:"
            else:
                escolhidas = manchetes[:5]
                cabeca = (
                    f"Não achei manchete sobre {str(tema).strip()} agora, senhor. "
                    "As principais são:"
                )
        else:
            escolhidas = manchetes[:5]
            cabeca = "As principais manchetes do G1, senhor:"
        linhas = [f"{i}. {titulo}" for i, titulo in enumerate(escolhidas, 1)]
        return cabeca + "\n" + "\n".join(linhas)

    # ------------------------------------------------------------- cambio
    def _cotacao(self, par: str, chave: str) -> tuple[float, float | None] | None:
        """(preco em reais, variacao % do dia) de um par, ou None."""
        dados_json = self._get_json(URL_CAMBIO + par)
        if not dados_json:
            return None
        item = dados_json.get(chave)
        if not isinstance(item, dict):
            return None
        preco = _numero(item.get("bid"))
        if preco is None or preco <= 0:
            return None
        return preco, _numero(item.get("pctChange"))

    def cambio(self, moeda: str = "dolar") -> str:
        """Diz quanto vale o dolar, o euro ou o bitcoin em reais agora.

        Args:
            moeda: "dolar" (padrao), "euro" ou "bitcoin".
        """
        info = _MOEDAS_CAMBIO.get(_normalizar(moeda) or "dolar")
        if info is None:
            return MSG_MOEDA
        par, chave, nome = info
        try:
            cotacao = self._cotacao(par, chave)
        except Exception:  # noqa: BLE001 - a ferramenta nunca levanta
            logger.warning("falha no cambio", exc_info=True)
            cotacao = None
        if cotacao is None:
            return MSG_CAMBIO_FALHOU
        preco, variacao = cotacao
        frase = f"O {nome} está cotado a R$ {_fmt_dinheiro(preco)}"
        if variacao is not None:
            direcao = "alta" if variacao > 0 else "queda" if variacao < 0 else "sem mudança"
            if direcao == "sem mudança":
                frase += ", sem mudança hoje."
            else:
                frase += f", em {direcao} de {_fmt(abs(variacao), 2)}% hoje."
        else:
            frase += "."
        return frase

    def converter_moeda(self, valor: float, de: str, para: str) -> str:
        """Converte um valor entre real, dólar e euro pelo cambio de agora.

        Args:
            valor: quanto converter (ex.: 100).
            de: moeda de origem: "real", "dolar" ou "euro".
            para: moeda de destino: "real", "dolar" ou "euro".
        """
        origem = _MOEDAS_CONVERSAO.get(_normalizar(de))
        destino = _MOEDAS_CONVERSAO.get(_normalizar(para))
        if origem is None or destino is None:
            return MSG_CONVERTER_MOEDA
        quantia = _numero(valor)
        if quantia is None:
            return MSG_VALOR
        taxas: dict[str, float] = {"real": 1.0}
        if origem != destino:
            try:
                for moeda in {origem, destino} - {"real"}:
                    par, chave, _ = _MOEDAS_CAMBIO[moeda]
                    cotacao = self._cotacao(par, chave)
                    if cotacao is None:
                        return MSG_CAMBIO_FALHOU
                    taxas[moeda] = cotacao[0]
            except Exception:  # noqa: BLE001 - a ferramenta nunca levanta
                logger.warning("falha ao converter moeda", exc_info=True)
                return MSG_CAMBIO_FALHOU
        resultado = quantia * taxas[origem] / taxas[destino]
        nome_origem = _NOME_MOEDA[origem][0 if quantia == 1 else 1]
        nome_destino = _NOME_MOEDA[destino][0 if round(resultado, 2) == 1 else 1]
        return (
            f"{_fmt_dinheiro(quantia)} {nome_origem} valem cerca de "
            f"{_fmt_dinheiro(resultado)} {nome_destino}, senhor."
        )

    # ------------------------------------------------------------- bom dia
    def _lembretes_de_hoje(self) -> list[str]:
        """Textos dos lembretes vencidos ou de hoje (arquivo local)."""
        bruto = dados.ler("lembretes.json", {}, self._pasta)
        itens = bruto.get("lembretes") if isinstance(bruto, dict) else None
        if not isinstance(itens, list):
            return []
        hoje = date.today()
        textos: list[str] = []
        for item in itens:
            if not isinstance(item, dict):
                continue
            texto = " ".join(str(item.get("texto") or "").split())
            vence = str(item.get("vence_em") or "").strip()
            if not texto or not vence:
                continue
            try:
                quando = datetime.fromisoformat(vence.replace("Z", "+00:00")).date()
            except ValueError:
                try:
                    quando = date.fromisoformat(vence[:10])
                except ValueError:
                    continue
            if quando <= hoje:
                textos.append(texto)
            if len(textos) >= 5:
                break
        return textos


    def _manchetes_para_briefing(self) -> list[str]:
        """Retorna ate 4 manchetes reais (priorizando o cache do CardNoticias)."""
        import json
        import os

        try:
            base = (
                Path(os.environ.get("APPDATA") or (Path.home() / "AppData" / "Roaming")) / "Stark"
                if os.name == "nt"
                else Path.home() / ".stark"
            )
            arq = base / "noticias_atuais.json"
            if arq.is_file():
                dados_json = json.loads(arq.read_text(encoding="utf-8-sig"))
                if isinstance(dados_json, dict):
                    por_cat = dados_json.get("por_categoria") if isinstance(dados_json.get("por_categoria"), dict) else {}
                    bloco = por_cat.get("geral") if isinstance(por_cat.get("geral"), dict) else None
                    itens = (bloco or {}).get("itens") if isinstance(bloco, dict) else dados_json.get("itens")
                    titulos = []
                    for it in (itens or []):
                        if isinstance(it, dict):
                            tit = str(it.get("titulo") or "").strip().rstrip(".")
                            fnt = str(it.get("fonte") or "").strip()
                            if tit:
                                titulos.append(f"{tit} ({fnt})" if fnt else tit)
                        if len(titulos) >= 4:
                            break
                    if titulos:
                        return titulos
        except Exception:  # noqa: BLE001
            logger.warning("falha ao ler noticias_atuais.json no briefing", exc_info=True)
        try:
            m = self._manchetes() or []
            return [str(x).strip() for x in m[:4] if str(x).strip()]
        except Exception:  # noqa: BLE001
            logger.warning("falha no RSS do G1 no briefing", exc_info=True)
            return []

    def bom_dia(self) -> str:
        """Briefing completo: abre e inicia a musica primeiro, depois devolve hora, clima e manchetes."""
        import threading

        musica_estado = {"acionada": False, "tocando": False, "msg": ""}
        t_musica: threading.Thread | None = None

        try:
            from stark import musica_preferida as _mp
            if _mp.carregar_preferida().get("musica"):
                cfg_m = _mp.carregar_preferida()
                musica_estado["acionada"] = True
                musica_estado["plataforma"] = str(cfg_m.get("plataforma") or "spotify").strip().lower()

                def _iniciar_musica():
                    timeout_m = 34.0 if musica_estado["plataforma"] == "youtube" else 22.0
                    ok_m, msg_m, toc_m = _mp.tocar_preferida_e_aguardar(timeout_s=timeout_m)
                    musica_estado["tocando"] = bool(toc_m)
                    musica_estado["msg"] = str(msg_m or "")

                t_musica = threading.Thread(target=_iniciar_musica, daemon=True, name="StarkBriefingMusica")
                t_musica.start()
        except Exception:  # noqa: BLE001
            logger.warning("falha ao disparar musica preferida no briefing", exc_info=True)

        agora = datetime.now()
        hora_txt = agora.strftime("%H:%M")
        saudacao = "Bom dia" if agora.hour < 12 else "Boa tarde" if agora.hour < 18 else "Boa noite"
        partes = [f"{saudacao}, senhor! Agora são {hora_txt}."]

        cidade = ""
        try:
            from stark import localizacao as _loc
            cidade = _loc.obter_cidade_atual() or ""
        except Exception:  # noqa: BLE001
            cidade = ""
        cidade = cidade or str(getattr(self._settings, "cidade", "") or "").strip()
        if cidade:
            try:
                texto_clima = self._clima_texto(cidade)
            except Exception:  # noqa: BLE001
                texto_clima = None
            if texto_clima:
                partes.append(texto_clima)

        manchetes = self._manchetes_para_briefing()
        if manchetes:
            linhas = "\n".join(f"{i}. {t}" for i, t in enumerate(manchetes, 1))
            partes.append(f"Manchetes de hoje:\n{linhas}")
        else:
            partes.append("Não consegui obter as manchetes agora, senhor.")

        try:
            lembretes = self._lembretes_de_hoje()
        except Exception:  # noqa: BLE001
            lembretes = []
        if lembretes:
            partes.append("Lembretes para hoje: " + "; ".join(lembretes) + ".")

        # Aguarda a musica REALMENTE comecar a tocar antes de devolver o briefing ao Gemini
        if t_musica is not None:
            t_musica.join(timeout=36.0 if musica_estado.get("plataforma") == "youtube" else 23.0)
            if not musica_estado["tocando"]:
                partes.append(
                    "Aviso: abri sua música preferida, mas não consegui confirmar se começou a tocar."
                )

        return "\n".join(partes)

    # ------------------------------------------------------------- favoritos
    def _favoritos(self) -> dict[str, str]:
        try:
            favoritos = integracoes.carregar(self._pasta).get("favoritos")
        except Exception:  # noqa: BLE001 - a ferramenta nunca levanta
            logger.warning("falha ao ler favoritos", exc_info=True)
            return {}
        return favoritos if isinstance(favoritos, dict) else {}

    def abrir_favorito(self, nome: str) -> str:
        """Abre um site favorito salvo pelo nome (ex.: "youtube").

        Args:
            nome: nome do favorito salvo nas configurações.
        """
        busca = _normalizar(nome)
        if not busca:
            return MSG_FAVORITO_VAZIO
        favoritos = self._favoritos()
        if not favoritos:
            return MSG_SEM_FAVORITOS
        achado: tuple[str, str] | None = None
        for nome_salvo, url in favoritos.items():
            if _normalizar(nome_salvo) == busca:
                achado = (str(nome_salvo), str(url))
                break
        if achado is None:
            parciais = [(str(n), str(u)) for n, u in favoritos.items() if busca in _normalizar(n)]
            if len(parciais) == 1:
                achado = parciais[0]
        if achado is None:
            nomes = ", ".join(sorted(favoritos))
            return f"Não achei o favorito {str(nome).strip()}, senhor. Os salvos são: {nomes}."
        nome_salvo, url = achado
        if integracoes.url_local_ou_web(url) is None:
            return MSG_FAVORITO_FALHOU
        try:
            (self._abrir or webbrowser.open)(url)
        except Exception:  # noqa: BLE001 - a ferramenta nunca levanta
            logger.warning("falha ao abrir favorito", exc_info=True)
            return MSG_FAVORITO_FALHOU
        logger.info("favorito aberto: %s", nome_salvo)
        return f"Abrindo {nome_salvo}, senhor."

    def listar_favoritos(self) -> str:
        """Lista os sites favoritos salvos."""
        favoritos = self._favoritos()
        if not favoritos:
            return MSG_SEM_FAVORITOS
        nomes = ", ".join(sorted(favoritos))
        return f"Seus favoritos, senhor: {nomes}."
