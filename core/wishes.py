"""Lista de desejos: o jogador marca no Codex, e o overlay avisa onde o item aparece."""

from __future__ import annotations

import re
from collections.abc import Iterable


def _words(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", text.casefold().replace("'", ""))


def _grants(name: list[str], wish: list[str]) -> bool:
    """O próprio item, o blueprint dele ou, se for Prime, uma peça: é o que as relíquias dão."""
    if name[: len(wish)] != wish:
        return False
    rest = name[len(wish) :]
    return rest in ([], ["blueprint"]) or "prime" in wish


def granted(names: Iterable[str], wishes: tuple[str, ...]) -> tuple[str, ...]:
    """Os nomes que atendem a algum desejo, na ordem em que vieram e sem repetir."""
    wanted = [words for words in map(_words, wishes) if words]
    return tuple(name for name in dict.fromkeys(names) if any(_grants(_words(name), wish) for wish in wanted))
