"""Janela "Meus buffs": cadastro dos buffs que o painel pode mostrar.

Uma linha por buff: nome (como o jogo escreve), o atributo que ele aumenta ou o que
ele faz, bônus por stack e se é buff ou debuff. O painel só dá nome aos cadastrados aqui: o
nome lido na tela é comparado com esta lista, tolerando erros do OCR. Os nomes que o
jogo mostrou e que não estão aqui aparecem no alto, prontos para adicionar. Os desenhos
que ninguém reconheceu também: o jogador diz o nome uma vez, e o leitor passa a saber.
"""

from __future__ import annotations

import unicodedata
from collections.abc import Callable
from pathlib import Path

import numpy as np
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QImage, QPixmap
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCompleter,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLineEdit,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from core.buff_catalog import load_catalog, merge, note_edition, with_limits
from core.buff_look import SLACK_X, SLACK_Y, is_debuff
from core.buffs import EFFECTS_FILE, Effect, Registry, read_effects_table, save_effects
from core.nameless import NAMELESS_FILE, Nameless, NamelessBuffs
from core.unknown_buffs import UNKNOWN_FILE, UnknownBuffs
from ui.theme import EMBER, LIGHT, suggestions_style
from ui.window import CardWindow, Pick, SearchField

WIDTH, TABLE_HEIGHT = 900, 400
KINDS = ("automático", "buff", "debuff")
STRANGERS_PER_ROW, MAX_STRANGERS = 3, 6
MAX_NAMELESS = 3  # desenhos de cada vez: uma linha para cada um
LONG_NAME = 26  # letras; mais que isso não cabe em três cápsulas por linha


def folded(text: str) -> str:
    """Para a busca: sem maiúsculas, acentos nem apóstrofos ("Cat's Eye" -> "cats eye")."""
    plain = unicodedata.normalize("NFKD", text.casefold())
    return "".join(c for c in plain if not unicodedata.combining(c) and c not in "'’")


def look_image(look: np.ndarray) -> QImage:
    """O desenho guardado, sem a margem, em branco sobre nada; em brasa, se é um debuff."""
    color = QColor(EMBER if is_debuff(look) else LIGHT)
    look = np.abs(look[SLACK_Y:-SLACK_Y, SLACK_X:-SLACK_X])
    height, width = look.shape
    pixels = np.empty((height, width, 4), np.uint8)
    pixels[:, :, :3] = color.red(), color.green(), color.blue()
    pixels[:, :, 3] = np.clip(look * (255 / max(1.0, look.max())), 0, 255)
    return QImage(pixels.data, width, height, 4 * width, QImage.Format.Format_RGBA8888).copy()


class NamelessRow(QWidget):
    """Um desenho sem nome: a figura, o que estava escrito nela e o campo para dizer qual é."""

    def __init__(
        self, one: Nameless, names: list[str], window: CardWindow, on_name: Callable[[Nameless, str], None]
    ) -> None:
        super().__init__()
        self.id = one.id
        self._one, self._on_name = one, on_name
        line = QHBoxLayout(self)
        line.setContentsMargins(0, 0, 0, 0)
        line.setSpacing(window.px(12))
        picture = window.label()
        picture.setPixmap(QPixmap.fromImage(look_image(one.look)).scaledToHeight(
            window.px(52), Qt.TransformationMode.SmoothTransformation
        ))
        line.addWidget(picture)
        written = [f"{text} {where}" for text, where in ((one.badge, "em cima"), (one.value, "embaixo")) if text]
        self.note = window.label("Estava com " + " e ".join(written), "hint")
        line.addWidget(self.note, 1)
        self.field = QLineEdit()
        self.field.setPlaceholderText("Nome do buff")
        self.field.setFixedWidth(window.px(320))
        self._suggestions = QCompleter(names, self.field)
        self._suggestions.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        self._suggestions.setFilterMode(Qt.MatchFlag.MatchContains)
        self._suggestions.popup().setStyleSheet(suggestions_style(window.k))
        self.field.setCompleter(self._suggestions)
        self.field.returnPressed.connect(self._entered)
        line.addWidget(self.field)
        line.addWidget(window.button("Dar nome", self.give))

    def _entered(self) -> None:
        if not self._suggestions.popup().isVisible():  # com a lista aberta, Enter escolhe nela
            self.give()

    def give(self) -> None:
        self._on_name(self._one, self.field.text().strip())


class BuffEditorWindow(CardWindow):
    """Editor do efeitos.json. on_saved: avisa o leitor para recarregar o cadastro."""

    def __init__(self, folder: Path, on_saved: Callable[[], None]) -> None:
        super().__init__("Meus buffs", "meus buffs", WIDTH)
        self._folder = folder
        self._on_saved = on_saved
        self._summary = ""  # quantos buffs há, para quando a busca está vazia
        self._stranger_buttons: list[QPushButton] = []
        self._nameless_rows: list[NamelessRow] = []

        self.body.addWidget(self.label(
            "O painel dá nome ao que está nesta lista. Escreva o nome como no jogo; pequenos erros de "
            "leitura são tolerados. O valor por stack (ex.: 2%) é multiplicado pelos stacks do jogo.",
            "hint", wrap=True,
        ))
        self._unknown = UnknownBuffs(folder / UNKNOWN_FILE)
        self.strangers = self._strangers_section()
        self.body.addWidget(self.strangers)
        self._drawings = NamelessBuffs(folder / NAMELESS_FILE)
        self.nameless = self._nameless_section()
        self.body.addWidget(self.nameless)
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
        self.table.setFixedHeight(self.px(TABLE_HEIGHT))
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

    # --- sem nome ---

    def _nameless_section(self) -> QWidget:
        """Desenhos que ninguém reconheceu. Some quando não há nenhum."""
        section = QWidget()
        column = self._nameless_column = QVBoxLayout(section)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(self.px(2))
        top = QHBoxLayout()
        self._nameless_note = self.label(name="hint")
        top.addWidget(self._nameless_note, 1)
        ignore = self.button("Não são buffs", self.ignore_nameless)
        ignore.setToolTip("O painel deixa de mostrar estes desenhos, e eles não aparecem mais aqui")
        top.addWidget(ignore)
        column.addLayout(top)
        return section

    def nameless_rows(self) -> list[NamelessRow]:
        return self._nameless_rows

    def _show_nameless(self) -> None:
        for row in self._nameless_rows:
            self._nameless_column.removeWidget(row)
            row.hide()
            row.deleteLater()
        waiting = self._drawings.waiting()
        registered = self.rows() if waiting else []
        names = self._unknown.names(Registry(registered)) + sorted(name for name, _ in registered)
        self._nameless_rows = [NamelessRow(one, names, self, self.name_drawing) for one in waiting[:MAX_NAMELESS]]
        for row in self._nameless_rows:
            self._nameless_column.addWidget(row)
        more = len(waiting) - len(self._nameless_rows)
        self._nameless_note.setText(
            "Estes apareceram sem nome no jogo. Quais são?" + (f" Depois destes há mais {more}." if more > 0 else "")
        )
        self.nameless.setVisible(bool(waiting))
        # A tabela cede o lugar: a janela não cresce, e o Salvar não sai das telas baixas.
        self._nameless_column.activate()
        taken = self._nameless_column.sizeHint().height() + self.body.spacing() if waiting else 0
        self.table.setFixedHeight(self.px(TABLE_HEIGHT) - taken)
        if self.isVisible():
            self.refit()

    def name_drawing(self, one: Nameless, text: str) -> None:
        """O jogador disse qual é. Vale na hora, sem mexer no que ele estava editando na tabela."""
        if not text:
            self.status.setText("Escreva o nome do buff primeiro.")
            return
        found = Registry(self.rows()).match(text)
        name, effect = found or (text, Effect())
        path = self._folder / EFFECTS_FILE
        saved = read_effects_table(path)
        if all(other != name for other, _ in saved):
            try:
                save_effects(path, [*saved, (name, effect)])
            except OSError as exc:
                self.status.setText(f"Não foi possível salvar ({exc}).")
                return
        if found is None:
            row = self.table.rowCount()
            self.table.insertRow(row)
            self._fill(row, name, effect)
        self._drawings.give(one.id, name)
        self._on_saved()
        self._show_strangers()
        self._show_nameless()
        self._filter(self.search.text())
        self.status.setText(
            f"Pronto: esse é {name}." if found else f"Pronto: esse é {name}, que entrou no fim da lista."
        )

    def ignore_nameless(self) -> None:
        self._drawings.ignore([row.id for row in self._nameless_rows])
        self._on_saved()
        self._show_nameless()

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
        self._show_nameless()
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
