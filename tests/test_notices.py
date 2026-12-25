from dataclasses import replace
from datetime import UTC, datetime, timedelta

from core.fissures import FissureFilter
from core.notices import NoticeWatcher
from core.worldstate import BaroStatus, WorldCycle, WorldState
from tests.test_fissures import fissure

NOW = datetime(2026, 12, 25, 2, 0, tzinfo=UTC)
MINUTE = timedelta(minutes=1)
BARO = BaroStatus("Orcus Relay (Pluto)", NOW + MINUTE, NOW + timedelta(days=2))
DAY = WorldState(cycles=(WorldCycle("Cetus", "day", NOW + MINUTE),), baro=BARO)
NIGHT = replace(DAY, cycles=(WorldCycle("Cetus", "night", NOW + 51 * MINUTE, NOW + MINUTE),))


def kinds(notices) -> list[str]:
    return [notice.kind for notice in notices]


def test_baro_and_night_are_told_once_when_they_happen() -> None:
    watcher = NoticeWatcher()
    assert watcher.update(DAY, NOW) == []
    baro, night = watcher.update(NIGHT, NOW + 2 * MINUTE)
    assert (baro.kind, baro.title, baro.detail, baro.expires_at) == (
        "baro", "Baro chegou", "Orcus Relay (Pluto)", BARO.leaves_at)
    assert (night.kind, night.title, night.expires_at) == ("cetus", "Anoiteceu em Cetus", NOW + 51 * MINUTE)
    assert watcher.update(NIGHT, NOW + 3 * MINUTE) == []


def test_what_was_already_happening_when_the_overlay_opened_is_not_news() -> None:
    watcher = NoticeWatcher(fissures=FissureFilter(notify=True))
    state = replace(NIGHT, fissures=(fissure(),))
    assert watcher.update(state, NOW + 2 * MINUTE) == []


def test_api_failure_is_not_news() -> None:
    """Sem resposta, o último estado bom continua: dia vencido não vira noite, e a volta não repete nada."""
    watcher = NoticeWatcher(fissures=FissureFilter(notify=True))
    assert watcher.update(WorldState(error="sem conexão"), NOW) == []
    assert watcher.update(replace(NIGHT, fissures=(fissure(),)), NOW + 2 * MINUTE) == []
    assert watcher.update(WorldState(error="sem conexão"), NOW + 3 * MINUTE) == []
    assert watcher.update(replace(NIGHT, fissures=(fissure(),)), NOW + 4 * MINUTE) == []


def test_answer_saved_on_disk_does_not_make_old_fissures_news() -> None:
    """Aberto com a API fora do ar: o que abriu nesse meio tempo não é novidade quando ela volta."""
    watcher = NoticeWatcher(fissures=FissureFilter(notify=True))
    saved = WorldState(error="warframestat.us fora do ar", fissures=(fissure("velha"),))
    assert watcher.update(saved, NOW) == []
    assert watcher.update(WorldState(fissures=(fissure("velha"), fissure("b"))), NOW) == []
    assert kinds(watcher.update(WorldState(fissures=(fissure("b"), fissure("c"))), NOW)) == ["fissure"]


def test_night_that_already_ended_is_not_told() -> None:
    watcher = NoticeWatcher()
    watcher.update(DAY, NOW)
    assert "cetus" not in kinds(watcher.update(NIGHT, NOW + 60 * MINUTE))


def test_each_notice_can_be_turned_off() -> None:
    watcher = NoticeWatcher()
    watcher.update(DAY, NOW)
    watcher.enabled = {"baro": False, "cetus": True}
    assert kinds(watcher.update(NIGHT, NOW + 2 * MINUTE)) == ["cetus"]


def test_new_fissure_of_the_filter() -> None:
    watcher = NoticeWatcher(fissures=FissureFilter(missions=("Capture",), notify=True))
    old = fissure("velha")
    watcher.update(WorldState(fissures=(old,)), NOW)
    spy, capture = fissure("b", mission="Spy"), fissure("c", "Neo")
    (notice,) = watcher.update(WorldState(fissures=(old, spy, capture)), NOW)
    assert (notice.kind, notice.title, notice.detail) == ("fissure", "Abriu Neo, Capture", "Ares (Mars)")
    assert notice.expires_at == capture.expires_at
    assert watcher.update(WorldState(fissures=(old, spy, capture)), NOW) == []


def test_several_fissures_at_once_are_one_notice() -> None:
    watcher = NoticeWatcher(fissures=FissureFilter(kinds=(), notify=True))
    watcher.update(WorldState(fissures=(fissure(),)), NOW)
    new = (fissure("b"), fissure("c", "Neo", "Spy", hard=True))
    (notice,) = watcher.update(WorldState(fissures=(fissure(), *new)), NOW)
    assert (notice.title, notice.detail) == ("Abriram 2 fendas", "Axi, Capture; Neo, Spy")


def test_fissures_are_told_only_when_asked_and_only_after_they_open() -> None:
    watcher = NoticeWatcher()  # padrão: sem aviso de fenda
    watcher.update(WorldState(fissures=(fissure(),)), NOW)
    soon = fissure("b", starts_at=NOW + 5 * MINUTE)
    state = WorldState(fissures=(fissure(), soon))
    assert watcher.update(state, NOW) == []
    watcher.fissures = FissureFilter(notify=True)
    assert watcher.update(state, NOW + MINUTE) == []
    assert kinds(watcher.update(state, NOW + 5 * MINUTE)) == ["fissure"]
