"""Janela "Fendas": o que está aberto agora e o filtro que vale para o painel e o aviso."""

from __future__ import annotations

from collections.abc import Iterable
from datetime import datetime

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QCheckBox, QGridLayout, QListWidget

from core.fissures import KINDS, MISSIONS, TIERS, Fissure, FissureFilter, open_fissures
from core.worldstate import time_left
from ui.window import CardWindow, Check, RowList, RowView

WIDTH = 640
COLUMNS = 3
MAX_ROWS = 3.5


class FissuresWindow(CardWindow):
    """Cada escolha vale na hora: `changed` sai com o novo FissureFilter."""

    changed = Signal(object)  # FissureFilter

    def __init__(self, wanted: FissureFilter) -> None:
        super().__init__("Fendas do Void", "fendas", WIDTH)
        self._fissures: list[Fissure] = []
        self._now: datetime | None = None

        self.tier_boxes = self._group("Relíquia", {t: t for t in TIERS}, wanted.tiers)[0]
        missions = sorted({*MISSIONS, *wanted.missions})
        self.mission_boxes, self._mission_grid = self._group("Missão", {m: m for m in missions}, wanted.missions)
        self.kind_boxes = self._group("Tipo", KINDS, wanted.kinds)[0]
        self.body.addWidget(self.label("Grupo sem nada marcado vale como qualquer um.", "hint", wrap=True))

        self.notify_box = Check("Avisar no canto da tela quando abrir uma destas", self.k)
        self.notify_box.setChecked(wanted.notify)
        self.notify_box.toggled.connect(self._choice_changed)
        self.body.addWidget(self.notify_box)

        self.body.addWidget(self.label("Abertas agora", "section"))
        self.list = RowList(self.k)  # só para ler: nenhuma linha se acende
        self.list.setSelectionMode(QListWidget.SelectionMode.NoSelection)
        self.list.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.list.setCursor(Qt.CursorShape.ArrowCursor)
        self.list.viewport().setCursor(Qt.CursorShape.ArrowCursor)
        self.body.addWidget(self.list)
        self.status = self.label(name="hint", wrap=True)
        self.body.addWidget(self.status)
        self._show_list()

    def _group(self, title: str, names: dict[str, str], chosen: Iterable[str]) -> tuple[dict[str, QCheckBox], QGridLayout]:
        self.body.addWidget(self.label(title, "section"))
        grid = QGridLayout()
        grid.setSpacing(0)
        boxes: dict[str, QCheckBox] = {}
        for column in range(COLUMNS):
            grid.setColumnStretch(column, 1)
        for key, text in names.items():
            self._add_box(grid, boxes, key, text, key in chosen)
        self.body.addLayout(grid)
        return boxes, grid

    def _add_box(self, grid: QGridLayout, boxes: dict[str, QCheckBox], key: str, text: str, checked: bool) -> None:
        box = Check(text, self.k)
        box.setChecked(checked)
        box.toggled.connect(self._choice_changed)
        grid.addWidget(box, *divmod(len(boxes), COLUMNS))
        boxes[key] = box

    def current(self) -> FissureFilter:
        def chosen(boxes: dict[str, QCheckBox]) -> tuple[str, ...]:
            return tuple(key for key, box in boxes.items() if box.isChecked())

        return FissureFilter(
            chosen(self.tier_boxes), chosen(self.mission_boxes), chosen(self.kind_boxes), self.notify_box.isChecked()
        )

    def set_fissures(self, fissures: list[Fissure], now: datetime) -> None:
        """As fendas que a API mandou por último."""
        self._fissures, self._now = fissures, now
        for mission in sorted({f.mission for f in fissures} - set(self.mission_boxes)):
            self._add_box(self._mission_grid, self.mission_boxes, mission, mission, False)
        self._show_list()

    def _choice_changed(self) -> None:
        self._show_list()
        self.changed.emit(self.current())

    def _show_list(self) -> None:
        found = open_fissures(self._fissures, self.current(), self._now) if self._now else []
        self.list.clear()
        for fissure in found:
            self.list.add(RowView(fissure.name, fissure.where, time_left(fissure.expires_at, self._now)), None)
        self.list.setVisible(bool(found))
        self.list.fit(MAX_ROWS)
        missing = "Nenhuma com este filtro." if self._fissures else "A lista de fendas ainda não chegou."
        self.status.setText("" if found else missing)
        self.status.setVisible(not found)
        self.refit()

    def open(self) -> None:
        self.show_at(0.08)
        self.setFocus()
