import json
from pathlib import Path

import pytest

from core.game_window import Rect
from core.http import HttpError
from core.market import (
    ITEMS_URL,
    ItemPrice,
    MarketClient,
    MarketDataError,
    MarketItem,
    MarketItems,
    SellOffer,
    parse_sell_offers,
    parse_trading_tax,
    RateLimiter,
    parse_items,
    parse_lowest_sell,
)
from core.ocr import TextLine

FIXTURES = Path(__file__).parent / "fixtures"
# Respostas reais da API v2 (2026-11-12). Itens: recorte. Ordens: nomes de
# usuários trocados por marcadores.
ITEMS = (FIXTURES / "wfm_items_sample.json").read_bytes()
TOP = (FIXTURES / "wfm_top_orders.json").read_bytes()
TOP_URL = "https://api.warframe.market/v2/orders/item/secura_dual_cestra/top"
CESTRA = MarketItem("Secura Dual Cestra", "secura_dual_cestra")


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


class FakeTime:
    def __init__(self) -> None:
        self.now = 100.0
        self.slept: list[float] = []

    def monotonic(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.slept.append(seconds)
        self.now += seconds


def make_client(tmp_path: Path, fetch: FakeFetch, clock: FakeTime | None = None, **kwargs) -> MarketClient:
    clock = clock or FakeTime()
    limiter = RateLimiter(monotonic=clock.monotonic, sleep=clock.sleep)
    return MarketClient(tmp_path, fetch, limiter, monotonic=clock.monotonic, **kwargs)


def test_parse_items_maps_name_to_slug() -> None:
    items = parse_items(ITEMS)
    assert len(items) == 15
    assert items.find("Secura Dual Cestra") == CESTRA
    assert items.find("  braton   PRIME barrel ").slug == "braton_prime_barrel"
    assert items.find("Nao Existe") is None


@pytest.mark.parametrize("body", [b"<html>", b"{}", b'{"data": null}', b'{"data": []}'])
def test_parse_items_rejects_unusable_body(body: bytes) -> None:
    with pytest.raises(MarketDataError):
        parse_items(body)


def line(text: str, left: int, top: int, width: int = 150, height: int = 20) -> TextLine:
    return TextLine(text, 1.0, Rect(left, top, width, height))


def ocr_fixture(name: str) -> list[TextLine]:
    raw = json.loads((FIXTURES / name).read_text())
    return [TextLine(item["text"], item["score"], Rect(*item["box"])) for item in raw]


def test_locate_exact_noisy_and_without_spaces() -> None:
    items = parse_items(ITEMS)
    found = items.locate([line("ruido", 0, 0), line("BratonPrimeBarrel", 10, 50), line("Brat0n Prime St0ck", 300, 50)])
    assert [(item.slug, box.left) for item, box in found] == [
        ("braton_prime_barrel", 10),
        ("braton_prime_stock", 300),
    ]


def test_locate_joins_name_wrapped_in_two_lines() -> None:
    items = parse_items(ITEMS)
    found = items.locate([line("Mag Prime Chassis", 100, 300), line("Blueprint", 130, 318, 90)])
    assert [item.slug for item, _ in found] == ["mag_prime_chassis_blueprint"]
    assert found[0][1] == Rect(100, 300, 150, 38)


def test_locate_ignores_unrelated_text() -> None:
    items = parse_items(ITEMS)
    assert items.locate([]) == []
    assert items.locate([line("Inventory", 0, 0), line("12,345", 0, 40), line("Mag", 0, 80)]) == []


def test_nearest_picks_the_name_closest_to_the_cursor() -> None:
    items = parse_items(ITEMS)
    lines = [line("Braton Prime Barrel", 0, 100), line("Braton Prime Stock", 400, 100)]
    assert items.nearest(lines, (60, 90)).slug == "braton_prime_barrel"
    assert items.nearest(lines, (480, 90)).slug == "braton_prime_stock"
    assert items.nearest([line("nada", 0, 0)], (0, 0)) is None


# Saída real do RapidOCR em prints do jogo (1440x900, inglês). A lista de itens
# vem do recorte real da API mais os itens que aparecem nos prints.
PRINT_ITEMS = parse_items(
    json.dumps(
        {
            "data": [
                {"slug": slug, "i18n": {"en": {"name": name}}}
                for name, slug in [
                    ("Burston Prime Receiver", "burston_prime_receiver"),
                    ("Burston Prime Set", "burston_prime_set"),
                    ("Alternox Prime Receiver", "alternox_prime_receiver"),
                    ("Sybaris Prime Blueprint", "sybaris_prime_blueprint"),
                    ("Paris Prime String", "paris_prime_string"),
                    ("Harrow Chassis Blueprint", "harrow_chassis_blueprint"),
                    ("Ayatan Cyan Star", "ayatan_cyan_star"),
                    ("Burning Wasp", "burning_wasp"),
                    ("Finishing Touch", "finishing_touch"),
                    ("Ammo Case", "ammo_case"),
                ]
            ]
        }
    ).encode()
)


def test_real_relic_reward_screen() -> None:
    lines = ocr_fixture("ocr_relic_rewards.json")
    assert sorted(l.text for l in lines) == [
        "AlternoxPrimeReceiver",
        "BurstonPrimeReceiver",
        "ParisPrime String",
        "SybarisPrimeBlueprint",
    ]
    assert sorted(item.name for item, _ in PRINT_ITEMS.locate(lines)) == [
        "Alternox Prime Receiver",
        "Burston Prime Receiver",
        "Paris Prime String",
        "Sybaris Prime Blueprint",
    ]
    # cursor sobre o primeiro e o último ícone da fileira de recompensas
    assert PRINT_ITEMS.nearest(lines, (447, 300)).name == "Burston Prime Receiver"
    assert PRINT_ITEMS.nearest(lines, (992, 300)).name == "Paris Prime String"


def test_real_mission_reward_grid_with_wrapped_names() -> None:
    lines = ocr_fixture("ocr_mission_rewards.json")
    names = sorted(item.name for item, _ in PRINT_ITEMS.locate(lines))
    assert names == [
        "Ammo Case",
        "Ayatan Cyan Star",
        "Burning Wasp",
        "Burston Prime Receiver",  # "Burston Prime" + "Receiver" em duas linhas
        "Finishing Touch",
        "Harrow Chassis Blueprint",  # "Harrow-Chassis" + "Blueprint"
    ]
    assert PRINT_ITEMS.nearest(lines, (1021, 255)).name == "Burston Prime Receiver"
    # Cursor sobre "Void Traces", que não é vendável: sem limite de distância o
    # vizinho "Burning Wasp" seria escolhido; com o limite, nada.
    assert PRINT_ITEMS.nearest(lines, (886, 400)).name == "Burning Wasp"
    assert PRINT_ITEMS.nearest(lines, (886, 400), max_dx=100, max_dy=135) is None
    assert PRINT_ITEMS.nearest(lines, (1021, 255), max_dx=100, max_dy=135).name == "Burston Prime Receiver"


def test_lowest_sell_from_real_response() -> None:
    assert parse_lowest_sell(TOP) == 25


def test_lowest_sell_only_counts_visible_online_sellers() -> None:
    def order(platinum: int, status: str = "ingame", visible: bool = True, kind: str = "sell") -> str:
        return (
            f'{{"type":"{kind}","platinum":{platinum},"visible":{str(visible).lower()},'
            f'"user":{{"status":"{status}"}}}}'
        )

    body = '{"data":{"sell":[%s]}}' % ",".join(
        [order(5, status="offline"), order(7, visible=False), order(9, kind="buy"), order(30), order(20, "online")]
    )
    assert parse_lowest_sell(body.encode()) == 20
    assert parse_lowest_sell(b'{"data":{"sell":[]}}') is None


@pytest.mark.parametrize("body", [b"oops", b'{"data": null}', b'{"data": {"buy": []}}'])
def test_lowest_sell_rejects_unusable_body(body: bytes) -> None:
    with pytest.raises(MarketDataError):
        parse_lowest_sell(body)


def test_rate_limiter_spaces_requests_one_third_of_a_second() -> None:
    clock = FakeTime()
    limiter = RateLimiter(monotonic=clock.monotonic, sleep=clock.sleep)
    for _ in range(4):
        limiter.wait()
    assert clock.slept == pytest.approx([1 / 3, 1 / 3, 1 / 3])

    clock.now += 10
    limiter.wait()
    assert len(clock.slept) == 3  # já passou tempo suficiente: não espera


def test_rate_limiter_cannot_exceed_three_per_second() -> None:
    with pytest.raises(ValueError):
        RateLimiter(max_per_second=10)


def test_price_is_cached_for_a_short_time(tmp_path: Path) -> None:
    clock = FakeTime()
    fetch = FakeFetch({TOP_URL: TOP})
    client = make_client(tmp_path, fetch, clock, price_ttl_seconds=60)

    assert client.lowest_sell(CESTRA) == ItemPrice("Secura Dual Cestra", 25)
    clock.now += 59
    client.lowest_sell(CESTRA)
    assert fetch.calls == [TOP_URL]
    clock.now += 2
    client.lowest_sell(CESTRA)
    assert len(fetch.calls) == 2


def test_price_error_is_short_and_cached(tmp_path: Path) -> None:
    fetch = FakeFetch({TOP_URL: HttpError("API respondeu 404")})
    client = make_client(tmp_path, fetch)
    assert client.lowest_sell(CESTRA) == ItemPrice("Secura Dual Cestra", None, "API respondeu 404")
    client.lowest_sell(CESTRA)
    assert len(fetch.calls) == 1


def test_every_request_goes_through_the_limiter(tmp_path: Path) -> None:
    clock = FakeTime()
    fetch = FakeFetch({ITEMS_URL: ITEMS, TOP_URL: TOP})
    client = make_client(tmp_path, fetch, clock)
    client.load_items()
    client.lowest_sell(CESTRA)
    assert clock.slept == pytest.approx([1 / 3])


def test_items_are_cached_on_disk_for_a_day(tmp_path: Path) -> None:
    fetch = FakeFetch({ITEMS_URL: ITEMS})
    first = make_client(tmp_path, fetch).load_items()
    assert first.note == "" and len(first.items) == 15

    again = FakeFetch({})
    assert len(make_client(tmp_path, again).load_items().items) == 15
    assert again.calls == []

    stale = FakeFetch({ITEMS_URL: ITEMS})
    make_client(tmp_path, stale, now=lambda: 9e12).load_items()
    assert stale.calls == [ITEMS_URL]


def test_items_offline(tmp_path: Path) -> None:
    offline = FakeFetch({ITEMS_URL: HttpError("sem conexão")})
    result = make_client(tmp_path, offline).load_items()
    assert result.items is None
    assert result.note == "sem lista de itens (sem conexão)"

    make_client(tmp_path, FakeFetch({ITEMS_URL: ITEMS})).load_items()
    result = make_client(tmp_path, offline, now=lambda: 9e12).load_items()
    assert len(result.items) == 15
    assert result.note == "itens do cache (sem conexão)"


# Ordens reais de Primed Flow (2026-11-14), com nomes trocados por marcadores.
RANKED = (FIXTURES / "wfm_top_orders_ranked.json").read_bytes()
PRIMED_FLOW = MarketItem("Primed Flow", "primed_flow", None, 10)
PF_URL = "https://api.warframe.market/v2/orders/item/primed_flow/top"


def test_parse_items_reads_max_rank() -> None:
    items = parse_items(ITEMS)
    assert items.find("Arcane Energize").max_rank == 5
    assert items.find("Braton Prime Barrel").max_rank is None


def test_search_prefers_names_that_start_with_the_text() -> None:
    items = MarketItems(
        [
            MarketItem("Braton Prime Barrel", "a"),
            MarketItem("Braton Prime Set", "b"),
            MarketItem("Paris Prime String", "c"),
            MarketItem("Prime Braton Thing", "d"),
        ]
    )
    assert [i.slug for i in items.search("braton")] == ["b", "a", "d"]
    assert [i.slug for i in items.search("PRIME")] == ["d", "b", "c", "a"]
    assert items.search("b") == []
    assert len(items.search("prime", limit=2)) == 2


def test_sell_offers_from_real_response() -> None:
    offers = parse_sell_offers(RANKED)
    assert [o.platinum for o in offers] == [20, 24, 24, 25, 30]
    assert offers[0] == SellOffer("Seller0", 20, 1, 0, True)


def test_sell_offers_order_ingame_first_on_same_price() -> None:
    body = json.dumps(
        {"data": {"sell": [
            {"type": "sell", "platinum": 10, "visible": True, "user": {"ingameName": "Web", "status": "online"}},
            {"type": "sell", "platinum": 10, "visible": True, "user": {"ingameName": "Game", "status": "ingame"}},
            {"type": "sell", "platinum": 5, "visible": True, "user": {"ingameName": "Off", "status": "offline"}},
        ]}}
    ).encode()
    assert [(o.user, o.ingame, o.rank, o.quantity) for o in parse_sell_offers(body)] == [
        ("Game", True, None, 1),
        ("Web", False, None, 1),
    ]


def test_sell_offers_filters_rank_and_caches(tmp_path: Path) -> None:
    clock = FakeTime()
    fetch = FakeFetch({PF_URL + "?rank=10": RANKED, PF_URL: HttpError("sem conexão")})
    client = make_client(tmp_path, fetch, clock)

    result = client.sell_offers(PRIMED_FLOW, 10)
    assert result.error is None and result.rank == 10 and len(result.offers) == 5
    client.sell_offers(PRIMED_FLOW, 10)
    assert fetch.calls == [PF_URL + "?rank=10"]

    failed = client.sell_offers(PRIMED_FLOW)
    assert failed.offers == () and failed.error == "sem conexão"


# Ficha real de /v2/item/nikana_prime_set (2026-11-15), só com o nome em inglês.
NIKANA_SET = (FIXTURES / "wfm_item_nikana_prime_set.json").read_bytes()
NIKANA_URL = "https://api.warframe.market/v2/item/nikana_prime_set"
NIKANA = MarketItem("Nikana Prime Set", "nikana_prime_set", 190)


def test_trading_tax_from_real_item() -> None:
    assert parse_trading_tax(NIKANA_SET) == 6000
    assert parse_trading_tax(b'{"data": {"slug": "x"}}') is None
    with pytest.raises(MarketDataError):
        parse_trading_tax(b"<html>")


def test_trading_tax_is_cached_but_errors_retry(tmp_path: Path) -> None:
    fetch = FakeFetch({NIKANA_URL: NIKANA_SET})
    client = make_client(tmp_path, fetch)
    assert client.trading_tax(NIKANA) == 6000
    assert client.trading_tax(NIKANA) == 6000
    assert fetch.calls == [NIKANA_URL]

    failing = FakeFetch({NIKANA_URL: HttpError("sem conexão")})
    client = make_client(tmp_path, failing)
    assert client.trading_tax(NIKANA) is None
    client.trading_tax(NIKANA)
    assert len(failing.calls) == 2
