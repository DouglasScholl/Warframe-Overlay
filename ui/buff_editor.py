"""Janela "Buffs…": cadastro dos buffs que o painel pode mostrar.

Uma linha por buff: nome (como o jogo escreve), atributo que ele aumenta, bônus
por stack e se é buff ou debuff. O painel só mostra buffs cadastrados aqui: o
nome lido na tela é comparado com esta lista, tolerando erros do OCR.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QGuiApplication, QKeyEvent
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from core.buff_catalog import load_catalog, merge
from core.buffs import EFFECTS_FILE, Effect, read_effects_table, save_effects
from ui.settings import SETTINGS_STYLE
from ui.style import GOLD, MUTED, icon_pixmap

WIDTH = 620
KINDS = ("buff (padrão)", "buff", "debuff")
EDITOR_STYLE = SETTINGS_STYLE + f"""
QTableWidget {{
    background: rgba(4, 10, 20, 200); color: #dcebff; gridline-color: rgba(120, 170, 220, 40);
    border: 1px solid rgba(120, 170, 220, 70); border-radius: 4px; font-size: 12px;
}}
QTableWidget::item:selected {{ background: rgba(214, 180, 106, 70); color: #ffffff; }}
QHeaderView::section {{
    background: rgba(16, 28, 50, 255); color: {GOLD}; border: none;
    padding: 4px; font-size: 10px; font-weight: bold; letter-spacing: 1px;
}}
QComboBox {{
    background: rgba(4, 10, 20, 200); color: #dcebff; border: 1px solid rgba(120, 170, 220, 70);
    border-radius: 3px; padding: 1px 6px; font-size: 12px;
}}
QPushButton#nav {{
    color: #dcebff; background: rgba(120, 170, 220, 30);
    border: 1px solid rgba(120, 170, 220, 70); border-radius: 4px; padding: 4px 10px;
}}
QPushButton#nav:hover {{ border: 1px solid {GOLD}; color: #ffffff; }}
QLabel#note {{ color: {MUTED}; font-size: 11px; }}
"""


class BuffEditorWindow(QWidget):
    """Editor do efeitos.json. on_saved: avisa o leitor para recarregar o cadastro."""

    def __init__(self, folder: Path, on_saved: Callable[[], None]) -> None:
        super().__init__()
        self._folder = folder
        self._on_saved = on_saved
        self.setWindowTitle("WF Overlay - buffs")
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setStyleSheet(EDITOR_STYLE)
        self.setFixedWidth(WIDTH)

        card = QFrame()
        card.setObjectName("tradeCard")
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(card)

        badge = QLabel()
        badge.setPixmap(icon_pixmap("buff"))
        title = QLabel("BUFFS")
        title.setObjectName("panelTitle")
        close = QPushButton("✕")
        close.setObjectName("close")
        close.clicked.connect(self.hide)
        header = QHBoxLayout()
        for widget in (badge, title):
            header.addWidget(widget)
        header.addStretch(1)
        header.addWidget(close)

        hint = QLabel(
            "O painel só mostra buffs cadastrados aqui. Escreva o nome como o jogo mostra "
            "(erros do OCR são tolerados). \"Por stack\" (ex.: 2%) é multiplicado pelos "
            "stacks do HUD (x3 = +6%). Só aparece em vermelho o que estiver marcado como debuff."
        )
        hint.setObjectName("note")
        hint.setWordWrap(True)

        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(["NOME", "ATRIBUTO", "POR STACK", "TIPO"])
        self.table.verticalHeader().hide()
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.table.setColumnWidth(2, 80)
        self.table.setColumnWidth(3, 110)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setMinimumHeight(260)

        add = QPushButton("+ Adicionar")
        remove = QPushButton("Remover")
        fill = QPushButton("Completar com o catálogo")
        fill.setToolTip("Adiciona arcanos, mods e habilidades do WFCD que ainda não estão na lista")
        for button in (add, remove, fill):
            button.setObjectName("nav")
            button.setCursor(Qt.CursorShape.PointingHandCursor)
        add.clicked.connect(self.add_row)
        remove.clicked.connect(self.remove_selected)
        fill.clicked.connect(self.fill_from_catalog)
        tools = QHBoxLayout()
        tools.addWidget(add)
        tools.addWidget(remove)
        tools.addStretch(1)
        tools.addWidget(fill)

        self.status = QLabel()
        self.status.setObjectName("note")
        self.status.setWordWrap(True)
        save = QPushButton("Salvar")
        save.setObjectName("save")
        save.setCursor(Qt.CursorShape.PointingHandCursor)
        save.clicked.connect(self.save)
        footer = QHBoxLayout()
        footer.addWidget(self.status, 1)
        footer.addWidget(save)

        layout = QVBoxLayout(card)
        layout.setContentsMargins(16, 10, 16, 12)
        layout.setSpacing(8)
        layout.addLayout(header)
        layout.addWidget(hint)
        layout.addWidget(self.table)
        layout.addLayout(tools)
        layout.addLayout(footer)
        self.reload()

    def set_on_saved(self, on_saved: Callable[[], None]) -> None:
        self._on_saved = on_saved

    # --- dados ---

    def reload(self) -> None:
        """Lê de novo o efeitos.json."""
        self.table.setRowCount(0)
        rows = read_effects_table(self._folder / EFFECTS_FILE)
        for name, effect in rows:
            self._add(name, effect)
        self.status.setText(f"{len(rows)} buffs cadastrados.")

    def _add(self, name: str, effect: Effect) -> None:
        row = self.table.rowCount()
        self.table.insertRow(row)
        name_item = QTableWidgetItem(name)
        name_item.setData(Qt.ItemDataRole.UserRole, effect.max_stacks)  # teto do catálogo, sem coluna
        self.table.setItem(row, 0, name_item)
        self.table.setItem(row, 1, QTableWidgetItem(effect.attribute))
        self.table.setItem(row, 2, QTableWidgetItem(effect.per_stack))
        kind = QComboBox()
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
            self.status.setText("⚠ catálogo não encontrado na instalação.")
            return
        rows, added = merge(self.rows(), catalog)
        try:
            save_effects(self._folder / EFFECTS_FILE, rows)
        except OSError as exc:
            self.status.setText(f"⚠ não foi possível salvar ({exc})")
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
            self.status.setText(f"⚠ não foi possível salvar ({exc})")
            return
        self._on_saved()
        self.reload()
        self.status.setText("Salvo. O painel já usa o cadastro novo.")

    # --- janela ---

    def open(self) -> None:
        self.reload()
        screen = QGuiApplication.primaryScreen().availableGeometry()
        self.adjustSize()
        self.move(screen.x() + (screen.width() - WIDTH) // 2, screen.y() + screen.height() // 8)
        self.show()
        self.raise_()
        self.activateWindow()

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802 (nome do Qt)
        if event.key() == Qt.Key.Key_Escape:
            self.hide()
        else:
            super().keyPressEvent(event)
