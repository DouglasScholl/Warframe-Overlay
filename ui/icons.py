"""Ícones do overlay: um traço só, numa grade de 24 x 24, desenhados para este projeto.

Cada um é um caminho SVG; a cor é escolhida na hora de desenhar.
"""

from __future__ import annotations

from functools import cache

from PySide6.QtCore import QBuffer, QByteArray, QRectF, Qt
from PySide6.QtGui import QIcon, QImage, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer

from ui.theme import LIGHT, VOID

STROKE = 1.6
PATHS: dict[str, str] = {
    "buff": "M5 12l7-7 7 7M5 19l7-7 7 7",
    "riven": "M4 5h16L12 20zM13.5 5l-3.5 5h4l-2 5",
    "resources": "M12 3l8 4.5v9L12 21l-8-4.5v-9zM4 7.5l8 4.5 8-4.5M12 12v9",
    "cycles": "M12 7a5 5 0 0 0 0 10M12 7a7 7 0 0 1 0 10 5 5 0 0 0 0-10zM12 2v2M5 5l1.4 1.4M2 12h2M5 19l1.4-1.4M12 20v2",
    "baro": "M6 3h12M6 21h12M7 3v3c0 3 5 4 5 6s-5 3-5 6v3M17 3v3c0 3-5 4-5 6s5 3 5 6v3",
    "fissure": "M14 2.5l-5 7 5.5 3.5-4.5 8.5M14.5 13l4.5-2M9 9.5L5 13",
    "storm": "M12 3c2 2.5 2.8 5 2.8 8l5.2 4.5v2.5l-5.2-1.5L13 20h-2l-1.8-3.5L4 18v-2.5L9.2 11c0-3 .8-5.5 2.8-8z",
    "plat": "M6.5 4h11L21 9.5 12 20 3 9.5zM3 9.5h18M9 9.5L12 20l3-10.5",
    "ducat": "M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18zM12 7.5l3.5 4.5-3.5 4.5L8.5 12z",
    "credits": "M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18zM15 8l-6 8",
    "codex": "M12 6.5C9 4.5 6 4.3 3 4.8v13.7c3-.5 6-.3 9 1.5 3-1.8 6-2 9-1.5V4.8c-3-.5-6-.3-9 1.7zM12 6.5V20",
    "gear": "M4 7h8.5M17.5 7H20M4 17h2.5M11.5 17H20M15 4.5a2.5 2.5 0 1 0 0 5 2.5 2.5 0 0 0 0-5zM9 14.5a2.5 2.5 0 1 0 0 5 2.5 2.5 0 0 0 0-5z",
    "search": "M11 5a6 6 0 1 0 0 12 6 6 0 0 0 0-12zM20 20l-4.7-4.7",
    "close": "M6 6l12 12M18 6L6 18",
    "back": "M15 5l-7 7 7 7",
    "external": "M14 4h6v6M20 4l-9 9M18 14v6H4V6h6",
    "check": "M5 12.5l4.5 4.5L19 7.5",
    "warn": "M12 4l9 16H3zM12 10v4.5M12 17.2v.3",
    "calibrate": "M4 9V4h5M15 4h5v5M20 15v5h-5M9 20H4v-5M12 9v6M9 12h6",
    "update": "M12 4v11M7 10.5l5 5 5-5M4 20h16",
    "pin": "M12 21c-5-5.5-7-8.5-7-11.5a7 7 0 0 1 14 0c0 3-2 6-7 11.5zM12 7a2.5 2.5 0 1 0 0 5 2.5 2.5 0 0 0 0-5z",
    "eye": "M2 12c3-4.8 6.3-7 10-7s7 2.2 10 7c-3 4.8-6.3 7-10 7s-7-2.2-10-7zM12 9a3 3 0 1 0 0 6 3 3 0 0 0 0-6z",
    "power": "M12 3v9M7 6a8 8 0 1 0 10 0",
    "file": "M6 3h8l4 4v14H6zM14 3v4h4M9 12h6M9 16h6",
    "record": "M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18zM12 9a3 3 0 1 0 0 6 3 3 0 0 0 0-6z",
    "plus": "M12 5v14M5 12h14",
    "star": "M12 3.5l2.6 5.5 6 .8-4.4 4.2 1.1 6-5.3-2.9L6.7 20l1.1-6L3.4 9.8l6-.8z",
    "today": "M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18zM8 12.5l3 3 5-6",
    "sun": "M12 8a4 4 0 1 0 0 8 4 4 0 0 0 0-8zM12 2.5v2M12 19.5v2M2.5 12h2M19.5 12h2M5.3 5.3l1.4 1.4M17.3 17.3l1.4 1.4M5.3 18.7l1.4-1.4M17.3 6.7l1.4-1.4",
    "moon": "M19 14.5A8 8 0 0 1 9.5 5a8 8 0 1 0 9.5 9.5z",
    "dot": "M12 8a4 4 0 1 0 0 8 4 4 0 0 0 0-8z",
    "down": "M6 9l6 6 6-6",
    "haste": "M5 5l7 7-7 7M12 5l7 7-7 7",
    "heart": "M12 20C6 15.5 3.5 12.5 3.5 9A4.5 4.5 0 0 1 12 7a4.5 4.5 0 0 1 8.5 2c0 3.5-2.5 6.5-8.5 11z",
    "bolt": "M13 3L5 13.5h6L10 21l8-11h-6z",
    "aim": "M12 5a7 7 0 1 0 0 14 7 7 0 0 0 0-14zM12 2v5M12 17v5M2 12h5M17 12h5",
    "shield": "M12 3l7.5 3v5.5c0 4.5-3 7.7-7.5 9.5-4.5-1.8-7.5-5-7.5-9.5V6z",
    "energy": "M12 3.5c3.5 4.3 6 7.3 6 10.5a6 6 0 0 1-12 0c0-3.2 2.5-6.2 6-10.5z",
    "slow": "M12 4v13M6 11.5l6 6 6-6M5 21h14",
}


def _renderer(name: str, color: str, stroke: float) -> QSvgRenderer:
    svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">'
        f'<path d="{PATHS[name]}" fill="none" stroke="{color}" stroke-width="{stroke}"'
        ' stroke-linecap="round" stroke-linejoin="round"/></svg>'
    )
    return QSvgRenderer(QByteArray(svg.encode()))


def draw_icon(painter: QPainter, name: str, box: QRectF, color: str = LIGHT, stroke: float = STROKE) -> None:
    """stroke: espessura do traço na grade de 24."""
    _renderer(name, color, stroke).render(painter, box)


def icon_image(name: str, px: int, color: str = LIGHT, ratio: float = 2.0) -> QImage:
    image = QImage(round(px * ratio), round(px * ratio), QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    draw_icon(painter, name, QRectF(image.rect()), color)
    painter.end()
    image.setDevicePixelRatio(ratio)
    return image


def icon_pixmap(name: str, px: int, color: str = LIGHT) -> QPixmap:
    return QPixmap.fromImage(icon_image(name, px, color))


def menu_icon(name: str, px: int) -> QIcon:
    """Branco no menu; preto na linha escolhida, que é branca."""
    icon = QIcon(icon_pixmap(name, px))
    icon.addPixmap(icon_pixmap(name, px, VOID), QIcon.Mode.Active)
    icon.addPixmap(icon_pixmap(name, px, VOID), QIcon.Mode.Selected)
    return icon


def image_uri(image: QImage) -> str:
    """A imagem como data URI, para o HTML de um QLabel."""
    data = QByteArray()
    buffer = QBuffer(data)
    buffer.open(QBuffer.OpenModeFlag.WriteOnly)
    image.save(buffer, "PNG")
    return "data:image/png;base64," + bytes(data.toBase64()).decode()


@cache
def icon_uri(name: str, px: int, color: str = LIGHT) -> str:
    return image_uri(icon_image(name, px, color))
