"""Ciclos do mundo, Baro, fendas, ofertas e tarefas via warframestat.us (API pública).

Uma única requisição por atualização, com cache de 30 a 60 segundos, timeout e
erros traduzidos em mensagens curtas para o overlay. Falhas também ficam em
cache, para nunca insistir contra a API. Nenhum dado do jogador é enviado.

A última resposta boa fica em disco: com a API fora do ar, o overlay mostra o que
dela ainda vale, mesmo que tenha sido aberto depois da queda.

As chamadas bloqueiam: use WorldStatePoller (thread própria), nunca a thread da UI.
"""

from __future__ import annotations

import gzip
import json
import os
import threading
import time
import zlib
from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from pathlib import Path

from core.files import write_atomic
from core.fissures import Fissure, parse_fissures
from core.http import HttpError, http_get
from core.offers import Offer, parse_offers, real_name
from core.today import Task, parse_tasks

SITE = "warframestat.us"
API_URL = f"https://api.{SITE}/pc?language=en"
CACHE_FILE = "worldstate.json.gz"
MIN_TTL_SECONDS = 30.0
MAX_TTL_SECONDS = 60.0
UNDATED_LIFE = timedelta(hours=1)  # invasão não tem hora para acabar: quanto confiar numa resposta velha

# Chave no JSON da API -> nome exibido.
CYCLE_NAMES: dict[str, str] = {
    "earthCycle": "Earth",
    "cetusCycle": "Cetus",
    "vallisCycle": "Orb Vallis",
    "cambionCycle": "Cambion Drift",
    "zarimanCycle": "Zariman",
    "duviriCycle": "Duviri",
}


class WorldStateError(Exception):
    """Falha ao obter o estado do mundo. A mensagem é curta e vai para o overlay."""


@dataclass(frozen=True)
class WorldCycle:
    """Estado atual de um ciclo (ex.: Cetus em "night") e quando ele muda."""

    name: str
    state: str
    expires_at: datetime
    started_at: datetime | None = None


@dataclass(frozen=True)
class BaroStatus:
    """Próxima (ou atual) visita do Baro Ki'Teer."""

    location: str
    arrives_at: datetime
    leaves_at: datetime
    weapons: tuple[str, ...] = ()
    primed: tuple[str, ...] = ()
    items: tuple[str, ...] = ()  # tudo o que ele trouxe, inclusive o que o painel não lista

    def is_active(self, now: datetime) -> bool:
        return self.arrives_at <= now < self.leaves_at

    def offer(self) -> Offer:
        return Offer("baro", self.arrives_at.isoformat(), "com o Baro", self.items, self.arrives_at, self.leaves_at)


@dataclass(frozen=True)
class WorldState:
    """Resultado para o overlay.

    error: mensagem curta quando a última atualização falhou; nesse caso
        o resto é o que ainda vale dos últimos dados bons (ou vazio).
    updated_at: quando os dados exibidos foram obtidos.
    """

    cycles: tuple[WorldCycle, ...] = ()
    baro: BaroStatus | None = None
    error: str | None = None
    updated_at: datetime | None = None
    fissures: tuple[Fissure, ...] = ()
    offers: tuple[Offer, ...] = ()  # Varzia, invasões e alertas
    tasks: tuple[Task, ...] = ()  # sortie, Archon, Nightwave e Steel Path

    def all_offers(self) -> tuple[Offer, ...]:
        """Tudo o que dá para pegar, com o Baro na frente."""
        return (self.baro.offer(), *self.offers) if self.baro else self.offers


def time_left(until: datetime, now: datetime) -> str:
    """Tempo restante legível: "45s", "26m", "1h 05m", "2d 3h" ou "agora"."""
    seconds = int((until - now).total_seconds())
    if seconds <= 0:
        return "agora"
    if seconds < 60:
        return f"{seconds}s"
    minutes = seconds // 60
    if minutes < 60:
        return f"{minutes}m"
    hours, minutes = divmod(minutes, 60)
    if hours < 24:
        return f"{hours}h {minutes:02d}m"
    days, hours = divmod(hours, 24)
    return f"{days}d {hours}h"


def fraction_left(start: datetime | None, end: datetime, now: datetime) -> float | None:
    """Quanto falta do período, de 1 (começou agora) a 0. None se o início é desconhecido."""
    if start is None or end <= start:
        return None
    return min(max((end - now) / (end - start), 0.0), 1.0)


def _parse_time(value: object) -> datetime:
    if not isinstance(value, str):
        raise ValueError("data ausente")
    return datetime.fromisoformat(value)


def parse_cycle(name: str, data: object) -> WorldCycle:
    """Converte um objeto *Cycle da API. Usa "state", "expiry" e, se vier, "activation"."""
    if not isinstance(data, dict) or not isinstance(data.get("state"), str):
        raise ValueError("ciclo sem estado")
    try:
        started = _parse_time(data.get("activation"))
    except ValueError:
        started = None  # só o anel de tempo precisa dele
    return WorldCycle(name, data["state"], _parse_time(data.get("expiry")), started)


# Caminhos reais do inventário (2026-11-14):
#   arma:        /Lotus/StoreItems/Weapons/VoidTrader/PrismaGrakata
#   mod primed:  /Lotus/StoreItems/Upgrades/Mods/Warframe/Expert/AvatarPowerMaxModExpert
# Skins de arma ficam em /Upgrades/Skins/ e não entram.
_WEAPON_PATH = "/StoreItems/Weapons/"
_MOD_PATH = "/Upgrades/Mods/"
_PRIMED_DIR = "/Expert/"


def parse_baro_inventory(
    items: object, names: Mapping[str, str] = {}
) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """(armas, mods primed) do inventário do Baro; o resto é ignorado."""
    weapons: list[str] = []
    primed: list[str] = []
    for entry in items if isinstance(items, list) else ():
        if not isinstance(entry, dict):
            continue
        name, path = real_name(entry, "item", names), entry.get("uniqueName")
        if not isinstance(name, str) or not isinstance(path, str):
            continue
        if _WEAPON_PATH in path:
            weapons.append(name)
        elif _MOD_PATH in path and (_PRIMED_DIR in path or name.startswith("Primed ")):
            primed.append(name)
    return tuple(weapons), tuple(primed)


def parse_baro(data: object, names: Mapping[str, str] = {}) -> BaroStatus:
    """Converte o objeto voidTrader da API: local, chegada, saída e inventário."""
    if not isinstance(data, dict) or not isinstance(data.get("location"), str):
        raise ValueError("Baro sem local")
    inventory = data.get("inventory")
    weapons, primed = parse_baro_inventory(inventory, names)
    items = (real_name(entry, "item", names) for entry in inventory) if isinstance(inventory, list) else ()
    return BaroStatus(
        data["location"],
        _parse_time(data.get("activation")),
        _parse_time(data.get("expiry")),
        weapons,
        primed,
        tuple(name for name in items if name),
    )


def parse_worldstate(body: bytes, now: datetime, names: Mapping[str, str] = {}) -> WorldState:
    """Interpreta a resposta de /pc. Itens malformados são ignorados um a um.

    names: identificador interno -> nome que o jogo mostra (core/item_names.py).
    """
    try:
        data = json.loads(body)
    except ValueError as exc:
        raise WorldStateError("resposta inesperada") from exc
    if not isinstance(data, dict):
        raise WorldStateError("resposta inesperada")

    cycles = []
    for key, name in CYCLE_NAMES.items():
        try:
            cycles.append(parse_cycle(name, data.get(key)))
        except ValueError:
            continue
    try:
        baro = parse_baro(data.get("voidTrader"), names)
    except ValueError:
        baro = None
    if not cycles and baro is None:
        raise WorldStateError("resposta inesperada")
    return WorldState(
        tuple(cycles),
        baro,
        None,
        now,
        parse_fissures(data.get("fissures")),
        parse_offers(data, names),
        parse_tasks(data),
    )


def still_valid(state: WorldState, now: datetime) -> WorldState:
    """O que uma resposta antiga ainda pode afirmar em `now`: só o que não venceu."""
    fresh = state.updated_at is not None and now - state.updated_at < UNDATED_LIFE
    kept = replace(
        state,
        cycles=tuple(c for c in state.cycles if c.expires_at > now),
        baro=state.baro if state.baro and state.baro.leaves_at > now else None,
        fissures=tuple(f for f in state.fissures if f.expires_at > now),
        offers=tuple(o for o in state.offers if (o.expires_at > now if o.expires_at else fresh)),
        tasks=tuple(t for t in state.tasks if t.expires_at > now),
    )
    return kept if kept.cycles or kept.baro or kept.fissures or kept.offers or kept.tasks else WorldState()


def error_text(exc: Exception) -> str:
    """Motivo da falha para o jogador, dizendo quando o problema é do site e não dele."""
    status = getattr(exc, "status", None)
    if status is None:
        return str(exc)
    # Fora do ar, o site responde 404 no endereço de sempre (visto em 2026-12-25) ou 5xx.
    return f"{SITE} {'fora do ar' if status == 404 or status >= 500 else f'respondeu {status}'}, tentando de novo"


class WorldStateClient:
    """Consulta o estado do mundo com cache.

    Dentro do TTL, get() devolve o resultado guardado sem tocar na rede, mesmo
    que o último resultado tenha sido um erro. cache_dir: onde fica a última
    resposta boa; sem ele, ela dura só até fechar o overlay.
    """

    def __init__(
        self,
        fetch: Callable[[str, float], bytes] = http_get,
        ttl_seconds: float = 60.0,
        timeout_seconds: float = 5.0,
        monotonic: Callable[[], float] = time.monotonic,
        utcnow: Callable[[], datetime] = lambda: datetime.now(UTC),
        names: Callable[[], Mapping[str, str]] = dict,
        cache_dir: Path | None = None,
    ) -> None:
        if not MIN_TTL_SECONDS <= ttl_seconds <= MAX_TTL_SECONDS:
            raise ValueError("ttl_seconds deve ficar entre 30 e 60")
        if timeout_seconds <= 0:
            raise ValueError("timeout_seconds deve ser positivo")
        self.ttl_seconds = ttl_seconds
        self._fetch = fetch
        self._timeout = timeout_seconds
        self._monotonic = monotonic
        self._utcnow = utcnow
        self._names = names
        self._lock = threading.Lock()
        self._cached: WorldState | None = None
        self._cached_at = 0.0
        self._path = cache_dir / CACHE_FILE if cache_dir else None
        self._last_good: tuple[bytes, datetime] | None = None  # a resposta e quando ela chegou

    def get(self) -> WorldState:
        """Estado do mundo; nunca levanta exceção (erros vêm em .error)."""
        with self._lock:
            now = self._monotonic()
            if self._cached is not None and now - self._cached_at < self.ttl_seconds:
                return self._cached
            try:
                body = self._fetch(API_URL, self._timeout)
                state = parse_worldstate(body, self._utcnow(), self._names())
                self._save(body)
            except (WorldStateError, HttpError) as exc:
                state = replace(self._old(), error=error_text(exc))
            self._cached = state
            self._cached_at = self._monotonic()
            return state

    def _old(self) -> WorldState:
        """O que ainda vale da última resposta boa, desta vez ou da anterior em que o overlay abriu.

        Interpreta de novo a cada falha, porque os nomes dos itens podem ter chegado depois.
        """
        try:
            if self._last_good is None and self._path:
                saved = datetime.fromtimestamp(os.path.getmtime(self._path), UTC)
                self._last_good = gzip.decompress(self._path.read_bytes()), saved
            if self._last_good is None:
                return WorldState()
            body, at = self._last_good
            return still_valid(parse_worldstate(body, at, self._names()), self._utcnow())
        except (OSError, EOFError, zlib.error, WorldStateError):
            return WorldState()  # sem cache, ou estragado

    def _save(self, body: bytes) -> None:
        """Guarda a resposta; falha de disco não impede o uso."""
        self._last_good = body, self._utcnow()
        if self._path:
            try:
                write_atomic(self._path, gzip.compress(body, compresslevel=6))
            except OSError:
                pass


class WorldStatePoller(threading.Thread):
    """Atualiza o estado do mundo em uma thread própria, uma vez por TTL.

    on_update é chamado NA THREAD DO POLLER; para a interface, emita um sinal Qt.
    """

    def __init__(
        self, client: WorldStateClient, on_update: Callable[[WorldState], None]
    ) -> None:
        super().__init__(name="wf-overlay-worldstate", daemon=True)
        self._client = client
        self._on_update = on_update
        self._stop_event = threading.Event()

    def stop(self) -> None:
        self._stop_event.set()

    def run(self) -> None:
        while not self._stop_event.is_set():
            self._on_update(self._client.get())
            self._stop_event.wait(self._client.ttl_seconds)
