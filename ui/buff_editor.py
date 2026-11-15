"""Janela "Buffs…": cadastro dos buffs sem mexer no JSON.

Uma linha por buff: nome, atributo que ele aumenta e se é buff ou debuff.
Os nomes aprendidos sozinhos aparecem marcados com ●; dá para corrigir um nome
que o OCR leu errado (renomear) ou apagar um aprendido por engano.
O botão "Importar ícones da wiki…" lê a página "Buff & Debuff/Icons" salva no
PC e monta o índice ícone -> atributo (core/wiki_icons.py).
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QGuiApplication, QKeyEvent
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QFileDialog,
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

from core.buffs import EFFECTS_FILE, BuffLibrary, Effect, read_effects_table, save_effects
from core.wiki_icons import ATLAS_FILE, BuffAtlas, WikiPageError, import_wiki_page
from ui.settings import SETTINGS_STYLE
from ui.style import GOLD, MUTED, icon_pixmap

WIDTH = 620
KINDS = ("automático", "buff", "debuff")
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
LEARNED = Qt.ItemDataRole.UserRole  # nome original de um buff aprendido


class BuffEditorWindow(QWidget):
    """Editor do efeitos.json e dos nomes aprendidos. on_saved: avisa o leitor para recarregar."""

    def __init__(self, folder: Path, on_saved: Callable[[], None]) -> None:
        super().__init__()
        self._folder = folder
        self._on_saved = on_saved
        self._removed: list[str] = []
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
            "● = aprendido pelo overlay (pode renomear ou apagar). Atributo e tipo aparecem "
            "ao lado do nome no painel. \"Por stack\" (ex.: 2%) é multiplicado pelos stacks "
            "do HUD (x3 = +6%). \"automático\" deixa a cor do ícone decidir."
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
        wiki = QPushButton("Importar ícones da wiki…")
        for button in (add, remove, wiki):
            button.setObjectName("nav")
            button.setCursor(Qt.CursorShape.PointingHandCursor)
        add.clicked.connect(self.add_row)
        remove.clicked.connect(self.remove_selected)
        wiki.clicked.connect(self._choose_wiki_page)
        tools = QHBoxLayout()
        tools.addWidget(add)
        tools.addWidget(remove)
        tools.addStretch(1)
        tools.addWidget(wiki)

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
        """Lê de novo os nomes aprendidos e o efeitos.json."""
        self._removed = []
        self.table.setRowCount(0)
        effects = dict(read_effects_table(self._folder / EFFECTS_FILE))
        learned = BuffLibrary(self._folder).names()
        for name in learned:
            self._add(name, effects.pop(name, Effect()), learned=True)
        for name, effect in effects.items():
            self._add(name, effect, learned=False)
        atlas = BuffAtlas.load(self._folder / ATLAS_FILE)
        self.status.setText(
            f"{len(atlas)} ícones da wiki importados." if len(atlas) else "Nenhum ícone da wiki importado."
        )

    def _add(self, name: str, effect: Effect, learned: bool) -> None:
        row = self.table.rowCount()
        self.table.insertRow(row)
        item = QTableWidgetItem(name)
        if learned:
            item.setData(LEARNED, name)
            item.setIcon(icon_pixmap("online"))
        self.table.setItem(row, 0, item)
        self.table.setItem(row, 1, QTableWidgetItem(effect.attribute))
        self.table.setItem(row, 2, QTableWidgetItem(effect.per_stack))
        kind = QComboBox()
        kind.addItems(KINDS)
        kind.setCurrentIndex(0 if effect.debuff is None else 2 if effect.debuff else 1)
        self.table.setCellWidget(row, 3, kind)

    def add_row(self) -> None:
        self._add("", Effect(), learned=False)
        self.table.editItem(self.table.item(self.table.rowCount() - 1, 0))

    def remove_selected(self) -> None:
        for index in sorted({i.row() for i in self.table.selectedIndexes()}, reverse=True):
            original = self.table.item(index, 0).data(LEARNED)
            if original:
                self._removed.append(original)
            self.table.removeRow(index)

    def rows(self) -> list[tuple[str, str | None, Effect]]:
        """(nome, nome aprendido original ou None, efeito) de cada linha."""
        out = []
        for row in range(self.table.rowCount()):
            name = (self.table.item(row, 0).text() if self.table.item(row, 0) else "").strip()
            original = self.table.item(row, 0).data(LEARNED) if self.table.item(row, 0) else None
            attribute = (self.table.item(row, 1).text() if self.table.item(row, 1) else "").strip()
            per_stack = (self.table.item(row, 2).text() if self.table.item(row, 2) else "").strip()
            choice = self.table.cellWidget(row, 3).currentIndex()
            out.append((name, original, Effect(attribute, None if choice == 0 else choice == 2, per_stack)))
        return out

    def save(self) -> None:
        library = BuffLibrary(self._folder)
        for name in self._removed:
            library.forget(name)
        effects = []
        for name, original, effect in self.rows():
            if original and not name:
                library.forget(original)
                continue
            if original and name != original:
                library.rename(original, name)
            if name and (effect.attribute or effect.debuff is not None or effect.per_stack):
                effects.append((name, effect))
        try:
            library.save()
            save_effects(self._folder / EFFECTS_FILE, effects)
        except OSError as exc:
            self.status.setText(f"⚠ não foi possível salvar ({exc})")
            return
        self._on_saved()
        self.reload()
        self.status.setText("Salvo. O painel já usa os dados novos.")

    # --- wiki ---

    def _choose_wiki_page(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, "Página salva da wiki (Buff & Debuff/Icons)", "", "Página da Web (*.html *.htm)"
        )
        if path:
            self.import_wiki(Path(path))

    def import_wiki(self, page: Path) -> None:
        try:
            atlas, missing = import_wiki_page(page)
            atlas.save(self._folder / ATLAS_FILE)
        except (WikiPageError, OSError) as exc:
            self.status.setText(f"⚠ {exc}")
            return
        extra = f" ({len(missing)} sem imagem)" if missing else ""
        self.status.setText(f"{len(atlas)} ícones da wiki importados{extra}.")
        self._on_saved()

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
