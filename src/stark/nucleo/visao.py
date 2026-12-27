from __future__ import annotations

import base64
import io
import os
import subprocess
from typing import Any

CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0

_PS_CAPTURA_TELA = r"""
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Windows.Forms
Add-Type -AssemblyName System.Drawing
try {
    Add-Type -MemberDefinition '[DllImport("user32.dll")] public static extern bool SetProcessDPIAware();' -Name WinDPI -Namespace StarkUtil -PassThru | Out-Null
    [StarkUtil.WinDPI]::SetProcessDPIAware() | Out-Null
} catch {}
$bounds = [System.Windows.Forms.Screen]::PrimaryScreen.Bounds
$bmp = New-Object System.Drawing.Bitmap($bounds.Width, $bounds.Height)
$g = [System.Drawing.Graphics]::FromImage($bmp)
$g.CopyFromScreen($bounds.Location, [System.Drawing.Point]::Empty, $bounds.Size)
$g.Dispose()
$maxW = 1280
if ($bmp.Width -gt $maxW) {
    $newH = [int]([double]$bmp.Height * ($maxW / [double]$bmp.Width))
    $scaled = New-Object System.Drawing.Bitmap($maxW, $newH)
    $g2 = [System.Drawing.Graphics]::FromImage($scaled)
    $g2.InterpolationMode = [System.Drawing.Drawing2D.InterpolationMode]::HighQualityBicubic
    $g2.DrawImage($bmp, 0, 0, $maxW, $newH)
    $g2.Dispose()
    $bmp.Dispose()
    $bmp = $scaled
}
$ms = New-Object System.IO.MemoryStream
$bmp.Save($ms, [System.Drawing.Imaging.ImageFormat]::Png)
$bmp.Dispose()
[Convert]::ToBase64String($ms.ToArray())
$ms.Dispose()
"""


def capturar_tela_png(max_largura: int = 1280) -> tuple[bool, bytes, str]:
    try:
        from PIL import ImageGrab  # type: ignore

        img = ImageGrab.grab()
        if img.width > max_largura:
            alt = int(img.height * (max_largura / float(img.width)))
            img = img.resize((max_largura, alt))
        buf = io.BytesIO()
        img.save(buf, format="PNG")
        return True, buf.getvalue(), "pil"
    except Exception:
        pass

    if os.name == "nt":
        try:
            proc = subprocess.run(
                ["powershell.exe", "-NoProfile", "-Command", _PS_CAPTURA_TELA],
                capture_output=True,
                text=True,
                timeout=12.0,
                creationflags=CREATE_NO_WINDOW,
            )
            b64 = (proc.stdout or "").strip()
            if proc.returncode == 0 and b64:
                return True, base64.b64decode(b64), "powershell_gdi"
            return False, b"", f"Falha ao capturar tela: {(proc.stderr or '').strip()[:160]}"
        except Exception as exc:
            return False, b"", f"Falha ao capturar tela: {exc}"
    return False, b"", "Captura de tela não suportada neste sistema."


def analisar_tela(pergunta: str, cliente_ia: Any, persona: str = "stark") -> dict[str, Any]:
    if not cliente_ia.servidor_online():
        return {"ok": False, "resposta": "Nenhuma chave API ativa no Holograma API & Voz."}
    ok, png_bytes, origem = capturar_tela_png()
    if not ok or not png_bytes:
        return {"ok": False, "resposta": origem}
    prompt = pergunta.strip() or "O que está aparecendo na minha tela agora? Resuma de forma objetiva."
    resp = str(cliente_ia.responder_com_imagem(mensagem=prompt, imagem_png=png_bytes, persona=persona) or "").strip()
    if not resp:
        return {"ok": False, "resposta": "A API não retornou descrição da tela."}
    return {"ok": True, "resposta": resp, "origem": origem}
