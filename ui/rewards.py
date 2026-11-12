"""Etiquetas de preço desenhadas embaixo de cada recompensa de relíquia."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QLabel, QWidget

from core.screens import RewardTag

STYLE = (
    "color: #ffe9a8; background: rgba(8, 16, 30, 225);"
    "border: 1px solid rgba(214, 180, 106, 200); border-radius: 2px;"
    "padding: 3px 12px; font-size: 16px; font-weight: bold;"
    'font-family: "Roboto Condensed", "Segoe UI", "Arial Narrow", sans-serif;'
)


def format_tag(tag: RewardTag) -> str:
    """ "12p" na primeira linha e "45 ducats" na segunda."""
    if tag.price.error:
        price = "preço: " + tag.price.error
    elif tag.price.lowest_sell is None:
        price = "sem vendedor online"
    else:
        price = f"{tag.price.lowest_sell}p"
    return price if tag.ducats is None else f"{price}\n{tag.ducats} ducats"


class RewardLabels:
    """Cria, posiciona e remove as etiquetas dentro da janela do overlay."""

    def __init__(self, parent: QWidget) -> None:
        self._parent = parent
        self._labels: list[QLabel] = []
        self._tags: list[RewardTag] = []

    def texts(self) -> list[str]:
        return [label.text() for label in self._labels]

    def set_tags(self, tags: list[RewardTag]) -> None:
        for label in self._labels:
            label.deleteLater()
        self._labels = []
        self._tags = list(tags)
        for tag in tags:
            label = QLabel(format_tag(tag), self._parent)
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
