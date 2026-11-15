"""Catálogo de buffs pronto, montado a partir dos dados do WFCD (warframe-items).

O HUD escreve o nome do arcano, do mod ou da habilidade que deu o buff. O WFCD
tem a descrição de cada um; daqui sai o atributo e, quando o efeito acumula
("Stacks up to 5x"), o bônus por stack. O catálogo vai junto com o programa
(core/data/buff_catalog.json, gerado por tools/build_buff_catalog.py) e entra
no cadastro do jogador pelo botão "Completar com o catálogo" da janela Buffs….
Nada é consultado na rede durante o jogo.
"""

from __future__ import annotations

import json
import re
from dataclasses import replace
from pathlib import Path

from core.buffs import Effect, _effect, _key

CATALOG_FILE = Path(__file__).parent / "data" / "buff_catalog.json"

# Tipos do WFCD sem buff no HUD da missão a pé.
SKIP_TYPES = {"Plexus Mod", "Archwing Mod", "K-Drive Mod", "Necramech Mod", "Arch-Gun Mod"}
_TIMED = re.compile(r"for \d+(?:\.\d+)?s|[Ss]tacks? up to")
_STACKS = re.compile(r"[Ss]tacks? up to (\d+)")
# "+30% Multishot", "+5 Energy Rate", "+0.24% Ability Strength"
_BONUS = re.compile(r"\+(\d+(?:\.\d+)?%?)\s+([A-Z][A-Za-z'-]*(?:\s+[A-Z][A-Za-z'-]*){0,3})")
# "60% increased critical chance", "increases weapon damage by 12%"
_INCREASED = re.compile(r"(\d+(?:\.\d+)?%)\s+increased\s+([a-z]+(?:\s+[a-z]+)?)", re.I)
_INCREASES = re.compile(r"increases?\s+([a-z]+(?:\s+[a-z]+)?)\s+by\s+(\d+(?:\.\d+)?%)", re.I)
# "gain 5 Energy/s", "Gain 65% ammo efficiency"
_GAIN = re.compile(r"\bgains?\s+(\d+(?:\.\d+)?%?)\s+([A-Za-z]+(?:\s+[a-z]+)?)", re.I)
_TAG = re.compile(r"<[^>]+>")
_STOP = {"For", "To", "And", "On", "While", "With", "Per", "When"}


def _clean(text: str) -> str:
    return _TAG.sub("", text.replace("\\n", "\n"))


def _attribute_words(words: str) -> str:
    kept = []
    for word in words.split():
        if word in _STOP:
            break
        kept.append(word)
    return " ".join(kept)


def parse_effect(description: str) -> Effect | None:
    """Atributo e bônus por stack de uma descrição do WFCD. None = não é buff temporário.

    "On Kill:\\n+30% Multishot for 20s. Stacks up to 5x." -> Multishot, 30% por stack.
    """
    text = _clean(description)
    if not _TIMED.search(text):
        return None
    # A parte que vale é a do gatilho (depois do "On Kill:"); a de antes é o bônus fixo do mod.
    part = text.split(":", 1)[1] if re.match(r"^\s*(On|While|When)\b[^:\n]*:", text) else text
    found = _BONUS.search(part)
    if found:
        amount, attribute = found[1], _attribute_words(found[2])
    else:
        increased = _INCREASED.search(part)
        increases = _INCREASES.search(part)
        gain = _GAIN.search(part)
        if increased:
            amount, attribute = increased[1], increased[2].title()
        elif increases:
            amount, attribute = increases[2], increases[1].title()
        elif gain:
            amount, attribute = gain[1], gain[2].title()
        else:
            return Effect()
    stacks = _STACKS.search(part)
    return Effect(attribute, None, amount if stacks else "", int(stacks[1]) if stacks else None)


def build_catalog(mods: list[dict], arcanes: list[dict], warframes: list[dict]) -> dict[str, Effect]:
    """Nome -> efeito, a partir dos JSON Mods, Arcanes e Warframes do warframe-items."""
    catalog: dict[str, Effect] = {}
    keys: set[str] = set()

    def add(name: str, effect: Effect) -> None:
        key = _key(name)
        if name and key not in keys:
            keys.add(key)
            catalog[name] = effect

    for item in [*arcanes, *mods]:
        if item.get("type") in SKIP_TYPES or not isinstance(item.get("name"), str):
            continue
        stats = (item.get("levelStats") or [{}])[-1].get("stats") or []
        # O bônus temporário costuma estar no último texto (o primeiro é o fixo do mod).
        for text in reversed([s for s in stats if isinstance(s, str)]):
            effect = parse_effect(text)
            if effect is not None:
                add(item["name"], effect)
                break
        else:
            if item in arcanes:  # arcano sempre tem ícone no HUD (ex.: Arcane Battery, "223")
                add(item["name"], Effect())
    for frame in warframes:
        for ability in frame.get("abilities") or []:
            name = ability.get("name")
            if isinstance(name, str):
                add(name, Effect())  # habilidade: o atributo varia demais para tirar do texto
    return catalog


def save_catalog(path: Path, catalog: dict[str, Effect]) -> None:
    data = {
        name: {
            "attribute": e.attribute,
            **({"per_stack": e.per_stack} if e.per_stack else {}),
            **({"max_stacks": e.max_stacks} if e.max_stacks else {}),
        }
        for name, e in sorted(catalog.items())
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=1, ensure_ascii=False), encoding="utf-8")


def load_catalog(path: Path = CATALOG_FILE) -> list[tuple[str, Effect]]:
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    rows = []
    for name, value in raw.items():
        effect = _effect(value) if isinstance(name, str) else None
        if effect is not None:
            rows.append((name, replace(effect, debuff=None)))
    return rows


def merge(rows: list[tuple[str, Effect]], catalog: list[tuple[str, Effect]]) -> tuple[list[tuple[str, Effect]], int]:
    """Cadastro do jogador + o que falta do catálogo. O que o jogador escreveu não muda
    (só ganha o teto de stacks, se não tinha)."""
    rows = with_limits(rows, catalog)
    have = {_key(name) for name, _ in rows}
    added = [(name, effect) for name, effect in catalog if _key(name) not in have]
    return rows + added, len(added)


def with_limits(rows: list[tuple[str, Effect]], catalog: list[tuple[str, Effect]] | None = None) -> list[tuple[str, Effect]]:
    """Completa o teto de stacks pelo catálogo (cadastros feitos antes dele não têm)."""
    limits = {_key(name): e.max_stacks for name, e in (load_catalog() if catalog is None else catalog) if e.max_stacks}
    return [
        (name, replace(effect, max_stacks=limits[_key(name)]) if not effect.max_stacks and _key(name) in limits else effect)
        for name, effect in rows
    ]
