"""Onde dá para pegar um item agora: Baro, Varzia, invasões e alertas.

Tudo vem da mesma resposta do warframestat.us que os painéis já usam.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import datetime

from core.item_names import ref_key
from core.wishes import granted


@dataclass(frozen=True)
class Offer:
    """kind: "baro", "varzia", "invasion" ou "alert". expires_at None = ninguém sabe quando acaba."""

    kind: str
    id: str
    where: str  # "com a Varzia", "alerta em Olympus (Mars)"
    items: tuple[str, ...]
    starts_at: datetime
    expires_at: datetime | None = None

    def is_open(self, now: datetime) -> bool:
        return self.starts_at <= now and (self.expires_at is None or now < self.expires_at)


def wished(offers: Iterable[Offer], wishes: tuple[str, ...], now: datetime) -> list[tuple[str, Offer]]:
    """(item, onde) de cada item da lista que dá para pegar agora."""
    return [(name, offer) for offer in offers if offer.is_open(now) for name in granted(offer.items, wishes)]


# --- leitura da resposta; o que vier malformado é ignorado um a um ---


def _time(value: object) -> datetime:
    if not isinstance(value, str):
        raise ValueError("data ausente")
    return datetime.fromisoformat(value)


def real_name(entry: object, key: str, names: Mapping[str, str]) -> str | None:
    """Nome de um item da API: o do índice, se ele conhecer o identificador; senão, o que ela mandou."""
    if not isinstance(entry, dict):
        return None
    ref, name = entry.get("uniqueName"), entry.get(key)
    known = names.get(ref_key(ref)) if isinstance(ref, str) else None
    return known or (name if isinstance(name, str) and name else None)


def _rewards(holder: object, names: Mapping[str, str]) -> tuple[str, ...]:
    reward = holder.get("reward") if isinstance(holder, dict) else None
    counted = reward.get("countedItems") if isinstance(reward, dict) else None
    found = (real_name(entry, "type", names) for entry in counted) if isinstance(counted, list) else ()
    return tuple(name for name in found if name)


def _place(node: object) -> str:
    return node if isinstance(node, str) and "(" in node else ""  # "TauNode124" não é nome de lugar


def _invasion(data: object, names: Mapping[str, str]) -> list[Offer]:
    if not isinstance(data, dict) or data.get("completed") is not False:
        return []
    ident, place, start = data.get("id"), _place(data.get("node")), _time(data.get("activation"))
    offers = []
    for side in ("attacker", "defender"):  # cada lado paga o seu, a quem lutar por ele
        holder = data.get(side)
        items = _rewards(holder, names)
        if items and isinstance(ident, str):
            where = f"invasão em {place}" if place else "numa invasão"
            faction = holder.get("faction")
            offers.append(Offer(
                "invasion", f"{ident}:{side}", f"{where}, lado {faction}" if isinstance(faction, str) else where,
                items, start,
            ))
    return offers


def _alert(data: object, names: Mapping[str, str]) -> list[Offer]:
    mission = data.get("mission") if isinstance(data, dict) else None
    items = _rewards(mission, names)
    if not items or not isinstance(data.get("id"), str):
        return []
    place = _place(mission.get("node"))
    return [Offer(
        "alert", data["id"], f"alerta em {place}" if place else "num alerta",
        items, _time(data.get("activation")), _time(data.get("expiry")),
    )]


def _varzia(data: object, names: Mapping[str, str]) -> list[Offer]:
    stock = data.get("inventory") if isinstance(data, dict) else None
    if not isinstance(stock, list):
        return []
    items = tuple(name for name in (real_name(entry, "item", names) for entry in stock) if name)
    start = _time(data.get("activation"))  # o id dela nunca muda; o começo, sim
    return [Offer("varzia", start.isoformat(), "com a Varzia", items, start, _time(data.get("expiry")))]


def parse_offers(data: Mapping[str, object], names: Mapping[str, str]) -> tuple[Offer, ...]:
    """Varzia, invasões e alertas da resposta de /pc. (O Baro já tem o seu lugar em WorldState.)"""

    def each(key: str) -> list[object]:
        found = data.get(key)
        return found if isinstance(found, list) else []

    offers: list[Offer] = []
    for parse, entries in (
        (_varzia, [data.get("vaultTrader")]), (_invasion, each("invasions")), (_alert, each("alerts"))
    ):
        for entry in entries:
            try:
                offers += parse(entry, names)
            except ValueError:
                continue
    return tuple(offers)
