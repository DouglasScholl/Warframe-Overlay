"""Quanto o item costuma valer: vendas fechadas dos últimos 7 dias.

Respostas reais de /v1/items/{slug}/statistics (2026-12-25), cortadas nos últimos
dias. São números agregados do site, sem nomes de jogadores.
"""

import json
from datetime import UTC, datetime
from pathlib import Path

import pytest

from core.http import HttpError
from core.market import MarketClient, MarketItem
from core.sales import DaySales, Sales, parse_statistics, summarize
from tests.test_market import FakeFetch, FakeTime, make_client

FIXTURES = Path(__file__).parent / "fixtures"
SYSTEMS_BODY = (FIXTURES / "wfm_statistics.json").read_bytes()
FLOW_BODY = (FIXTURES / "wfm_statistics_ranked.json").read_bytes()
SYSTEMS = MarketItem("Ash Prime Systems Blueprint", "ash_prime_systems_blueprint", 65)
FLOW = MarketItem("Primed Flow", "primed_flow", None, 10)
URL = "https://api.warframe.market/v1/items/{}/statistics"
NOW = datetime(2026, 12, 25, 10, tzinfo=UTC)


def day(date: int, volume: int, median: float, rank: int | None = None) -> DaySales:
    return DaySales(datetime(2026, 12, date, tzinfo=UTC), volume, median, rank)


def test_real_statistics_become_a_typical_price_and_a_weekly_volume() -> None:
    assert summarize(parse_statistics(SYSTEMS_BODY), None, NOW) == Sales(11, 231)


def test_each_rank_has_its_own_price() -> None:
    days = parse_statistics(FLOW_BODY)
    assert summarize(days, 0, NOW) == Sales(30, 458)
    assert summarize(days, 10, NOW) == Sales(85, 349)


def test_a_day_of_many_sales_weighs_more_than_a_lonely_one() -> None:
    assert summarize([day(22, 1, 500), day(23, 30, 12), day(24, 2, 90)], None, NOW).median == 12


def test_old_sales_do_not_count() -> None:
    assert summarize([day(10, 50, 99)], None, NOW) == Sales(None, 0)
    assert summarize([], None, NOW) == Sales(None, 0)


def test_platinum_has_no_cents() -> None:
    assert summarize([day(24, 5, 1.17)], None, NOW).median == 1
    assert summarize([day(24, 5, 0.4)], None, NOW).median == 1


@pytest.mark.parametrize(
    ("sales", "text"),
    [
        (Sales(11, 231), "costuma sair por 11 (33 por dia)"),
        (Sales(40, 3), "costuma sair por 40 (3 na semana)"),
        (Sales(None, 0), "ninguém comprou na semana"),
    ],
)
def test_text(sales: Sales, text: str) -> None:
    assert sales.text == text


def test_broken_rows_are_skipped_and_a_broken_body_is_an_error() -> None:
    good = {"datetime": "2026-12-24T00:00:00.000+00:00", "volume": 4, "median": 9}
    body = {"payload": {"statistics_closed": {"90days": [{"volume": 1}, None, {**good, "median": None}, good]}}}
    assert parse_statistics(json.dumps(body).encode()) == [day(24, 4, 9)]
    for broken in (b"<html>", b"[]", b'{"payload": {}}', b'{"payload": {"statistics_closed": {"90days": null}}}'):
        with pytest.raises(ValueError):
            parse_statistics(broken)


def make(tmp_path: Path, routes: dict, clock: FakeTime) -> tuple[MarketClient, FakeFetch]:
    fetch = FakeFetch(routes)
    return make_client(tmp_path, fetch, clock, now=lambda: NOW.timestamp()), fetch


def test_one_request_serves_every_rank_for_hours(tmp_path: Path) -> None:
    clock = FakeTime()
    client, fetch = make(tmp_path, {URL.format("primed_flow"): FLOW_BODY}, clock)
    assert client.sales(FLOW) == client.sales(FLOW, 0) == Sales(30, 458)  # sem rank dito: o mod sem melhoria
    assert client.sales(FLOW, 10) == Sales(85, 349)
    assert len(fetch.calls) == 1
    clock.now += 7 * 3600
    client.sales(FLOW)
    assert len(fetch.calls) == 2


def test_when_the_statistics_are_down_they_are_left_alone_for_a_while(tmp_path: Path) -> None:
    clock = FakeTime()
    routes = {URL.format("primed_flow"): HttpError("tempo esgotado"), URL.format(SYSTEMS.slug): SYSTEMS_BODY}
    client, fetch = make(tmp_path, routes, clock)
    assert client.sales(FLOW) is None
    assert client.sales(SYSTEMS) is None  # não espera outro tempo esgotado no meio da relíquia
    assert len(fetch.calls) == 1
    clock.now += 601
    assert client.sales(SYSTEMS) == Sales(11, 231)


def test_an_unexpected_answer_only_affects_that_item(tmp_path: Path) -> None:
    clock = FakeTime()
    client, fetch = make(tmp_path, {URL.format("primed_flow"): b"{}", URL.format(SYSTEMS.slug): SYSTEMS_BODY}, clock)
    assert client.sales(FLOW) is client.sales(FLOW) is None
    assert client.sales(SYSTEMS) == Sales(11, 231)
    assert len(fetch.calls) == 2  # o que veio estranho também não é pedido de novo a cada olhada
