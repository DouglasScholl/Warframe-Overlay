"""Preço embaixo de cada recompensa de relíquia; o mais valioso vem cheio, em branco."""

from __future__ import annotations

from PySide6.QtCore import QRectF, QSize, Qt
from PySide6.QtGui import QColor, QPainter, QPaintEvent
from PySide6.QtWidgets import QWidget

from core.screens import RewardTag
from ui.hud import Run, draw_icon, draw_price, draw_runs, run_width
from ui.theme import BODY, EMBER, LIGHT


def format_tag(tag: RewardTag) -> str:
    """Versão em texto puro: "12p" e "45 ducats"."""
    if tag.price.error:
        price = "preço: " + tag.price.error
    elif tag.price.lowest_sell is None:
        price = "sem vendedor"
    else:
        price = f"{tag.price.lowest_sell}p"
    return price if tag.ducats is None else f"{price}\n{tag.ducats} ducats"


def best_price(tags: list[RewardTag]) -> int | None:
    """Maior preço, para destacar; None se não há o que comparar (menos de dois, ou todos iguais)."""
    prices = [tag.price.lowest_sell for tag in tags if tag.price.lowest_sell is not None and not tag.price.error]
    return max(prices) if len(prices) > 1 and max(prices) > min(prices) else None


class RewardLabel(QWidget):
    """Círculo com o preço em platina e, embaixo, os ducats."""

    CIRCLE, PILL, WIDTH = 100, 30, 180  # px em 1080p

    def __init__(self, tag: RewardTag, best: bool, k: float, parent: QWidget) -> None:
        super().__init__(parent)
        self.tag, self.best, self._k = tag, best, k
        self.setFixedSize(QSize(round(self.WIDTH * k), round((self.CIRCLE + self.PILL + 10) * k)))

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802 (nome do Qt)
        p, k = QPainter(self), self._k
        p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.TextAntialiasing)
        price, size = self.tag.price, self.CIRCLE * k
        circle = QRectF((self.width() - size) / 2, k, size, size).adjusted(k, k, -k, -k)
        if price.error:
            draw_price(p, circle, "", k, best=False)
            inset = 32 * k
            draw_icon(p, "warn", circle.adjusted(inset, inset, -inset, -inset), EMBER)
            self._pill(p, [Run(price.error, 15, BODY, EMBER)], "")
            return
        if price.lowest_sell is None:
            draw_price(p, circle, "sem\nvendedor", k, best=False, px=15)
        else:
            draw_price(p, circle, str(price.lowest_sell), k, self.best)
        if self.tag.ducats is not None:
            self._pill(p, [Run(str(self.tag.ducats), 17)], "ducat")

    def _pill(self, p: QPainter, runs: list[Run], icon: str) -> None:
        k = self._k
        lead = 24 * k if icon else 0
        wide = min(run_width(runs, k) + lead + 26 * k, self.width())
        pill = QRectF((self.width() - wide) / 2, (self.CIRCLE + 8) * k, wide, self.PILL * k)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(13, 15, 16, 225))
        p.drawRoundedRect(pill, pill.height() / 2, pill.height() / 2)
        if icon:
            side = 18 * k
            draw_icon(p, icon, QRectF(pill.left() + 11 * k, pill.center().y() - side / 2, side, side), LIGHT)
        draw_runs(p, runs, pill.left() + 13 * k + lead, pill.center().y() + 6 * k, k)


class RewardLabels:
    """Cria, posiciona e remove os preços dentro da janela do overlay."""

    def __init__(self, parent: QWidget) -> None:
        self._parent = parent
        self._labels: list[RewardLabel] = []
        self._tags: list[RewardTag] = []
        self._k = 1.0
        self.enabled = True  # desligado na tela de configurações

    def texts(self) -> list[str]:
        return [format_tag(label.tag) for label in self._labels]

    def set_scale(self, k: float) -> None:
        self._k = k
        self.set_tags(self._tags)

    def set_tags(self, tags: list[RewardTag]) -> None:
        for label in self._labels:
            label.hide()
            label.deleteLater()
        self._tags = list(tags) if self.enabled else []
        best = best_price(self._tags)
        self._labels = [
            RewardLabel(tag, best is not None and tag.price.lowest_sell == best, self._k, self._parent)
            for tag in self._tags
        ]
        width, height = self._parent.width(), self._parent.height()
        for label in self._labels:  # cada um centrado na coluna da sua recompensa
            x = round(label.tag.x * width - label.width() / 2)
            label.move(max(0, min(x, width - label.width())), round(label.tag.y * height))
            label.show()
