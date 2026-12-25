"""Janela "Saúde do overlay": o que está funcionando, o que falta e o botão que resolve."""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QGuiApplication, QHideEvent, QPainter, QPaintEvent, QPen, QShowEvent
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from core.health import Item, Level, headline, summary
from ui.hud import draw_centered
from ui.icons import draw_icon
from ui.theme import EMBER, LIGHT, LINE, STRONG
from ui.window import CardWindow

WIDTH = 640
REFRESH_MS = 1000
ACTIONS = {
    "show": "Mostrar",
    "mission": "Escolher",
    "settings": "Configurar",
    "calibrate": "Calibrar",
    "buffs": "Meus buffs",
}


class _Light(QWidget):
    """O círculo de cada linha: certo, esperando ou com problema."""

    SIDE = 30

    def __init__(self, k: float) -> None:
        super().__init__()
        self._k = k
        self.level = Level.WAIT
        self.setFixedSize(round(self.SIDE * k), round(self.SIDE * k))

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802 (nome do Qt)
        p, k = QPainter(self), self._k
        p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.TextAntialiasing)
        color = {Level.OK: LIGHT, Level.WAIT: LINE, Level.PROBLEM: EMBER}[self.level]
        box = QRectF(self.rect()).adjusted(2 * k, 2 * k, -2 * k, -2 * k)
        p.setPen(QPen(QColor(color), 2 * k))
        p.drawEllipse(box)
        if self.level is Level.OK:
            inset = box.width() * 0.2
            draw_icon(p, "check", box.adjusted(inset, inset, -inset, -inset))
        elif self.level is Level.PROBLEM:
            draw_centered(p, "!", box, 17, k, STRONG, EMBER)


class HealthList(QWidget):
    """As linhas, uma por parte do overlay. `resized` sai quando a altura pode ter mudado."""

    action_requested = Signal(str)
    resized = Signal()

    def __init__(self, k: float) -> None:
        super().__init__()
        self._k = k
        self._items: dict[str, Item] = {}
        self._rows: dict[str, tuple[_Light, QLabel, QLabel]] = {}
        self.buttons: dict[str, QPushButton] = {}
        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(0, 0, 0, 0)
        self._layout.setSpacing(round(14 * k))

    def set_items(self, items: list[Item]) -> None:
        changed = False
        for item in items:
            if item.key not in self._rows:
                self._add_row(item)
            before = self._items.get(item.key)
            if item == before:
                continue
            self._items[item.key] = item
            light, text, fix = self._rows[item.key]
            light.level = item.level
            light.update()
            text.setText(item.text)
            fix.setText(item.fix)
            fix.setVisible(bool(item.fix))
            button = self.buttons[item.key]
            button.setText(ACTIONS.get(item.action, ""))
            button.setVisible(bool(item.action))
            # O tempo anda a cada segundo; só refaz a altura quando a linha muda de verdade.
            changed = changed or before is None or (before.fix, before.action) != (item.fix, item.action) \
                or len(before.text) != len(item.text)
        if changed:
            self.resized.emit()

    def _add_row(self, item: Item) -> None:
        light, title, text, fix = _Light(self._k), QLabel(item.title), QLabel(), QLabel()
        title.setObjectName("strong")
        fix.setObjectName("hint")
        for label in (text, fix):
            label.setWordWrap(True)
        words = QVBoxLayout()
        words.setSpacing(round(1 * self._k))
        for label in (title, text, fix):
            words.addWidget(label)
        button = QPushButton()
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        button.clicked.connect(lambda _=False, key=item.key: self.action_requested.emit(self._items[key].action))
        row = QHBoxLayout()
        row.setSpacing(round(16 * self._k))
        row.addWidget(light, 0, Qt.AlignmentFlag.AlignTop)
        row.addLayout(words, 1)
        row.addWidget(button, 0, Qt.AlignmentFlag.AlignVCenter)
        self._layout.addLayout(row)
        self._rows[item.key] = (light, text, fix)
        self.buttons[item.key] = button

    def texts(self) -> dict[str, str]:
        return {
            key: f"{item.title}: {' '.join(t for t in (item.text, item.fix) if t)}" for key, item in self._items.items()
        }


class HealthWindow(CardWindow):
    """Só exibe. check() devolve a situação agora; é chamado uma vez por segundo com a janela aberta."""

    action_requested = Signal(str)
    guide_requested = Signal()

    def __init__(self, check: Callable[[], list[Item]], version: str) -> None:
        super().__init__("Saúde do overlay", "saúde", WIDTH)
        self._check, self._version = check, version
        self._levels: list[Level] = []
        self.headline = self.label(name="section")
        self.body.addWidget(self.headline)
        self.list = HealthList(self.k)
        self.list.action_requested.connect(self.action_requested)
        self.list.resized.connect(self.refit)
        self.body.addWidget(self.list)
        self.body.addSpacing(self.px(4))
        self.body.addWidget(self.label(
            "Tudo certo aqui e nada por cima do jogo? Ele está em tela cheia: troque para borderless.", "hint", wrap=True
        ))
        self.copy_button = self.button("Copiar resumo", self._copy)
        self.copy_button.setToolTip("Para colar num pedido de ajuda. Não leva nada da sua conta")
        footer = QHBoxLayout()
        footer.setSpacing(self.px(10))
        footer.addWidget(self.button("Passo a passo", self.guide_requested.emit))
        footer.addStretch(1)
        footer.addWidget(self.copy_button)
        self.body.addLayout(footer)
        self._timer = QTimer(self)
        self._timer.setInterval(REFRESH_MS)
        self._timer.timeout.connect(self.refresh)

    def refresh(self) -> None:
        items = self._check()
        self.headline.setText(headline(items))
        self.list.set_items(items)
        levels = [item.level for item in items]
        if levels != self._levels:
            self._levels = levels
            self.copy_button.setText("Copiar resumo")

    def _copy(self) -> None:
        QGuiApplication.clipboard().setText(summary(self._check(), self._version))
        self.copy_button.setText("Copiado")

    def showEvent(self, event: QShowEvent) -> None:  # noqa: N802 (nome do Qt)
        super().showEvent(event)
        self._timer.start()

    def hideEvent(self, event: QHideEvent) -> None:  # noqa: N802 (nome do Qt)
        super().hideEvent(event)
        self._timer.stop()

    def open(self) -> None:
        self.refresh()
        self.show_at(0.08)
        self.setFocus()
