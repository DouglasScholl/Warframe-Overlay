"""Reconhecer o mesmo ícone por cima de cenários diferentes."""

import itertools

import pytest

from core.buff_look import SAME, likeness, portrait
from tests.hud_scene import Scene

SHAPES = ("box", "cross", "diag", "blob", "grid")


def look(kind: str, dx: int = 0, dy: int = 0, badge: bool = False):
    scene = Scene()
    scene.icon(100, 60, kind, "60%")
    if badge:  # selo do jogo: cinza, por cima do canto do ícone
        scene.image[41:57, 93:122] = 70
    return portrait(scene.image, 100 + dx, 60 + dy)


@pytest.mark.parametrize("kind", SHAPES)
def test_same_icon_even_when_its_center_is_off(kind: str) -> None:
    assert likeness(look(kind), look(kind, 5, -4)) > 0.95
    assert likeness(look(kind), look(kind, badge=True), badge=True) >= SAME


def test_same_icon_when_the_color_finds_half_of_it() -> None:
    assert likeness(look("grid"), look("faint")) >= SAME


def test_different_icons() -> None:
    for a, b in itertools.permutations(SHAPES[:4], 2):  # a "grid" lembra a "box" de propósito
        assert likeness(look(a), look(b)) < SAME, (a, b)


def test_nothing_in_cyan_is_nothing() -> None:
    scene = Scene()
    scene.icon(100, 60, "box", "6,0", color=(40, 40, 225))  # debuff
    assert portrait(scene.image, 100, 60) is None
    assert portrait(scene.image, 4000, 60) is None  # fora da imagem
    assert likeness(None, look("box")) == likeness(look("box"), None) == 0
