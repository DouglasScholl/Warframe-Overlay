"""Avaliador de roll de riven: compara cada stat com o range possível e dá nota.

A fórmula e as suposições estão documentadas em docs/RIVEN.md.

Este módulo recebe o card já interpretado (RivenCard); quem lê o card da tela
é core/riven_card.py. Como o OCR às vezes perde o sinal de um stat ou o rank,
o avaliador deduz o que falta: testa as combinações possíveis e fica com a
que é coerente com a fórmula.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from itertools import product

from core.ocr import TextLine
from core.riven_data import RivenData, StatInfo

MAX_RANK = 8
SPREAD = 0.10  # cada stat rola entre 90% e 110% do valor médio
# Faixa de disposições que existem no jogo, com folga. Fora dela, a hipótese
# (rank, sinais) é considerada implausível.
PLAUSIBLE_DISPOSITION = (0.4, 1.7)
# Sem o rank lido, tenta-se primeiro o máximo e depois o mínimo: é como quase
# todo riven está. Os demais ficam por último.
RANK_PREFERENCE = (8, 0, 7, 6, 5, 4, 3, 2, 1)

# (bônus, maldições) -> (multiplicador dos bônus, multiplicador da maldição).
# Constantes de conhecimento da comunidade (wiki do Warframe), NÃO presentes nos
# dados do WFCD.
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
    """Um stat como aparece no card.

    value: valor com sinal (ex.: +120.5, -45.2). Em stats de facção, que o
        jogo mostra como multiplicador ("x1,05"), é o que excede 1 (0.05).
    signed: False quando o OCR não leu o sinal; nesse caso o avaliador deduz
        se é bônus ou maldição.
    """

    name: str
    value: float
    signed: bool = True


@dataclass(frozen=True)
class RivenCard:
    """Card já interpretado. rank (0 a 8) é None quando não foi lido."""

    weapon: str
    stats: tuple[RivenStat, ...]
    rank: int | None = MAX_RANK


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


@dataclass(frozen=True)
class RivenGrade:
    """Nota do riven. overall é a média das notas dos stats (0 a 100).

    disposition: a oficial da arma (WFCD).
    used_disposition: a usada na conta. É a oficial quando os valores do card
        são compatíveis com ela; senão, o meio da faixa compatível com o card.
    disposition_matches: False quando foi preciso trocar a disposição, o que
        torna a nota apenas aproximada.
    rank_inferred: True quando o rank não foi lido e teve de ser deduzido.
    """

    weapon: str
    disposition: float
    used_disposition: float
    disposition_matches: bool
    rank: int
    rank_inferred: bool
    stats: tuple[StatGrade, ...]
    overall: float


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


def _tolerance(magnitude: float) -> float:
    """Folga pelo arredondamento do card (1 casa; 2 casas em valores abaixo de 1)."""
    return 0.01 if magnitude < 1 else 0.06


@dataclass(frozen=True)
class _Hypothesis:
    rank: int
    curses: tuple[bool, ...]
    low: float  # menor disposição compatível com todos os stats
    high: float  # maior disposição compatível


def _hypotheses(
    stats: list[tuple[RivenStat, StatInfo]], ranks: tuple[int, ...]
) -> list[_Hypothesis]:
    """Todas as combinações (rank, quem é maldição) coerentes com a fórmula."""
    options = []
    for stat, info in stats:
        as_read = (stat.value > 0) != (info.buff_sign > 0)
        options.append((as_read,) if stat.signed else (False, True))

    found = []
    for rank in ranks:
        for curses in product(*options):
            key = (curses.count(False), curses.count(True))
            if key not in MULTIPLIERS:
                continue
            buff_multiplier, curse_multiplier = MULTIPLIERS[key]
            low, high = 0.0, float("inf")
            for (stat, info), is_curse in zip(stats, curses):
                multiplier = curse_multiplier if is_curse else buff_multiplier
                per_disposition = info.display_base * 10 * (rank + 1) * multiplier
                magnitude = abs(stat.value)
                tolerance = _tolerance(magnitude)
                low = max(low, (magnitude - tolerance) / (per_disposition * (1 + SPREAD)))
                high = min(high, (magnitude + tolerance) / (per_disposition * (1 - SPREAD)))
            if low <= high:
                found.append(_Hypothesis(rank, curses, low, high))
    return found


def _distance(hypothesis: _Hypothesis, disposition: float) -> float:
    if hypothesis.low <= disposition <= hypothesis.high:
        return 0.0
    return min(abs(disposition - hypothesis.low), abs(disposition - hypothesis.high))


def evaluate(card: RivenCard, data: RivenData) -> RivenGrade:
    """Avalia o card. Levanta RivenError com mensagem curta se não der."""
    weapon = data.find_weapon(card.weapon)
    if weapon is None:
        raise RivenError(f"arma desconhecida: {card.weapon}")
    if card.rank is not None and not 0 <= card.rank <= MAX_RANK:
        raise RivenError(f"rank inválido: {card.rank}")

    stats = []
    for stat in card.stats:
        info = data.find_stat(weapon.riven_type, stat.name)
        if info is None:
            raise RivenError(f"stat desconhecido: {stat.name}")
        if stat.value == 0:
            raise RivenError(f"valor zero: {stat.name}")
        stats.append((stat, info))

    ranks = (card.rank,) if card.rank is not None else RANK_PREFERENCE
    candidates = _hypotheses(stats, ranks)
    if not candidates:
        signed = [(s.value > 0) != (i.buff_sign > 0) for s, i in stats if s.signed]
        if len(signed) == len(stats) and (signed.count(False), signed.count(True)) not in MULTIPLIERS:
            raise RivenError(
                f"combinação inválida: {signed.count(False)} bônus, {signed.count(True)} maldições"
            )
        raise RivenError("valores não batem com nenhum roll possível")

    def score(hypothesis: _Hypothesis) -> tuple[int, int, int, float]:
        # Ordem de preferência: disposição plausível, rank mais provável,
        # sinais como foram lidos e, por fim, proximidade da disposição oficial.
        # O rank vem antes da proximidade porque a disposição oficial nem
        # sempre bate com o que a tela de mods mostra (ver docs/RIVEN.md).
        distance = _distance(hypothesis, weapon.disposition)
        nearest = min(max(weapon.disposition, hypothesis.low), hypothesis.high)
        plausible = PLAUSIBLE_DISPOSITION[0] <= nearest <= PLAUSIBLE_DISPOSITION[1]
        flipped = sum(
            1
            for (stat, info), is_curse in zip(stats, hypothesis.curses)
            if not stat.signed and is_curse
        )
        return (0 if plausible else 1, ranks.index(hypothesis.rank), flipped, distance)

    best = min(candidates, key=score)
    matches = _distance(best, weapon.disposition) == 0
    used = weapon.disposition if matches else (best.low + best.high) / 2
    key = (best.curses.count(False), best.curses.count(True))
    buff_multiplier, curse_multiplier = MULTIPLIERS[key]

    grades = []
    for (stat, info), is_curse in zip(stats, best.curses):
        multiplier = curse_multiplier if is_curse else buff_multiplier
        low, high = stat_range(info.display_base, used, best.rank, multiplier)
        magnitude = abs(stat.value)
        value = magnitude * (info.buff_sign if not is_curse else -info.buff_sign)
        grades.append(
            StatGrade(
                info.name,
                info.unit,
                value,
                is_curse,
                low,
                high,
                grade_value(magnitude, low, high, is_curse),
            )
        )
    return RivenGrade(
        weapon.name,
        weapon.disposition,
        used,
        matches,
        best.rank,
        card.rank is None,
        tuple(grades),
        sum(g.grade for g in grades) / len(grades),
    )


class RivenTrigger:
    """Dispara a avaliação quando um riven aparece, sem repetir o mesmo card.

    parse: transforma as linhas do OCR em RivenCard, ou None se não há riven
        na tela.
    on_grade(nota), on_error(mensagem) e on_clear() são chamados uma vez por
    mudança: card novo, card inválido novo, ou card que saiu da tela.
    """

    def __init__(
        self,
        parse: Callable[[list[TextLine]], RivenCard | None],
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

    def feed(self, lines: list[TextLine]) -> None:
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
