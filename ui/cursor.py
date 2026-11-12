"""Lê a posição do cursor pelo Qt (QCursor.pos), apenas leitura.

Nada é enviado ao jogo: não há clique, tecla nem movimento do mouse.
"""

from __future__ import annotations

from PySide6.QtCore import QObject, QTimer
from PySide6.QtGui import QCursor

from core.game_window import to_native
from core.hover import CursorState
from ui.tracker import qt_screens


class CursorTracker(QObject):
    """Guarda periodicamente a posição do cursor (pixels nativos) em CursorState."""

    def __init__(self, state: CursorState, interval_ms: int, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._state = state
        self._timer = QTimer(self)
        self._timer.setInterval(interval_ms)
        self._timer.timeout.connect(self.poll)

    def start(self) -> None:
        self.poll()
        self._timer.start()

    def poll(self) -> None:
        pos = QCursor.pos()
        self._state.set(to_native((pos.x(), pos.y()), qt_screens()))
