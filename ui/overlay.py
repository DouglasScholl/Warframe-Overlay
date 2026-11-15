"""Janela do overlay: transparente, sem borda, sempre no topo e click-through.

Ela nunca recebe foco nem mouse (os cliques atravessam para o jogo) e não envia
nenhum input. Só exibe dados que chegam por sinais Qt.
"""

from __future__ import annotations

import sys

from PySide6.QtCore import Qt, QTimer, Signal, Slot
from PySide6.QtWidgets import QHBoxLayout, QVBoxLayout, QWidget

from core.game_window import Rect
from ui.panels import BaroPanel, BuffPanel, CyclesPanel, DropsPanel, MarketPanel, Panel, RivenPanel
from ui.rewards import RewardLabels
from ui.signals import OverlaySignals

# Visual inspirado na interface do jogo: fundo azul-escuro translúcido, filete
# dourado à esquerda, títulos pequenos em maiúsculas e texto azul-claro.
STYLE = """
#panel {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
        stop:0 rgba(14, 26, 46, 225), stop:1 rgba(8, 16, 30, 200));
    border: 1px solid rgba(120, 170, 220, 60);
    border-left: 2px solid rgba(214, 180, 106, 230);
    border-radius: 3px;
}
QLabel {
    color: #dcebff;
    font-family: "Roboto Condensed", "Segoe UI", "Arial Narrow", sans-serif;
    font-size: 12px;
    background: transparent;
}
QLabel#panelTitle {
    color: #d6b46a;
    font-size: 10px;
    font-weight: bold;
    letter-spacing: 2px;
}
QLabel#panelAside {
    color: #8ea5c2;
    font-size: 10px;
}
"""


# Topo de cada coluna, em fração da altura da janela.
LEFT_TOP = 0.10  # abaixo do cabeçalho das telas de menu
RIGHT_TOP = 0.30  # abaixo do minimapa
BUFFS_TOP = 0.42  # abaixo do objetivo da missão (print de 1440x900; não verificado em outras)
WDA_NONE = 0x00000000
WDA_EXCLUDEFROMCAPTURE = 0x00000011


def exclude_from_capture(window_id: int) -> bool:
    """Tira ESTA janela (a do overlay) das capturas de tela (Windows 10 2004+).

    Assim o OCR do overlay não lê os próprios painéis. Não afeta o jogo.
    """
    if sys.platform != "win32":
        return False
    import ctypes

    return bool(ctypes.windll.user32.SetWindowDisplayAffinity(window_id, WDA_EXCLUDEFROMCAPTURE))


def include_in_capture(window_id: int) -> bool:
    """Desfaz exclude_from_capture: a janela volta a aparecer em prints e gravações."""
    if sys.platform != "win32":
        return False
    import ctypes

    return bool(ctypes.windll.user32.SetWindowDisplayAffinity(window_id, WDA_NONE))


class OverlayWindow(QWidget):
    """Cobre a janela do jogo e hospeda um painel por módulo."""

    user_visible_changed = Signal(bool)

    def __init__(
        self,
        hide_from_capture: bool = False,
        hide_in_combat: bool = True,
        combat_show_delay_ms: int = 3000,
    ) -> None:
        super().__init__()
        self._hide_in_combat = hide_in_combat
        self._calm_timer = QTimer(self)
        self._calm_timer.setSingleShot(True)
        self._calm_timer.setInterval(combat_show_delay_ms)
        self._calm_timer.timeout.connect(self._show_panels)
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

        # Duas colunas, longe do que o jogo mostra em missão (objetivo no canto
        # superior esquerdo, minimapa no superior direito):
        # - esquerda: riven e preço, que só aparecem em telas de menu;
        # - direita, a meia altura: recursos, ciclos e Baro.
        # As colunas ficam numa caixa própria, que some em combate; as
        # etiquetas de preço das recompensas ficam fora dela.
        self.panels_box = QWidget(self)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(self.panels_box)
        root = QHBoxLayout(self.panels_box)
        root.setContentsMargins(12, 0, 12, 12)
        self._left = QVBoxLayout()
        self._right = QVBoxLayout()
        for column, panels, side in (
            (self._left, (self.riven, self.market), Qt.AlignmentFlag.AlignLeft),
            (self._right, (self.drops, self.cycles, self.baro), Qt.AlignmentFlag.AlignRight),
        ):
            column.setSpacing(6)
            for panel in panels:
                column.addWidget(panel, alignment=side)
            column.addStretch(1)
        root.addLayout(self._left)
        root.addStretch(1)
        root.addLayout(self._right)

        # Buffs: abaixo do objetivo da missão, fora da caixa que some em combate.
        self.buffs = BuffPanel(self)

        self.rewards = RewardLabels(self)
        self._user_visible = True
        self._has_game = False

    def showEvent(self, event) -> None:  # noqa: N802 (nome do Qt)
        super().showEvent(event)
        if self._hide_from_capture:
            exclude_from_capture(int(self.winId()))

    def set_hide_from_capture(self, hide: bool) -> None:
        """Muda na hora se o overlay aparece em prints (Win+Shift+S, gravação, OBS).

        Prints do próprio jogo (F6) e da Steam (F12) nunca mostram overlays.
        """
        self._hide_from_capture = hide
        if self.isVisible():
            (exclude_from_capture if hide else include_in_capture)(int(self.winId()))

    def resizeEvent(self, event) -> None:  # noqa: N802 (nome do Qt)
        super().resizeEvent(event)
        self.rewards.reposition()
        self._place_buffs()

    def _place_buffs(self) -> None:
        self.buffs.adjustSize()
        self.buffs.move(12, round(BUFFS_TOP * self.height()))
        self.buffs.raise_()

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
        signals.combat_changed.connect(self.set_combat)
        signals.buffs_changed.connect(self.buffs.update_buffs)
        signals.buffs_changed.connect(lambda _b: self._place_buffs())

    @Slot(object)
    def set_game_rect(self, rect: Rect | None) -> None:
        """Acompanha a janela do jogo; None = jogo fechado ou minimizado."""
        self._has_game = rect is not None
        if rect is not None:
            self.setGeometry(rect.left, rect.top, rect.width, rect.height)
            # Os painéis começam abaixo do cabeçalho da tela do jogo, que o
            # overlay lê para saber em que tela o jogador está.
            self._left.setContentsMargins(0, round(LEFT_TOP * rect.height), 0, 0)
            self._right.setContentsMargins(0, round(RIGHT_TOP * rect.height), 0, 0)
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

    def set_panel_enabled(self, key: str, enabled: bool) -> None:
        """Liga/desliga um painel pela chave de core.settings.PANELS."""
        if key == "rewards":
            self.rewards.enabled = enabled
            if not enabled:
                self.rewards.set_tags([])
            return
        panel = {
            "riven": self.riven, "market": self.market, "drops": self.drops,
            "cycles": self.cycles, "baro": self.baro, "buffs": self.buffs,
        }.get(key)
        if panel is not None:
            panel.set_enabled_by_user(enabled)

    @Slot(bool)
    def set_combat(self, in_combat: bool) -> None:
        """Esconde os painéis ao entrar em combate; mostra de novo após um tempo de calma."""
        if not self._hide_in_combat:
            return
        if in_combat:
            self._calm_timer.stop()
            self.panels_box.hide()
        elif self.panels_box.isHidden() and not self._calm_timer.isActive():
            self._calm_timer.start()

    def panels_hidden(self) -> bool:
        return self.panels_box.isHidden()

    def _show_panels(self) -> None:
        self.panels_box.show()

    @Slot()
    def toggle(self) -> None:
        self.set_user_visible(not self._user_visible)

    def _refresh(self) -> None:
        self.setVisible(self._user_visible and self._has_game)
