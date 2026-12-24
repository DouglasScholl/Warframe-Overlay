"""Um número por ícone: o OCR da fileira inteira junta vizinhos e pula outros."""

import numpy as np
import pytest

from core.buffs import find_slots, read_row
from core.calibration import BuffLayout
from core.game_window import Rect
from core.ocr import Preprocess, TextLine
from tests.test_buffs import blank, draw, line

GAME = Rect(0, 0, 1440, 900)


class Engine:
    """A fileira devolve `lines`; cada espaço devolve o texto do ícone que está nele."""

    settings = Preprocess()

    def __init__(self, lines: list[TextLine], cells: dict[int, tuple[str, float]]) -> None:
        self.lines, self.cells, self.reads = lines, cells, 0

    def read_preprocessed(self, image) -> list[TextLine]:
        return self.lines

    def read_text(self, image) -> str:
        return self.read_line(image)[0]

    def read_line(self, image) -> tuple[str, float]:
        self.reads += 1
        return self.cells.get(int(np.median(image[:, :, 2])), ("", 0.0))


def scene(count: int) -> np.ndarray:
    """Ícones de 20 px a cada 43; o vermelho embaixo de cada um diz qual ele é."""
    image = blank(494, 63)
    for i in range(count):
        draw(image, 100 + 43 * i, "box")
        image[34:, 89 + 43 * i : 131 + 43 * i, 2] = 100 + i
    return image


def values(engine: Engine, image: np.ndarray) -> list[str]:
    return [value for *_, value in find_slots(*read_row(engine, image, BuffLayout(), GAME))]


def test_merged_numbers_are_read_again_under_each_icon() -> None:
    engine = Engine([line("19,3", 98, 40, 26), line("x227,8", 143, 40, 66)],
                    {101: ("X22", 0.87), 102: ("7,8", 0.99)})
    assert values(engine, scene(3)) == ["19,3", "x22", "7,8"]
    assert engine.reads == 2  # o número que já estava certo não é lido de novo


def test_skipped_number_is_found_and_empty_icon_stays_empty() -> None:
    engine = Engine([line("19,3", 98, 40, 26)], {101: ("12,5", 0.98), 102: ("7", 0.3)})
    assert values(engine, scene(3)) == ["19,3", "12,5", ""]


@pytest.mark.parametrize("cell", [("", 0.0), ("4.,1", 0.9), ("7,8", 0.4)])
def test_unreadable_cells_keep_what_the_row_said(cell: tuple[str, float]) -> None:
    lines = [line("19,37,8", 98, 40, 68)]
    assert read_row(Engine(lines, {100: cell, 101: cell}), scene(2), BuffLayout(), GAME)[1] == lines


def test_number_without_a_blue_icon_is_not_lost() -> None:
    # Dois ícones azuis e, no fim da mesma linha, um que a cor não acha (ex.: debuff).
    engine = Engine([line("19,37,825,0", 98, 40, 112)], {100: ("19,3", 0.99), 101: ("7,8", 0.99)})
    assert values(engine, scene(2)) == ["19,3", "7,8", "25,0"]


def test_uppercase_x_is_a_stack() -> None:
    assert values(Engine([line("X22", 98, 40, 24)], {}), scene(1)) == ["x22"]


def test_no_numbers_and_no_icons() -> None:
    assert values(Engine([], {}), blank(494, 63)) == []
    assert values(Engine([], {100: ("3,5", 0.99)}), scene(1)) == ["3,5"]


def test_failed_cell_keeps_its_number_when_the_row_had_one_per_icon() -> None:
    engine = Engine([line("19,3 7,8", 98, 40, 68)], {100: ("19,3", 0.99), 101: ("", 0.0)})
    assert values(engine, scene(2)) == ["19,3", "7,8"]


def test_failed_cell_does_not_get_a_piece_of_merged_numbers() -> None:
    engine = Engine([line("x227,8", 98, 40, 68)], {100: ("x22", 0.99), 101: ("", 0.0)})
    assert values(engine, scene(2)) == ["x22", ""]
