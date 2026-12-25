"""Janela "Meus buffs": cadastro dos buffs que o painel pode mostrar.

Uma linha por buff: nome (como o jogo escreve), o atributo que ele aumenta ou o que
ele faz, bônus por stack e se é buff ou debuff. O painel só mostra buffs cadastrados aqui: o
nome lido na tela é comparado com esta lista, tolerando erros do OCR. Os nomes que o
jogo mostrou e que não estão aqui aparecem no alto, prontos para adicionar.
"""

from __future__ import annotations

import unicodedata
from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractItemView,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QWidget,
)

from core.buff_catalog import load_catalog, merge, note_edition, with_limits
from core.buffs import EFFECTS_FILE, Effect, Registry, read_effects_table, save_effects
from core.unknown_buffs import UNKNOWN_FILE, UnknownBuffs
from ui.window import CardWindow, Pick, SearchField

WIDTH = 900
KINDS = ("automático", "buff", "debuff")
STRANGERS_PER_ROW, MAX_STRANGERS = 3, 6
LONG_NAME = 26  # letras; mais que isso não cabe em três cápsulas por linha


def folded(text: str) -> str:
    """Para a busca: sem maiúsculas, acentos nem apóstrofos ("Cat's Eye" -> "cats eye")."""
    plain = unicodedata.normalize("NFKD", text.casefold())
    return "".join(c for c in plain if not unicodedata.combining(c) and c not in "'’")


class BuffEditorWindow(CardWindow):
    """Editor do efeitos.json. on_saved: avisa o leitor para recarregar o cadastro."""

    def __init__(self, folder: Path, on_saved: Callable[[], None]) -> None:
        super().__init__("Meus buffs", "meus buffs", WIDTH)
        self._folder = folder
        self._on_saved = on_saved
        self._summary = ""  # quantos buffs há, para quando a busca está vazia
        self._stranger_buttons: list[QPushButton] = []

        self.body.addWidget(self.label(
            "O painel só mostra o que está nesta lista. Escreva o nome como no jogo; pequenos erros de "
            "leitura são tolerados. O valor por stack (ex.: 2%) é multiplicado pelos stacks do jogo.",
            "hint", wrap=True,
        ))
        self._unknown = UnknownBuffs(folder / UNKNOWN_FILE)
        self.strangers = self._strangers_section()
        self.body.addWidget(self.strangers)
        self.search = SearchField("Nome do buff ou o que ele faz", self.k)
        self.search.textChanged.connect(self._filter)
        self.body.addWidget(self.search)
        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(["Nome", "Atributo", "Por stack", "Tipo"])
        self.table.horizontalHeader().setDefaultAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        self.table.horizontalHeader().setHighlightSections(False)
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.table.setColumnWidth(0, self.px(236))
        self.table.setColumnWidth(2, self.px(100))
        self.table.setColumnWidth(3, self.px(150))
        self.table.verticalHeader().hide()
        self.table.verticalHeader().setDefaultSectionSize(self.px(44))
        self.table.setShowGrid(False)
        self.table.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.table.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.table.setFixedHeight(self.px(400))
        self.body.addWidget(self.table)

        self.status = self.label(name="hint", wrap=True)
        self.body.addWidget(self.status)
        fill = self.button("Trazer do catálogo", self.fill_from_catalog)
        fill.setToolTip("Os buffs novos entram sozinhos; este botão traz de volta também os que você removeu")
        footer = QHBoxLayout()
        footer.setSpacing(self.px(10))
        footer.addWidget(self.button("Adicionar", self.add_row, icon="plus"))
        footer.addWidget(self.button("Remover", self.remove_selected))
        footer.addWidget(fill)
        footer.addStretch(1)
        footer.addWidget(self.button("Salvar", self.save, main=True))
        self.body.addLayout(footer)
        self.reload()

    def set_on_saved(self, on_saved: Callable[[], None]) -> None:
        self._on_saved = on_saved

    # --- vistos no jogo ---

    def _strangers_section(self) -> QWidget:
        """Nomes que o jogo mostrou e que não estão na lista. Some quando não há nenhum."""
        section = QWidget()
        grid = self._stranger_grid = QGridLayout(section)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setSpacing(self.px(10))
        self._stranger_note = self.label(name="hint")
        grid.addWidget(self._stranger_note, 0, 0, 1, STRANGERS_PER_ROW - 1)
        ignore = self.button("Ignorar estes", self.ignore_strangers)
        ignore.setToolTip("Para nomes lidos errado ou que não são buffs: não aparecem mais aqui")
        grid.addWidget(ignore, 0, STRANGERS_PER_ROW - 1, Qt.AlignmentFlag.AlignRight)
        for column in range(STRANGERS_PER_ROW):
            grid.setColumnStretch(column, 1)
        return section

    def stranger_buttons(self) -> list[QPushButton]:
        return self._stranger_buttons

    def _show_strangers(self) -> None:
        for button in self._stranger_buttons:
            self._stranger_grid.removeWidget(button)
            button.hide()
            button.deleteLater()
        names = self._unknown.names(Registry(self.rows()))
        self._stranger_buttons = []
        for i, name in enumerate(names[:MAX_STRANGERS]):
            text = name if len(name) <= LONG_NAME else name[: LONG_NAME - 1].rstrip() + "…"
            button = self.button(text, lambda name=name: self.add_stranger(name), icon="plus")
            button.setToolTip(name)
            self._stranger_grid.addWidget(button, 1 + i // STRANGERS_PER_ROW, i % STRANGERS_PER_ROW)
            self._stranger_buttons.append(button)
        more = len(names) - len(self._stranger_buttons)
        self._stranger_note.setText(
            "O jogo mostrou estes nomes, que não estão na lista." + (f" Há mais {more}." if more > 0 else "")
        )
        self.strangers.setVisible(bool(names))
        if self.isVisible():
            self.refit()

    def add_stranger(self, name: str) -> None:
        """Entra na lista com o nome pronto; falta dizer o que ele faz e salvar."""
        self._append(name, 1)
        self._show_strangers()
        self.status.setText(f"{name} entrou no fim da lista. Escreva o que ele faz, se souber, e salve.")

    def ignore_strangers(self) -> None:
        self._unknown.ignore([button.toolTip() for button in self._stranger_buttons])
        self._show_strangers()

    # --- busca ---

    def _filter(self, text: str) -> None:
        wanted = folded(text.strip())
        self.table.clearSelection()  # senão "Remover" levaria uma linha fora da vista
        found = 0
        for row in range(self.table.rowCount()):
            hidden = bool(wanted) and not any(wanted in folded(self.table.item(row, col).text()) for col in (0, 1))
            self.table.setRowHidden(row, hidden)
            found += not hidden
        if not wanted:
            self.status.setText(self._summary)
        elif found:
            self.status.setText(f"{found} de {self.table.rowCount()} buffs.")
        else:
            self.status.setText("Nada com esse texto na lista. Se o buff é novo, clique em Adicionar.")

    # --- dados ---

    def reload(self) -> None:
        """Lê de novo o efeitos.json, com os campos vazios completados como no painel."""
        catalog = load_catalog()
        rows = with_limits(read_effects_table(self._folder / EFFECTS_FILE), catalog)
        # Todas as linhas de uma vez: uma a uma, com a janela aberta, mil buffs levavam 3 s.
        self.table.setUpdatesEnabled(False)
        self.table.setRowCount(0)
        self.table.setRowCount(len(rows))
        for row, (name, effect) in enumerate(rows):
            self._fill(row, name, effect)
        self.table.setUpdatesEnabled(True)
        missing = merge(rows, catalog)[1]
        self._summary = (
            "Nenhum buff cadastrado ainda. O catálogo traz arcanos, mods e habilidades prontos." if not rows
            else f"{len(rows)} buffs cadastrados." + (f" O catálogo tem mais {missing}." if missing else "")
        )
        self._show_strangers()
        self._filter(self.search.text())

    def _fill(self, row: int, name: str, effect: Effect) -> None:
        name_item = QTableWidgetItem(name)
        name_item.setData(Qt.ItemDataRole.UserRole, effect.max_stacks)  # teto do catálogo, sem coluna
        self.table.setItem(row, 0, name_item)
        attribute_item = QTableWidgetItem(effect.attribute)
        attribute_item.setToolTip(effect.attribute)  # inteiro, quando a coluna corta
        self.table.setItem(row, 1, attribute_item)
        self.table.setItem(row, 2, QTableWidgetItem(effect.per_stack))
        kind = Pick(self.k)
        kind.addItems(KINDS)
        kind.setCurrentIndex(0 if effect.debuff is None else 2 if effect.debuff else 1)
        self.table.setCellWidget(row, 3, kind)

    def _append(self, name: str, column: int) -> None:
        """Linha nova no fim, à vista, já escrevendo na coluna dada."""
        self.search.clear()
        row = self.table.rowCount()
        self.table.insertRow(row)
        self._fill(row, name, Effect())
        self.table.scrollToBottom()
        self.table.setCurrentCell(row, column)
        self.table.editItem(self.table.item(row, column))

    def add_row(self) -> None:
        self._append("", 0)

    def remove_selected(self) -> None:
        for index in sorted({i.row() for i in self.table.selectedIndexes()}, reverse=True):
            self.table.removeRow(index)

    def fill_from_catalog(self) -> None:
        """Junta o catálogo do WFCD (vem com o programa) e salva. O que já existe não muda."""
        catalog = load_catalog()
        if not catalog:
            self.status.setText("Catálogo não encontrado na instalação.")
            return
        rows, added = merge(self.rows(), catalog)
        try:
            save_effects(self._folder / EFFECTS_FILE, rows)
            note_edition(self._folder)
        except OSError as exc:
            self.status.setText(f"Não foi possível salvar ({exc}).")
            return
        self._on_saved()
        self.reload()
        self.status.setText(f"{added} buffs do catálogo adicionados ({len(rows)} no total).")

    def rows(self) -> list[tuple[str, Effect]]:
        """(nome, efeito) de cada linha com nome."""
        out = []
        for row in range(self.table.rowCount()):
            def text(col: int) -> str:
                item = self.table.item(row, col)
                return item.text().strip() if item else ""

            choice = self.table.cellWidget(row, 3).currentIndex()
            name_item = self.table.item(row, 0)
            limit = name_item.data(Qt.ItemDataRole.UserRole) if name_item else None
            if text(0):
                out.append((text(0), Effect(
                    text(1), None if choice == 0 else choice == 2, text(2),
                    limit if isinstance(limit, int) and limit > 0 else None,
                )))
        return out

    def save(self) -> None:
        rows = self.rows()
        try:
            save_effects(self._folder / EFFECTS_FILE, rows)
        except OSError as exc:
            self.status.setText(f"Não foi possível salvar ({exc}).")
            return
        self._unknown.forget(Registry(rows))
        self._on_saved()
        self.reload()
        self.status.setText("Salvo. O painel já usa o cadastro novo.")

    # --- janela ---

    def open(self) -> None:
        self.search.clear()
        self.reload()
        self.show_at(0.1)
        self.search.setFocus()
