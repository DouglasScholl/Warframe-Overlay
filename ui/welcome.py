"""Primeira abertura: três passos curtos para o overlay começar funcionando."""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QHideEvent, QPainter, QPaintEvent, QPen
from PySide6.QtWidgets import QCheckBox, QGridLayout, QHBoxLayout, QVBoxLayout, QWidget

from core.game_window import Rect
from core.health import Item, headline
from core.settings import PANELS, UserSettings
from ui.health import REFRESH_MS, HealthList
from ui.settings import fill_resolutions, name_automatic
from ui.theme import LIGHT, LINE
from ui.window import CardWindow, Check, Pick

WIDTH = 600
STEPS = ("O jogo", "O que mostrar", "Teste rápido")
TESTED = ("game", "log", "reader", "buffs")  # o que depende do jogo aberto


class _Dots(QWidget):
    """Em que passo está: o círculo cheio."""

    SIDE, GAP = 11, 10

    def __init__(self, count: int, k: float) -> None:
        super().__init__()
        self._count, self._k, self.current = count, k, 0
        self.setFixedSize(round((count * (self.SIDE + self.GAP) + 2) * k), round((self.SIDE + 4) * k))

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802 (nome do Qt)
        p, k = QPainter(self), self._k
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        for i in range(self._count):
            here = i == self.current
            p.setPen(QPen(QColor(LIGHT if here else LINE), 1.6 * k))
            p.setBrush(QColor(LIGHT) if here else Qt.BrushStyle.NoBrush)
            p.drawEllipse(QRectF((2 + i * (self.SIDE + self.GAP)) * k, 2 * k, self.SIDE * k, self.SIDE * k))


class WelcomeWindow(CardWindow):
    """chosen(painéis, resolução) sai a cada passo; finished, uma vez por abertura, ao terminar ou fechar."""

    chosen = Signal(object, str)
    finished = Signal()
    action_requested = Signal(str)

    def __init__(self, settings: UserSettings, check: Callable[[], list[Item]]) -> None:
        super().__init__("Bem-vindo ao WF Overlay", "passo a passo", WIDTH)
        self._check = check
        self.step = 0
        self.section = self.label(name="section")
        self.body.addWidget(self.section)
        self._pages = [self._game_page(), self._panels_page(), self._test_page()]
        for page in self._pages:
            self.body.addWidget(page)
        self.set_settings(settings)

        self._dots = _Dots(len(STEPS), self.k)
        self.back = self.button("Voltar", lambda: self._go(self.step - 1))
        self.next = self.button("Continuar", self._advance, main=True)
        footer = QHBoxLayout()
        footer.setSpacing(self.px(10))
        footer.addWidget(self._dots)
        footer.addStretch(1)
        footer.addWidget(self.back)
        footer.addWidget(self.next)
        self.body.addSpacing(self.px(6))
        self.body.addLayout(footer)

        self._timer = QTimer(self)
        self._timer.setInterval(REFRESH_MS)
        self._timer.timeout.connect(self.refresh)
        self._show_step()

    # --- páginas ---

    def _page(self) -> tuple[QWidget, QVBoxLayout]:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(self.px(10))
        return page, layout

    def _game_page(self) -> QWidget:
        page, layout = self._page()
        layout.addWidget(self.label(
            "O overlay fica por cima do Warframe e só olha: não lê a memória, não aperta nada e não muda o jogo.",
            wrap=True,
        ))
        layout.addWidget(self.label(
            "Deixe o jogo em inglês e, nas opções de vídeo, em borderless ou windowed. "
            "Em tela cheia, nada aparece por cima dele.",
            wrap=True,
        ))
        layout.addSpacing(self.px(6))
        layout.addWidget(self.label("Resolução do jogo", "strong"))
        self.resolution = Pick(self.k)
        fill_resolutions(self.resolution)
        layout.addWidget(self.resolution)
        layout.addWidget(self.label("Deixe na automática. Troque só se os textos saírem do lugar.", "hint", wrap=True))
        return page

    def _panels_page(self) -> QWidget:
        page, layout = self._page()
        grid = QGridLayout()
        grid.setSpacing(0)
        self.panel_boxes: dict[str, QCheckBox] = {}
        for key, text in PANELS.items():
            box = Check(text, self.k)
            grid.addWidget(box, *divmod(len(self.panel_boxes), 2))
            self.panel_boxes[key] = box
        layout.addLayout(grid)
        layout.addWidget(self.label(
            "Os buffs mais comuns já vêm cadastrados. Os que faltarem entram em Meus buffs, no ícone da bandeja. "
            "Tudo isto muda depois em Configurações.",
            "hint", wrap=True,
        ))
        return page

    def _test_page(self) -> QWidget:
        page, layout = self._page()
        self.hint = self.label(wrap=True)
        layout.addWidget(self.hint)
        self.list = HealthList(self.k)
        self.list.action_requested.connect(self.action_requested)
        self.list.resized.connect(self.refit)
        layout.addWidget(self.list)
        return page

    # --- o que chega de fora ---

    def set_settings(self, settings: UserSettings) -> None:
        self.resolution.setCurrentIndex(max(0, self.resolution.findData(settings.resolution)))
        for key, box in self.panel_boxes.items():
            box.setChecked(settings.panel_enabled(key))

    def set_window(self, window: Rect | None) -> None:
        name_automatic(self.resolution, window)

    def refresh(self) -> None:
        items = self._check()
        tested = [item for item in items if item.key in TESTED]
        ready = headline(tested) == "Tudo funcionando."
        self.hint.setText(
            f"{headline(tested)} Bom jogo, Tenno." if ready
            else "Abra o jogo e entre numa missão. Os círculos se completam sozinhos."
        )
        self.list.set_items(tested)

    # --- passos ---

    def _advance(self) -> None:
        if self.step == len(STEPS) - 1:
            self.dismiss()
        else:
            self._choose()
            self._go(self.step + 1)

    def _go(self, step: int) -> None:
        self.step = step
        self._show_step()

    def _show_step(self) -> None:
        self.section.setText(STEPS[self.step])
        for i, page in enumerate(self._pages):
            page.setVisible(i == self.step)
        self._dots.current = self.step
        self._dots.setAccessibleName(f"Passo {self.step + 1} de {len(STEPS)}")
        self._dots.update()
        self.back.setVisible(self.step > 0)
        testing = self.step == len(STEPS) - 1
        self.next.setText("Pronto" if testing else "Continuar")
        if testing:
            self.refresh()
            self._timer.start()
        else:
            self._timer.stop()
        self.refit()

    def _choose(self) -> None:
        self.chosen.emit(
            {key: box.isChecked() for key, box in self.panel_boxes.items()}, self.resolution.currentData()
        )

    def dismiss(self) -> None:
        self._choose()
        self.hide()
        self.finished.emit()

    def hideEvent(self, event: QHideEvent) -> None:  # noqa: N802 (nome do Qt)
        super().hideEvent(event)
        self._timer.stop()

    def open(self) -> None:
        self._go(0)
        self.show_at(0.15)
        self.next.setFocus()
