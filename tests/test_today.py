"""Hoje no Warframe: sortie, caçada do Archon, Nightwave e loja do Steel Path."""

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from core.marks import Marks
from core.offers import Offer
from core.today import Task, open_tasks, parse_tasks
from core.worldstate import parse_worldstate

# Resposta real de /pc (2026-12-25).
BODY = (Path(__file__).parent / "fixtures" / "worldstate_today.json").read_bytes()
DATA = json.loads(BODY)
NOW = datetime(2026, 12, 25, 12, 56, tzinfo=UTC)
TASKS = parse_worldstate(BODY, NOW).tasks


def of(kind: str) -> list[Task]:
    return [task for task in TASKS if task.kind == kind]


def test_sortie_with_its_three_missions() -> None:
    (sortie,) = of("sortie")
    assert (sortie.title, sortie.detail) == ("Sortie", "Nef Anyo")
    assert sortie.steps == (
        ("Rescue, Larissa (Neptune)", "Weapon Restriction: Sniper Only"),
        ("Mobile Defense, Ananke (Jupiter)", "Eximus Stronghold"),
        ("Assassination, Iliad (Phobos)", "Environmental Hazard: Electromagnetic Anomalies"),
    )
    assert sortie.expires_at == datetime(2026, 12, 25, 17, 0, tzinfo=UTC)


def test_archon_hunt() -> None:
    (archon,) = of("archon")
    assert (archon.title, archon.detail) == ("Caçada do Archon", "Archon Amar")
    assert archon.steps[0] == ("Mobile Defense, Augustus (Mars)", "")


def test_steel_path_shop_of_the_week() -> None:
    (steel,) = of("steel")
    assert (steel.title, steel.steps) == ("Loja do Steel Path", (("Rifle Riven Mod", "75 Steel Essence"),))


def test_nightwave_acts() -> None:
    assert [(t.title, t.detail) for t in of("daily")] == [
        ("Kill 150 Enemies with a Melee Weapon", "1.000"),
        ("Kill 150 Enemies with a Secondary Weapon", "1.000"),
        ("Kill 150 Enemies with Viral Damage", "1.000"),
    ]
    weekly = of("weekly")
    assert [t.detail for t in weekly] == ["4.500"] * 5 + ["7.000"] * 2  # as de elite por último
    # "[PH] Season Weekly Bow Offense Desc": texto provisório da própria API; vale o título
    assert "Season Weekly Bow Offense" in [t.title for t in weekly]


def test_only_what_is_open_now() -> None:
    kinds = {task.kind for task in open_tasks(TASKS, NOW + timedelta(hours=5))}
    assert kinds == {"archon", "daily", "weekly", "steel"}  # a sortie trocou às 17h
    assert open_tasks(TASKS, NOW + timedelta(days=30)) == []


def test_each_rotation_has_its_own_mark() -> None:
    assert len({task.key for task in TASKS}) == len(TASKS)
    changed = {**DATA, "steelPath": {**DATA["steelPath"], "activation": "2026-12-28T00:00:00.000Z"}}
    (before,), after = of("steel"), [t for t in parse_tasks(changed) if t.kind == "steel"]
    assert before.key != after[0].key


@pytest.mark.parametrize(
    "data",
    [
        {},
        {"sortie": 1, "archonHunt": [], "nightwave": {"activeChallenges": 3}, "steelPath": None},
        {"sortie": {}, "archonHunt": {"missions": [1]}, "nightwave": {"activeChallenges": [{}, 2]}, "steelPath": {}},
        {"sortie": {**DATA["sortie"], "expiry": "amanhã"}, "steelPath": {**DATA["steelPath"], "currentReward": 2}},
    ],
)
def test_bad_data_is_ignored(data: dict) -> None:
    assert parse_tasks(data) == ()


# --- janela ---


@pytest.fixture
def window(qapp):
    from ui.today import TodayWindow

    out = TodayWindow(Marks(), now=lambda: NOW)
    out.set_tasks(list(TASKS))
    return out


def test_window_lists_everything_unmarked(window) -> None:
    assert len(window.rows) == 13 and not any(row.isChecked() for row in window.rows.values())
    sortie = window.rows[of("sortie")[0].key]
    assert "Sortie" in sortie.accessibleName() and "Larissa (Neptune)" in sortie.accessibleName()
    assert sortie.time_text() == "4h 04m"
    assert window.status.text() == "0 de 13 feitos. A marca some quando o jogo troca a tarefa."


def test_marking_is_saved_and_survives_the_next_update(qapp, tmp_path: Path) -> None:
    from ui.today import TodayWindow

    path = tmp_path / "marcas.json"
    window = TodayWindow(Marks(path), now=lambda: NOW)
    window.set_tasks(list(TASKS))
    key = of("sortie")[0].key
    window.rows[key].click()
    assert window.status.text().startswith("1 de 13 feitos")
    same = window.rows[key]
    window.set_tasks(list(TASKS))
    assert window.rows[key] is same and same.isChecked()  # a cada minuto chega tudo igual: nada pisca
    reopened = TodayWindow(Marks(path), now=lambda: NOW)
    reopened.set_tasks(list(TASKS))
    assert reopened.rows[key].isChecked()
    reopened.rows[key].click()
    assert key not in Marks(path)


def test_new_sortie_comes_unmarked(window) -> None:
    from dataclasses import replace

    old = of("sortie")[0]
    window.rows[old.key].click()
    new = replace(old, key="sortie:nova")
    window.set_tasks([new if task is old else task for task in TASKS])
    assert old.key not in window.rows and not window.rows["sortie:nova"].isChecked()


def test_before_the_first_answer(qapp) -> None:
    from ui.today import TodayWindow

    window = TodayWindow(Marks(), now=lambda: NOW)
    assert window.status.text() == "A lista de hoje ainda não chegou."


def test_where_the_wished_items_are(window) -> None:
    assert window.wished.isHidden() and window.wished_title.isHidden()
    place = Offer("invasion", "1", "invasão em Pallas (Ceres), lado Corpus", ("Sheev Blueprint",), NOW)
    shop = Offer("varzia", "2", "com a Varzia", ("Epitaph Prime",), NOW, NOW + timedelta(days=2, hours=3))
    window.set_wished([("Sheev Blueprint", place), ("Epitaph Prime", shop)])
    assert [(v.title, v.detail) for v in window.wished.views()] == [
        ("Sheev Blueprint", "invasão em Pallas (Ceres), lado Corpus"), ("Epitaph Prime", "com a Varzia, 2d 3h")]
    assert not window.wished_title.isHidden()
    window.set_wished([])
    assert window.wished.isHidden()
