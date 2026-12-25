"""Janela de configurações, aberta pelo menu do ícone na bandeja.

Os painéis e a aparência mudam na hora, e os avisos ao salvar. Comportamento e atalhos valem ao abrir o
overlay de novo (o aviso no rodapé diz isso). Tudo vai para settings.json.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QCheckBox, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QVBoxLayout

from core.game_window import RESOLUTIONS, Rect
from core.notices import NOTICES
from core.settings import MIN_HUD_SIZE, PANELS, UserSettings
from ui.window import CardWindow, Check, Pick, Slide

WIDTH = 690
HOTKEYS = (
    ("toggle_hotkey", "Mostrar ou ocultar"),
    ("trade_hotkey", "Market"),
    ("codex_hotkey", "Codex"),
)
BEHAVIOR = (
    ("hide_in_combat", "Esconder painéis em combate"),
    ("read_buffs", "Ler buffs"),
    ("hide_from_capture", "Esconder de prints e vídeos"),
)
LOOK = (  # preferência, nome e o mínimo em %
    ("hud_size", "Tamanho das informações", MIN_HUD_SIZE),
    ("hud_background", "Opacidade do fundo", 0),
)
DUCAT_LIMITS = (0, 5, 8, 10, 12, 15, 20)


def fill_resolutions(pick: Pick) -> None:
    pick.addItem("", "")
    for size in RESOLUTIONS:
        pick.addItem(size.replace("x", " x "), size)
    name_automatic(pick, None)


def name_automatic(pick: Pick, window: Rect | None) -> None:
    """A opção automática diz o tamanho da janela que achou."""
    found = f" (janela de {window.width} x {window.height})" if window else ""
    pick.setItemText(0, f"Automática{found}")


class SettingsWindow(CardWindow):
    """Formulário das preferências. `saved` sai com as novas UserSettings."""

    saved = Signal(object)  # UserSettings
    look_changed = Signal(int, int)  # tamanho e opacidade do fundo, em %, enquanto arrasta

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
        fill_resolutions(self.resolution)
        self.resolution.setCurrentIndex(max(0, self.resolution.findData(settings.resolution)))
        right.addWidget(self.resolution)
        right.addSpacing(self.px(6))
        right.addWidget(self.label(
            "Escolha a do jogo se a automática errar. Calibrar, só se ainda faltar algo.", "hint", wrap=True
        ))
        right.addStretch(1)

        halves = QGridLayout()
        halves.setHorizontalSpacing(self.px(34))
        halves.setVerticalSpacing(self.px(14))
        halves.setColumnStretch(0, 1)
        halves.setColumnStretch(1, 1)
        halves.addLayout(left, 0, 0)
        halves.addLayout(right, 0, 1)
        self.body.addLayout(halves)

        keys = QGridLayout()
        keys.setVerticalSpacing(self.px(8))
        keys.addWidget(self._section("Atalhos"), 0, 0, 1, 2)
        self.hotkey_edits: dict[str, QLineEdit] = {}
        for row, (name, label) in enumerate(HOTKEYS, start=1):
            edit = QLineEdit(getattr(settings, name) or "")
            edit.setObjectName("key")
            edit.setPlaceholderText("desligado")
            edit.setAlignment(Qt.AlignmentFlag.AlignCenter)
            edit.setFixedWidth(self.px(140))
            edit.setToolTip("Ctrl, Alt, Shift ou Win, mais uma tecla: A a Z, 0 a 9 ou F1 a F24")
            self.hotkey_edits[name] = edit
            keys.addWidget(QLabel(label), row, 0)
            keys.addWidget(edit, row, 1)
        keys.setColumnStretch(0, 1)
        keys.setRowStretch(len(HOTKEYS) + 1, 1)

        look = QGridLayout()
        look.setVerticalSpacing(self.px(4))
        look.addWidget(self._section("Aparência"), 0, 0, 1, 2)
        self.look_bars: dict[str, Slide] = {}
        self.look_values: dict[str, QLabel] = {}
        for row, (name, label, lowest) in enumerate(LOOK):
            bar = Slide(lowest, 100, getattr(settings, name), self.k)
            bar.setAccessibleName(label)
            value = QLabel(f"{bar.value()}%")
            bar.valueChanged.connect(self._on_look)
            self.look_bars[name], self.look_values[name] = bar, value
            look.addWidget(QLabel(label), 2 * row + 1, 0)
            look.addWidget(value, 2 * row + 1, 1, Qt.AlignmentFlag.AlignRight)
            look.addWidget(bar, 2 * row + 2, 0, 1, 2)
        look.setColumnStretch(0, 1)
        look.setRowStretch(2 * len(LOOK) + 1, 1)

        halves.addLayout(look, 1, 0)
        halves.addLayout(keys, 1, 1)

        self.updates_box = Check("Procurar versão nova uma vez por dia, no GitHub", self.k)
        self.updates_box.setChecked(settings.check_updates)
        self.body.addWidget(self.updates_box)

        self.error = self.label(name="error", wrap=True)
        self.error.hide()
        self.body.addWidget(self.error)
        footer = QHBoxLayout()
        footer.setSpacing(self.px(18))
        footer.addWidget(self.label(
            "Painéis, aparência, avisos, ducats, resolução e prints mudam na hora. O resto vale ao abrir o overlay de novo.", "hint", wrap=True
        ), 1)
        footer.addWidget(self.button("Salvar", self.save, main=True))
        self.body.addLayout(footer)

    def set_window(self, window: Rect | None) -> None:
        """Tamanho da janela do jogo agora, para o jogador ver o que o automático usa."""
        name_automatic(self.resolution, window)

    def choose(self, panels: dict[str, bool], resolution: str) -> None:
        """Escolhas feitas no passo a passo: entram neste formulário e são salvas por ele."""
        for key, on in panels.items():
            self.panel_boxes[key].setChecked(on)
        self.resolution.setCurrentIndex(max(0, self.resolution.findData(resolution)))
        self.save()

    def _on_look(self) -> None:
        for name, bar in self.look_bars.items():
            self.look_values[name].setText(f"{bar.value()}%")
        self.look_changed.emit(*(self.look_bars[name].value() for name, *_ in LOOK))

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
            **{name: bar.value() for name, bar in self.look_bars.items()},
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
