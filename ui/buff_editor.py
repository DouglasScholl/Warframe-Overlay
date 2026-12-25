"""Janela "Meus buffs": cadastro dos buffs que o painel pode mostrar.

Uma linha por buff: nome (como o jogo escreve), o atributo que ele aumenta ou o que
ele faz, bônus por stack e se é buff ou debuff. O painel só mostra buffs cadastrados aqui: o
nome lido na tela é comparado com esta lista, tolerando erros do OCR.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QAbstractItemView, QHBoxLayout, QHeaderView, QTableWidget, QTableWidgetItem

from core.buff_catalog import load_catalog, merge, with_limits
from core.buffs import EFFECTS_FILE, Effect, read_effects_table, save_effects
from ui.window import CardWindow, Pick

WIDTH = 900
KINDS = ("automático", "buff", "debuff")


class BuffEditorWindow(CardWindow):
    """Editor do efeitos.json. on_saved: avisa o leitor para recarregar o cadastro."""

    def __init__(self, folder: Path, on_saved: Callable[[], None]) -> None:
        super().__init__("Meus buffs", "meus buffs", WIDTH)
        self._folder = folder
        self._on_saved = on_saved

        self.body.addWidget(self.label(
            "O painel só mostra o que está nesta lista. Escreva o nome como no jogo; pequenos erros de "
            "leitura são tolerados. O valor por stack (ex.: 2%) é multiplicado pelos stacks do jogo.",
            "hint", wrap=True,
        ))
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
        fill.setToolTip("Adiciona arcanos, mods e habilidades do WFCD que ainda não estão na lista")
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

    # --- dados ---

    def reload(self) -> None:
        """Lê de novo o efeitos.json, com os campos vazios completados como no painel."""
        self.table.setRowCount(0)
        catalog = load_catalog()
        rows = with_limits(read_effects_table(self._folder / EFFECTS_FILE), catalog)
        for name, effect in rows:
            self._add(name, effect)
        missing = merge(rows, catalog)[1]
        self.status.setText(
            "Nenhum buff cadastrado ainda. O catálogo traz arcanos, mods e habilidades prontos." if not rows
            else f"{len(rows)} buffs cadastrados." + (f" O catálogo tem mais {missing}." if missing else "")
        )

    def _add(self, name: str, effect: Effect) -> None:
        row = self.table.rowCount()
        self.table.insertRow(row)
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

    def add_row(self) -> None:
        self._add("", Effect())
        self.table.editItem(self.table.item(self.table.rowCount() - 1, 0))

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
        try:
            save_effects(self._folder / EFFECTS_FILE, self.rows())
        except OSError as exc:
            self.status.setText(f"Não foi possível salvar ({exc}).")
            return
        self._on_saved()
        self.reload()
        self.status.setText("Salvo. O painel já usa o cadastro novo.")

    # --- janela ---

    def open(self) -> None:
        self.reload()
        self.show_at(0.1)
