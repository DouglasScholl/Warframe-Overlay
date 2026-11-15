"""Gera o ícone do executável (wf-overlay.ico) a partir do desenho do app.

Uso: python tools/make_icon.py [saída]   (padrão: build/wf-overlay.ico)
O .ico não fica no repositório: o build gera na hora.
"""

from __future__ import annotations

import os
import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QBuffer, QByteArray  # noqa: E402
from PySide6.QtGui import QGuiApplication  # noqa: E402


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


def main() -> int:
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("build/wf-overlay.ico")
    app = QGuiApplication.instance() or QGuiApplication([])
    from ui.tray import ICON_SIZES, icon_image

    write_ico(out, [(size, png_bytes(icon_image(size))) for size in ICON_SIZES])
    print(f"ícone gerado: {out}")
    del app
    return 0


if __name__ == "__main__":
    sys.exit(main())
