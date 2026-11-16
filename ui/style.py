"""Visual do overlay: cores, ícones desenhados em código e texto formatado.

Os ícones são vetoriais (QPainter), sem arquivos de imagem nem downloads, e
desenhados em 2x para ficarem nítidos em telas com escala. O texto dos painéis é
montado como linhas de segmentos (texto, papel); cada papel tem uma cor. Daí
saem duas versões: HTML para exibir e texto puro para testes e logs.
"""

from __future__ import annotations

import math
from functools import cache
from html import escape

from PySide6.QtCore import QBuffer, QByteArray, QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QImage, QPainter, QPen, QPixmap, QPolygonF

# --- cores ---

TEXT = "#dcebff"
BRIGHT = "#ffffff"
MUTED = "#8ea5c2"
GOLD = "#d6b46a"
PLAT = "#a8dcff"
GOOD = "#7ee0a1"
MID = "#e8c770"
BAD = "#ff8f7f"
FONT = '"Roboto Condensed", "Segoe UI", "Arial Narrow", sans-serif'

ROLE_STYLE: dict[str, str] = {
    "": f"color:{TEXT}",
    "name": f"color:{BRIGHT}; font-weight:600",
    "heading": f"color:{BRIGHT}; font-weight:700; font-size:15px",
    "muted": f"color:{MUTED}",
    "gold": f"color:{GOLD}; font-weight:600",
    "label": f"color:{GOLD}; font-size:10px; font-weight:700; letter-spacing:1px",
    "plat": f"color:{PLAT}; font-weight:700",
    "good": f"color:{GOOD}; font-weight:700",
    "mid": f"color:{MID}; font-weight:700",
    "bad": f"color:{BAD}; font-weight:700",
    "warn": f"color:{BAD}",
    "note": f"color:{MUTED}",  # texto longo e livre (ex.: o whisper copiado)
}
WRAP_ROLES = frozenset({"warn", "note"})  # só estes quebram no meio; o resto, só nos separadores

# --- ícones ---

ICON_PX = 14
_SCALE = 2  # desenha em 2x e exibe em 1x
# Texto equivalente de cada ícone na versão em texto puro.
ICON_PLAIN = {"plat": "p", "ducat": " ducats", "credits": " créditos"}


def _pen(color: str, width: float = 1.6) -> QPen:
    pen = QPen(QColor(color), width * _SCALE)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    return pen


def _poly(points: list[tuple[float, float]]) -> QPolygonF:
    s = ICON_PX * _SCALE / 14  # coordenadas em uma grade de 14x14
    return QPolygonF([QPointF(x * s, y * s) for x, y in points])


def _draw_plat(p: QPainter) -> None:
    """Platina: cristal azul-claro."""
    gem = _poly([(7, 1), (12.5, 5), (7, 13), (1.5, 5)])
    p.setPen(_pen("#e8f7ff", 1))
    p.setBrush(QColor("#6fb9ec"))
    p.drawPolygon(gem)
    p.setBrush(QColor("#bfe6ff"))
    p.setPen(Qt.PenStyle.NoPen)
    p.drawPolygon(_poly([(7, 1), (12.5, 5), (7, 6.5), (1.5, 5)]))


def _draw_ducat(p: QPainter) -> None:
    """Ducat: moeda dourada com anel interno."""
    s = _SCALE
    p.setPen(_pen("#fff0bf", 1))
    p.setBrush(QColor("#c9952f"))
    p.drawEllipse(QRectF(1.5 * s, 1.5 * s, 11 * s, 11 * s))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.setPen(_pen("#ffe08a", 1))
    p.drawEllipse(QRectF(4.2 * s, 4.2 * s, 5.6 * s, 5.6 * s))


def _draw_credits(p: QPainter) -> None:
    """Créditos: moeda prateada com um traço inclinado."""
    s = _SCALE
    p.setPen(_pen("#f2f6fb", 1))
    p.setBrush(QColor("#8d9db1"))
    p.drawEllipse(QRectF(1.5 * s, 1.5 * s, 11 * s, 11 * s))
    p.setPen(_pen("#f2f6fb", 1.5))
    p.drawLine(QPointF(5 * s, 9.6 * s), QPointF(9 * s, 4.4 * s))


def _draw_riven(p: QPainter) -> None:
    """Riven: losango roxo cortado por um traço."""
    p.setPen(_pen("#d9b8ff", 1.2))
    p.setBrush(QColor("#7b4fc9"))
    p.drawPolygon(_poly([(7, 0.8), (12, 7), (7, 13.2), (2, 7)]))
    p.setPen(_pen("#f3e6ff", 1.4))
    p.drawPolyline(_poly([(8.6, 3.5), (6, 7.4), (8.2, 7.4), (5.6, 10.8)]))


def _draw_resources(p: QPainter) -> None:
    """Recursos: caixa hexagonal verde-azulada."""
    p.setPen(_pen("#bff5ea", 1.1))
    p.setBrush(QColor("#2f8f86"))
    p.drawPolygon(_poly([(7, 1), (12.5, 4), (12.5, 10), (7, 13), (1.5, 10), (1.5, 4)]))
    p.drawPolyline(_poly([(1.5, 4), (7, 7), (12.5, 4)]))
    p.drawPolyline(_poly([(7, 7), (7, 13)]))


def _draw_cycles(p: QPainter) -> None:
    """Ciclos: meio sol, meia lua."""
    s = _SCALE
    rect = QRectF(2 * s, 2 * s, 10 * s, 10 * s)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor("#f0c862"))
    p.drawPie(rect, 90 * 16, 180 * 16)
    p.setBrush(QColor("#7aa6e0"))
    p.drawPie(rect, -90 * 16, 180 * 16)
    p.setPen(_pen("#f0c862", 1.1))
    for i in range(3):
        angle = math.radians(135 + 45 * i)
        x, y = 7 + 6.4 * math.cos(angle), 7 - 6.4 * math.sin(angle)
        p.drawPoint(QPointF(x * s, y * s))


def _draw_baro(p: QPainter) -> None:
    """Baro Ki'Teer: ampulheta dourada."""
    p.setPen(_pen("#ffe7a3", 1.3))
    p.setBrush(QColor("#b8862b"))
    p.drawPolygon(_poly([(3, 1.5), (11, 1.5), (7, 7), (11, 12.5), (3, 12.5), (7, 7)]))
    p.setPen(_pen("#ffe7a3", 1.6))
    s = ICON_PX * _SCALE / 14
    p.drawLine(QPointF(2 * s, 1.5 * s), QPointF(12 * s, 1.5 * s))
    p.drawLine(QPointF(2 * s, 12.5 * s), QPointF(12 * s, 12.5 * s))


def _draw_codex(p: QPainter) -> None:
    """Codex: livro aberto em azul com lombada dourada."""
    p.setPen(_pen("#d8ecff", 1.1))
    p.setBrush(QColor("#3d6fa8"))
    p.drawPolygon(_poly([(7, 3.5), (12.8, 2), (12.8, 11.5), (7, 13)]))
    p.drawPolygon(_poly([(7, 3.5), (1.2, 2), (1.2, 11.5), (7, 13)]))
    p.setPen(_pen("#f0c862", 1.4))
    s = ICON_PX * _SCALE / 14
    p.drawLine(QPointF(7 * s, 3.5 * s), QPointF(7 * s, 13 * s))


def _draw_buff(p: QPainter) -> None:
    """Buffs: duas setas para cima, em azul do HUD."""
    p.setPen(_pen("#7fe3ff", 1.8))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawPolyline(_poly([(3, 7), (7, 3), (11, 7)]))
    p.drawPolyline(_poly([(3, 11.5), (7, 7.5), (11, 11.5)]))


def _draw_gear(p: QPainter) -> None:
    """Configurações: engrenagem dourada."""
    s = _SCALE
    p.setPen(_pen("#f0d48a", 2.2))
    for i in range(8):
        angle = math.radians(45 * i)
        p.drawLine(
            QPointF((7 + 4.2 * math.cos(angle)) * s, (7 + 4.2 * math.sin(angle)) * s),
            QPointF((7 + 6.0 * math.cos(angle)) * s, (7 + 6.0 * math.sin(angle)) * s),
        )
    p.setPen(_pen("#f0d48a", 1.6))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawEllipse(QRectF(3.2 * s, 3.2 * s, 7.6 * s, 7.6 * s))
    p.drawEllipse(QRectF(5.6 * s, 5.6 * s, 2.8 * s, 2.8 * s))


def _draw_dot_green(p: QPainter) -> None:
    _draw_dot(p, GOOD)


def _draw_dot_gray(p: QPainter) -> None:
    _draw_dot(p, "#6e7f96")


def _draw_dot(p: QPainter, color: str) -> None:
    s = _SCALE
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(color))
    p.drawEllipse(QRectF(4 * s, 4 * s, 6 * s, 6 * s))


_DRAWERS = {
    "plat": _draw_plat,
    "ducat": _draw_ducat,
    "credits": _draw_credits,
    "riven": _draw_riven,
    "resources": _draw_resources,
    "cycles": _draw_cycles,
    "baro": _draw_baro,
    "codex": _draw_codex,
    "buff": _draw_buff,
    "gear": _draw_gear,
    "online": _draw_dot_green,
    "offline": _draw_dot_gray,
}


@cache
def _icon_image(name: str) -> QImage:
    # QImage, não QPixmap, no cache: um QPixmap global destruído depois do
    # QApplication derruba o processo na saída.
    size = ICON_PX * _SCALE
    image = QImage(size, size, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    _DRAWERS[name](painter)
    painter.end()
    image.setDevicePixelRatio(_SCALE)
    return image


def icon_pixmap(name: str) -> QPixmap:
    """Ícone em 2x com devicePixelRatio 2 (exibido com ICON_PX pixels lógicos)."""
    return QPixmap.fromImage(_icon_image(name))


@cache
def icon_uri(name: str) -> str:
    """O ícone como data URI, para usar dentro do HTML de um QLabel."""
    data = QByteArray()
    buffer = QBuffer(data)
    buffer.open(QBuffer.OpenModeFlag.WriteOnly)
    _icon_image(name).save(buffer, "PNG")
    return "data:image/png;base64," + bytes(data.toBase64()).decode()


# --- texto formatado ---

Segment = tuple[str, str]  # (texto, papel); papel "icon" = texto é o nome do ícone
Line = list[Segment]


def icon(name: str) -> Segment:
    return (name, "icon")


def grade_role(grade: float) -> str:
    """Cor da nota: verde a partir de 80, amarelo a partir de 50, vermelho abaixo."""
    return "good" if grade >= 80 else "mid" if grade >= 50 else "bad"


def to_plain(lines: list[Line]) -> str:
    return "\n".join(
        "".join(ICON_PLAIN.get(text, "") if role == "icon" else text for text, role in line if role != "gap")
        for line in lines
    )


def _segment_html(text: str, role: str, size: int) -> str:
    if role == "sep":  # " · " com respiro; a linha só quebra aqui, nunca no meio de um nome
        return f'<span style="color:{MUTED}">&nbsp;&nbsp;·&nbsp; </span>'
    if role == "icon":
        return (  # o espaço antes do ícone só existe na tela: em texto puro fica "12p"
            f'&nbsp;<img src="{icon_uri(text)}" width="{size}" height="{size}" '
            'style="vertical-align:middle">'
        )
    body = escape(text)
    if role not in WRAP_ROLES:
        body = body.replace(" ", "&nbsp;")
    return f'<span style="{ROLE_STYLE.get(role, ROLE_STYLE[""])}">{body}</span>'


GAP: Segment = ("", "gap")  # no início de uma linha: separa um bloco do anterior


def to_html(lines: list[Line], icon_size: int = 13, line_gap: int = 2) -> str:
    rows = []
    for i, line in enumerate(lines):
        gap = 0 if i == 0 else 7 if GAP in line else line_gap
        row = "".join(_segment_html(t, r, icon_size) for t, r in line if r != "gap")
        rows.append(f'<div style="margin-top:{gap}px">{row or "&nbsp;"}</div>')
    return "".join(rows)


Cell = Line  # uma célula da grade: segmentos como numa linha


def grid_html(rows: list[list[Cell]], align: list[str], gaps: list[int] | None = None, icon_size: int = 13) -> str:
    """Tabela sem bordas: cada coluna alinhada (nome embaixo de nome, tempo embaixo de tempo).

    align: "left" ou "right" por coluna. Coluna vazia em todas as linhas some.
    """
    used = [any(row[c] for row in rows) for c in range(len(align))]
    body = []
    for row in rows:
        cells = []
        for c, cell in enumerate(row):
            if not used[c]:
                continue
            pad = "0" if c == 0 else f"0 0 0 {gaps[c] if gaps else 10}px"
            html = "".join(_segment_html(t, r, icon_size) for t, r in cell if r != "gap")
            cells.append(f'<td align="{align[c]}" style="padding:{pad}">{html or "&nbsp;"}</td>')
        body.append("<tr>" + "".join(cells) + "</tr>")
    return '<table cellspacing="0" cellpadding="1">' + "".join(body) + "</table>"


def grid_plain(rows: list[list[Cell]], joins: list[str] | None = None) -> str:
    """Texto puro da grade: células com conteúdo, cada uma precedida do seu separador
    (joins[c]; padrão " · ")."""
    out = []
    for row in rows:
        text = ""
        for c, cell in enumerate(row):
            if cell:
                # O separador próprio da coluna só vale colado na anterior ("+120% Multishot").
                glue = joins[c] if joins and c and row[c - 1] else " · "
                text += (glue if text else "") + to_plain([cell])
        out.append(text)
    return "\n".join(out)
