"""Esconder de prints: tira as janelas do overlay das capturas de tela (Windows 10 2004+).

Assim o OCR não lê os próprios painéis. Vale para toda janela do programa, inclusive
listas abertas e janelas criadas depois: nenhuma precisa se lembrar de pedir. Não
afeta o jogo.
"""

from __future__ import annotations

import sys

from PySide6.QtCore import QEvent, QObject
from PySide6.QtWidgets import QApplication, QWidget

WDA_NONE = 0x00000000
WDA_EXCLUDEFROMCAPTURE = 0x00000011


def set_hidden_from_capture(window_id: int, hidden: bool) -> None:
    if sys.platform != "win32":
        return
    import ctypes

    ctypes.windll.user32.SetWindowDisplayAffinity(window_id, WDA_EXCLUDEFROMCAPTURE if hidden else WDA_NONE)


class CaptureShield(QObject):
    """Observa as janelas do programa e aplica a opção assim que cada uma aparece."""

    def __init__(self, app: QApplication, hide: bool) -> None:
        super().__init__(app)
        self._hide = hide
        app.installEventFilter(self)

    def set_hide(self, hide: bool) -> None:
        self._hide = hide
        for window in QApplication.topLevelWidgets():
            if window.internalWinId():  # também a que está fechada mas já foi aberta uma vez
                set_hidden_from_capture(int(window.winId()), hide)

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:  # noqa: N802 (nome do Qt)
        if self._hide and event.type() == QEvent.Type.Show and isinstance(watched, QWidget) and watched.isWindow():
            set_hidden_from_capture(int(watched.winId()), True)
        return False
