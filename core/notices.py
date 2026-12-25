"""Avisos com hora: Baro chegou, anoiteceu em Cetus, abriu uma fenda do filtro.

Compara cada estado do mundo com o anterior e diz só o que acabou de acontecer.
Não consulta nada: usa a resposta que os painéis já recebem.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from core.fissures import Fissure, FissureFilter
from core.worldstate import WorldState

# Avisos que se desligam nas configurações; o de fenda fica na janela do filtro.
NOTICES: dict[str, str] = {"baro": "Baro chegou", "cetus": "Noite em Cetus"}


@dataclass(frozen=True)
class Notice:
    """Um aviso curto; depois de expires_at não interessa mais."""

    kind: str  # "baro", "cetus" ou "fissure"
    title: str
    detail: str
    starts_at: datetime
    expires_at: datetime
    timed: bool = True  # mostrar quanto falta (com várias fendas, cada uma tem o seu)


class NoticeWatcher:
    """Diz o que mudou desde a última vez. O que já valia ao abrir o overlay não é novidade.

    enabled e fissures podem ser trocados por outra thread: são lidos inteiros a cada update.
    """

    def __init__(self, enabled: dict[str, bool] | None = None, fissures: FissureFilter = FissureFilter()) -> None:
        self.enabled = enabled or {}
        self.fissures = fissures
        self._baro_here: bool | None = None
        self._night: bool | None = None
        self._seen: dict[str, datetime] | None = None  # fendas já abertas -> quando fecham

    def update(self, state: WorldState, now: datetime) -> list[Notice]:
        found = [self._baro(state, now), self._cetus(state, now)]
        return [n for n in found if n and self.enabled.get(n.kind, True)] + self._fissures(state, now)

    def _baro(self, state: WorldState, now: datetime) -> Notice | None:
        baro = state.baro
        if baro is None:
            return None
        before, self._baro_here = self._baro_here, baro.is_active(now)
        if before is not False or not self._baro_here:
            return None
        return Notice("baro", "Baro chegou", baro.location, baro.arrives_at, baro.leaves_at)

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
        if not opened:
            return []
        first, seen = self._seen is None, self._seen or {}
        new = [f for f in opened if f.id not in seen]
        self._seen = {i: end for i, end in seen.items() if end > now} | {f.id: f.expires_at for f in new}
        wanted = [f for f in new if self.fissures.accepts(f)]
        return [_fissure_notice(wanted)] if wanted and self.fissures.notify and not first else []


def _fissure_notice(new: list[Fissure]) -> Notice:
    start, end = min(f.starts_at for f in new), max(f.expires_at for f in new)
    if len(new) == 1:
        return Notice("fissure", f"Abriu {new[0].name}", new[0].where, start, end)
    return Notice("fissure", f"Abriram {len(new)} fendas", "; ".join(f.name for f in new), start, end, timed=False)
