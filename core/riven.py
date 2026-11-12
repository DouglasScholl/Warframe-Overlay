"""Avaliador de roll de riven: compara cada stat com o range possível e dá nota.

A fórmula está documentada em docs/RIVEN.md.

O que NÃO está aqui: reconhecer o card na tela e extrair arma e stats do texto
do OCR. Isso depende do layout real do card e será escrito com prints do jogo;
este módulo recebe o card já interpretado (RivenCard).
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from core.riven_data import RivenData

MAX_RANK = 8
SPREAD = 0.10  # cada stat rola entre 90% e 110% do valor médio
ROUNDING_TOLERANCE = 0.06  # o card mostra uma casa decimal

# (bônus, maldições) -> (multiplicador dos bônus, multiplicador da maldição).
# Constantes de conhecimento da comunidade (wiki do Warframe), NÃO presentes nos
# dados do WFCD. A validar com rivens reais: ver docs/RIVEN.md.
MULTIPLIERS: dict[tuple[int, int], tuple[float, float]] = {
    (2, 0): (0.99, 0.0),
    (2, 1): (1.2375, 0.495),
    (3, 0): (0.75, 0.0),
    (3, 1): (0.9375, 0.75),
}


class RivenError(Exception):
    """Card que não dá para avaliar. Mensagem curta, própria para o overlay."""


@dataclass(frozen=True)
class RivenStat:
    """Um stat como aparece no card: nome e valor com sinal (ex.: +120.5, -45.2)."""

    name: str
    value: float


@dataclass(frozen=True)
class RivenCard:
    """Card já interpretado. rank vai de 0 a 8."""

    weapon: str
    stats: tuple[RivenStat, ...]
    rank: int = MAX_RANK


@dataclass(frozen=True)
class StatGrade:
    """Nota de um stat. low/high são o range possível (em módulo); grade vai de 0 a 100."""

    name: str
    unit: str
    value: float
    is_curse: bool
    low: float
    high: float
    grade: float
    in_range: bool


@dataclass(frozen=True)
class RivenGrade:
    """Nota do riven. overall é a média das notas dos stats (0 a 100)."""

    weapon: str
    disposition: float
    stats: tuple[StatGrade, ...]
    overall: float
    in_range: bool


def stat_range(
    display_base: float, disposition: float, rank: int, multiplier: float
) -> tuple[float, float]:
    """Range (mínimo, máximo) do módulo de um stat."""
    average = display_base * 10 * (rank + 1) * disposition * multiplier
    return average * (1 - SPREAD), average * (1 + SPREAD)


def grade_value(magnitude: float, low: float, high: float, is_curse: bool) -> float:
    """Posição do valor dentro do range, de 0 a 100.

    Bônus: 100 no máximo do range. Maldição: 100 no mínimo (penalidade menor).
    """
    if high <= low:
        return 100.0
    position = (magnitude - low) / (high - low)
    if is_curse:
        position = 1 - position
    return max(0.0, min(1.0, position)) * 100


def evaluate(card: RivenCard, data: RivenData) -> RivenGrade:
    """Avalia o card. Levanta RivenError com mensagem curta se não der."""
    weapon = data.find_weapon(card.weapon)
    if weapon is None:
        raise RivenError(f"arma desconhecida: {card.weapon}")
    if not 0 <= card.rank <= MAX_RANK:
        raise RivenError(f"rank inválido: {card.rank}")

    resolved = []
    for stat in card.stats:
        info = data.find_stat(weapon.riven_type, stat.name)
        if info is None:
            raise RivenError(f"stat desconhecido: {stat.name}")
        if stat.value == 0:
            raise RivenError(f"valor zero: {stat.name}")
        is_curse = (stat.value > 0) != (info.buff_sign > 0)
        resolved.append((stat, info, is_curse))

    curses = sum(1 for _, _, is_curse in resolved if is_curse)
    buffs = len(resolved) - curses
    if (buffs, curses) not in MULTIPLIERS:
        raise RivenError(f"combinação inválida: {buffs} bônus, {curses} maldições")
    buff_multiplier, curse_multiplier = MULTIPLIERS[(buffs, curses)]

    grades = []
    for stat, info, is_curse in resolved:
        multiplier = curse_multiplier if is_curse else buff_multiplier
        low, high = stat_range(info.display_base, weapon.disposition, card.rank, multiplier)
        magnitude = abs(stat.value)
        in_range = low - ROUNDING_TOLERANCE <= magnitude <= high + ROUNDING_TOLERANCE
        grades.append(
            StatGrade(
                info.name,
                info.unit,
                stat.value,
                is_curse,
                low,
                high,
                grade_value(magnitude, low, high, is_curse),
                in_range,
            )
        )
    overall = sum(g.grade for g in grades) / len(grades)
    return RivenGrade(
        weapon.name, weapon.disposition, tuple(grades), overall, all(g.in_range for g in grades)
    )


class RivenTrigger:
    """Dispara a avaliação quando um riven aparece, sem repetir o mesmo card.

    parse: transforma as linhas do OCR em RivenCard, ou None se não há riven
        na tela (a ser escrito com prints reais).
    on_grade(nota), on_error(mensagem) e on_clear() são chamados uma vez por
    mudança: card novo, card inválido novo, ou card que saiu da tela.
    """

    def __init__(
        self,
        parse: Callable[[list[str]], RivenCard | None],
        data: RivenData,
        on_grade: Callable[[RivenGrade], None],
        on_error: Callable[[str], None],
        on_clear: Callable[[], None],
    ) -> None:
        self._parse = parse
        self._data = data
        self._on_grade = on_grade
        self._on_error = on_error
        self._on_clear = on_clear
        self._current: RivenCard | None = None

    def feed(self, lines: list[str]) -> None:
        """Recebe as linhas de uma leitura da região do riven."""
        card = self._parse(lines)
        if card == self._current:
            return
        self._current = card
        if card is None:
            self._on_clear()
            return
        try:
            self._on_grade(evaluate(card, self._data))
        except RivenError as exc:
            self._on_error(str(exc))
