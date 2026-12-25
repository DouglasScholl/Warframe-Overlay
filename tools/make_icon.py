"""Gera o ícone do executável (wf-overlay.ico) e as imagens do instalador, do desenho do app.

Uso: python tools/make_icon.py [saída]   (padrão: build/wf-overlay.ico)
As imagens do instalador (wizard.bmp e wizard-small.bmp) saem na mesma pasta.
Nada disso fica no repositório: o build gera na hora.
"""

from __future__ import annotations

import os
import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QBuffer, QByteArray, QPointF, QRectF  # noqa: E402
from PySide6.QtGui import QColor, QGuiApplication, QImage, QPainter  # noqa: E402


def png_bytes(image) -> bytes:
    data = QByteArray()
    buffer = QBuffer(data)
    buffer.open(QBuffer.OpenModeFlag.WriteOnly)
    image.save(buffer, "PNG")
    return bytes(data)


def write_ico(path: Path, images: list[tuple[int, bytes]]) -> None:
    """ICO com uma imagem PNG por tamanho (formato aceito desde o Windows Vista)."""
    header = struct.pack("<HHH", 0, 1, len(images))
    offset = 6 + 16 * len(images)
    entries, blobs = b"", b""
    for size, png in images:
        side = 0 if size >= 256 else size  # 0 = 256 no formato ICO
        entries += struct.pack("<BBBBHHII", side, side, 0, 0, 1, 32, len(png), offset)
        blobs += png
        offset += len(png)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(header + entries + blobs)


def wizard_images() -> dict[str, QImage]:
    """Lateral do instalador (164 x 314, em dobro) e o selo do canto (55 x 55, em dobro)."""
    from ui.theme import LIGHT, THIN, VOID, font
    from ui.tray import draw_mark

    side = QImage(328, 628, QImage.Format.Format_RGB32)
    side.fill(QColor(VOID))
    painter = QPainter(side)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    draw_mark(painter, QRectF(19, -7, 190, 190))  # alinhada à esquerda com o nome
    painter.setPen(QColor(LIGHT))
    painter.setFont(font(THIN, 58))
    painter.drawText(QPointF(40, 524), "WF")
    painter.drawText(QPointF(40, 584), "Overlay")
    painter.end()
    small = QImage(110, 110, QImage.Format.Format_RGB32)
    small.fill(QColor(VOID))
    painter = QPainter(small)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    draw_mark(painter, QRectF(small.rect()))
    painter.end()
    return {"wizard.bmp": side, "wizard-small.bmp": small}


def main() -> int:
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("build/wf-overlay.ico")
    app = QGuiApplication.instance() or QGuiApplication([])
    from ui.tray import ICON_SIZES, icon_image

    write_ico(out, [(size, png_bytes(icon_image(size))) for size in ICON_SIZES])
    for name, image in wizard_images().items():
        if not image.save(str(out.with_name(name)), "BMP"):
            print(f"não foi possível gravar {name}")
            return 1
    print(f"ícone gerado: {out}")
    del app
    return 0


if __name__ == "__main__":
    sys.exit(main())
