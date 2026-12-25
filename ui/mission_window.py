"""Janela "Escolher missão": busca pelo nome do nó ou do planeta."""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import Qt
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import QHBoxLayout, QListWidgetItem

from core.resources import split_mission
from ui.window import CardWindow, RowList, RowView, SearchField

WIDTH = 470
MAX_ROWS = 7.5


def mission_view(label: str) -> RowView:
    """ "Hydron (Sedna)" -> nome à esquerda, planeta à direita."""
    name, _, rest = label.partition(" (")
    return RowView(name, rest.replace(")", "", 1))


def matches(label: str, text: str) -> tuple[int, str] | None:
    """Ordem de uma missão na busca: primeiro as que começam com o texto. None = não serve."""
    where = label.casefold().find(text.casefold().strip())
    return None if where < 0 else (min(where, 1), label)


class MissionWindow(CardWindow):
    """Lista filtrada enquanto se digita; Enter ou clique escolhe."""

    def __init__(self) -> None:
        super().__init__("Escolher missão", "escolher missão", WIDTH)
        self._labels: list[str] = []
        self._on_choose: Callable[[str], None] = lambda _label: None
        self.search = SearchField("Nome da missão ou do planeta", self.k)
        self.list = RowList(self.k)
        self.status = self.label(name="hint", wrap=True)
        self.clear_button = self.button("Limpar missão", lambda: self._choose_label(""))
        footer = QHBoxLayout()
        footer.addWidget(self.clear_button)
        footer.addStretch(1)
        for part in (self.search, self.list, self.status):
            self.body.addWidget(part)
        self.body.addLayout(footer)
        self.search.textChanged.connect(self._filter)
        self.search.returnPressed.connect(self._choose_current)
        self.list.itemClicked.connect(self._choose)
        self.list.itemActivated.connect(self._choose)

    def ask(self, labels: list[str], current: str, on_choose: Callable[[str], None]) -> None:
        self._labels, self._on_choose = labels, on_choose
        self.clear_button.setVisible(bool(current))
        self.search.clear()
        self._filter("")
        if current:
            self.status.setText(f"Agora: {current}")
            self.status.show()
        self.show_at(0.18)
        self.search.setFocus()

    def _filter(self, text: str) -> None:
        found = sorted((order, label) for label in self._labels if (order := matches(label, text)) is not None)
        if not found and split_mission(text.strip()):  # missão sem recompensas não está na lista
            found = [((0, ""), text.strip())]
        self.list.clear()
        for _order, label in found:
            self.list.add(mission_view(label), label)
        self.list.setCurrentRow(0)
        self.list.setVisible(bool(found))
        self.list.fit(MAX_ROWS)
        problem = "" if found else "Não está na lista. Escreva com o planeta, como: Mariana (Earth)." if self._labels else "A lista de missões ainda não chegou."
        self.status.setText(problem)
        self.status.setVisible(bool(problem))
        self.refit()

    def _choose_current(self) -> None:
        if self.list.currentItem() is not None:
            self._choose(self.list.currentItem())

    def _choose(self, row: QListWidgetItem) -> None:
        self._choose_label(row.data(Qt.ItemDataRole.UserRole))

    def _choose_label(self, label: str) -> None:
        if self.isVisible():  # clique e "ativar" podem vir juntos
            self.hide()
            self._on_choose(label)

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802 (nome do Qt)
        if event.key() == Qt.Key.Key_Down and self.search.hasFocus() and self.list.count():
            self.list.setFocus()
            self.list.setCurrentRow(min(1, self.list.count() - 1))
        else:
            super().keyPressEvent(event)
