"""Os desenhos já nomeados ficam guardados na máquina, de uma sessão para outra."""

from pathlib import Path

import cv2
import numpy as np

from core.buff_look import portrait
from core.buff_memory import LookMemory
from tests.hud_scene import CYAN, RED, Y, Scene, blank
from tests.test_buffs import badged_look, scene_look


def test_drawings_survive_closing_the_overlay(tmp_path: Path) -> None:
    file = tmp_path / "desenhos.npz"
    LookMemory(file).learn("Wellspring", scene_look("box"))
    again = LookMemory(file)
    assert again.recall(scene_look("box"), badge="") == "Wellspring"
    again.learn("Cat's Eye", scene_look("cross"))
    assert LookMemory(file).recall(scene_look("cross"), badge="") == "Cat's Eye"


def test_the_badge_is_kept_too_and_the_whole_drawing_replaces_it(tmp_path: Path) -> None:
    file = tmp_path / "desenhos.npz"
    LookMemory(file).learn("Wellspring", badged_look("box"), badge="x3")
    again = LookMemory(file)
    assert again.recall(badged_look("box"), badge="120%") is None
    again.learn("Wellspring", scene_look("box"), badge="")  # agora sem o selo na frente
    assert LookMemory(file).recall(badged_look("box"), badge="120%") == "Wellspring"


def test_a_file_from_the_loose_rule_is_dropped(tmp_path: Path) -> None:
    """O nome podia ir para o ícone do lado, e ficar: o que se aprendeu assim não vale."""
    file = tmp_path / "desenhos.npz"
    old = {"names": np.array(["Wellspring"]), "looks": np.stack([scene_look("box")]).astype(np.uint8)}
    for fields in (old, old | {"badges": np.array([""])}):
        np.savez_compressed(file, **fields)
        assert LookMemory(file).recall(scene_look("box"), badge="") is None


def test_a_drawing_under_the_wrong_name_is_forgotten(tmp_path: Path) -> None:
    file = tmp_path / "desenhos.npz"
    memory = LookMemory(file)
    memory.learn("Wellspring", scene_look("box"))
    memory.forget("Wellspring", scene_look("cross"))  # outro desenho: não é este
    assert LookMemory(file).recall(scene_look("box"), badge="") == "Wellspring"
    memory.forget("Wellspring", scene_look("box"))
    assert memory.recall(scene_look("box"), badge="") is None
    assert LookMemory(file).recall(scene_look("box"), badge="") is None


def test_the_same_drawing_is_written_only_once(tmp_path: Path) -> None:
    file = tmp_path / "desenhos.npz"
    memory = LookMemory(file)
    memory.learn("Wellspring", scene_look("box"))
    file.unlink()
    memory.learn("Wellspring", scene_look("box"))
    assert not file.exists()
    memory.learn("Wellspring", scene_look("grid"))  # o jogo trocou o desenho: vale o novo
    assert LookMemory(file).recall(scene_look("grid"), badge="") == "Wellspring"


def test_a_broken_file_starts_empty(tmp_path: Path) -> None:
    file = tmp_path / "desenhos.npz"
    file.write_bytes(b"lixo")
    memory = LookMemory(file)
    assert memory.recall(scene_look("box"), badge="") is None
    memory.learn("Wellspring", scene_look("box"))
    assert LookMemory(file).recall(scene_look("box"), badge="") == "Wellspring"


def test_the_drawing_of_a_debuff_survives_the_file(tmp_path: Path) -> None:
    red, cyan = (portrait(Scene().row([(300, "box", "")], color=color).image, 300, Y) for color in (RED, CYAN))
    LookMemory(tmp_path / "d.npz").learn("Slash", red)
    memory = LookMemory(tmp_path / "d.npz")
    assert memory.recall(red, "") == "Slash"
    assert memory.recall(cyan, "") is None


def test_a_thin_drawing_half_a_pixel_away_is_the_same() -> None:
    """Gravação de 2026-12-25: a fila é inclinada, e o mesmo traço fino cai entre dois pixels de um
    jeito em cada lugar dela. A Cascadia Flare e o Momentous Bond perdiam o nome ao mudar de lugar."""

    def rings(x: float, radius: float) -> np.ndarray:
        image = blank(52, 48)
        for step in (0, 5, 10):
            center = round(x * 16), 24 * 16
            cv2.circle(image, center, round((radius - step) * 16), CYAN, 1, cv2.LINE_AA, shift=4)
        return portrait(image, 26, 24)

    memory = LookMemory()
    memory.learn("Cascadia Flare", rings(26, 17), badge="12%")
    assert memory.recall(rings(26.5, 17), badge="120%") == "Cascadia Flare"
    assert memory.recall(rings(26, 14), badge="120%") is None  # outro tamanho é outro desenho


def test_twins_are_not_guessed() -> None:
    memory = LookMemory()
    memory.learn("Wellspring", scene_look("box"))
    memory.learn("Cat's Eye", scene_look("box"))
    assert memory.recall(scene_look("box"), badge="") is None
