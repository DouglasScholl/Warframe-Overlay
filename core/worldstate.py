"""Ciclos do mundo e Baro Ki'Teer via warframestat.us (API pública).

Este stub não faz chamadas de rede. Os campos virão da resposta real da API.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class WorldCycle:
    """Estado de um ciclo (ex.: dia/noite) e quando ele muda."""

    name: str
    state: str
    expires_at: str


@dataclass(frozen=True)
class BaroStatus:
    """Situação do Baro Ki'Teer."""

    active: bool
    location: str
    changes_at: str


class WorldStateClient:
    """Consulta o estado do mundo com cache e tratamento de erro."""

    def cycles(self) -> list[WorldCycle]:
        """Devolve os ciclos do mundo."""
        raise NotImplementedError

    def baro(self) -> BaroStatus:
        """Devolve a situação do Baro."""
        raise NotImplementedError
