import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

from core.fissures import KINDS, TIERS, Fissure, FissureFilter, filter_from, open_fissures, parse_fissures
from core.worldstate import parse_worldstate

# Resposta real de /pc?language=en (2026-12-25), reduzida a algumas fendas, Cetus e Baro.
FIXTURE = (Path(__file__).parent / "fixtures" / "worldstate_fissures.json").read_bytes()
NOW = datetime(2026, 12, 25, 2, 0, tzinfo=UTC)


def fissure(ident: str = "a", tier: str = "Axi", mission: str = "Capture", **kwargs) -> Fissure:
    times = {"starts_at": NOW - timedelta(minutes=10), "expires_at": NOW + timedelta(minutes=50)}
    return Fissure(ident, tier, mission, "Ares (Mars)", **{**times, **kwargs})


def test_reads_the_real_response() -> None:
    fissures = parse_worldstate(FIXTURE, NOW).fissures
    raw = json.loads(FIXTURE)["fissures"]
    assert len(fissures) == len(raw) and {f.tier for f in fissures} <= set(TIERS)
    despina = next(f for f in fissures if f.place.startswith("Despina"))
    assert (despina.tier, despina.mission, despina.place, despina.kind) == ("Neo", "Excavation", "Despina (Neptune)", "normal")
    assert despina.expires_at == datetime(2026, 12, 25, 2, 11, 42, 388000, tzinfo=UTC)
    assert {f.kind for f in fissures} == set(KINDS)


def test_place_the_api_does_not_know_is_left_out() -> None:
    """A API ainda devolve o código interno de alguns nós ("TauNode124"): não vira nome."""
    fissures = parse_worldstate(FIXTURE, NOW).fissures
    unknown = [f for f in fissures if f.tier == "Omnia"]
    assert unknown and all(f.place == "" for f in unknown)
    assert "Convoy Defense" in {f.mission for f in unknown}  # vem como "Convoy_defense"


def test_broken_entries_are_skipped_one_by_one() -> None:
    good = json.loads(FIXTURE)["fissures"][2]
    assert len(parse_fissures([good, None, {}, {**good, "expiry": "ontem"}, {**good, "tier": 4}])) == 1
    assert parse_fissures(None) == ()


def test_filter_nothing_chosen_means_any() -> None:
    capture, spy = fissure(), fissure("b", "Neo", "Spy")
    steel, storm = fissure("c", hard=True), fissure("d", storm=True)
    everything = [capture, spy, steel, storm]
    assert [f.id for f in everything if FissureFilter().accepts(f)] == ["a", "b"]  # padrão: só as normais
    assert [f.id for f in everything if FissureFilter(kinds=()).accepts(f)] == ["a", "b", "c", "d"]
    assert [f.id for f in everything if FissureFilter(tiers=("Axi",)).accepts(f)] == ["a"]
    assert [f.id for f in everything if FissureFilter(missions=("Spy", "Rescue")).accepts(f)] == ["b"]
    assert [f.id for f in everything if FissureFilter(kinds=("steel", "storm")).accepts(f)] == ["c", "d"]


def test_only_open_fissures_the_longest_first() -> None:
    short = fissure("curta", expires_at=NOW + timedelta(minutes=5))
    ended = fissure("fechou", expires_at=NOW)
    future = fissure("futura", starts_at=NOW + timedelta(minutes=1))
    found = open_fissures([short, ended, fissure("longa"), future], FissureFilter(), NOW)
    assert [f.id for f in found] == ["longa", "curta"]


def test_filter_survives_a_broken_settings_file() -> None:
    assert filter_from(None) == FissureFilter() == filter_from({"tiers": "Axi", "kinds": 3, "notify": "sim"})
    raw = {"tiers": ["Axi", "Ouro", 4], "missions": ["Capture", 7], "kinds": [], "notify": True}
    assert filter_from(raw) == FissureFilter(("Axi",), ("Capture",), (), True)
