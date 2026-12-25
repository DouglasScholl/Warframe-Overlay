"""Achar os buffs do jogador no HUD: inclinação, linhas, companheiro e números."""

import cv2
import numpy as np
import pytest

from core.buff_hud import INFINITE, find_icons, icon_mask, is_infinite, name_strip, read_hud, read_number
from tests.hud_scene import BACK, CYAN, RED, Engine, Scene, Y, blank

SHAPES = ("box", "cross", "diag", "blob")


def read(scene: Scene, scale: float = 1.0):
    engine = Engine()
    engine.scene = scene
    image = scene.image
    if scale != 1:
        image = cv2.resize(image, None, fx=scale, fy=scale, interpolation=cv2.INTER_NEAREST)
    return read_hud(engine, image, scale)


def buffs(values: list[str], right: float = 610, pitch: float = 42.6) -> list[tuple[float, str, str]]:
    """Fileira que cresce para a esquerda, como no jogo."""
    first = right - pitch * (len(values) - 1)
    return [(first + pitch * i, SHAPES[i % 4], value) for i, value in enumerate(values)]


@pytest.mark.parametrize("scale", [0.8, 1.0, 1.333, 2.4])
@pytest.mark.parametrize("slope", [0.0, -0.07, 0.05])
def test_leaning_row_of_any_size_gives_one_number_per_icon(scale: float, slope: float) -> None:
    values = ["19,3", "x22", "7,8", "60%", "244", "x3", "1,5", "33,0", "9,9", "x10"]
    reading = read(Scene().row(buffs(values), slope=slope), scale)
    assert [slot.value for slot in reading.slots] == values
    assert [slot.x for slot in reading.slots] == pytest.approx([x for x, *_ in buffs(values)], abs=2.5)
    assert len(reading.rows) == 1 and reading.rows[0].slope == pytest.approx(slope, abs=0.02)


def test_second_row_is_read_and_the_companion_row_is_not() -> None:
    scene = Scene().row(buffs(["19,3", "x22", "7,8", "60%"]), slope=-0.05)
    scene.row(buffs(["5,5", "x2"]), y=98, slope=-0.05)
    # Companheiro (print de 1920x1200): ícones a ~35 px e o número colado neles.
    scene.row(buffs(["11,1", "x9", "3,3"], pitch=34.5), y=152, slope=-0.05, gap=15, half=17)
    reading = read(scene)
    assert [(slot.row, slot.value) for slot in reading.slots] == [
        (0, "19,3"), (0, "x22"), (0, "7,8"), (0, "60%"), (1, "5,5"), (1, "x2"),
    ]
    assert [len(row.icons) for row in reading.team] == [3]


def test_only_the_companion_has_buffs() -> None:
    assert read(Scene().row(buffs(["11,1"]), y=120, gap=15)).slots == []
    assert [slot.value for slot in read(Scene().row(buffs(["11,1"]), y=60)).slots] == ["11,1"]


def test_icon_of_another_color_in_the_middle_keeps_its_number() -> None:
    scene = Scene()
    for i, (x, kind, value) in enumerate(buffs(["19,3", "x22", "7,8", "4,0"])):
        scene.icon(x, 50, kind, value, **({"color": RED} if i == 1 else {}))
    slots = read(scene).slots
    assert [slot.value for slot in slots] == ["19,3", "x22", "7,8", "4,0"]
    assert [slot.drawing is None for slot in slots] == [False, True, False, False]


def test_icon_of_another_color_at_the_right_end_keeps_its_number() -> None:
    scene = Scene()
    for i, (x, kind, value) in enumerate(buffs(["19,3", "x22", "7,8"])):
        scene.icon(x, 50, kind, value, **({"color": RED} if i == 2 else {}))
    assert [slot.value for slot in read(scene).slots] == ["19,3", "x22", "7,8"]


@pytest.mark.parametrize("scale", [1.0, 1.333])
def test_only_debuffs_are_found_by_their_numbers(scale: float) -> None:
    scene = Scene().row(buffs(["6,0", "x3"]), color=RED)
    scene.row(buffs(["11,1", "x9"], pitch=34.5), y=120, gap=15, half=17)  # companheiro
    slots = read(scene, scale).slots
    assert [(slot.row, slot.value) for slot in slots] == [(0, "6,0"), (0, "x3")]
    assert [slot.x for slot in slots] == pytest.approx([567.4, 610], abs=2)


def test_blue_scenery_is_not_a_buff() -> None:
    sky = blank()
    sky[:] = (200, 170, 60)  # céu da cor do HUD
    assert not icon_mask(sky).any()
    scene = Scene().row(buffs(["19,3", "x22"]))
    scene.image[4:24, 100:122] = (230, 210, 60)  # luz azul solta, sem nada escrito embaixo
    assert [(slot.row, slot.value) for slot in read(scene).slots] == [(0, "19,3"), (0, "x22")]
    assert read(Scene()).slots == []


def test_infinite_sign_is_not_an_eight() -> None:
    def cell(centers: tuple[tuple[int, int], ...], scale: int) -> np.ndarray:
        image = blank(40 * scale, 18 * scale)
        for x, y in centers:
            cv2.ellipse(image, (x * scale, y * scale), (4 * scale, 3 * scale), 0, 0, 360, (240, 240, 240), scale, cv2.LINE_AA)
        return image

    for scale in (1, 2):
        assert is_infinite(cell(((16, 9), (24, 9)), scale), scale)
        assert not is_infinite(cell(((20, 6), (20, 12)), scale), scale)  # 8 em pé
        assert not is_infinite(cell(((20, 9),), scale), scale)  # 0
    assert not is_infinite(blank(40, 18), 1)


class Says:
    def __init__(self, text: str, score: float = 0.99) -> None:
        self.answer = (text, score)

    def read_line(self, image) -> tuple[str, float]:
        return self.answer


@pytest.mark.parametrize(("text", "score", "value"), [
    ("X22", 0.9, "x22"), ("19.3", 0.9, "19,3"), ("4.,1", 0.9, "4,1"), ("60%", 0.9, "60%"),
    ("7,8", 0.3, ""), ("x227,8", 0.9, ""), ("abc", 0.9, ""),
    ("Cx1", 0.78, "x1"), ("0x1", 0.7, "x1"), ("1x", 0.9, ""),  # traço do ícone lido junto com o selo
])
def test_number_format(text: str, score: float, value: str) -> None:
    cell = blank(40, 18)
    cell[5:13, 12:28] = 250
    assert read_number(Says(text, score), cell, 1.0) == value


def test_wide_eight_is_a_broken_infinite_sign_and_empty_cell_is_not_read() -> None:
    cell = blank(40, 18)
    cell[6:12, 12:28] = 250
    assert read_number(Says("8"), cell, 1.0) == INFINITE
    narrow = blank(40, 18)
    narrow[4:14, 17:23] = 250
    assert read_number(Says("8"), narrow, 1.0) == "8"
    assert read_number(Says("8"), blank(40, 18), 1.0) == ""


def test_name_strip_follows_the_lean() -> None:
    scene = Scene().row(buffs(["19,3", "x22", "7,8"]), slope=-0.1)
    assert name_strip(scene.image, 1.0, read(scene)) is None  # nada escrito
    for x in range(500, 560):  # nome inclinado como a fileira
        y = round(50 - 0.1 * (x - 640) + 45)
        scene.image[y - 4 : y + 4, x] = 250
    strip, x0 = name_strip(scene.image, 1.0, read(scene))
    ys, xs = np.nonzero(strip.min(axis=2) > 200)
    assert np.ptp(ys) <= 9 and xs.min() + x0 == pytest.approx(500, abs=1)
    assert tuple(blank()[0, 0]) == BACK


def test_name_strip_reaches_the_icons_of_every_row() -> None:
    """Cinco em cima e um só embaixo: o nome pode ser do primeiro de cima."""
    scene = Scene().row([(400, "box", "60%"), (443, "cross", "9,0"), (486, "diag", "x2"), (529, "blob", "7,0"), (572, "box", "x3")])
    scene.row([(572, "cross", "5,0")], y=Y + 48)
    scene.write_name("Cat's Eye", 400, Y + 48)
    strip, left = name_strip(scene.image, 1.0, read(scene))
    assert left <= 400 - 60 and left + strip.shape[1] >= 572 + 60


def test_an_icon_as_wide_as_molt_augmented_is_found() -> None:
    """O dele tem 40 px, mais o que a escala e o balanço do HUD somam; antes o limite era 40."""
    scene = Scene().row([(300, "box", "60%"), (386, "cross", "9,0")])
    scene.image[Y - 10 : Y + 10, 343 - 22 : 343 + 22] = CYAN
    scene.image[Y - 6 : Y + 6, 343 - 18 : 343 + 18] = BACK
    assert [round(icon.w) for icon in find_icons(scene.image)] == [20, 44, 20]


class Cells(Engine):
    """Responde pela altura do recorte: selo (16 px) ou número (18 px)."""

    def __init__(self, badge, value) -> None:
        super().__init__()
        self.badge, self.value = badge, value

    def read_line(self, image) -> tuple[str, float]:
        height, width = image.shape[:2]
        return (self.badge(width) if height == 16 else self.value(image)), 0.99


def test_a_wide_badge_is_not_cut_in_half() -> None:
    """Visto em 2026-12-25: "120%" em cima do ícone virava "20%"."""
    scene = Scene().row([(400, "box", "3,8"), (443, "cross", "9,0")])
    scene.image[Y - 17 : Y - 5, 400:418] = 250
    found = read_hud(Cells(lambda width: "120%" if width > 30 else "20%", lambda image: "3,8"), scene.image, 1.0)
    assert found.slots[0].badge == "120%"
    found = read_hud(Cells(lambda width: "sujeira" if width > 30 else "20%", lambda image: "3,8"), scene.image, 1.0)
    assert found.slots[0].badge == "20%"


def test_a_number_the_ocr_missed_is_tried_a_little_higher_and_lower() -> None:
    """No mesmo print, "5,0" sumia com o recorte 1 px abaixo do lugar."""
    scene = Scene().row([(400, "box", "5,0"), (443, "cross", "5,0")])
    # O recorte no lugar certo tem o texto a partir da linha 5; só o de 2 px acima é legível.
    ink = lambda image: int(np.flatnonzero((image.min(axis=2) > 200).any(axis=1))[0])
    found = read_hud(Cells(lambda width: "", lambda image: "5,0" if ink(image) > 5 else ""), scene.image, 1.0)
    assert [slot.value for slot in found.slots] == ["5,0", "5,0"]
