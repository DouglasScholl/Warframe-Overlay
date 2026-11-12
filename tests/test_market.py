from pathlib import Path

import pytest

from core.http import HttpError
from core.market import (
    ITEMS_URL,
    ItemPrice,
    MarketClient,
    MarketDataError,
    MarketItem,
    RateLimiter,
    parse_items,
    parse_lowest_sell,
)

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


def test_match_lines_exact_noisy_and_wrapped() -> None:
    items = parse_items(ITEMS)
    assert items.match_lines(["ruido", "Braton Prime Barrel", "x1"]).slug == "braton_prime_barrel"
    assert items.match_lines(["Brat0n Prime Barre1"]).slug == "braton_prime_barrel"
    assert items.match_lines(["Mag Prime Chassis", "Blueprint"]).slug == "mag_prime_chassis_blueprint"
    assert items.match_lines(["Arcane", "Energize"]).slug == "arcane_energize"


def test_match_lines_ignores_unrelated_text() -> None:
    items = parse_items(ITEMS)
    assert items.match_lines([]) is None
    assert items.match_lines(["Inventory", "Sell", "12,345", "Mag"]) is None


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
