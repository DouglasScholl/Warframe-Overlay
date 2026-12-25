"""Qual recompensa vale mais, e se é melhor vender ou trocar com o Baro."""

from core.market import ItemPrice
from core.reward_choice import choose
from core.sales import Sales
from core.screens import RewardTag


def tag(price: int | None, ducats: int | None = 15, usual: int | None = None, error: str | None = None, sold: int = 70):
    sales = Sales(usual, sold) if usual is not None or sold == 0 else None
    return RewardTag("Item", ItemPrice("Item", price, error, sales), ducats, 0.5, 0.5)


def trades(*tags: RewardTag, limit: int = 10) -> list[bool]:
    return [choice.trade for choice in choose(list(tags), limit)]


def bests(*tags: RewardTag, limit: int = 0) -> list[bool]:
    return [choice.best for choice in choose(list(tags), limit)]


def test_cheap_piece_with_many_ducats_is_better_traded() -> None:
    # Com 100 ducats valendo 10 platinas, 45 ducats valem 4,5 e 100 ducats valem 10.
    assert trades(tag(4, 45), tag(5, 45), tag(10, 100), tag(11, 100)) == [True, False, True, False]


def test_the_limit_is_the_players() -> None:
    assert trades(tag(8, 100), limit=5) == [False]
    assert trades(tag(8, 100), limit=8) == [True]
    assert trades(tag(1, 100), limit=0) == [False]  # 0 = não comparar


def test_what_people_pay_counts_more_than_one_strange_offer() -> None:
    assert trades(tag(2, 45, usual=20)) == [False]  # alguém anunciou barato demais
    assert trades(tag(50, 45, usual=3)) == [True]  # único vendedor, preço de fantasia


def test_a_piece_nobody_buys_is_ducats() -> None:
    assert trades(tag(None, 45, sold=0)) == [True]


def test_without_a_price_or_ducats_nothing_is_said() -> None:
    assert trades(tag(None, 45), tag(None, 45, error="sem conexão"), tag(3, None)) == [False, False, False]


def test_the_most_valuable_stands_out_only_when_there_is_one() -> None:
    assert bests(tag(3), tag(12), tag(None)) == [False, True, False]
    assert bests(tag(3), tag(3)) == [False, False]
    assert bests(tag(3)) == [False]
    assert bests(tag(None), tag(None)) == [False, False]


def test_the_most_valuable_uses_what_people_pay() -> None:
    assert bests(tag(12, usual=10), tag(9, usual=15)) == [False, True]


def test_many_ducats_can_be_worth_more_than_a_little_platinum() -> None:
    assert bests(tag(4, 15), tag(2, 100), limit=10) == [False, True]
    assert bests(tag(4, 15), tag(2, 100), limit=0) == [True, False]
