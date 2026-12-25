"""Os desenhos já nomeados ficam guardados na máquina, de uma sessão para outra."""

from pathlib import Path

from core.buff_memory import LookMemory
from tests.test_buffs import scene_look


def test_drawings_survive_closing_the_overlay(tmp_path: Path) -> None:
    file = tmp_path / "desenhos.npz"
    LookMemory(file).learn("Wellspring", scene_look("box"))
    again = LookMemory(file)
    assert again.recall(scene_look("box"), badge=False) == "Wellspring"
    again.learn("Cat's Eye", scene_look("cross"))
    assert LookMemory(file).recall(scene_look("cross"), badge=False) == "Cat's Eye"


def test_the_same_drawing_is_written_only_once(tmp_path: Path) -> None:
    file = tmp_path / "desenhos.npz"
    memory = LookMemory(file)
    memory.learn("Wellspring", scene_look("box"))
    file.unlink()
    memory.learn("Wellspring", scene_look("box"))
    assert not file.exists()
    memory.learn("Wellspring", scene_look("grid"))  # o jogo trocou o desenho: vale o novo
    assert LookMemory(file).recall(scene_look("grid"), badge=False) == "Wellspring"


def test_a_broken_file_starts_empty(tmp_path: Path) -> None:
    file = tmp_path / "desenhos.npz"
    file.write_bytes(b"lixo")
    memory = LookMemory(file)
    assert memory.recall(scene_look("box"), badge=False) is None
    memory.learn("Wellspring", scene_look("box"))
    assert LookMemory(file).recall(scene_look("box"), badge=False) == "Wellspring"


def test_twins_are_not_guessed() -> None:
    memory = LookMemory()
    memory.learn("Wellspring", scene_look("box"))
    memory.learn("Cat's Eye", scene_look("box"))
    assert memory.recall(scene_look("box"), badge=False) is None
