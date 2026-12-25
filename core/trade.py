"""Consulta de compra no warframe.market: vendedores online e texto do whisper.

Só consulta (API pública, pelo MarketClient e seu limite de 3 req/s). Nada é
anunciado nem comprado: o jogador copia o whisper e cola no chat do jogo.
"""

from __future__ import annotations

import queue
from dataclasses import replace
import threading
from collections.abc import Callable

from core.market import MarketClient, MarketItem, MarketItems, OffersResult
from core.whisper import DEFAULT_WHISPER_TEMPLATE, check_template, whisper  # noqa: F401 (reexporta)

class TradeLookup(threading.Thread):
    """Busca a lista de itens e os vendedores numa thread própria.

    Pedidos acumulados são descartados: só o mais recente é atendido.
    Os callbacks rodam NESTA thread; para a interface, emita sinais Qt.
    """

    def __init__(
        self,
        client: MarketClient,
        on_items: Callable[[MarketItems | None, str], None],
        on_offers: Callable[[OffersResult], None],
    ) -> None:
        super().__init__(name="wf-overlay-trade", daemon=True)
        self._client = client
        self._on_items = on_items
        self._on_offers = on_offers
        self._requests: queue.Queue[tuple[MarketItem, int | None] | None] = queue.Queue()

    def request_offers(self, item: MarketItem, rank: int | None) -> None:
        self._requests.put((item, rank))

    def stop(self) -> None:
        self._requests.put(None)

    def run(self) -> None:
        result = self._client.load_items()
        self._on_items(result.items, result.note)
        while True:
            request = self._requests.get()
            while not self._requests.empty():  # pula pedidos que ficaram velhos
                request = self._requests.get_nowait()
                if request is None:
                    break
            if request is None:
                return
            result = self._client.sell_offers(*request)
            tax, sales = self._client.trading_tax(request[0]), self._client.sales(*request)
            self._on_offers(replace(result, tax=tax, sales=sales))
