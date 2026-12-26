"""Achar os buffs do jogador no HUD: inclinação, linhas, companheiro e números."""

import cv2
import numpy as np
import pytest

from core.buff_hud import INFINITE, find_icons, icon_mask, is_infinite, name_strip, pointer, read_hud, read_number
from core.buff_look import is_debuff
from tests.hud_scene import BACK, CYAN, RED, YELLOW, Engine, Scene, Y, blank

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


def test_a_badge_does_not_turn_a_lone_icon_into_the_companions() -> None:
    """O selo tapa o topo do desenho e o centro achado desce: o número parece colado, como no
    companheiro (Momentous Bond, "120%": 16,5 px no print de 2026-12-25)."""
    lone = Scene().row(buffs(["22,5"]), y=54, gap=17)
    assert [slot.value for slot in read(lone).slots] == ["22,5"]

    scene = Scene().row(buffs(["19,3", "x22", "7,8", "60%"]), y=44)
    scene.row(buffs(["22,5"]), y=90, gap=17)  # o quinto buff abriu a segunda linha
    scene.row(buffs(["11,1"], right=550), y=116, gap=15, half=17)  # companheiro: sempre ~70 px abaixo da 1ª
    reading = read(scene)
    assert [(slot.row, slot.value) for slot in reading.slots][-1] == (1, "22,5")
    assert [len(row.icons) for row in reading.team] == [1]


def test_only_what_the_edge_really_cuts_is_dropped() -> None:
    """Ícone largo na última coluna: o HUD balança uns 3 px e ele chega a 1 px da borda."""
    scene = Scene()
    scene.icon(629, 50, "box")
    assert [round(icon.x) for icon in find_icons(scene.image)] == [629]
    scene = Scene()
    scene.icon(630, 50, "box")  # encosta na borda: é o número do escudo, cortado
    assert find_icons(scene.image) == []


def test_an_icon_that_touches_one_cut_by_the_edge_is_not_dropped_with_it() -> None:
    """Gravação de 2026-12-25: na segunda linha, o ícone do companheiro, cortado pela borda, ficava a
    3 px da Cascadia Flare. Os dois viravam uma mancha só, e ela sumia enquanto ele estivesse ali."""
    scene = Scene()
    cv2.circle(scene.image, (610, 80), 17, CYAN, 3)
    cv2.circle(scene.image, (610, 80), 10, CYAN, 3)
    cv2.circle(scene.image, (635, 107), 11, CYAN, 3)
    assert [(round(icon.x), round(icon.y)) for icon in find_icons(scene.image)] == [(610, 80)]
    scene = Scene()
    cv2.circle(scene.image, (635, 107), 11, CYAN, 3)
    cv2.circle(scene.image, (616, 90), 5, CYAN, 3)  # pedaço pequeno: é do próprio ícone cortado
    assert find_icons(scene.image) == []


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
@pytest.mark.parametrize("buffs_at, debuffs_at", [
    ((443, 486), (529, 572)),  # dois seguidos na ponta
    ((529, 572), (443, 486)),
    ((529,), (572,)),  # com um buff só não há passo medido
    ((529,), (486, 572)),
])
def test_debuffs_at_the_ends_of_the_row_are_found(buffs_at, debuffs_at, scale: float) -> None:
    scene = Scene().row([(x, "box", f"{x // 40},1") for x in buffs_at])
    scene.row([(x, "cross", f"{x // 40},2") for x in debuffs_at], color=RED)
    slots = read(scene, scale).slots
    assert [round(slot.x) for slot in slots] == pytest.approx(sorted(buffs_at + debuffs_at), abs=2)
    assert [is_debuff(slot.look) for slot in slots] == [x in debuffs_at for x in sorted(buffs_at + debuffs_at)]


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


def test_a_lamp_behind_the_number_is_not_the_infinite_sign() -> None:
    """Gravação de 2026-12-25: com uma lâmpada atrás, o "60%" tinha a forma do ∞, e o OCR o lia bem."""
    cell = blank(40, 18)
    for x in (16, 24):
        cv2.ellipse(cell, (x, 9), (4, 3), 0, 0, 360, (240, 240, 240), 1, cv2.LINE_AA)
    assert is_infinite(cell, 1.0)
    assert read_number(Says("60%", 1.0), cell, 1.0) == "60%"
    assert read_number(Says("60%", 0.7), cell, 1.0) == INFINITE
    assert read_number(Says("00", 1.0), cell, 1.0) == INFINITE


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
    scene.image[Y - 17 : Y - 5, 390:418] = 250
    found = read_hud(Cells(lambda width: "120%" if width > 30 else "20%", lambda image: "3,8"), scene.image, 1.0)
    assert found.slots[0].badge == "120%"
    found = read_hud(Cells(lambda width: "sujeira" if width > 30 else "20%", lambda image: "3,8"), scene.image, 1.0)
    assert found.slots[0].badge == "20%"


def test_a_digit_cut_in_half_is_not_another_digit() -> None:
    """Gravação de 2026-12-25: o recorte estreito partia o "3" do "324%", e o selo virava "824%"."""
    scene = Scene().row([(400, "box", "3,8"), (443, "cross", "9,0")])
    scene.image[Y - 17 : Y - 5, 388:418] = 250
    found = read_hud(Cells(lambda width: "324%" if width > 30 else "824%", lambda image: "3,8"), scene.image, 1.0)
    assert found.slots[0].badge == "324%"


def test_the_companions_icon_is_not_a_digit_of_the_number() -> None:
    """Gravação de 2026-12-25: a ponta do ícone do companheiro, ao lado do "1", virava um "0"."""

    class Looks(Engine):
        def read_line(self, image) -> tuple[str, float]:
            return "10" if np.ptp(image[:, 25:], axis=2).max() > 60 else "1", 0.99

    scene = Scene().row([(400, "box", "1")])
    scene.image[Y + 18 : Y + 30, 412:420] = CYAN
    assert [slot.value for slot in read_hud(Looks(), scene.image, 1.0).slots] == ["1"]


def test_the_number_of_the_row_above_is_not_a_badge() -> None:
    """Gravação de 2026-12-25: ao entrar na segunda linha, o ícone passa por cima do "x250" do
    Molt Augmented, e o Arcane Pistoleer ficava com "250" por alguns segundos."""
    for y, badge in ((Y + 37, ""), (Y + 43, "x4")):
        scene = Scene().row([(400, "box", "x250"), (443, "cross", "60%")])
        scene.icon(400, y, "diag", "11,4")
        if badge:
            scene.texts[199] = badge
            scene.image[y - 19 : y - 3, 393:422, 2] = 199
            scene.image[y - 15 : y - 9, 402:418] = 250
        slot = read(scene).slots[-1]
        assert (slot.row, slot.value, slot.badge) == (1, "11,4", badge)


def badge_read(clean: str, whole: str, color=CYAN) -> str:
    """O selo lido quando o OCR vê `clean` sem nada colorido no recorte, e `whole` com o desenho junto."""

    class Looks(Engine):
        def read_line(self, image) -> tuple[str, float]:
            if image.shape[0] != 16:
                return "3,7", 0.99
            return whole if np.ptp(image, axis=2).max() > 60 else clean, 0.99

    scene = Scene().row([(400, "box", "3,7"), (443, "cross", "9,0")], color=color)
    scene.image[Y - 17 : Y - 7, 412:418] = 250
    return read_hud(Looks(), scene.image, 1.0, color).slots[0].badge


@pytest.mark.parametrize("color", [CYAN, YELLOW])
def test_the_drawing_is_erased_from_the_badge(color) -> None:
    """Gravação de 2026-12-25: o arco do Wellspring, lido junto, virava "15" ou "05" no lugar de "5"."""
    assert badge_read("5", "15", color) == "5"


def test_a_drawing_that_touches_the_x_of_the_badge_does_not_eat_it() -> None:
    """Num print de 2026-12-25 a ponta do ícone encosta no "x": apagada, "x3" virava "3"."""
    assert badge_read("3", "x3") == "x3"
    assert badge_read("3", "x8") == "3"  # não é o mesmo número: não ajuda


def test_a_number_the_ocr_missed_is_tried_a_little_higher_and_lower() -> None:
    """No mesmo print, "5,0" sumia com o recorte 1 px abaixo do lugar."""
    scene = Scene().row([(400, "box", "5,0"), (443, "cross", "5,0")])
    # O recorte no lugar certo tem o texto a partir da linha 5; só o de 2 px acima é legível.
    ink = lambda image: int(np.flatnonzero((image.min(axis=2) > 200).any(axis=1))[0])
    found = read_hud(Cells(lambda width: "", lambda image: "5,0" if ink(image) > 5 else ""), scene.image, 1.0)
    assert [slot.value for slot in found.slots] == ["5,0", "5,0"]


@pytest.mark.parametrize("color", [CYAN, YELLOW, RED, (250, 250, 250)])
def test_the_name_comes_in_the_color_of_its_icon(color) -> None:
    """Visto em 2026-12-25: só o branco contava como escrito, e a faixa do nome nem era lida."""
    scene = Scene().row(buffs(["19,3", "x22", "7,8"]))
    assert name_strip(scene.image, 1.0, read(scene)) is None
    scene.write_name("Wellspring", 567, color=color)
    assert name_strip(scene.image, 1.0, read(scene)) is not None


@pytest.mark.parametrize("scale", [1.0, 0.75, 4 / 3, 1.6])
@pytest.mark.parametrize("last", [False, True])
@pytest.mark.parametrize("color", [CYAN, YELLOW, RED])
def test_the_arrow_tells_whose_name_it_is(color, last: bool, scale: float) -> None:
    """O nome do último ícone termina junto com ele: o meio do texto cai no vizinho."""
    scene = Scene().row(buffs(["19,3", "x22", "7,8"]))
    scene.write_name("Wellspring", 567, color=color, last=last)
    strip, x0 = name_strip(scene.image, 1.0, read(scene))
    left = 567 - x0 - (36 if last else 20)
    size = (round(strip.shape[1] * scale), round(strip.shape[0] * scale))
    assert x0 + pointer(cv2.resize(strip, size), scale, left, left + 40) == pytest.approx(567, abs=1)


def test_a_name_without_the_arrow_points_at_nothing() -> None:
    scene = Scene().row(buffs(["19,3", "x22", "7,8"]))
    scene.write_name("Wellspring", 567, arrow=False)
    scene.image[Y + 36 : Y + 42, 560:580] = CYAN  # um pedaço de cenário da mesma cor
    strip, x0 = name_strip(scene.image, 1.0, read(scene))
    assert pointer(strip, 1.0, 547 - x0, 587 - x0) is None


def test_the_arrow_is_seen_over_bright_scenery() -> None:
    """Gravação de 2026-12-25: com uma viga dourada atrás do nome, a cor tirada dali era a dela."""
    scene = Scene().row(buffs(["19,3", "x22", "7,8"]))
    scene.image[Y + 44 :, 535:556] = (170, 225, 240)
    scene.write_name("Wellspring", 567)
    strip, x0 = name_strip(scene.image, 1.0, read(scene))
    assert x0 + pointer(strip, 1.0, 547 - x0, 587 - x0) == pytest.approx(567, abs=1)


def test_a_smudge_with_the_shape_of_the_arrow_is_not_the_arrow() -> None:
    """A nota mede a forma, e não a força: um borrão quase da cor do cenário também pontuava."""
    scene = Scene().row(buffs(["19,3", "x22", "7,8"]))
    scene.write_name("Wellspring", 567, arrow=False)
    for dy, half in ((38, 0), (39, 1), (40, 2), (41, 2)):
        scene.image[Y + dy, 575 - half : 575 + half + 1] = (125, 130, 55)
    strip, x0 = name_strip(scene.image, 1.0, read(scene))
    assert pointer(strip, 1.0, 547 - x0, 587 - x0) is None


def test_each_row_has_its_own_name() -> None:
    scene = Scene().row([(400, "box", "60%"), (443, "cross", "9,0"), (486, "diag", "x2")])
    scene.row([(486, "cross", "5,0")], y=Y + 48)
    scene.write_name("Cat's Eye", 400, Y)
    reading = read(scene)
    assert name_strip(scene.image, 1.0, reading) is None  # embaixo da segunda não há nada
    strip, x0 = name_strip(scene.image, 1.0, reading, 0)
    assert x0 + pointer(strip, 1.0, 380 - x0, 420 - x0) == pytest.approx(400, abs=1)


def test_smooth_scenery_below_the_icons_is_not_a_name() -> None:
    scene = Scene().row(buffs(["19,3", "x22", "7,8"]))
    scene.image[Y + 34 :, :] = np.linspace(20, 230, scene.image.shape[1])[None, :, None]
    assert name_strip(scene.image, 1.0, read(scene)) is None


def test_two_icons_that_touch_are_two_buffs() -> None:
    """No mesmo print, o Molt Augmented encostava no vizinho: sumiam os dois."""
    scene = Scene().row([(300, "box", "60%"), (429, "cross", "9,0")])
    for x in (343, 385):  # 39 px de desenho cada um, e só 3 px entre eles
        scene.image[Y - 10 : Y + 10, x - 20 : x + 19] = CYAN
        scene.image[Y - 6 : Y + 6, x - 16 : x + 15] = BACK
    assert [round(icon.x) for icon in find_icons(scene.image)] == pytest.approx([300, 343, 385, 429], abs=1)
    wide = blank()
    wide[Y - 10 : Y + 10, 300:380] = CYAN  # uma mancha inteira, sem emenda: é cenário
    wide[Y - 6 : Y + 6, 306:374] = BACK
    assert find_icons(wide) == []


def test_a_badge_that_fits_is_read_only_once() -> None:
    """Cada leitura custa uns 30 ms, e o "55%" da Haste Mote fica na tela a missão inteira."""
    scene = Scene().row([(400, "box", "3,8"), (443, "cross", "9,0")])
    scene.image[Y - 17 : Y - 5, 400:418] = 250
    widths: list[int] = []
    found = read_hud(Cells(lambda width: widths.append(width) or "55%", lambda image: "3,8"), scene.image, 1.0)
    assert found.slots[0].badge == "55%" and len(widths) == 1


class Sure(Cells):
    """Com o recorte largo o traço do ícone vira um dígito, e o OCR fica em dúvida."""

    def read_line(self, image) -> tuple[str, float]:
        height, width = image.shape[:2]
        return (("72", 0.68) if width > 27 else ("2", 0.99)) if height == 16 else ("0,9", 0.99)


def test_a_piece_of_the_icon_is_not_a_digit_of_the_badge() -> None:
    scene = Scene().row([(400, "box", "0,9"), (443, "cross", "9,0")])
    scene.image[Y - 17 : Y - 5, 400:418] = 250
    assert read_hud(Sure(None, None), scene.image, 1.0).slots[0].badge == "2"


class Arrow(Sure):
    """Print de 2026-12-25: com a ponta da seta no recorte, o "5" vira "↑5"."""

    def read_line(self, image) -> tuple[str, float]:
        height, width = image.shape[:2]
        return (("↑5", 0.65) if width > 27 else ("5", 0.97)) if height == 16 else ("12,7", 0.99)


def test_a_piece_of_the_icon_does_not_hide_the_badge() -> None:
    scene = Scene().row([(400, "box", "12,7"), (443, "cross", "9,0")])
    scene.image[Y - 17 : Y - 5, 400:418] = 250
    assert read_hud(Arrow(None, None), scene.image, 1.0).slots[0].badge == "5"
