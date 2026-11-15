"""Etiquetas de preço desenhadas embaixo de cada recompensa de relíquia."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QLabel, QWidget

from core.screens import RewardTag
from ui.style import Line, icon, to_html, to_plain

STYLE = (
    "color: #ffe9a8; background: rgba(8, 16, 30, 230);"
    "border: 1px solid rgba(214, 180, 106, 200); border-radius: 3px;"
    "padding: 3px 12px; font-size: 16px;"
    'font-family: "Roboto Condensed", "Segoe UI", "Arial Narrow", sans-serif;'
)


def tag_lines(tag: RewardTag) -> list[Line]:
    """Preço com o ícone de platina e, embaixo, os ducats com o ícone de ducat."""
    if tag.price.error:
        price: Line = [("preço: " + tag.price.error, "warn")]
    elif tag.price.lowest_sell is None:
        price = [("sem vendedor online", "muted")]
    else:
        price = [(str(tag.price.lowest_sell), "plat"), icon("plat")]
    if tag.ducats is None:
        return [price]
    return [price, [(str(tag.ducats), "gold"), icon("ducat")]]


def format_tag(tag: RewardTag) -> str:
    """Versão em texto puro: "12p" e "45 ducats"."""
    return to_plain(tag_lines(tag))


class RewardLabels:
    """Cria, posiciona e remove as etiquetas dentro da janela do overlay."""

    def __init__(self, parent: QWidget) -> None:
        self._parent = parent
        self._labels: list[QLabel] = []
        self._tags: list[RewardTag] = []
        self.enabled = True  # desligado na tela de configurações

    def texts(self) -> list[str]:
        return [label.property("plain") for label in self._labels]

    def set_tags(self, tags: list[RewardTag]) -> None:
        for label in self._labels:
            label.deleteLater()
        self._labels = []
        self._tags = list(tags) if self.enabled else []
        for tag in self._tags:
            label = QLabel(to_html(tag_lines(tag), icon_size=16), self._parent)
            label.setTextFormat(Qt.TextFormat.RichText)
            label.setProperty("plain", format_tag(tag))
            label.setStyleSheet(STYLE)
            label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            label.adjustSize()
            label.show()
            self._labels.append(label)
        self.reposition()

    def reposition(self) -> None:
        """Coloca cada etiqueta centrada na coluna da sua recompensa."""
        width, height = self._parent.width(), self._parent.height()
        for tag, label in zip(self._tags, self._labels):
            x = round(tag.x * width - label.width() / 2)
            label.move(max(0, min(x, width - label.width())), round(tag.y * height))
