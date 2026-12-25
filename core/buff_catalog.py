"""Catálogo de buffs pronto, montado a partir dos dados do WFCD (warframe-items).

O HUD escreve o nome do arcano, do mod ou da habilidade que deu o buff. O WFCD
tem a descrição de cada um; daqui sai o atributo e, quando o efeito acumula
("Stacks up to 5x"), o bônus por stack. Quando a descrição não diz um atributo,
vale o texto curto de tools/buff_notes.json, que também traz os buffs que o WFCD
não lista (status, passivas, evoluções Incarnon, decretos). O catálogo vai junto
com o programa (core/data/buff_catalog.json, gerado por
tools/build_buff_catalog.py) e entra no cadastro do jogador pelo botão "Trazer do
catálogo" da janela Meus buffs. Nada é consultado na rede durante o jogo.
"""

from __future__ import annotations

import json
import re
from dataclasses import replace
from pathlib import Path

from core.buffs import EFFECTS_FILE, Effect, _effect, _key, read_effects_table, save_effects

CATALOG_FILE = Path(__file__).parent / "data" / "buff_catalog.json"
EDITION_FILE = "catalogo.json"  # na pasta dos buffs: a última edição que o jogador recebeu

# Tipos do WFCD sem buff no HUD da missão a pé.
SKIP_TYPES = {"Plexus Mod", "Archwing Mod", "K-Drive Mod", "Necramech Mod", "Arch-Gun Mod"}
_TIMED = re.compile(r"for \d+(?:\.\d+)?s|[Ss]tacks? up to")
_STACKS = re.compile(r"[Ss]tacks? up to (\d+)(%?)")
# "+30% Multishot", "+5 Energy Rate", "+0.24% Ability Strength"
_BONUS = re.compile(r"\+(\d+(?:\.\d+)?%?)\s+([A-Z][A-Za-z'-]*(?:\s+[A-Z][A-Za-z'-]*){0,3})")
# "60% increased critical chance", "increases weapon damage by 12%"
_INCREASED = re.compile(r"(\d+(?:\.\d+)?%)\s+increased\s+([a-z]+(?:\s+[a-z]+)?)", re.I)
_INCREASES = re.compile(r"increases?\s+([a-z]+(?:\s+[a-z]+)?)\s+by\s+(\d+(?:\.\d+)?%)", re.I)
# "gain 5 Energy/s", "Gain 65% ammo efficiency"
_GAIN = re.compile(r"\bgains?\s+(\d+(?:\.\d+)?%?)\s+([A-Za-z]+(?:\s+[a-z]+)?)", re.I)
_TAG = re.compile(r"<[^>]+>")
_REVIVE = re.compile(r"\+\d+ Arcane Revive")  # todo arcano no rank máximo tem; não é o efeito do buff
_STOP = {"For", "To", "And", "On", "While", "With", "Per", "When"}


def _clean(text: str) -> str:
    return _REVIVE.sub("", _TAG.sub("", text.replace("\\n", "\n")))


def _attribute_words(words: str) -> str:
    kept = []
    for word in words.split():
        if word in _STOP:
            break
        kept.append(word)
    return " ".join(kept)


def _stack_limit(text: str, amount: str) -> int | None:
    """"Stacks up to 5x" -> 5. "Stacks up to 480%", a 12% cada -> 40."""
    found = _STACKS.search(text)
    if not found:
        return None
    if not found[2]:
        return int(found[1])
    each = float(amount.removesuffix("%")) if amount.endswith("%") else 0
    return round(int(found[1]) / each) if each else None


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
    limit = _stack_limit(part, amount)
    return Effect(attribute, None, amount if limit else "", limit)


# Atributo pelo texto quando não há "+N% Atributo": palavras que o jogo usa para o
# que um buff aumenta, na ordem em que aparecem. "damage" sozinho não conta (toda
# habilidade de ataque "deals damage"); só dano aumentado.
_KEYWORDS: tuple[tuple[str, str], ...] = (
    (r"immun\w* to status|status immunity", "Status Immunity"),
    (r"invulnerab", "Invulnerability"),
    (r"invisib", "Invisibility"),
    (r"reduc\w* (?:the )?damage|damage reduction|fortified against damage|damage resistance", "Damage Reduction"),
    (r"weapon damage", "Weapon Damage"),
    (r"melee damage", "Melee Damage"),
    (r"(?:increased?|bonus|boost\w*|amplif\w*) (?:\w+ ){0,2}damage", "Damage"),
    (r"critical chance", "Critical Chance"),
    (r"critical damage|critical multiplier", "Critical Damage"),
    (r"status chance", "Status Chance"),
    (r"multishot", "Multishot"),
    (r"fire rate", "Fire Rate"),
    (r"attack speed", "Attack Speed"),
    (r"reload speed", "Reload Speed"),
    (r"casting speed", "Casting Speed"),
    (r"ability strength", "Ability Strength"),
    (r"ability efficiency", "Ability Efficiency"),
    (r"ability duration", "Ability Duration"),
    (r"ability range", "Ability Range"),
    (r"(?<!per )\barmor\b(?! point)", "Armor"),
    (r"overshield", "Overshields"),
    (r"\bshields?\b", "Shields"),
    (r"health regen|heal", "Healing"),
    (r"\bhealth\b", "Health"),
    (r"maximum energy|max energy", "Max Energy"),
    (r"\benergy\b", "Energy"),
    (r"movement speed|sprint speed|\bspeed\b", "Speed"),
    (r"parkour", "Parkour Velocity"),
)


def keyword_attribute(description: str, limit: int = 2) -> str:
    """Até 2 atributos citados na descrição ("Armor, Attack Speed" no Warcry)."""
    text = _clean(description).lower()
    # O que a habilidade tira dos inimigos não é buff de quem usa.
    text = re.sub(r"strip\w* (?:\w+ ){0,2}armor|enemies'? armor", "", text)
    found = []
    for pattern, attribute in _KEYWORDS:
        match = re.search(pattern, text)
        if match:
            found.append((match.start(), attribute))
    names: list[str] = []
    for _, attribute in sorted(found):
        if attribute not in names and not any(attribute in n or n in attribute for n in names):
            names.append(attribute)
    return ", ".join(names[:limit])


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
                if not effect.attribute:
                    effect = replace(effect, attribute=keyword_attribute(text))
                add(item["name"], effect)
                break
        else:
            if item in arcanes:  # arcano sempre tem ícone no HUD (ex.: Arcane Battery, "223")
                add(item["name"], Effect(keyword_attribute(" ".join(s for s in stats if isinstance(s, str)))))
    for frame in warframes:
        for ability in frame.get("abilities") or []:
            name = ability.get("name")
            if isinstance(name, str):
                # Habilidade: o valor depende da força do warframe; o atributo sai das palavras.
                add(name, Effect(keyword_attribute(str(ability.get("description") or ""))))
    return catalog


def with_notes(catalog: dict[str, Effect], notes: dict[str, dict[str, str | list]]) -> dict[str, Effect]:
    """Catálogo com os textos curtos escritos à mão, por grupo: {"grupo": {"Nome": "o que faz"}}.

    Troca o atributo dos que já existem e acrescenta os que o WFCD não lista. Quando o
    efeito acumula: ["Attack Speed", "10%", 5] (atributo, bônus por stack, teto).
    """
    catalog = dict(catalog)
    names = {_key(name): name for name in catalog}
    for group in notes.values():
        for name, note in group.items():
            attribute, per_stack, limit = note if isinstance(note, list) else (note, "", None)
            known = catalog.get(names.get(_key(name), name), Effect())
            catalog[names.get(_key(name), name)] = replace(
                known, attribute=attribute, per_stack=per_stack or known.per_stack, max_stacks=limit or known.max_stacks,
            )
    return catalog


def old_attributes(path: Path = CATALOG_FILE) -> dict[str, set[str]]:
    """Chave do buff -> atributos que versões antigas do catálogo davam a ele."""
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return {_key(name): set(value["was"]) for name, value in raw.items() if isinstance(value, dict) and value.get("was")}


def editions(path: Path = CATALOG_FILE) -> dict[str, int]:
    """Chave do buff -> edição do catálogo em que ele entrou. 1 = a primeira."""
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return {_key(name): value.get("since", 1) for name, value in raw.items() if isinstance(value, dict)}


def save_catalog(path: Path, catalog: dict[str, Effect]) -> None:
    """Grava o catálogo. O atributo que mudou fica em "was", para corrigir quem já importou o antigo;
    o buff que entrou agora ganha a edição em "since", para chegar sozinho a quem atualizar."""
    born = editions(path)
    newest = max(born.values(), default=0) + 1
    before = {_key(name): effect.attribute for name, effect in load_catalog(path)}
    was = old_attributes(path)
    data = {}
    for name, e in sorted(catalog.items()):
        old = (was.get(_key(name), set()) | {before.get(_key(name), "")}) - {"", e.attribute}
        data[name] = {
            "attribute": e.attribute,
            **({"per_stack": e.per_stack} if e.per_stack else {}),
            **({"max_stacks": e.max_stacks} if e.max_stacks else {}),
            **({"was": sorted(old)} if old else {}),
            **({"since": since} if (since := born.get(_key(name), newest)) > 1 else {}),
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
    """Cadastro do jogador + o que falta do catálogo. O que o jogador escreveu não muda;
    campos que ele deixou vazios são preenchidos pelo catálogo."""
    rows = with_limits(rows, catalog)
    have = {_key(name) for name, _ in rows}
    added = [(name, effect) for name, effect in catalog if _key(name) not in have]
    return rows + added, len(added)


def with_limits(rows: list[tuple[str, Effect]], catalog: list[tuple[str, Effect]] | None = None) -> list[tuple[str, Effect]]:
    """Completa pelo catálogo só os campos vazios: atributo, bônus por stack e teto.

    Cadastros feitos antes de o catálogo ter esses dados ficam completos sem que
    o jogador perca o que escreveu. Atributo que veio de um catálogo antigo e foi
    corrigido depois conta como vazio.
    """
    outdated = old_attributes()
    known = {_key(name): e for name, e in (load_catalog() if catalog is None else catalog)}
    out = []
    for name, effect in rows:
        source = known.get(_key(name))
        if source is not None:
            effect = replace(
                effect,
                attribute=source.attribute if effect.attribute in outdated.get(_key(name), ()) else effect.attribute or source.attribute,
                per_stack=effect.per_stack or source.per_stack,
                max_stacks=effect.max_stacks or source.max_stacks,
            )
        out.append((name, effect))
    return out


# --- buffs novos entram sozinhos ---


def _edition_noted(folder: Path) -> int | None:
    try:
        value = json.loads((folder / EDITION_FILE).read_text(encoding="utf-8"))["edition"]
    except (OSError, ValueError, KeyError, TypeError):
        return None
    return value if isinstance(value, int) else None


def note_edition(folder: Path) -> None:
    """O jogador já recebeu o catálogo de hoje: o que ele apagar daqui em diante não volta sozinho."""
    newest = max(editions().values(), default=0)
    (folder / EDITION_FILE).write_text(json.dumps({"edition": newest}), encoding="utf-8")


def _edition_in(rows: list[tuple[str, Effect]], born: dict[str, int]) -> int | None:
    """Edição já trazida pelo botão antes de o overlay anotar isso: a mais nova da qual o
    cadastro tem ao menos metade dos nomes. None = lista feita à mão, sem o catálogo."""
    have = {_key(name) for name, _ in rows}
    for edition in sorted(set(born.values()), reverse=True):
        names = [key for key, since in born.items() if since == edition]
        if 2 * sum(key in have for key in names) >= len(names):
            return edition
    return None


def sync_catalog(folder: Path) -> int:
    """Põe no cadastro os buffs que entraram no catálogo desde a última vez e diz quantos foram.

    Instalação nova recebe o catálogo inteiro. O que o jogador apagou não volta, e
    lista curta feita à mão, cadastro esvaziado ou arquivo quebrado ficam como estão.
    """
    effects, catalog, born = folder / EFFECTS_FILE, load_catalog(), editions()
    rows = read_effects_table(effects)
    if not catalog or (effects.exists() and not rows):
        return 0
    last = _edition_noted(folder) if rows else 0
    if last is None:
        last = _edition_in(rows, born)
    if last is None:
        return 0
    merged, added = merge(rows, [(name, e) for name, e in catalog if born[_key(name)] > last])
    if added:
        save_effects(effects, merged)
    if _edition_noted(folder) != max(born.values()):
        note_edition(folder)
    return added
