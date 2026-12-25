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
    see(unknown, *distinct(MAX_NAMES + 20), times=1)  # lixo lido uma vez só: sai para dar lugar
    see(unknown, "Solar Grasp")
    assert unknown.names(EMPTY) == ["Void Lullaby", "Solar Grasp"]


def distinct(count: int) -> list[str]:
    """Nomes que não se parecem entre si."""
    return [f"{chr(97 + i % 26) * 5} {chr(97 + i // 26) * 7}" for i in range(count)]


def test_a_full_list_still_takes_new_names(unknown: UnknownBuffs) -> None:
    see(unknown, *distinct(MAX_NAMES), times=3)  # todos confirmados: antes, nenhum nome novo entrava mais
    see(unknown, "Void Lullaby", "Solar Grasp")
    names = unknown.names(EMPTY)
    assert {"Void Lullaby", "Solar Grasp"} <= set(names) and len(names) == MAX_NAMES


def test_ignored_names_do_not_take_the_place_of_new_ones(unknown: UnknownBuffs, tmp_path: Path) -> None:
    see(unknown, *distinct(MAX_NAMES))
    unknown.ignore(distinct(MAX_NAMES))
    see(unknown, "Void Lullaby", "Solar Grasp", "Quartz Oath")
    assert unknown.names(EMPTY) == ["Void Lullaby", "Solar Grasp", "Quartz Oath"]
    unknown.ignore(["Void Lullaby"])  # os ignorados também têm limite: sai o mais antigo
    see(unknown, "Void Lullaby", distinct(MAX_NAMES)[1])
    assert unknown.names(EMPTY) == ["Solar Grasp", "Quartz Oath"]
    assert len(UnknownBuffs(tmp_path / UNKNOWN_FILE)._read()) == MAX_NAMES + 2


def test_registered_names_leave_the_file(unknown: UnknownBuffs) -> None:
    see(unknown, "Void Lullaby", "Solar Grasp")
    unknown.forget(Registry([("Void Lullaby", Effect())]))
    assert unknown.names(EMPTY) == ["Solar Grasp"]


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
    assert UnknownBuffs(tmp_path / UNKNOWN_FILE).names(EMPTY) == ["Solar Grasp"]  # cadastrado: não ocupa mais lugar


def test_editor_ignores_the_names_that_are_not_buffs(qapp, tmp_path: Path) -> None:
    editor = editor_with(tmp_path, "Void Lullaby", "Solar Grasp")
    editor.ignore_strangers()
    assert editor.stranger_buttons() == [] and editor.strangers.isHidden()
    editor.reload()
    assert editor.strangers.isHidden()


def test_editor_hides_the_section_when_there_is_nothing(qapp, tmp_path: Path) -> None:
    assert editor_with(tmp_path).strangers.isHidden()
