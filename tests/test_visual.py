"""As regras de docs/VISUAL.md que dá para conferir sozinho."""

import re
from pathlib import Path

import pytest
from PySide6.QtCore import QPoint
from PySide6.QtGui import QFontInfo, QImage, QPainter, QRawFont, QRegion
from PySide6.QtWidgets import QPushButton, QWidget

from core.buffs import BuffView
from core.game_window import Rect
from core.market import ItemPrice
from core.sales import Sales
from core.screens import RewardTag
from ui import hud, theme
from ui.images import ImageStore
from ui.overlay import READ_BOTTOM, OverlayWindow
from ui.panels import buff_icon, buff_row, seconds_of
from ui.rewards import best_price

ROOT = Path(__file__).resolve().parents[1]


def test_bundled_fonts_load_with_every_character_we_write(qapp) -> None:
    assert theme.load_fonts()
    for family in (theme.THIN, theme.BODY, theme.STRONG):
        assert QFontInfo(theme.font(family, 20)).family() == family
        # inFont() e supportsCharacter() erram com acento no PySide (até na Arial); o índice 0 é "não tem"
        raw = QRawFont.fromFont(theme.font(family, 20))
        text = "áãçéíõúÁÇ0123456789+-%.,∞…–×·’"
        glyphs = raw.glyphIndexesForString(text)
        assert len(glyphs) == len(text)
        assert [f"U+{ord(c):04X}" for c, glyph in zip(text, glyphs) if glyph == 0] == []
        assert raw.glyphIndexesForString("Ж") == [0]


def test_colors_live_only_in_the_theme() -> None:
    """Preto, branco e cinza por toda parte; a brasa é a única cor."""
    for path in (ROOT / "ui").glob("*.py"):
        for color in re.findall(r"#([0-9a-fA-F]{6})\b", path.read_text(encoding="utf-8")):
            r, g, b = (int(color[i : i + 2], 16) for i in (0, 2, 4))
            assert max(r, g, b) - min(r, g, b) <= 16 or f"#{color}" == theme.EMBER, (path.name, color)


def test_no_text_smaller_than_the_minimum() -> None:
    style = theme.window_style(1.0) + theme.menu_style(1.0)
    assert min(int(px) for px in re.findall(r"font-size: (\d+)px", style)) >= theme.MIN_TEXT


def test_pills_stay_round_at_every_scale(qapp) -> None:
    """O Qt desenha cantos retos quando o raio passa da metade da altura."""
    for step in range(70, 241):
        k = step / 100
        for height, border in ((46, 1), (40, 1), (38, 1), (36, 0), (30, 1)):
            inner, radius = map(int, re.findall(r"(\d+)px", theme.pill(height, k, border)))
            assert 2 * radius <= inner + 2 * border
    for k in (0.8, 0.9, 1.0, 1.25, 1.333, 1.6, 2.0):
        button = QPushButton("Salvar")
        button.setObjectName("main")
        button.setStyleSheet(theme.window_style(k))
        button.adjustSize()
        image = QImage(button.size(), QImage.Format.Format_ARGB32_Premultiplied)
        image.fill(0)
        painter = QPainter(image)
        button.render(painter, QPoint(), QRegion(), QWidget.RenderFlag.DrawChildren)  # sem o fundo da janela
        painter.end()
        assert image.pixelColor(0, 0).alpha() == 0, k
        assert image.pixelColor(image.width() // 2, 3).alpha() == 255, k


@pytest.mark.parametrize("size", [(1280, 720), (1440, 900), (1920, 1080), (1920, 1200), (3840, 2160)])
def test_columns_stay_on_screen_and_off_the_areas_we_read(qapp, size: tuple[int, int]) -> None:
    width, height = size
    overlay = OverlayWindow()
    overlay.set_game_rect(Rect(0, 0, width, height))
    overlay.buffs.update_buffs([BuffView(f"Buff {i}", i, "Damage", "+6%", "9,0s") for i in range(14)])
    overlay.market.update_price(ItemPrice("Um item de nome comprido demais para a coluna", 15))
    for panel in (overlay.buffs, overlay.market):
        box = panel.geometry()
        assert box.left() >= 0 and box.bottom() <= height
        assert box.height() / height < 0.65
        column = panel.parentWidget()
        assert column._shade_box.top() >= READ_BOTTOM * height - 1


def test_hud_grows_with_the_game(qapp) -> None:
    widths = []
    for height in (1080, 2160):
        overlay = OverlayWindow()
        overlay.set_game_rect(Rect(0, 0, height * 16 // 9, height))
        overlay.market.update_price(ItemPrice("Item", 15))
        widths.append(overlay.market.width())
    assert widths[1] == 2 * widths[0]


def test_only_debuffs_and_buffs_about_to_end_are_warm() -> None:
    assert buff_row(BuffView("A", duration="9,0s"), 1).color == theme.LIGHT
    assert buff_row(BuffView("A", duration="2,9s"), 1).color == theme.EMBER
    assert buff_row(BuffView("A", duration="∞"), 1).color == theme.LIGHT
    debuff = buff_row(BuffView("A", debuff=True), 1)
    assert debuff.color == theme.EMBER and debuff.title_warns
    ended = buff_row(BuffView("A", active=False), 0)
    assert ended.faded and ended.time == "acabou"


def test_buff_icon_follows_the_first_attribute() -> None:
    icons = {a: buff_icon(BuffView("A", attribute=a)) for a in ("Critical Chance", "Energy, Critical Chance", "Fire Rate", "")}
    assert icons == {"Critical Chance": "aim", "Energy, Critical Chance": "energy", "Fire Rate": "haste", "": "buff"}


def test_ring_is_full_at_the_longest_time_seen(qapp) -> None:
    panel = OverlayWindow().buffs
    assert seconds_of("23,9s") == 23.9 and seconds_of("∞") is None
    fractions = []
    for time in ("10,0s", "5,0s", "20,0s"):
        panel.update_buffs([BuffView("A", duration=time)])
        fractions.append(panel._blocks[0].fraction)
    assert fractions == [1.0, 0.5, 1.0]


def test_best_reward_stands_out_only_when_there_is_one() -> None:
    def tags(*prices: int | None) -> list[RewardTag]:
        return [RewardTag("x", ItemPrice("x", price), 15, 0.5, 0.5) for price in prices]

    assert best_price(tags(3, 12, None)) == 12
    assert best_price(tags(3, 3)) is None and best_price(tags(3)) is None and best_price(tags(None, None)) is None


def test_image_store_asks_once_and_tells_when_it_arrives(qapp, tmp_path: Path) -> None:
    store, asked, changed = ImageStore(), [], []
    store.wanted.connect(asked.append)
    store.changed.connect(changed.append)
    assert store.get("Ferrite") is None and store.get("Ferrite") is None and store.get("") is None
    assert asked == ["Ferrite"]
    image = QImage(8, 8, QImage.Format.Format_RGB32)
    image.fill(0)
    image.save(str(tmp_path / "a.png"))
    store.add("Ferrite", str(tmp_path / "a.png"))
    store.add("Outra", str(tmp_path / "quebrada.png"))
    assert store.get("Ferrite") is not None and changed == ["Ferrite"]


def test_mission_window_filters_chooses_and_clears(qapp) -> None:
    from ui.mission_window import MissionWindow

    window, chosen = MissionWindow(), []
    labels = ["Cambria (Earth)", "Camenae (Uranus)", "Hydron (Sedna)"]
    window.ask(labels, "", chosen.append)
    assert window.clear_button.isHidden()
    window.search.setText("sedna")
    assert [(v.title, v.detail) for v in window.list.views()] == [("Hydron", "Sedna")]
    window.search.returnPressed.emit()
    assert chosen == ["Hydron (Sedna)"] and not window.isVisible()

    window.ask(labels, "Hydron (Sedna)", chosen.append)
    window.search.setText("Mariana (Earth)")  # sem tabela de recompensas: fora da lista, mas vale
    window.search.returnPressed.emit()
    window.ask(labels, "Mariana (Earth)", chosen.append)
    window.search.setText("nada disso")
    window.search.returnPressed.emit()
    assert window.isVisible() and "Não está na lista" in window.status.text()
    window.clear_button.click()
    assert chosen == ["Hydron (Sedna)", "Mariana (Earth)", ""]


def test_price_panel_says_the_lowest_offer_and_what_people_pay(qapp) -> None:
    panel = OverlayWindow().market
    panel.update_price(ItemPrice("Ash Prime Systems Blueprint", 14))
    assert panel.text().endswith("Ash Prime Systems Blueprint · 14p")
    panel.update_price(ItemPrice("Ash Prime Systems Blueprint", 14, sales=Sales(11, 231)))
    assert "14p · costuma sair por 11, 33 por dia" in panel.text()
    panel.update_price(ItemPrice("Ash Prime Systems Blueprint", None, sales=Sales(11, 231)))
    assert "sem vendedor online" in panel.text() and "costuma sair por 11" in panel.text()
