"""Drops do mapa atual: nome da missão (EE.log) + tabela de drops pública."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Drop:
    """Um item da tabela de drops e sua chance (0 a 1)."""

    item_name: str
    chance: float


class DropTable:
    """Consulta a tabela de drops por missão."""

    def drops_for(self, mission: str) -> list[Drop]:
        """Devolve os drops da missão informada."""
        raise NotImplementedError
