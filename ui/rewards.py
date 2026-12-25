"""Preço embaixo de cada recompensa de relíquia; o mais valioso vem cheio, em branco."""

from __future__ import annotations

from PySide6.QtCore import QRectF, QSize, Qt
from PySide6.QtGui import QColor, QPainter, QPaintEvent
from PySide6.QtWidgets import QWidget

from core.reward_choice import RewardChoice, choose
from core.sales import Sales
from core.screens import RewardTag
from core.settings import DUCAT_LIMIT
from ui.hud import Run, draw_icon, draw_mark, draw_price, draw_runs, run_width
from ui.theme import BODY, EMBER, LIGHT, MIST, STRONG, VOID


def format_choice(choice: RewardChoice) -> str:
    """Versão em texto puro, uma informação por linha: "12p", "45 ducats, melhor trocar"."""
    price, ducats = choice.tag.price, choice.tag.ducats
    if price.error:
        lines = ["preço: " + price.error]
    elif price.lowest_sell is None:
        lines = ["sem vendedor"]
    else:
        lines = [f"{price.lowest_sell}p"]
    if ducats is not None:
        lines.append(f"{ducats} ducats" + (", melhor trocar" if choice.trade else ""))
    if price.sales:
        lines.append(usual(price.sales))
    if choice.wished:
        lines.append("na sua lista")
    return "\n".join(lines)


def usual(sales: Sales) -> str:
    """O mesmo que Sales.text, no espaço de uma recompensa."""
    if sales.median is None:
        return "ninguém compra"
    return f"sai por {sales.median} ({sales.pace})"


class RewardLabel(QWidget):
    """Círculo com o menor preço; embaixo, os ducats e por quanto a peça costuma sair."""

    CIRCLE, PILL, PITCH, WIDTH = 100, 30, 35, 190  # px em 1080p

    def __init__(self, choice: RewardChoice, k: float, background: float, parent: QWidget) -> None:
        super().__init__(parent)
        self.choice, self._k, self._background = choice, k, background
        self.tag, self.best = choice.tag, choice.best
        self.setFixedSize(QSize(round(self.WIDTH * k), round((self.CIRCLE + 8 + 2 * self.PITCH) * k)))

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802 (nome do Qt)
        p, k = QPainter(self), self._k
        p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.TextAntialiasing)
        price, size = self.tag.price, self.CIRCLE * k
        circle = QRectF((self.width() - size) / 2, k, size, size).adjusted(k, k, -k, -k)
        if price.error:
            draw_price(p, circle, "", k, best=False, background=self._background)
            inset = 32 * k
            draw_mark(p, "warn", circle.adjusted(inset, inset, -inset, -inset), k, EMBER)
            self._pill(p, 0, [Run(price.error, 15, BODY, EMBER)])
            return
        if price.lowest_sell is None:
            draw_price(p, circle, "sem\nvendedor", k, best=self.best, px=15, background=self._background)
        else:
            draw_price(p, circle, str(price.lowest_sell), k, self.best, background=self._background)
        if self.choice.wished:
            side = 18 * k
            star = QRectF(circle.center().x() - side / 2, circle.top() + 9 * k, side, side)
            if self.best:
                draw_icon(p, "star", star, VOID)
            else:
                draw_mark(p, "star", star, k)
        row = 0
        if self.tag.ducats is not None:
            words = [Run(str(self.tag.ducats), 17)]
            if self.choice.trade:
                words.append(Run("  melhor trocar", 15, STRONG))
            self._pill(p, row, words, "ducat")
            row += 1
        if price.sales:
            self._pill(p, row, [Run(usual(price.sales), 15, BODY, MIST)])

    def _pill(self, p: QPainter, row: int, runs: list[Run], icon: str = "") -> None:
        k = self._k
        lead = 24 * k if icon else 0
        wide = min(run_width(runs, k) + lead + 26 * k, self.width())
        pill = QRectF((self.width() - wide) / 2, (self.CIRCLE + 8 + row * self.PITCH) * k, wide, self.PILL * k)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(13, 15, 16, round(225 * self._background)))
        p.drawRoundedRect(pill, pill.height() / 2, pill.height() / 2)
        if icon:
            side = 18 * k
            draw_mark(p, icon, QRectF(pill.left() + 11 * k, pill.center().y() - side / 2, side, side), k)
        draw_runs(p, runs, pill.left() + 13 * k + lead, pill.center().y() + 6 * k, k)


class RewardLabels:
    """Cria, posiciona e remove os preços dentro da janela do overlay."""

    def __init__(self, parent: QWidget) -> None:
        self._parent = parent
        self._labels: list[RewardLabel] = []
        self._tags: list[RewardTag] = []
        self._k = 1.0
        self._background = 1.0
        self._ducat_limit = DUCAT_LIMIT
        self._wishes: tuple[str, ...] = ()
        self.enabled = True  # desligado na tela de configurações

    def texts(self) -> list[str]:
        return [format_choice(label.choice) for label in self._labels]

    def set_scale(self, k: float) -> None:
        self._k = k
        self.set_tags(self._tags)

    def set_background(self, opacity: float) -> None:
        self._background = opacity
        self.set_tags(self._tags)

    def set_ducat_limit(self, limit: int) -> None:
        self._ducat_limit = limit
        self.set_tags(self._tags)

    def set_wishes(self, wishes: tuple[str, ...]) -> None:
        self._wishes = wishes
        self.set_tags(self._tags)

    def set_tags(self, tags: list[RewardTag]) -> None:
        for label in self._labels:
            label.hide()
            label.deleteLater()
        self._tags = list(tags) if self.enabled else []
        self._labels = [
            RewardLabel(choice, self._k, self._background, self._parent)
            for choice in choose(self._tags, self._ducat_limit, self._wishes)
        ]
        width, height = self._parent.width(), self._parent.height()
        for label in self._labels:  # cada um centrado na coluna da sua recompensa
            x = round(label.tag.x * width - label.width() / 2)
            label.move(max(0, min(x, width - label.width())), round(label.tag.y * height))
            label.show()
