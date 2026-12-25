"""Quanto um item costuma valer: vendas fechadas no warframe.market.

O menor anúncio engana: pode ser um engano, uma isca ou o único vendedor online. A
mediana das vendas dos últimos dias diz por quanto o item sai de verdade, e a
quantidade diz se ele sai. As estatísticas só existem na versão antiga da API, que
um dia pode sair do ar: quem usa segue sem elas.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime, timedelta

DAYS = 7
# O dia de hoje só entra depois de fechado: 7 dias completos começam há menos de 8.
WINDOW = timedelta(days=DAYS + 1)


@dataclass(frozen=True)
class DaySales:
    """Vendas de um dia. rank só existe em mods e arcanos."""

    date: datetime
    volume: int
    median: float
    rank: int | None = None


@dataclass(frozen=True)
class Sales:
    """Preço típico em platina (None se ninguém comprou) e vendas nos últimos 7 dias."""

    median: int | None
    week: int

    @property
    def pace(self) -> str:
        """Ritmo das vendas: "33 por dia" ou, quando são poucas, "3 na semana"."""
        return f"{round(self.week / DAYS)} por dia" if self.week >= DAYS else f"{self.week} na semana"

    @property
    def text(self) -> str:
        if self.median is None:
            return "ninguém comprou na semana"
        return f"costuma sair por {self.median} ({self.pace})"  # com vírgula pareceria centavos


def parse_statistics(body: bytes) -> list[DaySales]:
    """Vendas fechadas, dia a dia. Linhas estranhas são puladas; corpo estranho é ValueError."""
    try:
        rows = json.loads(body)["payload"]["statistics_closed"]["90days"]
        if not isinstance(rows, list):
            raise TypeError
    except (KeyError, TypeError) as exc:
        raise ValueError("estatísticas inesperadas") from exc
    days = []
    for row in rows:
        try:
            rank = row.get("mod_rank")
            days.append(
                DaySales(
                    datetime.fromisoformat(row["datetime"]),
                    int(row["volume"]),
                    float(row["median"]),
                    int(rank) if rank is not None else None,
                )
            )
        except (AttributeError, KeyError, TypeError, ValueError):
            continue
    return days


def summarize(days: list[DaySales], rank: int | None, now: datetime) -> Sales:
    """Mediana dos dias, pesada pela quantidade vendida em cada um. rank None = sem melhoria."""
    recent = sorted(
        (day for day in days if day.date > now - WINDOW and day.rank in (None, rank or 0) and day.volume > 0),
        key=lambda day: day.median,
    )
    total = sum(day.volume for day in recent)
    seen = 0
    for day in recent:
        seen += day.volume
        if seen * 2 >= total:
            return Sales(max(1, round(day.median)), total)  # platina não tem centavos
    return Sales(None, 0)
