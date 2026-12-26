"""As regras visuais do overlay: cores, letras, medidas e o estilo das janelas.

O porquê de cada regra está em docs/VISUAL.md. As medidas do código são em
pixels de uma tela de 1080p; hud_scale e window_scale ajustam às outras.
"""

from __future__ import annotations

from functools import cache
from pathlib import Path

from PySide6.QtGui import QFont, QFontDatabase, QGuiApplication

# --- cores: preto e branco; a brasa é a única cor, e só avisa ---

VOID = "#0d0f10"  # fundo das janelas
FIELD = "#24282a"  # campos e linha sob o cursor
LINE = "#34393b"  # separadores e o trilho das barras
LIGHT = "#ffffff"  # texto e a única forma cheia: o que está escolhido
MIST = "#c3c8ca"  # texto secundário em missão
ASH = "#aeb4b6"  # texto secundário nas janelas
EMBER = "#ff9a6b"  # acabando, atrapalha ou deu errado; nunca decoração

# --- letras ---

THIN, BODY, STRONG = "WF Saira Light", "WF Saira Text", "WF Saira Medium"
FALLBACK = "Segoe UI"  # se a fonte embutida faltar
MIN_TEXT = 14  # px em 1080p
FONT_DIR = Path(__file__).resolve().parent / "assets" / "fonts"


@cache
def load_fonts() -> bool:
    """Registra as fontes embutidas no programa (não instala nada no Windows)."""
    files = sorted(FONT_DIR.glob("*.ttf"))
    return len(files) == 3 and all(QFontDatabase.addApplicationFont(str(path)) >= 0 for path in files)


def font(family: str, px: float) -> QFont:
    load_fonts()
    out = QFont([family, FALLBACK])
    out.setPixelSize(max(1, round(px)))
    out.setHintingPreference(QFont.HintingPreference.PreferNoHinting)
    return out


# --- medidas ---


def hud_scale(height: int) -> float:
    """Painéis em missão: acompanham a altura do jogo."""
    return min(max(height / 1080, 0.7), 2.4)


def window_scale() -> float:
    """Janelas: acompanham a altura útil do monitor, já com a escala do Windows."""
    screen = QGuiApplication.primaryScreen()
    return min(max(screen.geometry().height() / 1080, 0.8), 1.6) if screen else 1.0


def pill(height: float, k: float, border: int = 1) -> str:
    """Altura e raio de uma cápsula, em QSS.

    O Qt desenha cantos retos se o raio passar da metade da altura; com
    arredondamentos separados isso acontecia em algumas escalas.
    """
    inner = round(height * k)
    return f"min-height: {inner}px; border-radius: {(inner + 2 * border) // 2}px;"


def window_style(k: float) -> str:
    """Folha de estilo das janelas. Forma única: cápsula nos controles, cantos largos no cartão."""

    def px(value: float) -> str:
        return f"{round(value * k)}px"

    def text(family: str, size: float) -> str:
        return f"font-family: '{family}', '{FALLBACK}'; font-size: {px(size)};"

    return f"""
* {{ color: {LIGHT}; {text(BODY, 16)} outline: none; }}
#card {{ background: {VOID}; border: 1px solid #2a2f31; border-radius: {px(26)}; }}
QLabel {{ background: transparent; }}
QLabel#title {{ {text(THIN, 25)} }}
QLabel#section {{ {text(THIN, 19)} }}
QLabel#aside, QLabel#hint {{ color: {ASH}; {text(BODY, 14.5)} }}
QLabel#name {{ {text(THIN, 25)} }}
QLabel#strong {{ {text(STRONG, 16)} }}
QLabel#error {{ color: {EMBER}; {text(BODY, 14.5)} }}
QLineEdit, QComboBox {{
    background: {FIELD}; border: 1px solid {FIELD}; {pill(40, k)}
    padding: 0 {px(14)};
    selection-background-color: {LIGHT}; selection-color: {VOID};
}}
QLineEdit:focus, QComboBox:focus {{ border: 1px solid {ASH}; }}
QLineEdit#key {{ {pill(30, k)} {text(STRONG, 14.5)} }}
QTableWidget QLineEdit {{ min-height: 0; border-radius: {px(8)}; padding: 0 {px(8)}; }}
QTableWidget QComboBox {{ min-height: 0; border: none; background: transparent; padding: 0 {px(8)}; }}
QComboBox::drop-down {{ border: none; width: {px(34)}; }}
QComboBox::down-arrow {{ image: none; }}
QComboBox QAbstractItemView {{
    background: {FIELD}; border: 1px solid {LINE}; padding: {px(4)};
    selection-background-color: {LIGHT}; selection-color: {VOID};
}}
QComboBox QAbstractItemView::item {{ min-height: {px(32)}; padding: 0 {px(10)}; }}
QComboBox QAbstractItemView::item:selected {{ background: {LIGHT}; color: {VOID}; }}
QPushButton {{
    background: transparent; border: 1px solid #5d6467; {pill(38, k)}
    padding: 0 {px(18)}; {text(STRONG, 15)}
}}
QPushButton:hover, QPushButton:focus {{ border-color: {LIGHT}; }}
QPushButton:pressed {{ background: {FIELD}; }}
QPushButton:disabled {{ color: #6f7679; border-color: {LINE}; }}
QPushButton#main {{ background: {LIGHT}; color: {VOID}; border-color: {LIGHT}; }}
QPushButton#main:hover, QPushButton#main:focus {{ background: #dfe3e4; border-color: #dfe3e4; }}
QPushButton#close {{ border: none; {pill(36, k, 0)} min-width: {px(36)}; max-width: {px(36)};
    max-height: {px(36)}; padding: 0; }}
QPushButton#close:hover, QPushButton#close:focus {{ background: {FIELD}; }}
QListWidget {{ background: transparent; border: none; }}
QScrollArea, QScrollArea > QWidget > QWidget {{ background: transparent; border: none; }}
QScrollBar:vertical {{ background: transparent; width: {px(8)}; margin: 0; }}
QScrollBar::handle:vertical {{ background: #4a5154; border-radius: {round(8 * k) // 2}px; min-height: {px(28)}; }}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{ background: transparent; }}
QProgressBar {{ background: {LINE}; border: none; border-radius: {round(4 * k) // 2}px; min-height: {px(4)}; max-height: {px(4)}; }}
QProgressBar::chunk {{ background: {LIGHT}; border-radius: {round(4 * k) // 2}px; }}
QTableWidget {{
    background: transparent; border: none; gridline-color: transparent;
    selection-background-color: {FIELD}; selection-color: {LIGHT};
}}
QTableWidget::item {{ padding: 0 {px(8)}; border-bottom: 1px solid #1f2325; }}
QTableWidget::item:selected {{ background: {FIELD}; color: {LIGHT}; }}
QHeaderView, QHeaderView::section {{ background: {VOID}; color: {ASH}; border: none; {text(BODY, 14.5)} }}
QHeaderView::section {{ padding: {px(4)} {px(11)}; }}
QToolTip {{ background: {FIELD}; color: {LIGHT}; border: 1px solid {LINE}; padding: {px(4)}; }}
"""


def suggestions_style(k: float) -> str:
    """Lista de sugestões embaixo de um campo: é uma janela à parte, não herda o estilo da outra."""
    return f"""
QListView {{ background: {FIELD}; color: {LIGHT}; border: 1px solid {LINE}; outline: none;
    font-family: '{BODY}', '{FALLBACK}'; font-size: {round(16 * k)}px; }}
QListView::item {{ min-height: {round(32 * k)}px; padding: 0 {round(14 * k)}px; }}
QListView::item:selected {{ background: {LIGHT}; color: {VOID}; }}
"""


def menu_style(k: float) -> str:
    def px(value: float) -> str:
        return f"{round(value * k)}px"

    return f"""
QMenu {{
    background: {VOID}; color: {LIGHT}; border: 1px solid #2a2f31; border-radius: {px(20)};
    padding: {px(9)}; icon-size: {px(18)}; font-family: '{BODY}', '{FALLBACK}'; font-size: {px(15)};
}}
QMenu::item {{ padding: {px(9)} {px(26)} {px(9)} {px(14)}; border-radius: {px(18)}; }}
QMenu::item:selected {{ background: {LIGHT}; color: {VOID}; }}
QMenu::icon {{ padding-left: {px(12)}; }}
QMenu::separator {{ height: 1px; background: {LINE}; margin: {px(6)} {px(14)}; }}
"""
