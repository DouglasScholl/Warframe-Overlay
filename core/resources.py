"""Recursos que caem em cada planeta, a partir de dados públicos do WFCD.

A descrição de cada recurso no jogo termina com "Location: Mercury, Earth,
Lua, Neptune, and the Void". Essas descrições vêm em api.warframestat.us/items.
Só entram os locais que são exatamente um planeta ou um nó; frases como
"Railjack Missions" ou "Eximus units" não viram chave de nada útil aqui.
"""

from __future__ import annotations

import json
import os
import re
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from core.http import HttpError, http_get

ITEMS_URL = "https://api.warframestat.us/items?language=en&only=name,description"
CACHE_FILE = "itemDescriptions.json"
CACHE_MAX_AGE_SECONDS = 7 * 24 * 3600
_LOCATION = re.compile(r"Location:\s*(.+)")
_SEPARATOR = re.compile(r",\s*(?:and\s+)?|\s+and\s+")
_MISSION = re.compile(r"^\s*(?P<node>.+?)\s*\((?P<planet>[^()]+)\)")


class ResourceDataError(Exception):
    """Dados inutilizáveis. Mensagem curta, própria para o overlay."""


def _key(place: str) -> str:
    return re.sub(r"^the\s+", "", " ".join(place.split()).casefold()).rstrip(".")


def split_mission(label: str) -> tuple[str, str] | None:
    """ "Yuvarium (Lua)" -> ("Yuvarium", "Lua"). None se não estiver nesse formato."""
    match = _MISSION.match(label)
    return (match["node"], match["planet"]) if match else None


class PlanetResources:
    def __init__(self, by_place: dict[str, list[str]]) -> None:
        self._by_place = by_place

    def for_place(self, place: str) -> list[str]:
        """Recursos de um planeta ou nó, em ordem alfabética. Vazio se desconhecido."""
        return list(self._by_place.get(_key(place), []))


def parse_resources(body: bytes) -> PlanetResources:
    try:
        items = json.loads(body)
        if not isinstance(items, list):
            raise TypeError
    except (ValueError, TypeError) as exc:
        raise ResourceDataError("dados de recursos inesperados") from exc

    by_place: dict[str, set[str]] = {}
    for item in items:
        if not isinstance(item, dict):
            continue
        match = _LOCATION.search(str(item.get("description") or ""))
        name = item.get("name")
        if not match or not isinstance(name, str):
            continue
        for place in _SEPARATOR.split(match[1].strip()):
            if place.strip():
                by_place.setdefault(_key(place), set()).add(name)
    if not by_place:
        raise ResourceDataError("dados de recursos inesperados")
    return PlanetResources({place: sorted(names) for place, names in by_place.items()})


@dataclass(frozen=True)
class ResourcesResult:
    """resources é None quando não há dados; note é um aviso curto para o overlay."""

    resources: PlanetResources | None
    note: str = ""


class ResourcesLoader:
    """Carrega os recursos por planeta, com cache em disco de 7 dias.

    As chamadas bloqueiam: rode load() fora da thread da interface.
    """

    def __init__(
        self,
        cache_dir: Path,
        fetch: Callable[[str, float], bytes] = http_get,
        timeout_seconds: float = 20.0,
        now: Callable[[], float] = time.time,
    ) -> None:
        self._path = cache_dir / CACHE_FILE
        self._fetch = fetch
        self._timeout = timeout_seconds
        self._now = now

    def load(self) -> ResourcesResult:
        cached: PlanetResources | None = None
        try:
            cached = parse_resources(self._path.read_bytes())
            if self._now() - os.path.getmtime(self._path) < CACHE_MAX_AGE_SECONDS:
                return ResourcesResult(cached)
        except (OSError, ResourceDataError):
            pass
        try:
            body = self._fetch(ITEMS_URL, self._timeout)
            resources = parse_resources(body)
        except (HttpError, ResourceDataError) as exc:
            if cached:
                return ResourcesResult(cached, f"recursos do cache ({exc})")
            return ResourcesResult(None, f"sem lista de recursos ({exc})")
        try:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            temp = self._path.with_suffix(".tmp")
            temp.write_bytes(body)
            temp.replace(self._path)
        except OSError:
            pass
        return ResourcesResult(resources)
