"""Visao continua da tela do computador para a sessao de voz ao vivo."""
from __future__ import annotations

import ctypes
import hashlib
import io
import logging
import os
import sys
import threading
import time

logger = logging.getLogger(__name__)

# Sempre ativa por padrao; defina STARK_VISAO_SEMPRE_ATIVA=0 no .env para iniciar desligada.
from stark.visao_modelo import env_visao as _env_visao

INICIAR_LIGADA = _env_visao("STARK_VISAO_SEMPRE_ATIVA", "1").lower() not in {"0", "false", "nao", "off"}

# False = monitor principal (texto mais nitido). Troque para True se usar 2+ monitores.
TODOS_MONITORES = False

# Anotacoes desenhadas APENAS na imagem enviada ao Stark (sua tela real nao muda).
DESENHAR_GRADE = True
DESENHAR_CURSOR = True

# 1920px = nitidez 1:1 em monitor Full HD (menus e botoes pequenos sem borrao).
LARGURA_MAX_PX = 1920
QUALIDADE_JPEG = 90
# 0 = chroma 4:4:4 (evita borrao em texto colorido fino sobre fundo escuro).
JPEG_SUBSAMPLING = 0
INTERVALO_MIN_S = 1.0
REENVIO_ESTATICO_S = 8.0

TELA_LIGADA_NOTICE = (
    "(Aviso do sistema: a visao da tela do computador foi ligada. "
    "Voce agora recebe imagens em tempo real da tela com uma grade discreta de 0 a 100 "
    "(X da esquerda para a direita, Y de cima para baixo) e uma mira vermelha com contorno "
    "branco indicando onde o ponteiro do mouse esta agora. "
    "Para levar o mouse ou clicar em um texto, botao ou icone visivel, prefira a ferramenta "
    "apontar_na_tela(alvo, clicar=...). Se usar mover_mouse('x,y'), leia a grade 0-100 "
    "e confira a mira vermelha na proxima imagem antes de clicar.)"
)
TELA_DESLIGADA_NOTICE = (
    "(Aviso do sistema: a visao da tela do computador foi desligada. "
    "Voce nao recebe mais imagens em tempo real da tela ate ser ligada novamente.)"
)


class _Point(ctypes.Structure):
    _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]


def _posicao_cursor() -> tuple[int, int] | None:
    if sys.platform != "win32":
        return None
    try:
        pt = _Point()
        if ctypes.windll.user32.GetCursorPos(ctypes.byref(pt)):
            return (int(pt.x), int(pt.y))
    except Exception:
        logger.debug("falha ao ler GetCursorPos", exc_info=True)
    return None


def _origem_tela() -> tuple[int, int]:
    if sys.platform != "win32" or not TODOS_MONITORES:
        return (0, 0)
    try:
        u32 = ctypes.windll.user32
        return (int(u32.GetSystemMetrics(76)), int(u32.GetSystemMetrics(77)))
    except Exception:
        return (0, 0)


def _carregar_fonte(tamanho: int):
    from PIL import ImageFont

    try:
        return ImageFont.load_default(size=tamanho)
    except TypeError:
        return ImageFont.load_default()


def _anotar_imagem(
    img,
    cursor_xy: tuple[int, int] | None,
    orig_w: int,
    orig_h: int,
):
    from PIL import Image, ImageDraw

    if not DESENHAR_GRADE and not (DESENHAR_CURSOR and cursor_xy is not None):
        return img

    base = img.convert("RGBA")
    overlay = Image.new("RGBA", base.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)
    w, h = base.size

    if DESENHAR_GRADE:
        fonte_grade = _carregar_fonte(14)
        for p in range(10, 100, 10):
            cor_linha = (0, 220, 255, 85) if p == 50 else (0, 220, 255, 48)
            gx = int(round(w * (p / 100.0)))
            gy = int(round(h * (p / 100.0)))
            draw.line([(gx, 0), (gx, h)], fill=cor_linha, width=1)
            draw.line([(0, gy), (w, gy)], fill=cor_linha, width=1)

            rot = str(p)
            bx = draw.textbbox((0, 0), rot, font=fonte_grade)
            tw, th = bx[2] - bx[0], bx[3] - bx[1]
            # Topo (eixo X)
            tx = min(max(gx - tw // 2, 2), w - tw - 4)
            draw.rectangle([tx - 2, 1, tx + tw + 2, th + 5], fill=(0, 0, 0, 150))
            draw.text((tx, 2), rot, fill=(130, 245, 255, 235), font=fonte_grade)
            # Esquerda (eixo Y)
            ty = min(max(gy - th // 2, th + 10), h - th - 4)
            draw.rectangle([1, ty - 2, tw + 6, ty + th + 2], fill=(0, 0, 0, 150))
            draw.text((3, ty - 1), rot, fill=(130, 245, 255, 235), font=fonte_grade)

    if DESENHAR_CURSOR and cursor_xy is not None and orig_w > 0 and orig_h > 0:
        ox, oy = _origem_tela()
        fx = min(max((cursor_xy[0] - ox) / float(orig_w), 0.0), 1.0)
        fy = min(max((cursor_xy[1] - oy) / float(orig_h), 0.0), 1.0)
        px = min(max(int(round(fx * (w - 1))), 0), w - 1)
        py = min(max(int(round(fy * (h - 1))), 0), h - 1)

        r = 14
        draw.ellipse([px - r - 1, py - r - 1, px + r + 1, py + r + 1], outline=(255, 255, 255, 245), width=4)
        draw.ellipse([px - r, py - r, px + r, py + r], outline=(255, 32, 80, 255), width=2)
        draw.line([(px - r - 8, py), (px - 5, py)], fill=(255, 32, 80, 255), width=2)
        draw.line([(px + 5, py), (px + r + 8, py)], fill=(255, 32, 80, 255), width=2)
        draw.line([(px, py - r - 8), (px, py - 5)], fill=(255, 32, 80, 255), width=2)
        draw.line([(px, py + 5), (px, py + r + 8)], fill=(255, 32, 80, 255), width=2)
        draw.ellipse([px - 2, py - 2, px + 2, py + 2], fill=(255, 32, 80, 255))

        fonte_cur = _carregar_fonte(13)
        tag = f"CURSOR {int(round(fx * 100))},{int(round(fy * 100))}%"
        bx = draw.textbbox((0, 0), tag, font=fonte_cur)
        tw, th = bx[2] - bx[0], bx[3] - bx[1]
        lx = px + r + 8 if (px + r + 16 + tw) < w else max(2, px - r - 12 - tw)
        ly = py - th - 10 if (py - th - 14) > 0 else min(h - th - 6, py + r + 6)
        draw.rectangle([lx - 3, ly - 2, lx + tw + 3, ly + th + 3], fill=(185, 0, 42, 220))
        draw.text((lx, ly), tag, fill=(255, 255, 255, 255), font=fonte_cur)

    return Image.alpha_composite(base, overlay).convert("RGB")


class FonteTela:
    """Captura quadros JPEG da tela com grade 0-100, mira do cursor e limite de taxa."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._ativa = bool(INICIAR_LIGADA)
        self._ultimo_envio = 0.0
        self._ultimo_hash = b""

    @property
    def ativa(self) -> bool:
        with self._lock:
            return self._ativa

    def ligar(self) -> None:
        with self._lock:
            self._ativa = True
            self._ultimo_envio = 0.0
            self._ultimo_hash = b""

    def desligar(self) -> None:
        with self._lock:
            self._ativa = False
            self._ultimo_envio = 0.0
            self._ultimo_hash = b""

    def pedir_novo_quadro(self) -> None:
        """Forca o envio imediato de um novo quadro no proximo ciclo do loop de video."""
        with self._lock:
            self._ultimo_envio = 0.0
            self._ultimo_hash = b""

    def quadro_jpeg(self, forcar: bool = False) -> bytes | None:
        with self._lock:
            if not self._ativa and not forcar:
                return None
            agora = time.monotonic()
            if not forcar and (agora - self._ultimo_envio) < INTERVALO_MIN_S:
                return None

        try:
            from PIL import Image, ImageGrab

            img = ImageGrab.grab(all_screens=TODOS_MONITORES)
            orig_w, orig_h = img.size
            if img.mode != "RGB":
                img = img.convert("RGB")
            if img.width > LARGURA_MAX_PX:
                nova_altura = max(1, int(img.height * (LARGURA_MAX_PX / img.width)))
                img = img.resize((LARGURA_MAX_PX, nova_altura), Image.Resampling.LANCZOS)

            cursor_xy = _posicao_cursor()
            img = _anotar_imagem(img, cursor_xy, orig_w, orig_h)

            buf = io.BytesIO()
            img.save(buf, format="JPEG", quality=QUALIDADE_JPEG, subsampling=JPEG_SUBSAMPLING)
            dados = buf.getvalue()
        except Exception:
            logger.debug("falha ao capturar quadro da tela", exc_info=True)
            return None

        hasher = hashlib.blake2b(digest_size=16)
        hasher.update(dados)
        hasher.update(repr(cursor_xy).encode("ascii"))
        digest = hasher.digest()

        with self._lock:
            if forcar:
                return dados
            if not self._ativa:
                return None
            agora2 = time.monotonic()
            if digest == self._ultimo_hash and (agora2 - self._ultimo_envio) < REENVIO_ESTATICO_S:
                return None
            self._ultimo_hash = digest
            self._ultimo_envio = agora2
            return dados


fonte_tela = FonteTela()
