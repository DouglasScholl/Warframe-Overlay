"""O que dá para fazer hoje e nesta semana: sortie, caçada do Archon, Nightwave e Steel Path.

Vem da mesma resposta do warframestat.us que os painéis já usam. O overlay não sabe
o que o jogador já fez (o jogo não conta): é ele quem marca, na janela.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from datetime import datetime

PLACEHOLDER = "[PH]"  # texto provisório que a própria API manda às vezes


@dataclass(frozen=True)
class Task:
    """key muda quando o jogo troca a tarefa: a marca de "feito" não passa para a próxima."""

    key: str
    kind: str  # "sortie", "archon", "daily", "weekly" ou "steel"
    title: str
    starts_at: datetime
    expires_at: datetime
    detail: str = ""
    steps: tuple[tuple[str, str], ...] = ()  # (missão ou item, condição ou preço)


def open_tasks(tasks: Iterable[Task], now: datetime) -> list[Task]:
    return [task for task in tasks if task.starts_at <= now < task.expires_at]


def _text(data: Mapping[str, object], key: str) -> str:
    value = data[key]
    if not isinstance(value, str) or not value:
        raise ValueError(f"{key} ausente")
    return value


def _span(data: Mapping[str, object]) -> tuple[datetime, datetime]:
    return datetime.fromisoformat(_text(data, "activation")), datetime.fromisoformat(_text(data, "expiry"))


def _number(value: object) -> str:
    if not isinstance(value, int):
        raise ValueError("número ausente")
    return f"{value:,}".replace(",", ".")


def _sortie(data: Mapping[str, object]) -> list[Task]:
    steps = tuple(
        (f"{_text(v, 'missionType')}, {_text(v, 'node')}", _text(v, "modifier")) for v in data["variants"]
    )
    return [Task(f"sortie:{_text(data, 'id')}", "sortie", "Sortie", *_span(data), _text(data, "boss"), steps)]


def _archon(data: Mapping[str, object]) -> list[Task]:
    steps = tuple((f"{_text(m, 'type')}, {_text(m, 'node')}", "") for m in data["missions"])
    return [Task(f"archon:{_text(data, 'id')}", "archon", "Caçada do Archon", *_span(data), _text(data, "boss"), steps)]


def _steel(data: Mapping[str, object]) -> list[Task]:
    reward = data["currentReward"]
    start, end = _span(data)
    steps = ((_text(reward, "name"), f"{_number(reward['cost'])} Steel Essence"),)
    return [Task(f"steel:{start.isoformat()}", "steel", "Loja do Steel Path", start, end, steps=steps)]


def _act(data: Mapping[str, object]) -> Task:
    title = _text(data, "desc")
    if title.startswith(PLACEHOLDER):
        title = _text(data, "title")
    kind = "daily" if data.get("isDaily") is True else "weekly"
    return Task(f"nightwave:{_text(data, 'id')}", kind, title, *_span(data), _number(data["reputation"]))


def _nightwave(data: Mapping[str, object]) -> list[Task]:
    found = []
    for entry in data["activeChallenges"]:
        try:
            found.append((entry.get("isElite") is True, _act(entry)))
        except (AttributeError, KeyError, TypeError, ValueError):
            continue
    return [act for _, act in sorted(found, key=lambda pair: pair[0])]  # as de elite por último


SOURCES: tuple[tuple[str, Callable[[Mapping[str, object]], list[Task]]], ...] = (
    ("sortie", _sortie), ("archonHunt", _archon), ("steelPath", _steel), ("nightwave", _nightwave),
)


def parse_tasks(data: Mapping[str, object]) -> tuple[Task, ...]:
    """As tarefas da resposta de /pc. Bloco malformado é ignorado sem derrubar os outros."""
    tasks: list[Task] = []
    for key, parse in SOURCES:
        try:
            tasks += parse(data[key])
        except (AttributeError, KeyError, TypeError, ValueError):
            continue
    return tuple(tasks)
