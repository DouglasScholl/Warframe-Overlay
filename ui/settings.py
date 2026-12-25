"""Janela de configurações, aberta pelo menu do ícone na bandeja.

Os painéis ligam e desligam na hora, e os avisos ao salvar. Comportamento e atalhos valem ao abrir o
overlay de novo (o aviso no rodapé diz isso). Tudo vai para settings.json.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QCheckBox, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QVBoxLayout

from core.game_window import RESOLUTIONS, Rect
from core.notices import NOTICES
from core.settings import PANELS, UserSettings
from ui.window import CardWindow, Check, Pick

WIDTH = 690
HOTKEYS = (
    ("toggle_hotkey", "Mostrar ou ocultar o overlay"),
    ("trade_hotkey", "Market"),
    ("codex_hotkey", "Codex"),
)
BEHAVIOR = (
    ("hide_in_combat", "Esconder painéis em combate"),
    ("read_buffs", "Ler buffs"),
    ("hide_from_capture", "Esconder de prints e vídeos"),
)
DUCAT_LIMITS = (0, 5, 8, 10, 12, 15, 20)


class SettingsWindow(CardWindow):
    """Formulário das preferências. `saved` sai com as novas UserSettings."""

    saved = Signal(object)  # UserSettings

    def __init__(
        self,
        settings: UserSettings,
        on_panel_toggled: Callable[[str, bool], None],
    ) -> None:
        super().__init__("Configurações", "configurações", WIDTH)
        self._settings = settings
        self._on_panel_toggled = on_panel_toggled

        left = QVBoxLayout()
        left.setSpacing(0)
        left.addWidget(self._section("Painéis"))
        self.panel_boxes: dict[str, QCheckBox] = {}
        for key, label in PANELS.items():
            box = Check(label, self.k)
            box.setChecked(settings.panel_enabled(key))
            box.toggled.connect(lambda checked, k=key: self._on_panel_toggled(k, checked))
            self.panel_boxes[key] = box
            left.addWidget(box)
        left.addSpacing(self.px(18))
        left.addWidget(self._section("Vender ou trocar com o Baro"))
        self.ducats = Pick(self.k)
        for limit in sorted({*DUCAT_LIMITS, settings.ducat_limit}):
            self.ducats.addItem(f"100 ducats valem {limit} platinas" if limit else "Não comparar", limit)
        self.ducats.setCurrentIndex(self.ducats.findData(settings.ducat_limit))
        left.addWidget(self.ducats)
        left.addSpacing(self.px(6))
        left.addWidget(self.label("Na relíquia, avisa quando a peça rende mais em ducats.", "hint", wrap=True))
        left.addStretch(1)

        right = QVBoxLayout()
        right.setSpacing(0)
        right.addWidget(self._section("Em missão"))
        self.behavior_boxes: dict[str, QCheckBox] = {}
        for name, label in BEHAVIOR:
            box = Check(label, self.k)
            box.setChecked(getattr(settings, name))
            self.behavior_boxes[name] = box
            right.addWidget(box)
        right.addSpacing(self.px(18))
        right.addWidget(self._section("Avisos no canto da tela"))
        self.notice_boxes: dict[str, QCheckBox] = {}
        for key, label in NOTICES.items():
            box = Check(label, self.k)
            box.setChecked(settings.notices.get(key, True))
            self.notice_boxes[key] = box
            right.addWidget(box)
        right.addSpacing(self.px(18))
        right.addWidget(self._section("Resolução do jogo"))
        self.resolution = Pick(self.k)
        self.resolution.addItem("", "")
        for size in RESOLUTIONS:
            self.resolution.addItem(size.replace("x", " x "), size)
        self.resolution.setCurrentIndex(max(0, self.resolution.findData(settings.resolution)))
        self.set_window(None)
        right.addWidget(self.resolution)
        right.addSpacing(self.px(6))
        right.addWidget(self.label(
            "Escolha a do jogo se a automática errar. Calibrar, só se ainda faltar algo.", "hint", wrap=True
        ))
        right.addStretch(1)

        columns = QHBoxLayout()
        columns.setSpacing(self.px(34))
        columns.addLayout(left, 1)
        columns.addLayout(right, 1)
        self.body.addLayout(columns)

        keys = QGridLayout()
        keys.setVerticalSpacing(self.px(8))
        keys.addWidget(self._section("Atalhos"), 0, 0, 1, 2)
        self.hotkey_edits: dict[str, QLineEdit] = {}
        for row, (name, label) in enumerate(HOTKEYS, start=1):
            edit = QLineEdit(getattr(settings, name) or "")
            edit.setObjectName("key")
            edit.setPlaceholderText("desligado")
            edit.setAlignment(Qt.AlignmentFlag.AlignCenter)
            edit.setFixedWidth(self.px(190))
            edit.setToolTip("Ctrl, Alt, Shift ou Win, mais uma tecla: A a Z, 0 a 9 ou F1 a F24")
            self.hotkey_edits[name] = edit
            keys.addWidget(QLabel(label), row, 0)
            keys.addWidget(edit, row, 1)
        keys.setColumnStretch(0, 1)
        self.body.addLayout(keys)

        self.updates_box = Check("Procurar versão nova uma vez por dia, no GitHub", self.k)
        self.updates_box.setChecked(settings.check_updates)
        self.body.addWidget(self.updates_box)

        self.error = self.label(name="error", wrap=True)
        self.error.hide()
        self.body.addWidget(self.error)
        footer = QHBoxLayout()
        footer.setSpacing(self.px(18))
        footer.addWidget(self.label(
            "Painéis, avisos, ducats, resolução e prints mudam na hora. O resto vale ao abrir o overlay de novo.", "hint", wrap=True
        ), 1)
        footer.addWidget(self.button("Salvar", self.save, main=True))
        self.body.addLayout(footer)

    def set_window(self, window: Rect | None) -> None:
        """Tamanho da janela do jogo agora, para o jogador ver o que o automático usa."""
        found = f" (janela de {window.width} x {window.height})" if window else ""
        self.resolution.setItemText(0, f"Automática{found}")

    def _section(self, text: str) -> QLabel:
        label = self.label(text, "section")
        label.setContentsMargins(0, 0, 0, self.px(4))
        return label

    def current(self) -> UserSettings:
        """As preferências como estão no formulário (ainda não salvas)."""
        return replace(
            self._settings,
            panels={key: box.isChecked() for key, box in self.panel_boxes.items()},
            notices={key: box.isChecked() for key, box in self.notice_boxes.items()},
            **{name: box.isChecked() for name, box in self.behavior_boxes.items()},
            check_updates=self.updates_box.isChecked(),
            ducat_limit=self.ducats.currentData(),
            resolution=self.resolution.currentData(),
            **{name: (edit.text().strip() or None) for name, edit in self.hotkey_edits.items()},
        )

    def save(self) -> None:
        settings = self.current()
        problem = settings.validate()
        self.error.setText(problem or "")
        self.error.setVisible(bool(problem))
        if problem:
            self.refit()
            return
        self._settings = settings
        self.saved.emit(settings)
        self.hide()

    def open(self) -> None:
        self.show_at(0.12)
        self.setFocus()
