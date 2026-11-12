"""Janela do overlay: transparente, sem borda, sempre no topo e click-through.

Ela nunca recebe foco nem mouse (os cliques atravessam para o jogo) e não envia
nenhum input. Só exibe dados que chegam por sinais Qt.
"""

from __future__ import annotations

import sys

from PySide6.QtCore import Qt, Signal, Slot
from PySide6.QtWidgets import QVBoxLayout, QWidget

from core.game_window import Rect
from ui.panels import BaroPanel, CyclesPanel, DropsPanel, MarketPanel, Panel, RivenPanel
from ui.rewards import RewardLabels
from ui.signals import OverlaySignals

STYLE = """
#panel {
    background: rgba(10, 14, 20, 200);
    border: 1px solid rgba(255, 255, 255, 40);
    border-radius: 6px;
}
QLabel { color: #e8e8e8; font-size: 13px; }
QLabel#panelTitle { color: #d4b36a; font-size: 11px; font-weight: bold; }
"""


PANELS_TOP = 0.10  # fração da altura da janela
WDA_EXCLUDEFROMCAPTURE = 0x00000011


def exclude_from_capture(window_id: int) -> bool:
    """Tira ESTA janela (a do overlay) das capturas de tela (Windows 10 2004+).

    Assim o OCR do overlay não lê os próprios painéis. Não afeta o jogo.
    """
    if sys.platform != "win32":
        return False
    import ctypes

    return bool(ctypes.windll.user32.SetWindowDisplayAffinity(window_id, WDA_EXCLUDEFROMCAPTURE))


class OverlayWindow(QWidget):
    """Cobre a janela do jogo e hospeda um painel por módulo."""

    user_visible_changed = Signal(bool)

    def __init__(self, hide_from_capture: bool = False) -> None:
        super().__init__()
        self._hide_from_capture = hide_from_capture
        self.setWindowTitle("WF Overlay")
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
            | Qt.WindowType.WindowTransparentForInput
            | Qt.WindowType.WindowDoesNotAcceptFocus
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setStyleSheet(STYLE)

        self.riven = RivenPanel()
        self.market = MarketPanel()
        self.drops = DropsPanel()
        self.cycles = CyclesPanel()
        self.baro = BaroPanel()

        layout = QVBoxLayout(self)
        self._layout = layout
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(8)
        for panel in self.panels():
            layout.addWidget(panel, alignment=Qt.AlignmentFlag.AlignLeft)
        layout.addStretch(1)

        self.rewards = RewardLabels(self)
        self._user_visible = True
        self._has_game = False

    def showEvent(self, event) -> None:  # noqa: N802 (nome do Qt)
        super().showEvent(event)
        if self._hide_from_capture:
            exclude_from_capture(int(self.winId()))

    def resizeEvent(self, event) -> None:  # noqa: N802 (nome do Qt)
        super().resizeEvent(event)
        self.rewards.reposition()

    def panels(self) -> list[Panel]:
        return [self.riven, self.market, self.drops, self.cycles, self.baro]

    def connect_signals(self, signals: OverlaySignals) -> None:
        """Liga cada sinal de dados ao painel correspondente."""
        signals.riven_changed.connect(self.riven.update_grades)
        signals.rewards_changed.connect(self.rewards.set_tags)
        signals.riven_note_changed.connect(self.riven.set_note)
        signals.price_changed.connect(self.market.update_price)
        signals.price_note_changed.connect(self.market.set_note)
        signals.drops_changed.connect(self.drops.update_loot)
        signals.drops_note_changed.connect(self.drops.set_note)
        signals.cycles_changed.connect(self.cycles.update_cycles)
        signals.baro_changed.connect(self.baro.update_baro)
        signals.world_note_changed.connect(self.cycles.set_note)

    @Slot(object)
    def set_game_rect(self, rect: Rect | None) -> None:
        """Acompanha a janela do jogo; None = jogo fechado ou minimizado."""
        self._has_game = rect is not None
        if rect is not None:
            self.setGeometry(rect.left, rect.top, rect.width, rect.height)
            # Os painéis começam abaixo do cabeçalho da tela do jogo, que o
            # overlay lê para saber em que tela o jogador está.
            self._layout.setContentsMargins(16, round(PANELS_TOP * rect.height), 16, 16)
        self._refresh()

    def user_visible(self) -> bool:
        return self._user_visible

    @Slot(bool)
    def set_user_visible(self, visible: bool) -> None:
        """Mostrar/ocultar pedido pelo usuário (ícone da bandeja)."""
        if visible == self._user_visible:
            return
        self._user_visible = visible
        self._refresh()
        self.user_visible_changed.emit(visible)

    @Slot()
    def toggle(self) -> None:
        self.set_user_visible(not self._user_visible)

    def _refresh(self) -> None:
        self.setVisible(self._user_visible and self._has_game)
