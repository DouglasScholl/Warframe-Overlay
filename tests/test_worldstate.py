import json
import threading
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from core.worldstate import (
    API_URL,
    BaroStatus,
    WorldCycle,
    WorldState,
    WorldStateClient,
    WorldStateError,
    WorldStatePoller,
    fraction_left,
    parse_baro,
    parse_baro_inventory,
    parse_worldstate,
    time_left,
)

# Resposta real de /pc?language=en (2026-11-12), reduzida às chaves usadas.
FIXTURE = (Path(__file__).parent / "fixtures" / "worldstate_pc.json").read_bytes()
NOW = datetime(2026, 11, 12, 11, 40, tzinfo=UTC)


class FakeClock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


class FakeFetch:
    def __init__(self, *responses: bytes | Exception) -> None:
        self.responses = list(responses)
        self.calls: list[tuple[str, float]] = []

    def __call__(self, url: str, timeout: float) -> bytes:
        self.calls.append((url, timeout))
        response = self.responses.pop(0)
        if isinstance(response, Exception):
            raise response
        return response


def make_client(fetch: FakeFetch, clock: FakeClock, **kwargs) -> WorldStateClient:
    return WorldStateClient(fetch, monotonic=clock, utcnow=lambda: NOW, **kwargs)


def test_parses_real_response() -> None:
    state = parse_worldstate(FIXTURE, NOW)
    assert state.error is None
    assert state.updated_at == NOW
    assert [replace(cycle, started_at=None) for cycle in state.cycles] == [
        WorldCycle("Earth", "day", datetime(2026, 11, 12, 12, 0, 0, 263000, tzinfo=UTC)),
        WorldCycle("Cetus", "night", datetime(2026, 11, 12, 12, 8, tzinfo=UTC)),
        WorldCycle("Orb Vallis", "cold", datetime(2026, 11, 12, 11, 46, 48, tzinfo=UTC)),
        WorldCycle("Cambion Drift", "vome", datetime(2026, 11, 12, 12, 8, tzinfo=UTC)),
        WorldCycle("Zariman", "corpus", datetime(2026, 11, 12, 12, 8, tzinfo=UTC)),
        WorldCycle("Duviri", "anger", datetime(2026, 11, 12, 12, 0, tzinfo=UTC)),
    ]
    assert state.cycles[0].started_at == datetime(2026, 11, 12, 8, 0, 0, 263000, tzinfo=UTC)
    assert state.baro == BaroStatus(
        "Orcus Relay (Pluto)",
        datetime(2026, 11, 13, 14, 0, tzinfo=UTC),
        datetime(2026, 11, 15, 14, 0, tzinfo=UTC),
    )


def test_fraction_left_of_a_cycle() -> None:
    start, end = NOW, NOW + timedelta(hours=4)
    assert fraction_left(start, end, NOW + timedelta(hours=1)) == 0.75
    assert fraction_left(start, end, end + timedelta(hours=1)) == 0
    assert fraction_left(None, end, NOW) is None and fraction_left(end, start, NOW) is None


def test_baro_active_only_between_arrival_and_departure() -> None:
    baro = parse_worldstate(FIXTURE, NOW).baro
    assert baro is not None
    assert not baro.is_active(NOW)
    assert baro.is_active(baro.arrives_at)
    assert baro.is_active(baro.arrives_at + timedelta(hours=47))
    assert not baro.is_active(baro.leaves_at)


def test_malformed_items_are_skipped_one_by_one() -> None:
    data = json.loads(FIXTURE)
    data["cetusCycle"] = {"state": "night"}  # sem expiry
    del data["vallisCycle"]
    data["voidTrader"] = "oops"
    state = parse_worldstate(json.dumps(data).encode(), NOW)
    assert [c.name for c in state.cycles] == ["Earth", "Cambion Drift", "Zariman", "Duviri"]
    assert state.baro is None


@pytest.mark.parametrize("body", [b"<html>502</html>", b"[]", b"{}", b'{"error":"x","code":404}'])
def test_unusable_response_is_an_error(body: bytes) -> None:
    with pytest.raises(WorldStateError, match="resposta inesperada"):
        parse_worldstate(body, NOW)


@pytest.mark.parametrize(
    ("seconds", "expected"),
    [(-5, "agora"), (0, "agora"), (45, "45s"), (26 * 60, "26m"), (3900, "1h 05m"), (183600, "2d 3h")],
)
def test_time_left(seconds: int, expected: str) -> None:
    assert time_left(NOW + timedelta(seconds=seconds), NOW) == expected


def test_cache_avoids_requests_within_ttl() -> None:
    clock = FakeClock()
    fetch = FakeFetch(FIXTURE, FIXTURE)
    client = make_client(fetch, clock, ttl_seconds=60, timeout_seconds=5)

    first = client.get()
    clock.now += 59
    assert client.get() is first
    assert fetch.calls == [(API_URL, 5)]

    clock.now += 2
    client.get()
    assert len(fetch.calls) == 2


def test_error_keeps_last_good_data_with_short_message() -> None:
    clock = FakeClock()
    fetch = FakeFetch(FIXTURE, WorldStateError("tempo esgotado"), FIXTURE)
    client = make_client(fetch, clock)

    good = client.get()
    clock.now += 61
    failed = client.get()
    assert failed.error == "tempo esgotado"
    assert failed.cycles == good.cycles
    assert failed.baro == good.baro

    clock.now += 61
    assert client.get().error is None


def test_error_is_cached_too_so_api_is_not_hammered() -> None:
    clock = FakeClock()
    fetch = FakeFetch(WorldStateError("sem conexão"), FIXTURE)
    client = make_client(fetch, clock)

    assert client.get() == WorldState(error="sem conexão")
    clock.now += 30
    assert client.get().error == "sem conexão"
    assert len(fetch.calls) == 1


def test_bad_body_becomes_error_state() -> None:
    client = make_client(FakeFetch(b"not json"), FakeClock())
    assert client.get().error == "resposta inesperada"


@pytest.mark.parametrize("ttl", [10, 29.9, 61, 300])
def test_ttl_must_be_between_30_and_60(ttl: float) -> None:
    with pytest.raises(ValueError):
        WorldStateClient(ttl_seconds=ttl)


def test_poller_updates_from_its_own_thread_and_stops() -> None:
    client = make_client(FakeFetch(FIXTURE), FakeClock())
    got = threading.Event()
    seen: list[tuple[WorldState, int]] = []

    def on_update(state: WorldState) -> None:
        seen.append((state, threading.get_ident()))
        got.set()

    poller = WorldStatePoller(client, on_update)
    poller.start()
    assert got.wait(5)
    poller.stop()
    poller.join(5)

    assert not poller.is_alive()
    assert len(seen) == 1  # depois da primeira leitura, espera o TTL inteiro
    assert seen[0][0].error is None
    assert seen[0][1] == poller.ident != threading.get_ident()


# voidTrader real de 2026-11-14 (Baro em Orcus Relay), com o inventário inteiro.
BARO_FIXTURE = json.loads(
    (Path(__file__).parent / "fixtures" / "baro_void_trader.json").read_text(encoding="utf-8")
)


def test_baro_lists_only_weapons_and_primed_mods() -> None:
    baro = parse_baro(BARO_FIXTURE)
    assert baro.weapons == ("Machete Wraith", "Prisma Grakata", "Supra Vandal")
    assert baro.primed == (
        "Primed Steady Hands",
        "Primed Flow",
        "Primed Heavy Trauma",
        "Primed Target Cracker",
        "Primed Bane of Corpus",
        "Primed Bane of Infested",
        "Primed Redirection",
        # Nome cru que a API devolveu para um primed de shotgun (pasta Expert).
        "Weapon Recoil Reduction Mod Expert",
    )


def test_baro_ignores_skins_relics_and_malformed_items() -> None:
    weapons, primed = parse_baro_inventory(
        [
            {"item": "Xoris Exilis Skin", "uniqueName": "/Lotus/StoreItems/Upgrades/Skins/Weapons/Glaives/XorisExilisSkin"},
            {"item": "Axi M5 Relic", "uniqueName": "/Lotus/StoreItems/Types/Game/Projections/T4VoidProjectionBaroAkmagnusPrimeBronze"},
            {"item": "Pummel", "uniqueName": "/Lotus/StoreItems/Upgrades/Mods/Pistol/WeaponEventPistolImpactDamageMod"},
            {"item": None, "uniqueName": "/Lotus/StoreItems/Weapons/X"},
            "lixo",
        ]
    )
    assert weapons == () and primed == ()
    assert parse_baro_inventory(None) == ((), ())


def test_baro_without_inventory_still_parses() -> None:
    baro = parse_worldstate(FIXTURE, NOW).baro
    assert baro is not None and baro.weapons == () and baro.primed == ()
