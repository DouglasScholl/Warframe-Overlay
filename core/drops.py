"""Tabela de drops por missão, a partir dos dados públicos do WFCD.

Fonte: drops.warframestat.us (a tabela oficial de drops da DE convertida em
JSON pela comunidade). O arquivo tem cerca de 1 MB e muda só quando o jogo
atualiza, então fica em cache no disco: a cada execução baixa-se apenas o
info.json (menos de 100 bytes) para saber se o cache ainda vale.
"""

from __future__ import annotations

import json
import os
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from core.http import HttpError, http_get

DATA_URL = "https://drops.warframestat.us/data/missionRewards.json"
INFO_URL = "https://drops.warframestat.us/data/info.json"
CACHE_DATA = "missionRewards.json"
CACHE_HASH = "missionRewards.hash"


class DropDataError(Exception):
    """Dados de drops inutilizáveis. Mensagem curta, própria para o overlay."""


@dataclass(frozen=True)
class Drop:
    """Um item da tabela. chance é em porcentagem (10 = 10%)."""

    item_name: str
    rarity: str
    chance: float


@dataclass(frozen=True)
class Rotation:
    """Grupo de recompensas. name é "A", "B", "C" ou "" quando não há rotação."""

    name: str
    drops: tuple[Drop, ...]


@dataclass(frozen=True)
class Mission:
    planet: str
    node: str
    game_mode: str
    is_event: bool
    rotations: tuple[Rotation, ...]

    @property
    def label(self) -> str:
        """Nome único para exibir e escolher, ex.: "Hydron (Sedna)"."""
        return f"{self.node} ({self.planet})"


class DropTable:
    """Missões indexadas para consulta por nome."""

    def __init__(self, missions: list[Mission]) -> None:
        self.missions = tuple(missions)
        self._by_label = {m.label.casefold(): m for m in missions}
        by_node: dict[str, list[Mission]] = {}
        for mission in missions:
            by_node.setdefault(mission.node.casefold(), []).append(mission)
        self._by_node = by_node

    def labels(self) -> list[str]:
        return sorted(m.label for m in self.missions)

    def find(self, name: str) -> Mission | None:
        """Acha por "Nó (Planeta)" ou só pelo nó, se ele for único. Ignora maiúsculas."""
        key = " ".join(name.split()).casefold()
        if key in self._by_label:
            return self._by_label[key]
        matches = self._by_node.get(key, [])
        return matches[0] if len(matches) == 1 else None


def _parse_drops(items: object) -> tuple[Drop, ...]:
    if not isinstance(items, list):
        raise ValueError("lista de recompensas ausente")
    drops = [
        Drop(str(item["itemName"]), str(item["rarity"]), float(item["chance"])) for item in items
    ]
    return tuple(sorted(drops, key=lambda drop: (-drop.chance, drop.item_name)))


def _parse_mission(planet: str, node: str, info: object) -> Mission:
    if not isinstance(info, dict):
        raise ValueError("missão malformada")
    rewards = info["rewards"]
    if isinstance(rewards, dict):
        rotations = tuple(Rotation(str(name), _parse_drops(items)) for name, items in rewards.items())
    else:
        rotations = (Rotation("", _parse_drops(rewards)),)
    return Mission(planet, node, str(info["gameMode"]), bool(info["isEvent"]), rotations)


def parse_mission_rewards(body: bytes) -> DropTable:
    """Interpreta o missionRewards.json do WFCD. Missões malformadas são ignoradas."""
    try:
        planets = json.loads(body)["missionRewards"]
        if not isinstance(planets, dict):
            raise TypeError
    except (ValueError, KeyError, TypeError) as exc:
        raise DropDataError("tabela de drops inesperada") from exc

    missions = []
    for planet, nodes in planets.items():
        if not isinstance(nodes, dict):
            continue
        for node, info in nodes.items():
            try:
                missions.append(_parse_mission(planet, node, info))
            except (KeyError, TypeError, ValueError):
                continue
    if not missions:
        raise DropDataError("tabela de drops inesperada")
    return DropTable(missions)


def default_cache_dir() -> Path:
    """Pasta de cache do overlay (dados públicos, nada do jogador)."""
    base = os.environ.get("LOCALAPPDATA")
    root = Path(base) if base else Path.home() / ".cache"
    return root / "wf-overlay" / "cache"


@dataclass(frozen=True)
class DropTableResult:
    """table é None quando não há dados; note é um aviso curto para o overlay."""

    table: DropTable | None
    note: str = ""


class DropTableLoader:
    """Carrega a tabela de drops usando o cache em disco sempre que possível.

    As chamadas bloqueiam: rode load() fora da thread da interface.
    """

    def __init__(
        self,
        cache_dir: Path,
        fetch: Callable[[str, float], bytes] = http_get,
        timeout_seconds: float = 15.0,
    ) -> None:
        self._cache_dir = cache_dir
        self._fetch = fetch
        self._timeout = timeout_seconds

    def load(self) -> DropTableResult:
        """Nunca levanta exceção: sem dados, devolve table=None e o motivo em note."""
        cached = self._read_cache()
        try:
            remote_hash = self._remote_hash()
        except (HttpError, DropDataError) as exc:
            if cached:
                return DropTableResult(cached[0], f"drops do cache ({exc})")
            return DropTableResult(None, f"sem tabela de drops ({exc})")

        if cached and cached[1] == remote_hash:
            return DropTableResult(cached[0])
        try:
            body = self._fetch(DATA_URL, self._timeout)
            table = parse_mission_rewards(body)
        except (HttpError, DropDataError) as exc:
            if cached:
                return DropTableResult(cached[0], f"drops do cache ({exc})")
            return DropTableResult(None, f"sem tabela de drops ({exc})")
        self._write_cache(body, remote_hash)
        return DropTableResult(table)

    def _remote_hash(self) -> str:
        try:
            value = json.loads(self._fetch(INFO_URL, self._timeout))["hash"]
        except (ValueError, KeyError, TypeError) as exc:
            raise DropDataError("resposta inesperada") from exc
        if not isinstance(value, str) or not value:
            raise DropDataError("resposta inesperada")
        return value

    def _read_cache(self) -> tuple[DropTable, str] | None:
        try:
            body = (self._cache_dir / CACHE_DATA).read_bytes()
            saved_hash = (self._cache_dir / CACHE_HASH).read_text(encoding="utf-8").strip()
            return parse_mission_rewards(body), saved_hash
        except (OSError, DropDataError):
            return None

    def _write_cache(self, body: bytes, remote_hash: str) -> None:
        """Grava o cache; falha de disco não impede o uso da tabela."""
        try:
            self._cache_dir.mkdir(parents=True, exist_ok=True)
            temp = self._cache_dir / (CACHE_DATA + ".tmp")
            temp.write_bytes(body)
            temp.replace(self._cache_dir / CACHE_DATA)
            (self._cache_dir / CACHE_HASH).write_text(remote_hash, encoding="utf-8")
        except OSError:
            pass
