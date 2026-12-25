"""Avisos com hora: Baro chegou, anoiteceu em Cetus, abriu uma fenda do filtro.

Compara cada estado do mundo com o anterior e diz só o que acabou de acontecer.
Não consulta nada: usa a resposta que os painéis já recebem.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta

from core.fissures import Fissure, FissureFilter
from core.marks import Marks
from core.offers import Offer, wished
from core.wishes import granted
from core.worldstate import WorldState

# Avisos que se desligam nas configurações; o de fenda fica na janela do filtro.
NOTICES: dict[str, str] = {"baro": "Baro chegou", "cetus": "Noite em Cetus", "wish": "Item da lista de desejos"}
REWARD_TIME = timedelta(seconds=20)  # a tela de recompensa fecha antes disso
OFFER_TIME = timedelta(hours=1)  # quanto o aviso pode esperar a vez, se o fim não é um só
OFFER_NAMES = {"baro": "Baro", "varzia": "Varzia", "invasion": "invasão", "alert": "alerta"}


@dataclass(frozen=True)
class Notice:
    """Um aviso curto; depois de expires_at não interessa mais."""

    kind: str  # "baro", "cetus", "wish" ou "fissure"
    title: str
    detail: str
    starts_at: datetime
    expires_at: datetime
    timed: bool = True  # mostrar quanto falta (com várias fendas, cada uma tem o seu)


class NoticeWatcher:
    """Diz o que mudou desde a última vez. O que já valia ao abrir o overlay não é novidade.

    A lista de desejos é a exceção: com o Baro já lá, ainda dá tempo de comprar. Cada item é
    avisado uma vez por visita, invasão ou alerta. A Varzia fica um mês, então o aviso dela vai
    para as marcas, e reabrir o overlay não o repete.

    enabled, fissures e wishes podem ser trocados por outra thread: são lidos inteiros a cada
    update. rewards roda na thread da interface e só mexe no que é dela.
    """

    def __init__(
        self,
        enabled: dict[str, bool] | None = None,
        fissures: FissureFilter = FissureFilter(),
        wishes: tuple[str, ...] = (),
        marks: Marks | None = None,
    ) -> None:
        self.enabled = enabled or {}
        self.fissures = fissures
        self.wishes = wishes
        self._marks = marks or Marks()
        self._told: set[str] = set()  # ofertas já avisadas: tipo, visita e item
        self._rewards: frozenset[str] = frozenset()  # desejos já avisados nesta tela de recompensa
        self._baro_here: bool | None = None
        self._night: bool | None = None
        self._seen: dict[str, datetime] | None = None  # fendas já abertas -> quando fecham

    def update(self, state: WorldState, now: datetime) -> list[Notice]:
        found = [self._baro(state, now), self._offers(state, now), self._cetus(state, now)]
        return [n for n in found if n and self.enabled.get(n.kind, True)] + self._fissures(state, now)

    def rewards(self, names: list[str], now: datetime) -> list[Notice]:
        """Recompensas na tela agora; lista vazia = a tela fechou."""
        found = granted(names, self.wishes) if self.enabled.get("wish", True) else ()
        new = [name for name in found if name not in self._rewards]
        self._rewards = self._rewards | frozenset(found) if names else frozenset()
        if not new:
            return []
        title = new[0] if len(new) == 1 else f"{len(new)} itens da sua lista"
        detail = "da sua lista, nesta relíquia" if len(new) == 1 else f"Tem {', '.join(new)}"
        return [Notice("wish", title, detail, now, now + REWARD_TIME, timed=False)]

    def _baro(self, state: WorldState, now: datetime) -> Notice | None:
        baro = state.baro
        if baro is None:
            return None
        before, self._baro_here = self._baro_here, baro.is_active(now)
        if before is not False or not self._baro_here:
            return None
        return Notice("baro", "Baro chegou", baro.location, baro.arrives_at, baro.leaves_at)

    def _offers(self, state: WorldState, now: datetime) -> Notice | None:
        if not self.enabled.get("wish", True):
            return None
        new = []
        for name, offer in wished(state.all_offers(), self.wishes, now):
            key = f"{offer.kind}:{offer.id}:{name}"
            if key in self._told or key in self._marks:
                continue
            self._told.add(key)
            if offer.kind == "varzia" and offer.expires_at:
                self._marks.add(key, offer.expires_at, now)
            new.append((name, offer))
        return _wish_notice(new, now) if new else None

    def _cetus(self, state: WorldState, now: datetime) -> Notice | None:
        cycle = next((c for c in state.cycles if c.name == "Cetus" and c.expires_at > now), None)
        if cycle is None:
            return None
        before, self._night = self._night, cycle.state == "night"
        if before is not False or not self._night:
            return None
        return Notice("cetus", "Anoiteceu em Cetus", "a noite acaba em", cycle.started_at or now, cycle.expires_at)

    def _fissures(self, state: WorldState, now: datetime) -> list[Notice]:
        opened = [f for f in state.fissures if f.is_open(now)]
        first, seen = self._seen is None, self._seen or {}
        if not opened or (first and state.error):  # lista guardada: não diz o que abriu depois dela
            return []
        new = [f for f in opened if f.id not in seen]
        self._seen = {i: end for i, end in seen.items() if end > now} | {f.id: f.expires_at for f in new}
        wanted = [f for f in new if self.fissures.accepts(f)]
        return [_fissure_notice(wanted)] if wanted and self.fissures.notify and not first else []


def _capital(text: str) -> str:
    return text[:1].upper() + text[1:]


def _wish_notice(new: list[tuple[str, Offer]], now: datetime) -> Notice:
    """Um aviso só para tudo o que apareceu junto: dois do mesmo tipo se atropelariam na tela."""
    names = list(dict.fromkeys(name for name, _ in new))
    places = {offer.id: offer for _, offer in new}
    first = new[0][1]
    timed = len(places) == 1 and first.expires_at is not None
    start, end = (first.starts_at, first.expires_at) if timed else (now, now + OFFER_TIME)
    if len(names) == 1:
        if len(places) > 1:
            invasions = all(offer.kind == "invasion" for offer in places.values())
            detail = f"da sua lista, em {len(places)} {'invasões' if invasions else 'lugares'}"
        elif first.kind in ("invasion", "alert"):  # o lugar é comprido, e a estrela já diz que é da lista
            detail = _capital(first.where)
        else:
            detail = f"da sua lista, {first.where}"
        return Notice("wish", names[0], detail, start, end, timed)
    by_kind: dict[str, dict[str, None]] = {}
    for name, offer in new:
        by_kind.setdefault(offer.kind, {})[name] = None
    detail = "; ".join(f"{OFFER_NAMES[kind]}: {', '.join(found)}" for kind, found in by_kind.items())
    return Notice("wish", f"{len(names)} itens da sua lista", _capital(detail), start, end, timed)


def _fissure_notice(new: list[Fissure]) -> Notice:
    start, end = min(f.starts_at for f in new), max(f.expires_at for f in new)
    if len(new) == 1:
        return Notice("fissure", f"Abriu {new[0].name}", new[0].where, start, end)
    return Notice("fissure", f"Abriram {len(new)} fendas", "; ".join(f.name for f in new), start, end, timed=False)
