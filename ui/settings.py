"""Janela de configurações, aberta pelo menu do ícone na bandeja.

Os painéis ligam e desligam na hora. Comportamento e atalhos valem ao abrir o
overlay de novo (o aviso no rodapé diz isso). Tudo vai para settings.json.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QGuiApplication, QKeyEvent
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from core.game_window import RESOLUTIONS, Rect
from core.settings import PANELS, UserSettings
from ui.style import GOLD, icon_pixmap
from ui.trade import TRADE_STYLE

WIDTH = 440
SETTINGS_STYLE = TRADE_STYLE + f"""
QLabel#section {{ color: {GOLD}; font-size: 10px; font-weight: bold; letter-spacing: 2px; }}
QLineEdit {{ font-size: 12px; padding: 4px 6px; }}
QPushButton#save {{
    color: #0b1424; background: {GOLD}; border: none; border-radius: 4px;
    padding: 6px 18px; font-weight: bold;
}}
QPushButton#save:hover {{ background: #e6c87f; }}
QComboBox {{
    background: rgba(4, 10, 20, 200); color: #dcebff; border: 1px solid rgba(120, 170, 220, 70);
    border-radius: 3px; padding: 1px 6px; font-size: 12px;
}}
QLabel#error {{ color: #ff8f7f; font-size: 11px; }}
"""
HOTKEYS = (
    ("toggle_hotkey", "Mostrar/ocultar overlay"),
    ("trade_hotkey", "Consulta de compra (market)"),
    ("codex_hotkey", "Codex"),
)
BEHAVIOR = (
    ("hide_in_combat", "Esconder painéis em combate"),
    ("read_buffs", "Ler buffs em missão"),
    ("hide_from_capture", "Esconder o overlay de prints e gravações"),
)


class SettingsWindow(QWidget):
    """Formulário das preferências. `saved` sai com as novas UserSettings."""

    saved = Signal(object)  # UserSettings

    def __init__(
        self,
        settings: UserSettings,
        on_panel_toggled: Callable[[str, bool], None],
    ) -> None:
        super().__init__()
        self._settings = settings
        self._on_panel_toggled = on_panel_toggled
        self.setWindowTitle("WF Overlay - configurações")
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setStyleSheet(SETTINGS_STYLE)
        self.setFixedWidth(WIDTH)

        card = QFrame()
        card.setObjectName("tradeCard")
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(card)

        badge = QLabel()
        badge.setPixmap(icon_pixmap("gear"))
        title = QLabel("CONFIGURAÇÕES")
        title.setObjectName("panelTitle")
        close = QPushButton("✕")
        close.setObjectName("close")
        close.setCursor(Qt.CursorShape.PointingHandCursor)
        close.clicked.connect(self.hide)
        header = QHBoxLayout()
        header.addWidget(badge)
        header.addWidget(title)
        header.addStretch(1)
        header.addWidget(close)

        layout = QVBoxLayout(card)
        layout.setContentsMargins(16, 10, 16, 12)
        layout.setSpacing(6)
        layout.addLayout(header)

        layout.addWidget(self._section("PAINÉIS"))
        self.panel_boxes: dict[str, QCheckBox] = {}
        grid = QGridLayout()
        for i, (key, label) in enumerate(PANELS.items()):
            box = QCheckBox(label)
            box.setChecked(settings.panel_enabled(key))
            box.toggled.connect(lambda checked, k=key: self._on_panel_toggled(k, checked))
            self.panel_boxes[key] = box
            grid.addWidget(box, i // 2, i % 2)
        layout.addLayout(grid)

        layout.addWidget(self._section("RESOLUÇÃO DO JOGO"))
        self.resolution = QComboBox()
        self.resolution.addItem("", "")
        for size in RESOLUTIONS:
            self.resolution.addItem(size.replace("x", " x "), size)
        self.resolution.setCurrentIndex(max(0, self.resolution.findData(settings.resolution)))
        self.set_window(None)
        layout.addWidget(self.resolution)
        size_hint = QLabel(
            "Escolha a mesma do jogo se o automático não acertar. Calibre pela bandeja só se ainda faltar algo."
        )
        size_hint.setObjectName("hint")
        size_hint.setWordWrap(True)
        layout.addWidget(size_hint)

        layout.addWidget(self._section("EM MISSÃO"))
        self.behavior_boxes: dict[str, QCheckBox] = {}
        for name, label in BEHAVIOR:
            box = QCheckBox(label)
            box.setChecked(getattr(settings, name))
            self.behavior_boxes[name] = box
            layout.addWidget(box)

        layout.addWidget(self._section("ATUALIZAÇÕES"))
        self.updates_box = QCheckBox("Procurar versão nova ao abrir (GitHub, uma vez por dia)")
        self.updates_box.setChecked(settings.check_updates)
        layout.addWidget(self.updates_box)

        layout.addWidget(self._section("ATALHOS"))
        self.hotkey_edits: dict[str, QLineEdit] = {}
        keys = QGridLayout()
        for row, (name, label) in enumerate(HOTKEYS):
            edit = QLineEdit(getattr(settings, name) or "")
            edit.setPlaceholderText("desligado")
            self.hotkey_edits[name] = edit
            keys.addWidget(QLabel(label), row, 0)
            keys.addWidget(edit, row, 1)
        layout.addLayout(keys)
        hint = QLabel("Ex.: Ctrl+Shift+O. Modificadores Ctrl, Alt, Shift, Win; tecla A-Z, 0-9 ou F1-F24.")
        hint.setObjectName("hint")
        hint.setWordWrap(True)
        layout.addWidget(hint)

        self.error = QLabel()
        self.error.setObjectName("error")
        self.error.setWordWrap(True)
        self.error.hide()
        layout.addWidget(self.error)
        footer = QHBoxLayout()
        note = QLabel("Painéis, resolução e prints mudam na hora. O resto vale ao abrir o overlay de novo.")
        note.setObjectName("hint")
        note.setWordWrap(True)
        save = QPushButton("Salvar")
        save.setObjectName("save")
        save.setCursor(Qt.CursorShape.PointingHandCursor)
        save.clicked.connect(self.save)
        footer.addWidget(note, 1)
        footer.addWidget(save)
        layout.addLayout(footer)

    def set_window(self, window: Rect | None) -> None:
        """Tamanho da janela do jogo agora, para o jogador ver o que o automático usa."""
        found = f"janela de {window.width} x {window.height}" if window else "o tamanho da janela do jogo"
        self.resolution.setItemText(0, f"Automática ({found})")

    def _section(self, text: str) -> QLabel:
        label = QLabel(text)
        label.setObjectName("section")
        label.setContentsMargins(0, 8, 0, 0)
        return label

    def current(self) -> UserSettings:
        """As preferências como estão no formulário (ainda não salvas)."""
        return replace(
            self._settings,
            panels={key: box.isChecked() for key, box in self.panel_boxes.items()},
            **{name: box.isChecked() for name, box in self.behavior_boxes.items()},
            check_updates=self.updates_box.isChecked(),
            resolution=self.resolution.currentData(),
            **{name: (edit.text().strip() or None) for name, edit in self.hotkey_edits.items()},
        )

    def save(self) -> None:
        settings = self.current()
        problem = settings.validate()
        if problem:
            self.error.setText(f"⚠ {problem}")
            self.error.show()
            self.adjustSize()
            return
        self.error.hide()
        self._settings = settings
        self.saved.emit(settings)
        self.hide()

    def open(self) -> None:
        screen = QGuiApplication.primaryScreen().availableGeometry()
        self.adjustSize()
        self.move(screen.x() + (screen.width() - WIDTH) // 2, screen.y() + screen.height() // 6)
        self.show()
        self.raise_()
        self.activateWindow()

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802 (nome do Qt)
        if event.key() == Qt.Key.Key_Escape:
            self.hide()
        else:
            super().keyPressEvent(event)
