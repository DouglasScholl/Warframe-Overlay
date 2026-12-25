import threading
from pathlib import Path

import pytest

from config import Config
from core.market import MarketItem, MarketItems, MarketItemsResult, OffersResult, SellOffer
from core.sales import Sales
from core.trade import DEFAULT_WHISPER_TEMPLATE, TradeLookup, check_template, whisper

FLOW = MarketItem("Primed Flow", "primed_flow", None, 10)
SET = MarketItem("Braton Prime Set", "braton_prime_set")


def test_whisper_for_plain_and_ranked_items() -> None:
    assert whisper(DEFAULT_WHISPER_TEMPLATE, "Player0", "Braton Prime Set", 45, None) == (
        '/w Player0 Hi! I want to buy: "Braton Prime Set" for 45 platinum. (warframe.market)'
    )
    assert whisper(DEFAULT_WHISPER_TEMPLATE, "Player0", "Primed Flow", 70, 10) == (
        '/w Player0 Hi! I want to buy: "Primed Flow (rank 10)" for 70 platinum. (warframe.market)'
    )


@pytest.mark.parametrize("template", ["/w {user} {item}", "{user} {item} {platinum} {x}", "{"])
def test_check_template_rejects_broken_templates(template: str) -> None:
    with pytest.raises(ValueError):
        check_template(template)


def test_config_validates_trade_settings() -> None:
    assert Config().trade_hotkey == "Ctrl+Shift+M"
    with pytest.raises(ValueError):
        Config(trade_hotkey="Ctrl+Shift+O")  # igual ao de mostrar/ocultar
    with pytest.raises(ValueError):
        Config(whisper_template="sem campos")
    Config(toggle_hotkey=None, trade_hotkey=None)


class FakeClient:
    def __init__(self) -> None:
        self.calls: list[tuple[MarketItem, int | None]] = []
        self.release = threading.Event()

    def load_items(self) -> MarketItemsResult:
        self.release.wait(5)
        return MarketItemsResult(MarketItems([FLOW, SET]))

    def sell_offers(self, item: MarketItem, rank: int | None = None) -> OffersResult:
        self.calls.append((item, rank))
        return OffersResult(item, rank, (SellOffer("Player0", 70, 1, rank, True),))

    def trading_tax(self, item: MarketItem) -> int | None:
        return 1000000

    def sales(self, item: MarketItem, rank: int | None = None) -> Sales | None:
        return Sales(85, 349) if rank == 10 else None


def test_lookup_loads_items_then_answers_only_the_latest_request() -> None:
    client = FakeClient()
    items: list[MarketItems | None] = []
    results: list[OffersResult] = []
    answered = threading.Event()

    def on_offers(result: OffersResult) -> None:
        results.append(result)
        answered.set()

    lookup = TradeLookup(client, lambda found, note: items.append(found), on_offers)
    lookup.start()
    lookup.request_offers(SET, None)  # fica velho antes de ser atendido
    lookup.request_offers(FLOW, 10)
    client.release.set()
    assert answered.wait(5)
    lookup.stop()
    lookup.join(5)
    assert not lookup.is_alive()
    assert len(items) == 1 and len(items[0]) == 2
    assert client.calls == [(FLOW, 10)]
    assert results[0].offers[0].rank == 10
    assert results[0].tax == 1000000 and results[0].sales == Sales(85, 349)


def test_window_flow_search_choose_and_copy(qapp) -> None:
    from PySide6.QtGui import QGuiApplication

    from ui.trade import TradeWindow, offer_line

    window = TradeWindow(DEFAULT_WHISPER_TEMPLATE)
    requests: list[tuple[MarketItem, int | None]] = []
    window.offers_requested.connect(lambda item, rank: requests.append((item, rank)))
    window.set_items(MarketItems([FLOW, SET]), "")

    window.search.setText("flow")
    assert window.suggestions.count() == 1
    window._choose_first()
    assert requests == [(FLOW, 0)]
    assert not window.max_rank.isHidden() and window.max_rank.text() == "rank máximo (R10)"

    window.max_rank.setChecked(True)
    assert requests[-1] == (FLOW, 10)

    window.show_offers(OffersResult(FLOW, 0, (SellOffer("Old", 1, 1, 0, True),)))
    assert window.offer_texts() == []  # resposta de uma busca anterior

    offers = (SellOffer("Player0", 70, 2, 10, True), SellOffer("Player1", 75, 1, 10, False))
    window.show_offers(OffersResult(FLOW, 10, offers, tax=1000000, sales=Sales(85, 349)))
    assert window.sales_text() == "Costuma sair por 85 (50 por dia)"
    assert window.tax_text() == "Taxa de troca: 1.000.000 créditos"
    assert window.offer_texts() == [
        "70p · Player0 · x2 · R10",
        "75p · Player1 · x1 · R10 · no site",
    ]
    assert offer_line(offers[0]) == "70p · Player0 · x2 · R10"

    window._copy(window.offers.item(0))
    copied = '/w Player0 Hi! I want to buy: "Primed Flow (rank 10)" for 70 platinum. (warframe.market)'
    assert QGuiApplication.clipboard().text() == copied
    assert window.status_text().startswith("Mensagem copiada.")


def test_window_shows_errors_and_empty_results(qapp) -> None:
    from ui.trade import TradeWindow

    window = TradeWindow(DEFAULT_WHISPER_TEMPLATE)
    window.set_items(None, "sem lista de itens (sem conexão)")
    assert window.status_text() == "Sem lista de itens (sem conexão)"

    window.set_items(MarketItems([SET]), "")
    window.search.setText("braton")
    window._choose_first()
    assert window.max_rank.isHidden()
    window.show_offers(OffersResult(SET, None, (), "tempo esgotado"))
    assert window.status_text() == "Tempo esgotado"
    window.show_offers(OffersResult(SET, None, ()))
    assert window.status_text() == "Ninguém online vendendo agora.\nTente de novo daqui a pouco."
    assert window.tax_text() == window.sales_text() == ""  # nada conhecido, nenhuma linha
