"""Em que tela do jogo o jogador está, pelo texto do cabeçalho."""

from __future__ import annotations

from enum import Enum

from core.riven_data import normalize


class Screen(Enum):
    OTHER = "outra"
    MODS = "mods"
    REWARDS = "recompensas"
    INVENTORY = "inventário"


def classify_header(text: str) -> Screen:
    """Tela atual pelo texto do cabeçalho, tolerando os erros vistos no OCR
    ("NVENTORY/MOOS", "JID FISSURE/REWARDS")."""
    key = normalize(text)
    if "fissure" in key or "rewards" in key:
        return Screen.REWARDS
    if any(mark in key for mark in ("mods", "m0ds", "moos", "mod5")):
        return Screen.MODS
    if "nventory" in key:
        return Screen.INVENTORY
    return Screen.OTHER
