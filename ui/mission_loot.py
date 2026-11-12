"""Dado pronto para o painel de mapa: missão e recursos do planeta."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class MissionLoot:
    label: str  # "Yuvarium (Lua)"
    planet: str
    planet_resources: tuple[str, ...]
    node_resources: tuple[str, ...]  # recursos que só caem neste nó
