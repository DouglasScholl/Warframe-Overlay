"""HUD de outra cor: o jogo deixa trocar, e o leitor aprende a cor pelos próprios ícones."""

import numpy as np
import pytest

from core.buff_hud import icon_mask, read_hud
from core.buff_icons import IconBank
from core.buffs import Effect, Registry
from core.hud_color import ColorLearner, drawing_color, recolor
from tests.hud_scene import RED, Engine, Scene, blank, shape_of
from tests.test_buff_hud import SHAPES, buffs
from tests.test_buffs import GAME, LEFT, Harness, reference

GREEN, ORANGE, WHITE = (90, 230, 60), (40, 150, 250), (240, 240, 240)


BANK = IconBank(["Arcane Box", "Arcane Cross", "Arcane Diag"], np.stack([reference(k) for k in ("box", "cross", "diag")]))
REGISTRY = Registry([(name, Effect("dano")) for name in BANK.names])


@pytest.mark.parametrize("color", [GREEN, ORANGE, WHITE, (230, 60, 170)])
def test_recolor_paints_the_drawing_in_the_default_cyan(color) -> None:
    other, default = Scene().row(buffs(["19,3", "x22"]), color=color), Scene().row(buffs(["19,3", "x22"]))
    found = icon_mask(recolor(other.image, color, 1.0))[36:64]
    assert (found == icon_mask(default.image)[36:64]).mean() > 0.99


def test_recolor_ignores_scenery_of_another_color() -> None:
    scene = Scene().row(buffs(["19,3"]), color=RED)
    assert not icon_mask(recolor(scene.image, GREEN, 1.0)).any()


@pytest.mark.parametrize("scale", [1.0, 1.333])
@pytest.mark.parametrize("color", [GREEN, ORANGE, WHITE])
def test_known_color_gives_the_drawings_and_not_only_the_numbers(color, scale: float) -> None:
    import cv2

    engine = Engine()
    engine.scene = Scene().row(buffs(["19,3", "x22", "7,8"]), color=color, slope=-0.05)
    image = cv2.resize(engine.scene.image, None, fx=scale, fy=scale, interpolation=cv2.INTER_NEAREST)
    assert all(slot.drawing is None for slot in read_hud(engine, image, scale).slots)
    slots = read_hud(engine, image, scale, color).slots
    assert [slot.value for slot in slots] == ["19,3", "x22", "7,8"]
    assert all(slot.drawing is not None for slot in slots)


def test_default_cyan_wins_when_it_explains_more_icons() -> None:
    # Só um debuff vermelho na tela ensinou "vermelho"; os buffs ciano continuam valendo.
    engine = Engine()
    engine.scene = scene = Scene().row(buffs(["19,3", "x22", "7,8"]))
    assert len([s for s in read_hud(engine, scene.image, 1.0, RED).slots if s.drawing is not None]) == 3


def test_drawing_color() -> None:
    cell = blank(34, 28)
    assert drawing_color(cell) is None
    cell[4:24, 7:27][shape_of("cross")] = ORANGE
    assert drawing_color(cell) == pytest.approx(ORANGE, abs=3)
    cell[1:9, 14:32] = 250  # selo branco por cima ("55%"), como nos motes do print real
    assert drawing_color(cell) == pytest.approx(ORANGE, abs=3)


def test_learner_needs_agreement_and_follows_a_change() -> None:
    learner = ColorLearner()
    learner.observe([GREEN, (200, 30, 90)])
    assert learner.color is None  # uma leitura só pode ser o cenário
    learner.observe([(94, 226, 64), GREEN])
    assert learner.color == pytest.approx(GREEN, abs=5)
    for _ in range(3):  # o jogador trocou a cor nas opções
        learner.observe([ORANGE, ORANGE])
    assert learner.color == pytest.approx(ORANGE, abs=5)


@pytest.mark.parametrize("color", [GREEN, ORANGE, WHITE])
def test_buffs_of_a_colored_hud_get_their_names(color) -> None:
    h = Harness(REGISTRY, BANK)
    for i in range(5):
        h.engine.scene = scene = Scene()
        scene.row([(LEFT + x, kind, value) for x, kind, value in ((150, "box", f"1{9 - i},3"), (193, "cross", "x18"))],
                  color=color)
        h.now += 1
        scene.image[0, 0] = i
        h.grabber.image = scene.image
        h.reader.step(GAME)
    assert [(v.name, v.stacks, v.duration) for v in h.shown[-1]] == [
        ("Arcane Box", None, "15,3s"), ("Arcane Cross", 18, ""),
    ]


def damage(seed: int) -> Scene:
    """Números de dano empilhados: o de cima parece o ícone do de baixo, e todos são inteiros."""
    return Scene().row([(300 + 43 * i, SHAPES[i % 4], str(100 * seed + 37 * i + 11)) for i in range(3)], color=WHITE)


def test_damage_numbers_do_not_teach_a_color() -> None:
    # Visto em jogo (0.1.19, HUD ciano): o dano ensinava "branco" e o painel de buffs sumia.
    h = Harness(REGISTRY, BANK)
    for i in range(1, 7):
        h.engine.scene = scene = damage(i)
        scene.image[0, 0] = i
        h.now += 1
        h.grabber.image = scene.image
        h.reader.step(GAME)
    assert h.reader._hud.color is None


def test_buffs_win_over_more_damage_numbers_in_the_learned_color() -> None:
    engine = Engine()
    engine.scene = scene = Scene().row(buffs(["19,3", "x22"]))
    scene.row([(60 + 43 * i, SHAPES[i % 4], str(37 * i + 11)) for i in range(5)], y=110, color=WHITE)
    slots = [s for s in read_hud(engine, scene.image, 1.0, WHITE).slots if s.drawing is not None]
    assert [s.value for s in slots if not s.value.isdigit()] == ["19,3", "x22"]
