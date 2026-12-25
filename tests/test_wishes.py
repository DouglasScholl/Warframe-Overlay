"""Lista de desejos: reconhecer o item na relíquia e no Baro, avisar e guardar."""

import json
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from core.market import ItemPrice
from core.notices import NoticeWatcher
from core.reward_choice import choose
from core.screens import RewardTag
from core.settings import UserSettings, load_settings, save_settings
from core.wishes import granted
from core.worldstate import BaroStatus, WorldState, parse_baro

# Visita real do Baro (2026-11-14), com o inventário inteiro.
BARO = parse_baro(json.loads((Path(__file__).parent / "fixtures" / "baro_void_trader.json").read_bytes()))
HERE = BARO.arrives_at + timedelta(hours=1)
AWAY = BARO.arrives_at - timedelta(hours=1)


@pytest.mark.parametrize(
    ("name", "wish", "expected"),
    [
        ("Primed Flow", "Primed Flow", True),
        ("Nikana Prime Blade", "Nikana Prime", True),  # peça do item desejado
        ("Ash Prime Systems Blueprint", "Ash Prime", True),
        ("Sands Of Inaros Blueprint", "Sands of Inaros", True),
        ("Nikana Prime Blade", "Nikana", False),  # o comum não é o Prime
        ("Supra Vandal", "Supra", False),
        ("Primed Flow", "Flow", False),
        ("Magnus Prime Barrel", "Mag Prime", False),
        ("Snipetron Vandal Receiver", "Snipetron Vandal", True),  # peças das invasões
        ("Furax Wraith Right Gauntlet", "Furax Wraith", True),
        ("Snipetron Vandal Receiver", "Snipetron", False),
        ("Sheev Heatsink", "Sheev", True),
        ("Fieldron Sample", "Fieldron", False),
    ],
)
def test_what_counts_as_the_wished_item(name: str, wish: str, expected: bool) -> None:
    assert granted([name], (wish,)) == ((name,) if expected else ())


def test_granted_keeps_the_order_seen_and_needs_a_list() -> None:
    names = ["B Prime Barrel", "Nada", "A Prime Barrel"]
    assert granted(names, ("A Prime", "B Prime")) == ("B Prime Barrel", "A Prime Barrel")
    assert granted(names, ()) == ()


def test_wished_reward_is_marked() -> None:
    tags = [RewardTag(n, ItemPrice(n, 5), 45, 0.5, 0.5) for n in ("Nikana Prime Blade", "Paris Prime String")]
    assert [c.wished for c in choose(tags, 0, ("Nikana Prime",))] == [True, False]


# --- avisos ---


def test_baro_with_a_wish_is_told_once_even_if_he_was_already_there() -> None:
    watcher = NoticeWatcher(wishes=("Primed Flow",))
    (notice,) = watcher.update(WorldState(baro=BARO), HERE)
    assert (notice.kind, notice.title, notice.detail) == ("wish", "Primed Flow", "da sua lista, com o Baro")
    assert notice.expires_at == BARO.leaves_at
    assert watcher.update(WorldState(baro=BARO), HERE + timedelta(minutes=1)) == []


def test_baro_arriving_with_a_wish_gives_both_notices() -> None:
    watcher = NoticeWatcher(wishes=("Primed Flow", "Prisma Grakata"))
    assert watcher.update(WorldState(baro=replace(BARO, items=())), AWAY) == []
    arrival, wish = watcher.update(WorldState(baro=BARO), HERE)
    assert (arrival.kind, wish.kind) == ("baro", "wish")
    assert (wish.title, wish.detail) == ("2 itens da sua lista", "Baro: Primed Flow, Prisma Grakata")


def test_item_marked_during_the_visit_is_told_alone() -> None:
    watcher = NoticeWatcher(wishes=("Primed Flow",))
    watcher.update(WorldState(baro=BARO), HERE)
    watcher.wishes = ("Primed Flow", "Prisma Grakata")
    (notice,) = watcher.update(WorldState(baro=BARO), HERE)
    assert notice.title == "Prisma Grakata"


def test_next_visit_tells_again() -> None:
    watcher = NoticeWatcher(wishes=("Primed Flow",))
    watcher.update(WorldState(baro=BARO), HERE)
    two_weeks = timedelta(days=14)
    later = replace(BARO, arrives_at=BARO.arrives_at + two_weeks, leaves_at=BARO.leaves_at + two_weeks)
    assert "wish" in [n.kind for n in watcher.update(WorldState(baro=later), HERE + two_weeks)]


def test_baro_away_or_notice_off_is_silent() -> None:
    assert NoticeWatcher(wishes=("Primed Flow",)).update(WorldState(baro=BARO), AWAY) == []
    silent = NoticeWatcher({"wish": False}, wishes=("Primed Flow",))
    assert silent.update(WorldState(baro=BARO), HERE) == []
    assert silent.rewards(["Primed Flow"], HERE) == []


def test_wish_in_a_relic_is_told_once_per_screen() -> None:
    watcher = NoticeWatcher(wishes=("Nikana Prime",))
    names = ["Paris Prime String", "Nikana Prime Blade"]
    assert watcher.rewards(names[:1], HERE) == []  # a segunda ainda não tinha sido lida
    (notice,) = watcher.rewards(names, HERE)
    assert (notice.kind, notice.title, notice.detail) == ("wish", "Nikana Prime Blade", "da sua lista, nesta relíquia")
    assert HERE < notice.expires_at <= HERE + timedelta(minutes=1) and not notice.timed
    assert watcher.rewards(names, HERE) == []  # os preços típicos chegaram: a mesma tela
    assert watcher.rewards([], HERE) == []  # fechou
    assert len(watcher.rewards(names, HERE)) == 1


def test_a_name_that_comes_and_goes_in_the_reading_is_not_told_again() -> None:
    watcher = NoticeWatcher(wishes=("Nikana Prime",))
    names = ["Nikana Prime Blade", "Paris Prime String"]
    assert len(watcher.rewards(names, HERE)) == 1
    assert watcher.rewards(names[1:], HERE) == watcher.rewards(names, HERE) == []


def test_the_same_piece_twice_in_the_squad_is_one_item() -> None:
    (notice,) = NoticeWatcher(wishes=("Nikana Prime",)).rewards(["Nikana Prime Blade"] * 2, HERE)
    assert notice.title == "Nikana Prime Blade"


# --- guardar ---


def test_wishes_are_saved_and_tolerate_a_bad_file(tmp_path: Path) -> None:
    path = tmp_path / "s.json"
    save_settings(UserSettings(wishes=("Nikana Prime", "Primed Flow")), path)
    assert load_settings(path).wishes == ("Nikana Prime", "Primed Flow")
    path.write_text(json.dumps({"wishes": ["A", 3, " ", None, "A", "B"]}), encoding="utf-8")
    assert load_settings(path).wishes == ("A", "B")
    path.write_text(json.dumps({"wishes": "Primed Flow"}), encoding="utf-8")
    assert load_settings(path).wishes == ()


def test_settings_window_does_not_erase_the_list(tmp_path: Path) -> None:
    from main import Preferences

    preferences = Preferences(UserSettings(), tmp_path / "s.json")
    preferences.save_wishes(("Primed Flow",))
    preferences.save(UserSettings(read_buffs=False))
    loaded = load_settings(tmp_path / "s.json")
    assert loaded.wishes == ("Primed Flow",) and loaded.read_buffs is False


# --- na tela ---


def test_baro_panel_puts_the_wishes_first(qapp) -> None:
    from ui.panels import baro_blocks

    def lines(now: datetime, wishes: tuple[str, ...]) -> list[str]:
        return [block.plain() for block in baro_blocks(BARO, now, wishes)]

    assert lines(HERE, ("Primed Flow", "Pummel"))[1] == "Da sua lista Pummel, Primed Flow"
    assert not any("lista" in line for line in lines(HERE, ("Outro",)) + lines(AWAY, ("Primed Flow",)))


def test_marking_during_the_visit_updates_the_baro_panel(qapp) -> None:
    from ui.overlay import OverlayWindow

    panel = OverlayWindow().baro
    now = datetime.now(UTC)
    baro = BaroStatus("Relay", now - timedelta(hours=1), now + timedelta(hours=5), items=("Pummel",))
    panel.set_wishes(("Pummel",))  # antes de o Baro ser conhecido
    assert panel.text() == ""
    panel.update_baro(baro)
    assert "Da sua lista Pummel" in panel.text()
    panel.set_wishes(())
    assert "lista" not in panel.text()


def test_reward_label_says_it_is_on_the_list(qapp) -> None:
    from ui.overlay import OverlayWindow

    rewards = OverlayWindow().rewards
    rewards.set_wishes(("Nikana Prime",))
    rewards.set_tags([RewardTag("Nikana Prime Blade", ItemPrice("Nikana Prime Blade", 9), None, 0.5, 0.5)])
    assert rewards.texts() == ["9p\nna sua lista"]


def test_a_wished_reward_reaches_the_corner_of_the_screen(qapp) -> None:
    from main import publish_reward_notices
    from ui.overlay import OverlayWindow
    from ui.signals import OverlaySignals

    overlay, signals = OverlayWindow(), OverlaySignals()
    overlay.connect_signals(signals)
    tags = [RewardTag("Nikana Prime Blade", ItemPrice("Nikana Prime Blade", 9), 65, 0.5, 0.5)]
    publish_reward_notices(signals, tags, NoticeWatcher(wishes=("Nikana Prime",)), datetime.now(UTC))
    assert overlay.notices.text() == "Nikana Prime Blade · da sua lista, nesta relíquia"
