"""Consulta periodicamente onde está a janela do jogo e avisa quando muda."""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import QObject, QTimer, Signal
from PySide6.QtGui import QGuiApplication

from core.game_window import Rect, ScreenInfo

_UNSET = object()


def qt_screens() -> list[ScreenInfo]:
    """Monitores atuais, no formato que core.game_window.to_logical espera."""
    screens = []
    for screen in QGuiApplication.screens():
        geo = screen.geometry()
        screens.append(
            ScreenInfo(geo.x(), geo.y(), geo.width(), geo.height(), screen.devicePixelRatio())
        )
    return screens


class GameWindowTracker(QObject):
    """Emite rect_changed(Rect | None) só quando a geometria do jogo muda."""

    rect_changed = Signal(object)

    def __init__(
        self,
        locate: Callable[[], Rect | None],
        interval_ms: int,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self._locate = locate
        self._last: object = _UNSET
        self._timer = QTimer(self)
        self._timer.setInterval(interval_ms)
        self._timer.timeout.connect(self.poll)

    def start(self) -> None:
        self.poll()
        self._timer.start()

    def poll(self) -> None:
        rect = self._locate()
        if rect != self._last:
            self._last = rect
            self.rect_changed.emit(rect)
