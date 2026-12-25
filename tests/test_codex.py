import json
import threading
from pathlib import Path

import pytest

from core.codex import (
    INDEX_URL,
    CodexClient,
    CodexContext,
    CodexError,
    CodexLookup,
    build_card,
    parse_index,
    parse_relics,
    pick_item,
    pretty_place,
    split_location,
)
from core.drops import parse_mission_rewards
from core.http import HttpError
from core.market import ItemPrice, MarketItem, MarketItems, MarketItemsResult
from core.sales import Sales

# Respostas reais (2026-11-15): recorte do índice de api.warframestat.us/items,
# fichas de /items/search (sem os campos de dano e patchlogs), recorte do
# relics.json de drops.warframestat.us.
F = Path(__file__).parent / "fixtures" / "codex"
INDEX = parse_index((F / "index_sample.json").read_bytes())
RELICS = parse_relics((F / "relics_sample.json").read_bytes())
DROPS = parse_mission_rewards((Path(__file__).parent / "fixtures" / "mission_rewards_sample.json").read_bytes())


def card_for(name: str, fixture: str | None):
    ctx = CodexContext(INDEX, RELICS, DROPS)
    entry = INDEX.find(name)
    item = pick_item(json.loads((F / f"{fixture}.json").read_bytes()), entry) if fixture else None
    return build_card(entry, item, ctx)


def section(card, title: str):
    return next(s for s in card.sections if s.title == title)


def test_index_keeps_useful_categories_and_one_entry_per_relic() -> None:
    names = {e.name for e in INDEX.entries}
    assert {"Rhino", "Nikana Prime", "Neo C7 Relic", "Hydron (Sedna)", "Lephantis"} <= names
    assert "Bronze Rhino Helmet" not in names and "Monotone Rhino Glyph" not in names
    assert not any(n.startswith("Neo C7 Radiant") for n in names)
    assert INDEX.find("neo c7 relic").query == "Neo C7 Intact"
    assert INDEX.find("Hydron (Sedna)").query == "Hydron"


def test_search_prefix_first_then_close_matches() -> None:
    assert [e.name for e in INDEX.search("rhino")] == ["Rhino", "Rhino Prime"]
    assert INDEX.search("orokn cell")[0].name == "Orokin Cell"  # erro de digitação
    assert INDEX.search("r") == []


def test_resolve_links_drop_names_to_index_entries() -> None:
    assert INDEX.resolve("Neo C7 Relic (Radiant)").name == "Neo C7 Relic"
    assert INDEX.resolve("750X Alloy Plate").name == "Alloy Plate"
    assert INDEX.resolve("Rhino Prime Systems Blueprint").name == "Rhino Prime"
    assert INDEX.resolve("Prime") is None


def test_parse_index_rejects_garbage() -> None:
    with pytest.raises(CodexError):
        parse_index(b"<html>")
    with pytest.raises(CodexError):
        parse_index(b'[{"name": "x", "category": "Skins"}]')


def test_split_location_and_pretty_place() -> None:
    assert split_location("Cell.\n\nLocation: Ceres, Saturn") == ("Cell.", "Ceres, Saturn")
    assert split_location("Sem local") == ("Sem local", "")
    assert pretty_place("Ceres/Hapke (Spy), Rotation C") == ("Hapke (Ceres) · Spy · rotação C", "Hapke (Ceres)")
    assert pretty_place("Neo C7 Relic (Radiant)") == ("Neo C7 Relic (Radiant)", None)


def test_prime_weapon_card_is_a_build_guide() -> None:
    card = card_for("Nikana Prime", "nikana_prime")
    facts = dict(card.facts)
    assert facts["Maestria"] == "MR 12"
    assert facts["Comercializável"] == "só as peças"
    assert facts["Fabricação"] == "15.000 créditos · 12h"
    assert card.market_name == "Nikana Prime Set"
    assert card.wiki_url == "https://wiki.warframe.com/w/Nikana_Prime"
    rows = section(card, "Como construir").rows
    assert [r.title for r in rows] == ["Blueprint", "Blade", "Hilt", "Orokin Cell"]
    assert rows[0].tags == ("comercializável", "25 ducats")
    assert rows[1].sources[0].place == "Axi S5 Relic (Radiant)" and rows[1].sources[0].chance == 20.0
    cell = rows[3]
    assert cell.tags == ("×15",) and cell.link == "Orokin Cell"
    assert cell.sources[-1].place == "Ceres, Saturn, and Deimos" and cell.sources[-1].chance is None


def test_warframe_card_shows_market_blueprint_and_boss_drops() -> None:
    card = card_for("Rhino", "rhino")
    facts = dict(card.facts)
    assert facts["Blueprint"] == "Mercado do jogo, 35.000 créditos"
    assert facts["Pronto"] == "Mercado do jogo, 375 platina"
    assert card.market_name is None
    rows = {r.title: r for r in section(card, "Como construir").rows}
    assert rows["Blueprint"].sources[0].place == "Mercado do jogo (35.000 créditos)"
    assert rows["Chassis"].sources[0].place == "Venus/Fossa (Assassination)"
    assert rows["Neurodes"].sources[-1].place == "Earth, Lua, Eris, and Deimos"


def test_mod_card_picks_the_real_mod_among_homonyms() -> None:
    card = card_for("Serration", "serration")
    facts = dict(card.facts)
    assert facts["Rank máximo"] == "10" and facts["Polaridade"] == "Madurai"
    assert card.summary == "No rank máximo: +165% Damage"
    rows = section(card, "Onde conseguir").rows
    assert rows[0].title.endswith("· Spy · rotação C") and rows[0].tags == ("8.6%",)


def test_craftable_resource_lists_location_and_recipe() -> None:
    card = card_for("Orokin Cell", "orokin_cell")
    assert card.summary == "Ancient energy cell from the Orokin era."
    assert section(card, "Onde conseguir").rows[0].text == "Ceres, Saturn, and Deimos"
    recipe = section(card, "Também dá para fabricar").rows
    assert recipe[0].title == "Blueprint" and recipe[0].sources == ()
    assert ("Fabricação", "15.000 créditos · 1h") in card.facts


def test_enemy_card_hides_self_drop() -> None:
    card = card_for("Lephantis", "lephantis")
    assert dict(card.facts)["Vida"] == "1.200"
    titles = [r.title for r in section(card, "Drops").rows]
    assert titles[:2] == ["Quick Return", "Rebound"] and "Lephantis" not in titles


def test_node_card_with_rotations() -> None:
    card = card_for("Hydron (Sedna)", "hydron")
    assert dict(card.facts) == {"Planeta": "Sedna", "Nível dos inimigos": "30–40", "Modo": "Defense"}
    rotation_a = section(card, "Recompensas, rotação A").rows
    neo = next(r for r in rotation_a if r.title == "Neo C7 Relic")
    assert neo.link == "Neo C7 Relic" and neo.tags == ("Uncommon", "10%")


def test_relic_card_rewards_and_where_it_drops() -> None:
    card = card_for("Neo C7 Relic", None)
    assert dict(card.facts)["Vaulted"] == "não"
    rewards = {r.title: r.tags for r in section(card, "Recompensas").rows}
    assert rewards["Caliban Prime Neuroptics Blueprint"] == ("Rare", "2% → 10% radiant")
    where = section(card, "Onde cai").rows
    assert where[0].title == "Hydron (Sedna)" and where[0].link == "Hydron (Sedna)"
    assert where[0].tags == ("Defense", "rotação A", "10%")


class FakeFetch:
    def __init__(self, routes: dict[str, bytes | Exception]) -> None:
        self.routes = routes
        self.calls: list[str] = []

    def __call__(self, url: str, timeout: float) -> bytes:
        self.calls.append(url)
        response = self.routes[url]
        if isinstance(response, Exception):
            raise response
        return response


RHINO_URL = "https://api.warframestat.us/items/search/Rhino?language=en"


def test_client_caches_index_on_disk_and_cards_in_memory(tmp_path: Path) -> None:
    fetch = FakeFetch({INDEX_URL: (F / "index_sample.json").read_bytes(), RHINO_URL: (F / "rhino.json").read_bytes()})
    client = CodexClient(tmp_path, fetch=fetch)
    index, note = client.load_index()
    assert note == "" and index.find("Rhino")
    assert CodexClient(tmp_path, fetch=FakeFetch({})).load_index()[0] is not None  # do disco

    first = client.card(index.find("Rhino"))
    assert first.error is None and first.card.name == "Rhino"
    client.card(index.find("Rhino"))
    assert fetch.calls.count(RHINO_URL) == 1


def test_client_errors_are_short_and_not_cached(tmp_path: Path) -> None:
    fetch = FakeFetch({INDEX_URL: HttpError("sem conexão")})
    assert CodexClient(tmp_path, fetch=fetch).load_index() == (None, "sem lista de itens (sem conexão)")

    fetch = FakeFetch({RHINO_URL: HttpError("tempo esgotado")})
    client = CodexClient(tmp_path, CodexContext(INDEX), fetch=fetch)
    assert client.card(INDEX.find("Rhino")).error == "tempo esgotado"
    client.card(INDEX.find("Rhino"))
    assert fetch.calls == [RHINO_URL, RHINO_URL]


class FakeMarket:
    def load_items(self) -> MarketItemsResult:
        return MarketItemsResult(MarketItems([MarketItem("Nikana Prime Set", "nikana_prime_set")]))

    def lowest_sell(self, item: MarketItem) -> ItemPrice:
        return ItemPrice(item.name, 42)

    def trading_tax(self, item: MarketItem) -> int | None:
        return 6000

    def sales(self, item: MarketItem, rank: int | None = None) -> Sales | None:
        return Sales(40, 231)


def test_lookup_adds_market_price_and_answers_latest_request(tmp_path: Path) -> None:
    nikana_url = "https://api.warframestat.us/items/search/Nikana%20Prime?language=en"
    fetch = FakeFetch({INDEX_URL: (F / "index_sample.json").read_bytes(), nikana_url: (F / "nikana_prime.json").read_bytes()})
    results, done = [], threading.Event()
    prepared = []

    def on_card(result) -> None:
        results.append(result)
        done.set()

    lookup = CodexLookup(
        CodexClient(tmp_path, fetch=fetch), lambda index, note: None, on_card,
        prepare=prepared.append, market=FakeMarket(),
    )
    lookup.request(INDEX.find("Nikana Prime"))
    lookup.start()
    assert done.wait(5)
    lookup.stop()
    lookup.join(5)
    assert prepared and results[0].price == ItemPrice("Nikana Prime Set", 42, sales=Sales(40, 231))
    assert results[0].tax == 6000
