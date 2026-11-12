"""Preço no warframe.market (API pública, no máximo ~3 requisições por segundo).

Este stub não faz chamadas de rede.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class ItemPrice:
    """Menor preço de venda de um item, em platina."""

    item_name: str
    lowest_sell: int | None


class MarketClient:
    """Consulta preços com cache e limite de requisições."""

    def lowest_sell_price(self, item_name: str) -> ItemPrice:
        """Devolve o menor preço de venda do item."""
        raise NotImplementedError
