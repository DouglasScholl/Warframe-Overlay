"""Janela do overlay: transparente, sem borda, sempre no topo e click-through.

Ela nunca recebe foco nem mouse (os cliques atravessam para o jogo) e não envia
nenhum input. Só exibe dados que chegam por sinais Qt.
"""

from __future__ import annotations

import sys

from PySide6.QtCore import QRect, Qt, QTimer, Signal, Slot
from PySide6.QtGui import QImage, QPainter, QPaintEvent
from PySide6.QtWidgets import QWidget

from core.game_window import Rect
from ui.hud import scrim
from ui.images import ImageStore
from ui.panels import (
    BaroPanel,
    BuffPanel,
    CyclesPanel,
    DropsPanel,
    FissuresPanel,
    MarketPanel,
    NoticePanel,
    Panel,
    RivenPanel,
)
from ui.rewards import RewardLabels
from ui.signals import OverlaySignals
from ui.theme import hud_scale

# Onde cada coluna fica, em fração da altura da janela.
LEFT_TOP = 0.135  # abaixo do cabeçalho das telas de menu, que o overlay lê
RIGHT_TOP = 0.30  # abaixo do esquadrão...
RIGHT_TOP_MIN = 0.18  # ...ou mais acima, se o conteúdo não couber até RIGHT_BOTTOM
NOTICE_TOP = 0.115  # canto direito: abaixo do que o leitor olha, acima da coluna
RIGHT_BOTTOM = 0.84  # acima da arma e das habilidades
BUFFS_TOP = 0.42  # abaixo do objetivo da missão (print de 1440x900; não verificado em outras)
BUFFS_TOP_MIN = 0.27
BUFFS_BOTTOM = 0.94
READ_BOTTOM = 0.09  # até aqui o leitor procura o cabeçalho e os buffs: nada escurece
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


class HudColumn(QWidget):
    """Painéis empilhados numa borda da tela, com o escurecido só atrás deles.

    corner: painel fixo no canto, acima da pilha, no mesmo escurecido (dois
    escurecidos sobrepostos apagariam o texto de baixo).
    """

    MARGIN, GAP, FADE_IN, PAD = 30, 24, 230, 110  # px em 1080p

    def __init__(
        self,
        parent: QWidget,
        panels: tuple[Panel, ...],
        top: float,
        top_min: float,
        bottom: float,
        right: bool = False,
        corner: Panel | None = None,
    ) -> None:
        super().__init__(parent)
        self._panels, self._corner = panels, corner
        self._top, self._top_min, self._bottom, self._right = top, top_min, bottom, right
        self._shade: QImage | None = None
        self._shade_box = QRect()
        for panel in self._all():
            panel.setParent(self)
            panel.resized.connect(self.arrange)

    def _all(self) -> tuple[Panel, ...]:
        return (*self._panels, self._corner) if self._corner else self._panels

    def arrange(self) -> None:
        """Posiciona os painéis visíveis; se não couberem, a coluna sobe até top_min."""
        parent = self.parentWidget()
        width, height = parent.width(), parent.height()
        k = hud_scale(height)
        shown = [panel for panel in self._panels if not panel.isHidden()]
        corner = self._corner if self._corner and not self._corner.isHidden() else None
        if not shown and corner is None:
            self.hide()
            return
        gap, margin, pad = round(self.GAP * k), round(self.MARGIN * k), round(self.PAD * k)
        content = sum(panel.height() for panel in shown) + gap * max(0, len(shown) - 1)
        top = max(self._top_min * height, min(self._top * height, self._bottom * height - content))
        wide = min(max(panel.width() for panel in self._all() if not panel.isHidden()) + margin + round(self.FADE_IN * k), width)
        self.setGeometry(width - wide if self._right else 0, 0, wide, height)
        y = round(top)
        first, last = y, y + content
        if corner is not None:
            first = round(NOTICE_TOP * height)
            last = last if shown else first + corner.height()
            corner.move(wide - margin - corner.width() if self._right else margin, first)
        above = min(pad, first - round(READ_BOTTOM * height))
        self._shade_box = QRect(0, first - above, wide, above + last - first + pad)
        for panel in shown:
            panel.move(wide - margin - panel.width() if self._right else margin, y)
            y += panel.height() + gap
        if self._shade is None or self._shade.size() != self._shade_box.size():
            tall = self._shade_box.height()
            self._shade = scrim(wide, tall, self._right, above / tall, pad / tall)
        self.show()
        self.update()

    def set_scale(self, k: float) -> None:
        for panel in self._all():
            panel.set_scale(k)

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802 (nome do Qt)
        if self._shade is not None:
            QPainter(self).drawImage(self._shade_box.topLeft(), self._shade)


class OverlayWindow(QWidget):
    """Cobre a janela do jogo e hospeda um painel por módulo."""

    user_visible_changed = Signal(bool)

    def __init__(
        self,
        hide_from_capture: bool = False,
        hide_in_combat: bool = True,
        combat_show_delay_ms: int = 3000,
        images: ImageStore | None = None,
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

        self.riven = RivenPanel()
        self.market = MarketPanel()
        self.drops = DropsPanel(images=images)
        self.fissures = FissuresPanel()
        self.cycles = CyclesPanel()
        self.baro = BaroPanel()
        self.notices = NoticePanel()

        # Longe do que o jogo mostra em missão (minimapa e objetivo à esquerda,
        # vida, buffs e esquadrão no alto à direita, arma embaixo à direita):
        # - esquerda: riven e preço, que só aparecem em telas de menu;
        # - direita: recursos (em missão) ou fendas (fora dela), ciclos e Baro;
        # - canto direito: os avisos, um por vez.
        # Todas ficam numa caixa própria, que some em combate; os buffs e os
        # preços das recompensas ficam fora dela.
        self.panels_box = QWidget(self)
        self._columns = (
            HudColumn(self.panels_box, (self.riven, self.market), LEFT_TOP, LEFT_TOP, BUFFS_BOTTOM),
            HudColumn(
                self.panels_box, (self.drops, self.fissures, self.cycles, self.baro),
                RIGHT_TOP, RIGHT_TOP_MIN, RIGHT_BOTTOM, right=True, corner=self.notices,
            ),
        )
        self.buffs = BuffPanel()
        self._buff_column = HudColumn(self, (self.buffs,), BUFFS_TOP, BUFFS_TOP_MIN, BUFFS_BOTTOM)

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
        self.panels_box.setGeometry(self.rect())
        for column in (*self._columns, self._buff_column):
            column.set_scale(hud_scale(self.height()))
            column.arrange()
        self.rewards.set_scale(hud_scale(self.height()))

    def panels(self) -> list[Panel]:
        return [self.riven, self.market, self.drops, self.fissures, self.cycles, self.baro]

    def connect_signals(self, signals: OverlaySignals) -> None:
        """Liga cada sinal de dados ao painel correspondente."""
        signals.riven_changed.connect(self.riven.update_grades)
        signals.rewards_changed.connect(self.rewards.set_tags)
        signals.riven_note_changed.connect(self.riven.set_note)
        signals.price_changed.connect(self.market.update_price)
        signals.price_note_changed.connect(self.market.set_note)
        signals.drops_changed.connect(self.drops.update_loot)
        signals.drops_changed.connect(self.fissures.set_mission)
        signals.drops_note_changed.connect(self.drops.set_note)
        signals.fissures_changed.connect(self.fissures.update_fissures)
        signals.notice.connect(self.notices.add)
        signals.cycles_changed.connect(self.cycles.update_cycles)
        signals.baro_changed.connect(self.baro.update_baro)
        signals.world_note_changed.connect(self.cycles.set_note)
        signals.combat_changed.connect(self.set_combat)
        signals.buffs_changed.connect(self.buffs.update_buffs)

    @Slot(object)
    def set_game_rect(self, rect: Rect | None) -> None:
        """Acompanha a janela do jogo; None = jogo fechado ou minimizado."""
        self._has_game = rect is not None
        if rect is not None:
            self.setGeometry(rect.left, rect.top, rect.width, rect.height)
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
            "fissures": self.fissures, "cycles": self.cycles, "baro": self.baro, "buffs": self.buffs,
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
