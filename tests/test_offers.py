"""Onde um item desejado está agora: Baro, Varzia, invasões e alertas."""

import json
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from core.codex import parse_index
from core.item_names import ItemNames, ref_key
from core.marks import Marks
from core.notices import NoticeWatcher
from core.offers import Offer, parse_offers, wished
from core.worldstate import WorldState, parse_baro, parse_worldstate

FIXTURES = Path(__file__).parent / "fixtures"
# Resposta real de /pc (2026-12-25) e as entradas do índice do WFCD para os itens dela.
BODY = (FIXTURES / "worldstate_today.json").read_bytes()
DATA = json.loads(BODY)
NAMES = parse_index((FIXTURES / "codex" / "index_refs.json").read_bytes()).names
NOW = datetime(2026, 12, 25, 12, 56, tzinfo=UTC)
STATE = parse_worldstate(BODY, NOW, NAMES)


def offers(kind: str, state: WorldState = STATE) -> list[Offer]:
    return [offer for offer in state.offers if offer.kind == kind]


# --- leitura ---


def test_open_invasions_with_what_each_side_gives() -> None:
    found = offers("invasion")
    assert (found[0].where, found[0].items) == (
        "invasão em Pallas (Ceres), lado Corpus", ("Snipetron Vandal Receiver",))
    assert (found[1].where, found[1].items) == ("invasão em Pallas (Ceres), lado Grineer", ("Sheev Blueprint",))
    assert found[0].expires_at is None  # ninguém sabe quando uma invasão acaba
    places = {offer.where.split(",")[0] for offer in found}
    assert not any("Carme" in place for place in places)  # já terminou


def test_infested_side_gives_nothing() -> None:
    assert not any("Infested" in offer.where for offer in offers("invasion"))


def test_alert_items_have_the_name_the_game_shows() -> None:
    first, second = offers("alert")
    assert (first.where, first.items) == ("alerta em Olympus (Mars)", ("Umbra Forma", "Primary Arcane Adapter"))
    assert first.expires_at == datetime(2026, 12, 26, 16, 0, tzinfo=UTC)
    assert second.where == "num alerta"  # "TauNode124" não é nome de lugar


def test_varzia_items_have_the_name_the_game_shows() -> None:
    (varzia,) = offers("varzia")
    assert varzia.where == "com a Varzia"
    assert {"Sevagoth Prime", "Epitaph Prime", "Nami Skyla Prime", "Lith S20 Relic"} <= set(varzia.items)
    assert varzia.expires_at == datetime(2027, 1, 7, 19, 20, tzinfo=UTC)


def test_without_the_list_of_names_the_api_name_stays() -> None:
    (varzia,) = offers("varzia", parse_worldstate(BODY, NOW))
    assert "Prime Epitaph Sidearm Weapon" in varzia.items


def test_baro_items_get_the_real_name_too() -> None:
    """A API chama o Primed Counterbalance de "Weapon Recoil Reduction Mod Expert"."""
    raw = json.loads((FIXTURES / "baro_void_trader.json").read_bytes())
    ref = next(e["uniqueName"] for e in raw["inventory"] if e["item"] == "Weapon Recoil Reduction Mod Expert")
    baro = parse_baro(raw, {ref_key(ref): "Primed Counterbalance"})
    assert "Primed Counterbalance" in baro.items and "Primed Counterbalance" in baro.primed
    assert "Primed Flow" in baro.items


@pytest.mark.parametrize(
    "data",
    [
        {},
        {"invasions": "x", "alerts": 3, "vaultTrader": []},
        {"invasions": [None, {}, {"node": "A"}], "alerts": [{}, {"mission": 1}], "vaultTrader": {"inventory": "x"}},
        {"invasions": [{**DATA["invasions"][0], "attacker": 1, "defender": {"reward": {"countedItems": [{}]}}}]},
    ],
)
def test_bad_data_is_ignored(data: dict) -> None:
    assert parse_offers(data, {}) == ()


def test_varzia_away_is_not_an_offer() -> None:
    late = datetime(2027, 1, 8, tzinfo=UTC)
    (varzia,) = offers("varzia")
    assert not varzia.is_open(late) and varzia.is_open(NOW)


# --- nomes ---


def test_index_knows_the_internal_name_of_each_item() -> None:
    assert NAMES["/Lotus/Weapons/Tenno/Pistols/PrimeEpitaph/PrimeEpitaphSidearmWeapon"] == "Epitaph Prime"
    assert ref_key("/Lotus/StoreItems/Powersuits/Pirate/HydroidPrime") == "/Lotus/Powersuits/Pirate/HydroidPrime"


def test_names_are_tried_again_when_the_network_fails() -> None:
    answers = [{}, {"/Lotus/A": "A"}]
    pauses = []
    names = ItemNames(lambda: answers.pop(0), wait=lambda seconds: pauses.append(seconds))
    assert names.current == {}
    names.run()
    assert names.current == {"/Lotus/A": "A"} and len(pauses) == 1


# --- o que é da lista ---


def test_wished_items_and_where_they_are() -> None:
    found = wished(STATE.offers, ("Epitaph Prime", "Snipetron Vandal", "Sheev", "Umbra Forma"), NOW)
    assert {(name, offer.kind) for name, offer in found} == {
        ("Epitaph Prime", "varzia"), ("Snipetron Vandal Receiver", "invasion"),
        ("Sheev Blueprint", "invasion"), ("Umbra Forma", "alert"),
    }
    assert wished(STATE.offers, ("Snipetron",), NOW) == []  # a comum não é a Vandal
    assert wished(STATE.offers, ("Umbra Forma",), NOW + timedelta(days=5)) == []  # o alerta acabou


# --- avisos ---


def test_invasion_with_a_wish_is_told_once_even_if_it_was_already_open() -> None:
    watcher = NoticeWatcher(wishes=("Snipetron Vandal",))
    (notice,) = watcher.update(STATE, NOW)
    assert (notice.kind, notice.title, notice.detail) == (
        "wish", "Snipetron Vandal Receiver", "Invasão em Pallas (Ceres), lado Corpus")  # a estrela já diz que é da lista
    assert not notice.timed and notice.expires_at > NOW  # sem hora para acabar
    assert watcher.update(STATE, NOW + timedelta(minutes=1)) == []
    gone = replace(STATE, offers=())
    assert watcher.update(gone, NOW) == [] == watcher.update(STATE, NOW)  # a API piscou


def test_same_item_in_several_invasions_is_one_notice() -> None:
    (notice,) = NoticeWatcher(wishes=("Fieldron",)).update(STATE, NOW)
    assert (notice.title, notice.detail) == ("Fieldron", "da sua lista, em 2 invasões")


def test_items_in_several_places_are_one_notice() -> None:
    """Dois avisos do mesmo tipo se atropelariam no canto da tela."""
    (notice,) = NoticeWatcher(wishes=("Umbra Forma", "Epitaph Prime")).update(STATE, NOW)
    assert notice.title == "2 itens da sua lista"
    assert notice.detail == "Varzia: Epitaph Prime; alerta: Umbra Forma"
    assert not notice.timed


def test_new_invasion_is_told_again() -> None:
    watcher = NoticeWatcher(wishes=("Snipetron Vandal",))
    watcher.update(STATE, NOW)
    other = replace(offers("invasion")[0], id="outra", where="invasão em Ares (Mars), lado Corpus")
    (notice,) = watcher.update(replace(STATE, offers=(*STATE.offers, other)), NOW)
    assert "Ares" in notice.detail


def test_varzia_is_told_once_per_visit_even_after_reopening_the_overlay(tmp_path: Path) -> None:
    """Ela fica um mês: avisar a cada vez que o overlay abre cansaria."""
    path = tmp_path / "marcas.json"
    (notice,) = NoticeWatcher(wishes=("Epitaph Prime",), marks=Marks(path)).update(STATE, NOW)
    assert (notice.title, notice.detail) == ("Epitaph Prime", "da sua lista, com a Varzia") and notice.timed
    again = NoticeWatcher(wishes=("Epitaph Prime", "Hydroid Prime"), marks=Marks(path))
    assert [n.title for n in again.update(STATE, NOW)] == ["Hydroid Prime"]
    (varzia,) = offers("varzia")
    later = replace(varzia, id="outra visita")
    assert [n.title for n in NoticeWatcher(wishes=("Epitaph Prime",), marks=Marks(path)).update(
        replace(STATE, offers=(later,)), NOW)] == ["Epitaph Prime"]


def test_wish_notices_off_is_silent() -> None:
    assert NoticeWatcher({"wish": False}, wishes=("Fieldron",)).update(STATE, NOW) == []
