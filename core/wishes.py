"""Lista de desejos: o jogador marca no Codex, e o overlay avisa onde o item aparece."""

from __future__ import annotations

import re
from collections.abc import Iterable


# Peças soltas das armas que não são Prime (nomes do warframe.market), como a "Sheev Blade" das invasões.
PARTS = frozenset({
    "blueprint", "barrel", "barrels", "receiver", "receivers", "stock", "blade", "handle", "hilt", "heatsink",
    "grip", "guard", "disc", "link", "motor", "limbs", "gauntlet", "head", "rivet", "chassis", "systems",
})
BUILT = frozenset({"prime", "vandal", "wraith"})  # versões que só se montam com as próprias peças


def _words(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", text.casefold().replace("'", ""))


def _grants(name: list[str], wish: list[str]) -> bool:
    """O próprio item, o blueprint ou uma peça dele: é o que relíquias e invasões dão."""
    if name[: len(wish)] != wish:
        return False
    rest = name[len(wish) :]
    return not rest or (len(rest) == 1 and rest[0] in PARTS) or not BUILT.isdisjoint(wish)


def granted(names: Iterable[str], wishes: tuple[str, ...]) -> tuple[str, ...]:
    """Os nomes que atendem a algum desejo, na ordem em que vieram e sem repetir."""
    wanted = [words for words in map(_words, wishes) if words]
    return tuple(name for name in dict.fromkeys(names) if any(_grants(_words(name), wish) for wish in wanted))
