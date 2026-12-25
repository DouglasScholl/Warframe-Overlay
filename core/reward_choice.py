"""Qual recompensa da relíquia vale mais, e se é melhor vender ou trocar com o Baro.

Conta com o que as pessoas pagam (a mediana das vendas) e, sem isso, com o menor
anúncio. Os ducats entram pela troca que o jogador escolheu: quantas platinas valem
100 ducats para ele. Só informa: a escolha no jogo é do jogador.
"""

from __future__ import annotations

from dataclasses import dataclass

from core.screens import RewardTag
from core.wishes import granted


@dataclass(frozen=True)
class RewardChoice:
    tag: RewardTag
    best: bool  # a que mais vale entre as da tela
    trade: bool  # rende mais trocada por ducats do que vendida
    wished: bool = False  # está na lista de desejos


def _platinum(tag: RewardTag) -> int | None:
    """Quanto se consegue vendendo; 0 se ninguém compra; None se não se sabe."""
    sales = tag.price.sales
    if sales and sales.median is not None:
        return sales.median
    if tag.price.lowest_sell is not None:
        return tag.price.lowest_sell
    return 0 if sales else None


def choose(tags: list[RewardTag], ducat_limit: int, wishes: tuple[str, ...] = ()) -> list[RewardChoice]:
    """ducat_limit: platinas que 100 ducats valem para o jogador; 0 = não comparar."""
    values: list[tuple[float | None, bool]] = []  # quanto vale, em platina, e se é pelos ducats
    for tag in tags:
        sold, traded = _platinum(tag), (tag.ducats or 0) * ducat_limit / 100
        trade = sold is not None and traded > 0 and traded >= sold
        values.append((traded if trade else sold, trade))
    known = [value for value, _ in values if value is not None]
    top = max(known) if len(known) > 1 and max(known) > min(known) else None
    wished = granted((tag.name for tag in tags), wishes)
    return [
        RewardChoice(tag, top is not None and value == top, trade, tag.name in wished)
        for tag, (value, trade) in zip(tags, values, strict=True)
    ]
