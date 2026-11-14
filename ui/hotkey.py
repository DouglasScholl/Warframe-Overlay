"""Atalho global (Windows) que alterna o overlay.

Usa RegisterHotKey: o Windows manda WM_HOTKEY para a fila desta thread quando a
combinação é pressionada, e um filtro de eventos nativos do Qt a recebe. Sem
hook de teclado e sem enviar input. Fora do Windows não faz nada.
"""

from __future__ import annotations

import logging
import sys

from PySide6.QtCore import QAbstractNativeEventFilter, QCoreApplication, QObject, Signal

from core.hotkey import MOD_NOREPEAT, parse_hotkey

WM_HOTKEY = 0x0312
_HOTKEY_ID = 0x5746  # "WF"; qualquer número de 0x0000 a 0xBFFF serve

log = logging.getLogger(__name__)


class _Filter(QAbstractNativeEventFilter):
    def __init__(self, on_hotkey) -> None:
        super().__init__()
        self._on_hotkey = on_hotkey

    def nativeEventFilter(self, event_type, message):  # noqa: N802 (nome do Qt)
        import ctypes.wintypes

        if bytes(event_type) == b"windows_generic_MSG":
            msg = ctypes.wintypes.MSG.from_address(int(message))
            if msg.message == WM_HOTKEY and msg.wParam == _HOTKEY_ID:
                self._on_hotkey()
                return True, 0
        return False, 0


class GlobalHotkey(QObject):
    """Emite `activated` quando o atalho é pressionado, mesmo com o jogo em foco."""

    activated = Signal()

    def __init__(self, text: str, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.text = text
        self._modifiers, self._vk = parse_hotkey(text)
        self._filter: _Filter | None = None
        self.registered = False

    def register(self) -> bool:
        """Registra o atalho. False fora do Windows ou se outro programa já o usa."""
        if sys.platform != "win32" or self.registered:
            return self.registered
        import ctypes

        ok = ctypes.windll.user32.RegisterHotKey(
            None, _HOTKEY_ID, self._modifiers | MOD_NOREPEAT, self._vk
        )
        if not ok:
            log.warning("atalho %s indisponível (já usado por outro programa?)", self.text)
            return False
        self._filter = _Filter(self.activated.emit)
        QCoreApplication.instance().installNativeEventFilter(self._filter)
        self.registered = True
        return True

    def unregister(self) -> None:
        if not self.registered:
            return
        import ctypes

        ctypes.windll.user32.UnregisterHotKey(None, _HOTKEY_ID)
        QCoreApplication.instance().removeNativeEventFilter(self._filter)
        self._filter = None
        self.registered = False
