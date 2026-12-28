"""Ferramentas de utilidade: calculadora, conversoes, área de transferência e tela.

Calculadora segura via ``ast`` (so numeros e ``+ - * / // % **`` com parenteses;
nada de nomes, chamadas ou atributos). Area de transferência e print usam APIs
do Windows (ctypes/PIL) ou ferramentas do Linux (xclip/xsel/wl-clipboard,
gnome-screenshot/scrot/grim) protegidas: sem elas a resposta e uma frase
simples explicando o que instalar. Resumo/quiz/explicacao pedem texto ao provedor configurado
(``stark.provedores.gerar_texto``, importado tarde); sem IA, frase simples.
Nenhuma ferramenta levanta excecao.
"""

from __future__ import annotations

import ast
import logging
import math
import sys
import unicodedata
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any, Protocol

if TYPE_CHECKING:
    import httpx

    from stark.config import Settings
    from stark.tools.security import PathGuard

logger = logging.getLogger(__name__)

MSG_CONTA = "Não entendi a conta, senhor. Diga algo como: quanto e 15 vezes 8?"
MSG_CONTA_GRANDE = "Essa conta e grande demais para mim, senhor."
MSG_DIV_ZERO = "Divisão por zero não existe, senhor."
MSG_MEDIDA = (
    "Consigo converter quilômetros, milhas, metros, pés, centímetros, polegadas, "
    "quilos, libras, litros, galões, celsius e fahrenheit, senhor."
)
MSG_MEDIDA_INCOMPATIVEL = "Essas medidas não combinam, senhor (ex.: quilos não viram litros)."
MSG_VALOR = "Diga um valor válido para converter, senhor."
MSG_COPIAR_VAZIO = "Diga o texto para copiar, senhor."
MSG_CLIPBOARD_WINDOWS = (
    "Senhor, para a área de transferência no Linux instale o xclip "
    "(X11) ou o wl-clipboard (Wayland)."
)
MSG_CLIPBOARD_FALHOU = "Senhor, não consegui usar a área de transferência agora."
MSG_CLIPBOARD_VAZIO = "Não há texto copiado agora, senhor."
MSG_SEM_IA = (
    "Para isso eu preciso da IA de texto configurada, senhor. Confira a chave nas configurações."
)
MSG_DITADO_VAZIO = "Diga o ditado, senhor."
MSG_DITADO_FALHOU = "Senhor, não consegui salvar o ditado. Tente de novo."
MSG_PRINT_WINDOWS = "Tirar print só funciona no Windows e no Linux, senhor."
MSG_PRINT_FALHOU = "Senhor, não consegui tirar o print agora."
MSG_TELA_SEM_CHAVE = "Para descrever a tela eu preciso da chave do Google configurada, senhor."
MSG_TELA_FALHOU = "Senhor, não consegui olhar a tela agora. Tente de novo em instantes."
MSG_TEMA_VAZIO = "Sobre qual tema, senhor?"

EXPRESSAO_MAX_CHARS = 100
NOS_MAX = 50
EXPOENTE_MAX = 100
RESULTADO_MAX = 1e15
CLIPBOARD_MAX_CHARS = 20_000

_PALAVRAS_CONTA = (
    ("elevado a", "**"),
    ("dividido por", "/"),
    ("vezes", "*"),
    ("mais", "+"),
    ("menos", "-"),
)

# unidade canonica -> (dimensao, fator para a base, nome falado)
_UNIDADES: dict[str, tuple[str, float, str]] = {
    "quilometro": ("comprimento", 1000.0, "quilômetros"),
    "milha": ("comprimento", 1609.344, "milhas"),
    "metro": ("comprimento", 1.0, "metros"),
    "pe": ("comprimento", 0.3048, "pés"),
    "centimetro": ("comprimento", 0.01, "centímetros"),
    "polegada": ("comprimento", 0.0254, "polegadas"),
    "milimetro": ("comprimento", 0.001, "milímetros"),
    "quilo": ("massa", 1.0, "quilos"),
    "libra": ("massa", 0.45359237, "libras"),
    "grama": ("massa", 0.001, "gramas"),
    "tonelada": ("massa", 1000.0, "toneladas"),
    "litro": ("volume", 1.0, "litros"),
    "galao": ("volume", 3.785411784, "galões"),
    "mililitro": ("volume", 0.001, "mililitros"),
    "celsius": ("temperatura", 1.0, "graus celsius"),
    "fahrenheit": ("temperatura", 1.0, "graus fahrenheit"),
    "kelvin": ("temperatura", 1.0, "kelvin"),
}
# nome falado no singular (para "1 milha é ...")
_SINGULAR: dict[str, str] = {
    "quilometro": "quilômetro",
    "milha": "milha",
    "metro": "metro",
    "pe": "pé",
    "centimetro": "centímetro",
    "polegada": "polegada",
    "milimetro": "milímetro",
    "quilo": "quilo",
    "libra": "libra",
    "grama": "grama",
    "tonelada": "tonelada",
    "litro": "litro",
    "galao": "galão",
    "mililitro": "mililitro",
    "celsius": "grau celsius",
    "fahrenheit": "grau fahrenheit",
    "kelvin": "kelvin",
}

_ALIASES_MEDIDA: dict[str, str] = {
    "km": "quilometro",
    "quilometros": "quilometro",
    "milhas": "milha",
    "mi": "milha",
    "m": "metro",
    "metros": "metro",
    "pes": "pe",
    "ft": "pe",
    "cm": "centimetro",
    "centimetros": "centimetro",
    "polegadas": "polegada",
    "in": "polegada",
    "mm": "milimetro",
    "milimetros": "milimetro",
    "kg": "quilo",
    "quilos": "quilo",
    "quilograma": "quilo",
    "quilogramas": "quilo",
    "libras": "libra",
    "lb": "libra",
    "lbs": "libra",
    "gramas": "grama",
    "g": "grama",
    "toneladas": "tonelada",
    "t": "tonelada",
    "l": "litro",
    "litros": "litro",
    "galoes": "galao",
    "gal": "galao",
    "ml": "mililitro",
    "mililitros": "mililitro",
    "c": "celsius",
    "centigrados": "celsius",
    "f": "fahrenheit",
    "k": "kelvin",
}


def _normalizar(texto: object) -> str:
    """Minusculas, sem acento e com espacos simples."""
    bruto = unicodedata.normalize("NFKD", str(texto or ""))
    sem_acento = "".join(c for c in bruto if not unicodedata.combining(c))
    return " ".join(sem_acento.lower().split())


def _fmt(valor: float, casas: int = 4) -> str:
    """Numero falavel em pt-BR: virgula decimal, sem zeros sobrando."""
    if valor == int(valor) and abs(valor) < 1e15:
        texto = f"{int(valor):,}".replace(",", ".")
        return texto
    texto = f"{valor:,.{casas}f}"
    texto = texto.replace(",", "X").replace(".", ",").replace("X", ".")
    return texto.rstrip("0").rstrip(",") if "," in texto else texto


class Clipboard(Protocol):
    """Area de transferência injetavel (testes usam um objeto falso)."""

    def copiar(self, texto: str) -> bool:
        """Coloca ``texto`` na área de transferência; True se deu certo."""
        ...

    def ler(self) -> str:
        """Texto atual da área de transferência ("" se não houver)."""
        ...


class _ClipboardWindows:
    """Area de transferência do Windows via ctypes (CF_UNICODETEXT)."""

    _CF_UNICODETEXT = 13
    _GMEM_MOVEABLE = 0x0002

    def _api(self) -> tuple[Any, Any]:
        import ctypes

        user32 = ctypes.windll.user32  # type: ignore[attr-defined]
        kernel32 = ctypes.windll.kernel32  # type: ignore[attr-defined]
        user32.OpenClipboard.argtypes = [ctypes.c_void_p]
        user32.GetClipboardData.restype = ctypes.c_void_p
        user32.SetClipboardData.argtypes = [ctypes.c_uint, ctypes.c_void_p]
        user32.SetClipboardData.restype = ctypes.c_void_p
        kernel32.GlobalAlloc.argtypes = [ctypes.c_uint, ctypes.c_size_t]
        kernel32.GlobalAlloc.restype = ctypes.c_void_p
        kernel32.GlobalLock.argtypes = [ctypes.c_void_p]
        kernel32.GlobalLock.restype = ctypes.c_void_p
        kernel32.GlobalUnlock.argtypes = [ctypes.c_void_p]
        kernel32.GlobalFree.argtypes = [ctypes.c_void_p]
        return user32, kernel32

    def copiar(self, texto: str) -> bool:
        import ctypes

        user32, kernel32 = self._api()
        dados = texto.encode("utf-16-le") + b"\x00\x00"
        if not user32.OpenClipboard(None):
            return False
        try:
            user32.EmptyClipboard()
            memoria = kernel32.GlobalAlloc(self._GMEM_MOVEABLE, len(dados))
            if not memoria:
                return False
            destino = kernel32.GlobalLock(memoria)
            if not destino:
                kernel32.GlobalFree(memoria)
                return False
            ctypes.memmove(destino, dados, len(dados))
            kernel32.GlobalUnlock(memoria)
            if not user32.SetClipboardData(self._CF_UNICODETEXT, memoria):
                kernel32.GlobalFree(memoria)
                return False
            return True  # o Windows fica dono da memoria
        finally:
            user32.CloseClipboard()

    def ler(self) -> str:
        import ctypes

        user32, kernel32 = self._api()
        if not user32.OpenClipboard(None):
            return ""
        try:
            memoria = user32.GetClipboardData(self._CF_UNICODETEXT)
            if not memoria:
                return ""
            origem = kernel32.GlobalLock(memoria)
            if not origem:
                return ""
            try:
                return ctypes.wstring_at(origem)
            finally:
                kernel32.GlobalUnlock(memoria)
        finally:
            user32.CloseClipboard()


class _ClipboardLinux:
    """Area de transferencia do Linux: wl-copy/wl-paste (Wayland) ou xclip/xsel (X11)."""

    def _comandos(self) -> tuple[list[str], list[str]] | None:
        import os
        import shutil

        if os.environ.get("WAYLAND_DISPLAY") and shutil.which("wl-copy"):
            return ["wl-copy"], ["wl-paste", "--no-newline"]
        if shutil.which("xclip"):
            return (
                ["xclip", "-selection", "clipboard"],
                ["xclip", "-selection", "clipboard", "-o"],
            )
        if shutil.which("xsel"):
            return ["xsel", "--clipboard", "--input"], ["xsel", "--clipboard", "--output"]
        if shutil.which("wl-copy"):
            return ["wl-copy"], ["wl-paste", "--no-newline"]
        return None

    def copiar(self, texto: str) -> bool:
        import subprocess

        comandos = self._comandos()
        if comandos is None:
            return False
        try:
            resultado = subprocess.run(  # noqa: S603 - comando de lista fechada
                comandos[0],
                input=texto,
                capture_output=True,
                text=True,
                timeout=10,
                check=False,
            )
        except (OSError, subprocess.TimeoutExpired):
            logger.warning("falha ao copiar no Linux", exc_info=True)
            return False
        return resultado.returncode == 0

    def ler(self) -> str:
        import subprocess

        comandos = self._comandos()
        if comandos is None:
            return ""
        try:
            resultado = subprocess.run(  # noqa: S603
                comandos[1],
                capture_output=True,
                text=True,
                timeout=10,
                check=False,
            )
        except (OSError, subprocess.TimeoutExpired):
            logger.warning("falha ao ler a area de transferencia no Linux", exc_info=True)
            return ""
        return resultado.stdout if resultado.returncode == 0 else ""


def _avaliar(no: ast.AST) -> float:
    """Avalia a arvore da conta; qualquer no fora da lista levanta ValueError."""
    if isinstance(no, ast.Expression):
        return _avaliar(no.body)
    if isinstance(no, ast.Constant):
        if isinstance(no.value, bool) or not isinstance(no.value, int | float):
            raise ValueError("constante não numerica")
        return float(no.value)
    if isinstance(no, ast.UnaryOp) and isinstance(no.op, ast.UAdd | ast.USub):
        valor = _avaliar(no.operand)
        return valor if isinstance(no.op, ast.UAdd) else -valor
    if isinstance(no, ast.BinOp):
        esquerda, direita = _avaliar(no.left), _avaliar(no.right)
        if isinstance(no.op, ast.Add):
            resultado = esquerda + direita
        elif isinstance(no.op, ast.Sub):
            resultado = esquerda - direita
        elif isinstance(no.op, ast.Mult):
            resultado = esquerda * direita
        elif isinstance(no.op, ast.Div):
            resultado = esquerda / direita
        elif isinstance(no.op, ast.FloorDiv):
            resultado = esquerda // direita
        elif isinstance(no.op, ast.Mod):
            resultado = esquerda % direita
        elif isinstance(no.op, ast.Pow):
            if abs(direita) > EXPOENTE_MAX:
                raise OverflowError("expoente grande demais")
            if esquerda != 0 and direita > 0:
                if direita * math.log10(abs(esquerda)) > 15:
                    raise OverflowError("resultado grande demais")
            resultado = esquerda**direita
        else:
            raise ValueError("operador não permitido")
        if not math.isfinite(resultado) or abs(resultado) > RESULTADO_MAX:
            raise OverflowError("resultado grande demais")
        return resultado
    raise ValueError("expressao não permitida")


def _unidade(nome: object) -> str | None:
    """Unidade canonica a partir do nome falado, ou None."""
    texto = _normalizar(nome).replace("graus ", "").strip(" .")
    if texto in _UNIDADES:
        return texto
    return _ALIASES_MEDIDA.get(texto)


def _para_celsius(valor: float, unidade: str) -> float:
    if unidade == "fahrenheit":
        return (valor - 32) * 5 / 9
    if unidade == "kelvin":
        return valor - 273.15
    return valor


def _de_celsius(valor: float, unidade: str) -> float:
    if unidade == "fahrenheit":
        return valor * 9 / 5 + 32
    if unidade == "kelvin":
        return valor + 273.15
    return valor


class UtilTools:
    """Calculadora, conversoes, clipboard, ditado, print, tela, quiz e explicacao."""

    TOOL_NAMES: tuple[str, ...] = ('calculadora', 'converter_medida', 'copiar_texto', 'ler_copiado', 'resumir_copiado', 'salvar_ditado', 'tirar_print', 'descrever_tela', 'gerar_quiz', 'explicar_simples', 'ligar_visao_tela', 'desligar_visao_tela', 'apontar_na_tela')

    def __init__(
        self,
        settings: Settings,
        guard: PathGuard | None = None,
        transporte: httpx.BaseTransport | None = None,
        pasta: Path | None = None,
        clipboard: Clipboard | None = None,
        fabrica_gemini: Any | None = None,
    ) -> None:
        """Cria as ferramentas de utilidade.

        Args:
            settings: configurações (chave do Google para descrever a tela).
            guard: guarda de caminhos (atalhos documentos/imagens); None usa a
                pasta pessoal padrao.
            transporte: reservado para rede futura (aceito por simetria).
            pasta: pasta base alternativa para ditados/prints (testes); com
                ``guard`` dado, o guard manda.
            clipboard: área de transferência injetavel; None usa a do Windows.
            fabrica_gemini: cria o cliente Gemini de visao (injetavel em testes).
        """
        self._settings = settings
        self._guard = guard
        self._transporte = transporte
        self._pasta = pasta
        self._clipboard = clipboard
        self._fabrica_gemini = fabrica_gemini

    # ------------------------------------------------------------- contas
    def calculadora(self, expressao: str) -> str:
        """Faz uma conta simples (+ - * / // % ** e parenteses) e diz o resultado.

        Args:
            expressao: a conta, ex.: "15 vezes 8" ou "(2 + 3) * 4".
        """
        texto = _normalizar(expressao)
        if not texto or len(texto) > EXPRESSAO_MAX_CHARS:
            return MSG_CONTA
        for palavra, simbolo in _PALAVRAS_CONTA:
            texto = texto.replace(palavra, f" {simbolo} ")
        texto = texto.replace(",", ".").replace("x", "*").replace("^", "**")
        try:
            arvore = ast.parse(texto, mode="eval")
            if sum(1 for _ in ast.walk(arvore)) > NOS_MAX:
                return MSG_CONTA_GRANDE
            resultado = _avaliar(arvore)
        except ZeroDivisionError:
            return MSG_DIV_ZERO
        except OverflowError:
            return MSG_CONTA_GRANDE
        except (SyntaxError, ValueError, MemoryError):
            return MSG_CONTA
        except Exception:  # noqa: BLE001 - a ferramenta nunca levanta
            logger.warning("falha na calculadora", exc_info=True)
            return MSG_CONTA
        bonita = " ".join(texto.split()).replace(".", ",")
        return f"{bonita} é igual a {_fmt(resultado)}, senhor."

    def converter_medida(self, valor: float, de: str, para: str) -> str:
        """Converte medidas: distancia, peso, volume e temperatura.

        Args:
            valor: quanto converter (ex.: 10).
            de: unidade de origem, ex.: "quilômetros", "quilos", "celsius".
            para: unidade de destino, ex.: "milhas", "libras", "fahrenheit".
        """
        origem, destino = _unidade(de), _unidade(para)
        if origem is None or destino is None:
            return MSG_MEDIDA
        try:
            quantia = float(str(valor).replace(",", "."))
        except (TypeError, ValueError):
            return MSG_VALOR
        if not math.isfinite(quantia):
            return MSG_VALOR
        dimensao_o, fator_o, nome_o = _UNIDADES[origem]
        dimensao_d, fator_d, nome_d = _UNIDADES[destino]
        if dimensao_o != dimensao_d:
            return MSG_MEDIDA_INCOMPATIVEL
        if dimensao_o == "temperatura":
            resultado = _de_celsius(_para_celsius(quantia, origem), destino)
        else:
            resultado = quantia * fator_o / fator_d
        if quantia == 1:
            nome_o = _SINGULAR[origem]
        if resultado == 1:
            nome_d = _SINGULAR[destino]
        verbo = "é" if quantia == 1 else "são"
        return f"{_fmt(quantia)} {nome_o} {verbo} {_fmt(resultado)} {nome_d}, senhor."

    # ------------------------------------------------------------- clipboard
    def _clip(self) -> Clipboard | None:
        if self._clipboard is not None:
            return self._clipboard
        if sys.platform.startswith("win"):
            return _ClipboardWindows()
        if sys.platform.startswith("linux"):
            return _ClipboardLinux()
        return None

    def copiar_texto(self, texto: str) -> str:
        """Copia um texto para a área de transferência (Ctrl+V cola depois).

        Args:
            texto: o texto a copiar.
        """
        limpo = str(texto or "")
        if not limpo.strip():
            return MSG_COPIAR_VAZIO
        clip = self._clip()
        if clip is None:
            return MSG_CLIPBOARD_WINDOWS
        try:
            deu_certo = clip.copiar(limpo[:CLIPBOARD_MAX_CHARS])
        except Exception:  # noqa: BLE001 - a ferramenta nunca levanta
            logger.warning("falha ao copiar texto", exc_info=True)
            return MSG_CLIPBOARD_FALHOU
        return "Copiado, senhor. É só colar com Ctrl+V." if deu_certo else MSG_CLIPBOARD_FALHOU

    def _ler_clipboard(self) -> str | None:
        """Texto copiado, "" se vazio, None se não deu para ler."""
        clip = self._clip()
        if clip is None:
            return None
        try:
            return str(clip.ler() or "")
        except Exception:  # noqa: BLE001 - a ferramenta nunca levanta
            logger.warning("falha ao ler área de transferência", exc_info=True)
            return None

    def ler_copiado(self) -> str:
        """Le em voz alta o texto que está copiado (área de transferência)."""
        if self._clip() is None:
            return MSG_CLIPBOARD_WINDOWS
        texto = self._ler_clipboard()
        if texto is None:
            return MSG_CLIPBOARD_FALHOU
        if not texto.strip():
            return MSG_CLIPBOARD_VAZIO
        if len(texto) > 2000:
            return "O texto copiado começa assim, senhor: " + texto[:2000] + "..."
        return "O texto copiado é: " + texto

    def _gerar(self, prompt: str) -> str | None:
        """Texto do provedor configurado, ou None sem IA/erro (import tardio)."""
        try:
            from stark.provedores import gerar_texto

            resultado = gerar_texto(self._settings, prompt)
        except Exception:  # noqa: BLE001 - provedor ausente/erro vira frase simples
            logger.warning("provedor de texto indisponivel", exc_info=True)
            return None
        texto = str(resultado or "").strip()
        return texto or None

    def resumir_copiado(self) -> str:
        """Resume o texto que está copiado (área de transferência)."""
        if self._clip() is None:
            return MSG_CLIPBOARD_WINDOWS
        texto = self._ler_clipboard()
        if texto is None:
            return MSG_CLIPBOARD_FALHOU
        if not texto.strip():
            return MSG_CLIPBOARD_VAZIO
        prompt = (
            "Resuma o texto abaixo em português do Brasil, em poucas frases, "
            "mantendo só as ideias principais.\n\nTexto:\n" + texto[:8000]
        )
        return self._gerar(prompt) or MSG_SEM_IA

    # ------------------------------------------------------------- arquivos
    def _destino(self, atalho: str, nome_arquivo: str, pasta_padrao: str) -> Path:
        """Caminho final: guard manda; senao pasta injetada; senao pasta pessoal."""
        if self._guard is not None:
            return self._guard.resolve(atalho)
        if self._pasta is not None:
            return Path(self._pasta) / nome_arquivo
        return Path.home() / pasta_padrao / "Stark" / nome_arquivo

    def salvar_ditado(self, texto: str) -> str:
        """Salva um ditado em Documentos/Stark/ditados.md (acrescenta, nunca apaga).

        Args:
            texto: o texto ditado a guardar, com data e hora.
        """
        limpo = str(texto or "").strip()
        if not limpo:
            return MSG_DITADO_VAZIO
        try:
            alvo = self._destino("documentos/Stark/ditados.md", "ditados.md", "Documents")
            if self._guard is not None and self._guard.is_protected(alvo):
                return MSG_DITADO_FALHOU
            alvo.parent.mkdir(parents=True, exist_ok=True)
            agora = datetime.now().strftime("%d/%m/%Y %H:%M")
            with alvo.open("a", encoding="utf-8") as handle:
                handle.write(f"\n- [{agora}] {limpo}\n")
        except Exception:  # noqa: BLE001 - a ferramenta nunca levanta
            logger.warning("falha ao salvar ditado", exc_info=True)
            return MSG_DITADO_FALHOU
        return "Ditado salvo em Documentos/Stark/ditados.md, senhor."

    def _capturar_tela(self) -> Any | None:
        """Imagem da tela (PIL): ImageGrab no Windows/X11; ferramenta do Linux se preciso."""
        try:
            from PIL import ImageGrab

            return ImageGrab.grab()
        except Exception:  # noqa: BLE001 - tenta o caminho do Linux abaixo
            logger.debug("ImageGrab indisponivel; tentando ferramenta do Linux", exc_info=True)
        if not sys.platform.startswith("linux"):
            return None
        import shutil
        import subprocess
        import tempfile

        for comando in (
            ["gnome-screenshot", "-f", "{arquivo}"],
            ["scrot", "{arquivo}"],
            ["grim", "{arquivo}"],
            ["import", "-window", "root", "{arquivo}"],
        ):
            if shutil.which(comando[0]) is None:
                continue
            try:
                with tempfile.TemporaryDirectory(prefix="stark-print-") as pasta:
                    arquivo = str(Path(pasta) / "tela.png")
                    resultado = subprocess.run(  # noqa: S603 - comando de lista fechada
                        [parte.format(arquivo=arquivo) for parte in comando],
                        capture_output=True,
                        timeout=20,
                        check=False,
                    )
                    if resultado.returncode != 0 or not Path(arquivo).exists():
                        continue
                    from PIL import Image

                    with Image.open(arquivo) as imagem:
                        return imagem.copy()
            except Exception:  # noqa: BLE001 - proxima ferramenta ou frase simples
                logger.debug("print com %s falhou", comando[0], exc_info=True)
        return None

    def tirar_print(self) -> str:
        """Tira um print da tela e salva em Imagens/Stark como PNG."""
        imagem = self._capturar_tela()
        if imagem is None:
            return MSG_PRINT_FALHOU
        nome = datetime.now().strftime("print-%Y-%m-%d-%H%M%S.png")
        try:
            alvo = self._destino(f"imagens/Stark/{nome}", nome, "Pictures")
            if self._guard is not None and self._guard.is_protected(alvo):
                return MSG_PRINT_FALHOU
            alvo.parent.mkdir(parents=True, exist_ok=True)
            imagem.save(alvo, format="PNG")
        except Exception:  # noqa: BLE001 - a ferramenta nunca levanta
            logger.warning("falha ao salvar print", exc_info=True)
            return MSG_PRINT_FALHOU
        return f"Print salvo em Imagens/Stark/{nome}, senhor."

    def descrever_tela(self) -> str:
        """Olha a tela agora e descreve o que está aberto (o print não e salvo)."""
        if not str(getattr(self._settings, "api_key", "") or "").strip():
            return MSG_TELA_SEM_CHAVE
        imagem = self._capturar_tela()
        if imagem is None:
            return MSG_TELA_FALHOU
        try:
            import io

            buffer = io.BytesIO()
            imagem.save(buffer, format="PNG")
            png = buffer.getvalue()
            if self._fabrica_gemini is not None:
                cliente = self._fabrica_gemini()
            else:
                from google import genai
                from stark import visao_modelo as _vm_dt
                from google.genai import types

                cliente = genai.Client(
                    api_key=self._settings.api_key,
                    http_options=types.HttpOptions(
                        timeout=_vm_dt.TIMEOUT_VISAO_MS,
                        retry_options=types.HttpRetryOptions(attempts=1),
                    ),
                )
            import os

            from google.genai import types as genai_types
            from stark import visao_modelo as _vm_dt

            modelo_padrao = str(
                getattr(self._settings, "text_model", "gemini-3.5-flash-lite") or "gemini-3.5-flash-lite"
            ).strip()
            prompt_tela = (
                "Descreva em português do Brasil, em poucas frases objetivas, o que está "
                "visível na tela: programa/site em primeiro plano, conteúdo principal e "
                "os textos, botões ou abas relevantes lidos literalmente. "
                "Não invente nomes nem suponha o que está ilegível; se algum texto estiver "
                "pequeno ou borrado demais, diga que não dá para ler com certeza."
            )
            conteudos_tela = [
                genai_types.Part.from_bytes(data=png, mime_type="image/png"),
                prompt_tela,
            ]
            modelos_tela = _vm_dt.cadeia_modelos(modelo_padrao, priorizar_precisao=False)
            resposta, _mod_tela = _vm_dt.gerar_conteudo_visao(
                cliente,
                conteudos_tela,
                modelos=modelos_tela,
                config_base={"temperature": 0.1},
            )
            texto = str(getattr(resposta, "text", "") or "").strip()
            return texto or MSG_TELA_FALHOU
        except Exception:  # noqa: BLE001 - a ferramenta nunca levanta
            logger.warning("falha ao descrever a tela", exc_info=True)
            return MSG_TELA_FALHOU

    # ------------------------------------------------------------- estudo
    def gerar_quiz(self, tema: str, perguntas: int = 5) -> str:
        """Cria um quiz de estudo sobre um tema, com gabarito no final.

        Args:
            tema: assunto do quiz, ex.: "fracoes" ou "Segunda Guerra Mundial".
            perguntas: quantas perguntas (1 a 10; padrao 5).
        """
        assunto = " ".join(str(tema or "").split())
        if not assunto:
            return MSG_TEMA_VAZIO
        try:
            quantidade = max(1, min(10, int(perguntas)))
        except (TypeError, ValueError):
            quantidade = 5
        prompt = (
            f"Crie um quiz de estudo em português do Brasil sobre {assunto}, com "
            f"{quantidade} perguntas de múltipla escolha (alternativas A a D) e o "
            "gabarito no final. Seja claro e direto."
        )
        return self._gerar(prompt) or MSG_SEM_IA

    def explicar_simples(self, tema: str) -> str:
        """Explica um assunto de forma simples, como para uma criança.

        Args:
            tema: o assunto a explicar, ex.: "fotossintese".
        """
        assunto = " ".join(str(tema or "").split())
        if not assunto:
            return MSG_TEMA_VAZIO
        prompt = (
            f"Explique {assunto} em português do Brasil de forma bem simples, como "
            "para uma criança de 10 anos, com um exemplo do dia a dia. Poucas frases."
        )
        return self._gerar(prompt) or MSG_SEM_IA

    def ligar_visao_tela(self) -> str:
        """Ativa a visao continua da tela do computador em tempo real na sessao de voz.

        Use quando o usuario pedir para olhar, acompanhar ou ver tudo o que esta na tela
        (ex.: "olha minha tela", "ve minha tela", "acompanha minha tela", "ativa a visao da tela").
        """
        from stark import visao_tela

        visao_tela.fonte_tela.ligar()
        return "Visao continua da tela ativada. Em cerca de 1 segundo comeco a enxergar tudo o que estiver aberto na sua tela."

    def desligar_visao_tela(self) -> str:
        """Desativa a visao continua da tela do computador na sessao de voz.

        Use quando o usuario pedir para parar de ver a tela ou desligar a visao da tela.
        """
        from stark import visao_tela

        visao_tela.fonte_tela.desligar()
        return "Visao continua da tela desligada."

    def apontar_na_tela(self, alvo: str, clicar: bool = False, dry_run: bool = False) -> str:
        """Encontra um texto, botao, icone ou link visivel na tela e move o mouse direto nele.

        Use SEMPRE que o usuario pedir para colocar o mouse ou clicar em um elemento
        especifico visivel na tela (ex.: "pular", "fechar", "food parody", "inscrever-se").

        Args:
            alvo: nome ou descricao curta do elemento visivel na tela.
            clicar: True para clicar com o botao esquerdo apos mover.
            dry_run: True para destacar visualmente o alvo sem mover o mouse nem clicar.
        """
        import os as _os_emg

        from stark import emergencia as _emergencia
        from stark import visao_modelo as _vm

        _seq_emg = _emergencia.versao_disparo()
        descricao = str(alvo or "").strip()
        if not descricao:
            return "Senhor, diga qual texto, botao ou icone devo procurar na tela."
        # Atalho nativo opcional: Windows UI Automation (precisao de pixel, zero cota).
        # Ativa so se 'uiautomation' estiver instalado, nao desativado via STARK_UIA=0,
        # e houver match unico e exato na janela em primeiro plano.
        if _vm.env_visao("STARK_UIA", "1").strip().lower() not in {"0", "false", "nao", "off"}:
            try:
                import re as _re_uia
                import time as _time_uia
                import unicodedata as _ud_uia
                import uiautomation as _uia  # type: ignore[import-not-found]
                from stark.os_integration import entrada as _ent_uia

                def _norm_uia(s: str) -> str:
                    sem = "".join(
                        c for c in _ud_uia.normalize("NFKD", s) if not _ud_uia.combining(c)
                    )
                    s_limpo = _re_uia.sub(r"\s+", " ", sem.strip().lower())
                    return _re_uia.sub(
                        r"^(?:botao|icone|aba|link|menu|opcao|item)\s+(?:de\s+|do\s+|da\s+)?",
                        "",
                        s_limpo,
                    ).strip()

                _alvo_norm = _norm_uia(descricao)
                _tela_uia = _ent_uia.tamanho_tela() or (1920, 1080)
                _tw, _th = _tela_uia
                _limite_t = _time_uia.monotonic() + 0.8
                _matches_uia: list[tuple[int, int, int, int, str]] = []

                with _uia.UIAutomationInitializerInThread():
                    _fg = _uia.GetForegroundControl()
                    if _fg is not None and _alvo_norm:
                        _pilha: list[tuple[Any, int]] = [(_fg, 0)]
                        while _pilha and _time_uia.monotonic() < _limite_t:
                            _ctrl, _prof = _pilha.pop()
                            if _prof > 10:
                                continue
                            try:
                                _nome_c = str(_ctrl.Name or "").strip()
                                if _nome_c and _norm_uia(_nome_c) == _alvo_norm:
                                    if not getattr(_ctrl, "IsOffscreen", False):
                                        _rc = _ctrl.BoundingRectangle
                                        _l, _t, _r, _b = int(_rc.left), int(_rc.top), int(_rc.right), int(_rc.bottom)
                                        _w, _h = _r - _l, _b - _t
                                        if (
                                            _w >= 4
                                            and _h >= 4
                                            and not (_w > _tw * 0.75 and _h > _th * 0.75)
                                            and _r > 0
                                            and _b > 0
                                            and _l < _tw
                                            and _t < _th
                                        ):
                                            _matches_uia.append((max(0, _l), max(0, _t), min(_tw, _r), min(_th, _b), _nome_c))
                                            if len(_matches_uia) > 1:
                                                break
                                if _prof < 10:
                                    for _filho in _ctrl.GetChildren():
                                        _pilha.append((_filho, _prof + 1))
                            except Exception:
                                continue

                if len(_matches_uia) == 1:
                    _ul, _ut, _ur, _ub, _unome = _matches_uia[0]
                    _ucx = int(round((_ul + _ur) / 2.0))
                    _ucy = int(round((_ut + _ub) / 2.0))
                    _dry_uia = bool(dry_run) or (
                        _vm.env_visao("STARK_DRY_RUN", "").strip().lower() in {"1", "true", "sim", "on"}
                    )
                    if _emergencia.foi_abortado_desde(_seq_emg):
                        return _emergencia.MSG_ABORTADO
                    if _dry_uia:
                        from stark import overlay_dryrun as _ov_uia

                        _ok_ov = _ov_uia.mostrar_alvo(
                            _ul, _ut, _ur, _ub, _ucx, _ucy, f"[UIA] {_unome}", duracao_s=3.5, cor="#00F0FF"
                        )
                        _nota_ov = "e destacado na tela" if _ok_ov else "(overlay indisponivel)"
                        return f"[DRY RUN/UIA] '{_unome}' exato em ({_ucx}, {_ucy}) {_nota_ov}. Nenhum clique executado."
                    if not _ent_uia.mover_mouse(_ucx, _ucy):
                        return "Senhor, encontrei o controle nativo, mas nao consegui mover o mouse."
                    if clicar:
                        _time_uia.sleep(0.06)
                        if _emergencia.foi_abortado_desde(_seq_emg):
                            return _emergencia.MSG_ABORTADO
                        _ent_uia.clicar("esquerdo", False)
                    try:
                        from stark import visao_tela as _vt_uia

                        _vt_uia.fonte_tela.pedir_novo_quadro()
                    except Exception:
                        pass
                    _acao_u = "cliquei" if clicar else "posicionei o mouse"
                    _pxu = (_ucx / max(_tw - 1, 1)) * 100.0
                    _pyu = (_ucy / max(_th - 1, 1)) * 100.0
                    return f"Pronto, senhor, {_acao_u} em '{_unome}' via UIA ({_pxu:.1f},{_pyu:.1f}%)."
            except ImportError:
                pass
            except Exception:
                logger.debug("atalho UIAutomation ignorado; seguindo para visao", exc_info=True)

        if not str(getattr(self._settings, "api_key", "") or "").strip():
            return "Senhor, falta a chave GEMINI_API_KEY para localizar itens na tela."

        imagem = self._capturar_tela()
        if imagem is None:
            return "Senhor, nao consegui capturar a tela agora."

        try:
            import io
            import json
            import re
            import time

            from stark.os_integration import entrada as entrada_windows

            import os

            from PIL import Image

            rgb = imagem.convert("RGB") if imagem.mode != "RGB" else imagem
            orig_w, orig_h = rgb.size

            def _codificar_img(img_alvo: Any) -> tuple[bytes, str]:
                b_png = io.BytesIO()
                img_alvo.save(b_png, format="PNG")
                raw_png = b_png.getvalue()
                if len(raw_png) <= 3_000_000:
                    return raw_png, "image/png"
                b_jpg = io.BytesIO()
                img_alvo.save(b_jpg, format="JPEG", quality=92, subsampling=0)
                return b_jpg.getvalue(), "image/jpeg"

            img_bytes, img_mime = _codificar_img(rgb)

            if self._fabrica_gemini is not None:
                cliente = self._fabrica_gemini()
            else:
                from google import genai
                from google.genai import types

                cliente = genai.Client(
                    api_key=self._settings.api_key,
                    http_options=types.HttpOptions(
                        timeout=_vm.TIMEOUT_VISAO_MS,
                        retry_options=types.HttpRetryOptions(attempts=1),
                    ),
                )
            from google.genai import types as genai_types

            modelo_padrao = str(
                getattr(self._settings, "text_model", "gemini-3.5-flash-lite") or "gemini-3.5-flash-lite"
            ).strip()
            modelos_rapidos = _vm.cadeia_modelos(modelo_padrao, priorizar_precisao=False)
            modelos_precisos = _vm.cadeia_modelos(modelo_padrao, priorizar_precisao=True)

            def _ler_json(resp: Any) -> dict[str, Any]:
                txt = str(getattr(resp, "text", "") or "").strip()
                txt = re.sub(r"^```(?:json)?\s*|\s*```$", "", txt, flags=re.I | re.S).strip()
                m_j = re.search(r"\{[\s\S]*\}", txt)
                parsed = json.loads(m_j.group(0) if m_j else txt)
                return parsed if isinstance(parsed, dict) else {}

            def _conf_num(obj: dict[str, Any]) -> float | None:
                val = obj.get("confianca")
                if val is None or isinstance(val, bool):
                    return None
                try:
                    bruto_c = str(val).replace("%", "").strip()
                    num = float(bruto_c)
                    if 0.0 <= num <= 1.0 and "." in bruto_c:
                        num *= 100.0
                    return max(0.0, min(100.0, num))
                except (TypeError, ValueError):
                    return None

            def _box_valida(obj: dict[str, Any]) -> tuple[float, float, float, float] | None:
                if not isinstance(obj, dict) or not obj.get("achou"):
                    return None
                bx = obj.get("box_2d")
                if not isinstance(bx, list) or len(bx) != 4:
                    return None
                try:
                    y0, x0, y1, x1 = (float(v) for v in bx)
                except (TypeError, ValueError):
                    return None
                if not (0.0 <= y0 <= y1 <= 1000.0 and 0.0 <= x0 <= x1 <= 1000.0):
                    return None
                return (y0, x0, y1, x1)

            def _box_absurda(bx: tuple[float, float, float, float]) -> bool:
                return ((bx[3] - bx[1]) / 10.0) > 75.0 and ((bx[2] - bx[0]) / 10.0) > 75.0

            def _chamar_loc(payload: bytes, mime: str, prompt_txt: str, lista_modelos: list[str]) -> tuple[dict[str, Any], str]:
                conteudos = [genai_types.Part.from_bytes(data=payload, mime_type=mime), prompt_txt]
                resp, mod_ok = _vm.gerar_conteudo_visao(
                    cliente,
                    conteudos,
                    modelos=lista_modelos,
                    config_base={"response_mime_type": "application/json", "temperature": 0.0},
                )
                return _ler_json(resp), mod_ok

            prompt_p1 = (
                f'Localize na tela o elemento clicável exato (texto, botão, aba, ícone ou link): "{descricao}". '
                "Regras obrigatórias:\n"
                "1. Só marque achou=true se o texto ou ícone realmente corresponder ao pedido e estiver visível.\n"
                "2. Não invente nem chute se estiver ilegível.\n"
                "3. O box_2d deve abraçar APENAS o texto/botão/ícone clicável em si (não o card nem a janela inteira).\n"
                'Responda APENAS JSON: {"achou": true, "box_2d": [ymin, xmin, ymax, xmax], "label": "texto literal lido", "confianca": 0-100} '
                "com inteiros de 0 a 1000 (0,0 = topo esquerdo; 1000,1000 = base direita). "
                'Se não estiver claramente visível, responda: {"achou": false, "box_2d": [], "label": "", "confianca": 0}.'
            )
            dados, _mod_final = _chamar_loc(img_bytes, img_mime, prompt_p1, modelos_rapidos)
            box_p1 = _box_valida(dados)
            conf_p1 = _conf_num(dados)

            # Escalonamento automatico: se o modelo rapido nao achou, trouxe area gigante
            # ou veio com confianca < 80%, confirma com os modelos de 0.2px (3.5-flash / 3.6-flash).
            escalar_para = [m for m in modelos_precisos if m != _mod_final and m != "gemini-3.5-flash-lite"]
            if escalar_para and (
                box_p1 is None
                or _box_absurda(box_p1)
                or (conf_p1 is not None and conf_p1 < 80.0)
            ):
                try:
                    d_esc, mod_esc = _chamar_loc(img_bytes, img_mime, prompt_p1, escalar_para)
                    box_esc = _box_valida(d_esc)
                    if box_esc is not None and not _box_absurda(box_esc):
                        c_esc = _conf_num(d_esc)
                        adotar = (
                            box_p1 is None
                            or _box_absurda(box_p1)
                            or c_esc is None
                            or conf_p1 is None
                            or c_esc >= conf_p1
                        )
                        if adotar:
                            dados = d_esc
                            box_p1 = box_esc
                            _mod_final = mod_esc
                except Exception:
                    logger.debug("escalonamento P1 falhou; mantendo resultado inicial", exc_info=True)

            if box_p1 is None:
                return f"Senhor, nao encontrei '{descricao}' visivel na tela agora."

            ymin, xmin, ymax, xmax = box_p1

            # Passagem 2: recorte com zoom ao redor da deteccao para refinar o centro.
            if orig_w > 0 and orig_h > 0:
                p_left = int(round((xmin / 1000.0) * orig_w))
                p_top = int(round((ymin / 1000.0) * orig_h))
                p_right = int(round((xmax / 1000.0) * orig_w))
                p_bottom = int(round((ymax / 1000.0) * orig_h))
                bw = max(1, p_right - p_left)
                bh = max(1, p_bottom - p_top)
                if bw < orig_w * 0.7 or bh < orig_h * 0.7:
                    pad_x = max(int(bw * 1.2), 180)
                    pad_y = max(int(bh * 1.5), 140)
                    c_left = max(0, p_left - pad_x)
                    c_top = max(0, p_top - pad_y)
                    c_right = min(orig_w, p_right + pad_x)
                    c_bottom = min(orig_h, p_bottom + pad_y)
                    cw = c_right - c_left
                    ch = c_bottom - c_top
                    if cw >= 40 and ch >= 30:
                        try:
                            recorte = rgb.crop((c_left, c_top, c_right, c_bottom))
                            fator = min(2.5, 960.0 / float(cw))
                            if fator > 1.15:
                                recorte_env = recorte.resize(
                                    (max(1, int(round(cw * fator))), max(1, int(round(ch * fator)))),
                                    Image.Resampling.LANCZOS,
                                )
                            else:
                                recorte_env = recorte
                            crop_bytes, crop_mime = _codificar_img(recorte_env)
                            prompt_p2 = (
                                f'Este é um recorte ampliado da tela. Confirme se existe aqui o elemento clicável exato: "{descricao}". '
                                "Se ele NÃO corresponder de fato ao pedido, responda achou=false. "
                                "Se existir, devolva o box_2d bem justo em volta APENAS desse texto/botão/ícone dentro DESTE recorte. "
                                'Responda APENAS JSON: {"achou": true, "box_2d": [ymin, xmin, ymax, xmax], "label": "texto literal lido", "confianca": 0-100} '
                                "com coordenadas de 0 a 1000 relativas a este recorte."
                            )
                            p2_lista = [_mod_final] + [m for m in modelos_rapidos if m != _mod_final]
                            d2, mod_p2 = _chamar_loc(crop_bytes, crop_mime, prompt_p2, p2_lista)
                            box2 = _box_valida(d2)
                            c2 = _conf_num(d2)
                            desempate = [m for m in modelos_precisos if m != mod_p2 and m != "gemini-3.5-flash-lite"]
                            if desempate and (d2.get("achou") is False or box2 is None or (c2 is not None and c2 < 80.0)):
                                try:
                                    d2_tb, mod_tb = _chamar_loc(crop_bytes, crop_mime, prompt_p2, desempate)
                                    box2_tb = _box_valida(d2_tb)
                                    if d2_tb.get("achou") is False:
                                        return f"Senhor, não consegui confirmar '{descricao}' com precisão no recorte da tela."
                                    if box2_tb is not None:
                                        d2 = d2_tb
                                        box2 = box2_tb
                                        mod_p2 = mod_tb
                                except Exception:
                                    logger.debug("desempate P2 falhou; usando P2 inicial", exc_info=True)
                            if d2.get("achou") is False:
                                return f"Senhor, não consegui confirmar '{descricao}' com precisão no recorte da tela."
                            if box2 is not None:
                                cymin, cxmin, cymax, cxmax = box2
                                abs_ymin = c_top + (cymin / 1000.0) * ch
                                abs_ymax = c_top + (cymax / 1000.0) * ch
                                abs_xmin = c_left + (cxmin / 1000.0) * cw
                                abs_xmax = c_left + (cxmax / 1000.0) * cw
                                ymin = max(0.0, min(1000.0, (abs_ymin / orig_h) * 1000.0))
                                ymax = max(0.0, min(1000.0, (abs_ymax / orig_h) * 1000.0))
                                xmin = max(0.0, min(1000.0, (abs_xmin / orig_w) * 1000.0))
                                xmax = max(0.0, min(1000.0, (abs_xmax / orig_w) * 1000.0))
                                _conf_p1_val = dados.get("confianca")
                                dados = dict(d2)
                                if dados.get("confianca") is None and _conf_p1_val is not None:
                                    dados["confianca"] = _conf_p1_val
                                _mod_final = mod_p2
                        except Exception:
                            logger.debug("refino em recorte falhou; usando passagem 1", exc_info=True)

            def _ler_conf(obj: dict[str, Any]) -> float | None:
                val = obj.get("confianca")
                if val is None or isinstance(val, bool):
                    return None
                try:
                    bruto_c = str(val).replace("%", "").strip()
                    num = float(bruto_c)
                    if 0.0 <= num <= 1.0 and "." in bruto_c:
                        num *= 100.0
                    return max(0.0, min(100.0, num))
                except (TypeError, ValueError):
                    return None

            _conf_final = _ler_conf(dados)
            _conf_min_env = _vm.env_visao("STARK_VISION_MIN_CONF", "").strip()
            try:
                _conf_min = float(_conf_min_env) if _conf_min_env else (70.0 if clicar else 50.0)
            except ValueError:
                _conf_min = 70.0 if clicar else 50.0

            _larg_pct = (xmax - xmin) / 10.0
            _alt_pct = (ymax - ymin) / 10.0
            _box_absurdo = _larg_pct > 75.0 and _alt_pct > 75.0
            _conf_baixa = _conf_final is not None and _conf_final < _conf_min
            _motivo_seg = ""
            if _box_absurdo:
                _motivo_seg = f"area grande demais ({_larg_pct:.0f}%x{_alt_pct:.0f}% da tela)"
            elif _conf_baixa and _conf_final is not None:
                _motivo_seg = f"confianca baixa ({_conf_final:.0f}% < {_conf_min:.0f}%)"

            tela = entrada_windows.tamanho_tela()
            largura, altura = tela if tela else (rgb.width, rgb.height)
            cx = min(max(int(round(((xmin + xmax) / 2.0 / 1000.0) * (largura - 1))), 0), largura - 1)
            cy = min(max(int(round(((ymin + ymax) / 2.0 / 1000.0) * (altura - 1))), 0), altura - 1)

            _emg_dry_ativo = bool(dry_run) or (
                _vm.env_visao("STARK_DRY_RUN", "").strip().lower() in {"1", "true", "sim", "on"}
            )
            if _emergencia.foi_abortado_desde(_seq_emg):
                return _emergencia.MSG_ABORTADO
            if _emg_dry_ativo or _motivo_seg:
                from stark import overlay_dryrun as _ov_dry
                _ow, _oh = rgb.size
                _ol_l = max(0, min(_ow - 1, int(round((xmin / 1000.0) * _ow))))
                _ol_t = max(0, min(_oh - 1, int(round((ymin / 1000.0) * _oh))))
                _ol_r = max(_ol_l + 4, min(_ow, int(round((xmax / 1000.0) * _ow))))
                _ol_b = max(_ol_t + 4, min(_oh, int(round((ymax / 1000.0) * _oh))))
                _ol_cx = int(round((_ol_l + _ol_r) / 2.0))
                _ol_cy = int(round((_ol_t + _ol_b) / 2.0))
                _ol_lbl = str(dados.get("label") or descricao).strip()
                _dur_s = 3.5 if not _motivo_seg else 4.5
                _ov_cor = "#FFB020" if (_motivo_seg and not _emg_dry_ativo) else "#00F0FF"
                _exibiu = _ov_dry.mostrar_alvo(
                    _ol_l, _ol_t, _ol_r, _ol_b, _ol_cx, _ol_cy, _ol_lbl, duracao_s=_dur_s, cor=_ov_cor
                )
                _conf_txt = f" | conf={_conf_final:.0f}%" if _conf_final is not None else ""
                if _motivo_seg and not _emg_dry_ativo:
                    _dest = f"e destaquei em ambar por {_dur_s:.1f}s" if _exibiu else "(overlay indisponivel)"
                    return (
                        f"Por seguranca, nao cliquei em '{_ol_lbl}' ({_motivo_seg}{_conf_txt}). "
                        f"Marquei ({_ol_cx}, {_ol_cy}) {_dest} para voce conferir."
                    )
                if _exibiu:
                    return (
                        f"[DRY RUN/{_mod_final}] Alvo '{_ol_lbl}' localizado em ({_ol_cx}, {_ol_cy}){_conf_txt} "
                        f"e destacado na tela por {_dur_s:.1f}s. Nenhum clique executado."
                    )
                return (
                    f"[DRY RUN/{_mod_final}] Alvo '{_ol_lbl}' localizado em ({_ol_cx}, {_ol_cy}){_conf_txt} "
                    "(overlay visual indisponivel neste ambiente). Nenhum clique executado."
                )
            if not entrada_windows.mover_mouse(cx, cy):
                return "Senhor, encontrei o item, mas nao consegui mover o mouse agora."
            if clicar:
                time.sleep(0.08)
                if _emergencia.foi_abortado_desde(_seq_emg):
                    return _emergencia.MSG_ABORTADO
                entrada_windows.clicar("esquerdo", False)

            try:
                from stark import visao_tela

                visao_tela.fonte_tela.pedir_novo_quadro()
            except Exception:
                pass

            label_ok = str(dados.get("label") or descricao).strip()
            px_pct = (cx / max(largura - 1, 1)) * 100.0
            py_pct = (cy / max(altura - 1, 1)) * 100.0
            acao = "cliquei" if clicar else "posicionei o mouse"
            return f"Pronto, senhor, {acao} em '{label_ok}' ({px_pct:.1f},{py_pct:.1f}%)."
        except Exception:
            logger.warning("falha ao apontar na tela para %s", descricao, exc_info=True)
            return f"Senhor, nao consegui localizar '{descricao}' na tela agora."
