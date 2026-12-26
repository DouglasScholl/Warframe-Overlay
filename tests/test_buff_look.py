"""Reconhecer o mesmo ícone por cima de cenários diferentes."""

import itertools

import pytest

from core.buff_look import SAME, is_debuff, likeness, portrait
from tests.hud_scene import CYAN, RED, YELLOW, Scene, blank

SHAPES = ("box", "cross", "diag", "blob", "grid")


def look(kind: str, dx: int = 0, dy: int = 0, badge: bool = False, color=CYAN):
    scene = Scene()
    scene.icon(100, 60, kind, "60%", color=color)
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


def test_a_debuff_is_known_by_its_red_drawing() -> None:
    """O jogo desenha os debuffs em vermelho (Slash, gravação de 2026-12-25)."""
    red = {kind: look(kind, color=RED) for kind in SHAPES[:4]}
    assert all(is_debuff(one) for one in red.values())
    assert not is_debuff(look("box")) and not is_debuff(None)
    for a, b in itertools.product(red, red):
        assert (likeness(red[a], look(b, 5, -4, color=RED)) >= SAME) == (a == b), (a, b)
    # O mesmo desenho em ciano é um buff, e não o debuff.
    assert all(likeness(red[kind], look(kind)) < SAME for kind in red)


def test_red_ground_is_not_a_debuff() -> None:
    """Cenários da mesma gravação: terra, lava e luz alaranjada."""
    for ground in ((30, 60, 110), (30, 130, 230), (60, 90, 150), (40, 40, 200)):
        image = blank()
        image[:] = ground
        assert portrait(image, 100, 60) is None, ground


def test_neither_cyan_nor_red_is_nothing() -> None:
    scene = Scene()
    scene.icon(100, 60, "box", "6,0", color=YELLOW)  # buff do companheiro
    assert portrait(scene.image, 100, 60) is None
    assert portrait(scene.image, 4000, 60) is None  # fora da imagem
    assert likeness(None, look("box")) == likeness(look("box"), None) == 0
