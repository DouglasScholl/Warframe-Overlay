"""Nomes que o jogo escreveu embaixo dos buffs e que não estão em Meus buffs."""

from pathlib import Path

import pytest

from core.buffs import EFFECTS_FILE, Effect, Registry, save_effects
from core.unknown_buffs import MAX_NAMES, UNKNOWN_FILE, UnknownBuffs

EMPTY = Registry([])


@pytest.fixture
def unknown(tmp_path: Path) -> UnknownBuffs:
    return UnknownBuffs(tmp_path / UNKNOWN_FILE)


def see(unknown: UnknownBuffs, *names: str, times: int = 2) -> None:
    for name in names:
        for _ in range(times):
            unknown.saw(name)


def test_a_name_read_once_may_be_garbage_and_is_not_offered(unknown: UnknownBuffs) -> None:
    unknown.saw("Void Lullaby")
    assert unknown.names(EMPTY) == []
    unknown.saw("Void Lullaby")
    assert unknown.names(EMPTY) == ["Void Lullaby"]


def test_most_seen_first_and_kept_between_sessions(unknown: UnknownBuffs, tmp_path: Path) -> None:
    see(unknown, "Void Lullaby")
    see(unknown, "Solar Grasp", times=4)
    assert UnknownBuffs(tmp_path / UNKNOWN_FILE).names(EMPTY) == ["Solar Grasp", "Void Lullaby"]


def test_ocr_variants_are_one_name(unknown: UnknownBuffs) -> None:
    unknown.saw("Void Lullaby")
    unknown.saw("Void Lullaoy")
    assert unknown.names(EMPTY) == ["Void Lullaby"]


def test_the_whole_name_replaces_the_cut_one(unknown: UnknownBuffs) -> None:
    unknown.saw("Void Lulla")
    unknown.saw("Void Lullaby")
    assert unknown.names(EMPTY) == ["Void Lullaby"]


def test_registered_and_ignored_names_are_not_offered(unknown: UnknownBuffs) -> None:
    see(unknown, "Void Lullaby", "Solar Grasp")
    assert unknown.names(Registry([("Solar Grasp", Effect())])) == ["Void Lullaby"]
    unknown.ignore(["Void Lullaby"])
    see(unknown, "Void Lullaby", "Void Lullaoy")  # continua aparecendo no jogo: segue ignorado
    assert unknown.names(EMPTY) == ["Solar Grasp"]


def test_the_list_does_not_grow_forever(unknown: UnknownBuffs) -> None:
    see(unknown, "Void Lullaby")
    for i in range(MAX_NAMES + 20):  # lixo lido uma vez só: sai para dar lugar
        unknown.saw(f"{chr(97 + i % 26) * 5} {chr(97 + i // 26) * 7}")
    see(unknown, "Solar Grasp")
    assert unknown.names(EMPTY) == ["Void Lullaby", "Solar Grasp"]


def test_a_broken_or_locked_file_never_stops_the_reading(tmp_path: Path) -> None:
    broken = tmp_path / UNKNOWN_FILE
    broken.write_text("{nada", encoding="utf-8")
    see(UnknownBuffs(broken), "Void Lullaby")
    assert UnknownBuffs(broken).names(EMPTY) == ["Void Lullaby"]
    broken.write_text('["lista"]', encoding="utf-8")
    assert UnknownBuffs(broken).names(EMPTY) == []
    folder = tmp_path / "pasta"
    folder.mkdir()
    UnknownBuffs(folder).saw("Void Lullaby")  # o caminho é uma pasta: não grava, não levanta
    assert UnknownBuffs(folder).names(EMPTY) == []


# --- na janela Meus buffs ---


def editor_with(tmp_path: Path, *names: str):
    from ui.buff_editor import BuffEditorWindow

    save_effects(tmp_path / EFFECTS_FILE, [("Roar", Effect("dano")), ("Cat's Eye", Effect("Critical Chance"))])
    see(UnknownBuffs(tmp_path / UNKNOWN_FILE), *names)
    return BuffEditorWindow(tmp_path, lambda: None)


def test_editor_offers_the_names_seen_in_the_game(qapp, tmp_path: Path) -> None:
    editor = editor_with(tmp_path, "Void Lullaby", "Solar Grasp")
    assert [b.toolTip() for b in editor.stranger_buttons()] == ["Void Lullaby", "Solar Grasp"]
    assert not editor.strangers.isHidden()
    editor.search.setText("cat")
    editor.stranger_buttons()[0].click()
    assert editor.search.text() == ""  # a linha nova não pode nascer escondida
    assert [name for name, _ in editor.rows()] == ["Roar", "Cat's Eye", "Void Lullaby"]
    assert [b.toolTip() for b in editor.stranger_buttons()] == ["Solar Grasp"]
    editor.save()
    assert [b.toolTip() for b in editor.stranger_buttons()] == ["Solar Grasp"]


def test_editor_ignores_the_names_that_are_not_buffs(qapp, tmp_path: Path) -> None:
    editor = editor_with(tmp_path, "Void Lullaby", "Solar Grasp")
    editor.ignore_strangers()
    assert editor.stranger_buttons() == [] and editor.strangers.isHidden()
    editor.reload()
    assert editor.strangers.isHidden()


def test_editor_hides_the_section_when_there_is_nothing(qapp, tmp_path: Path) -> None:
    assert editor_with(tmp_path).strangers.isHidden()
