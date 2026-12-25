"""Codex: guia de itens, mods, relíquias, recursos, inimigos e missões.

Só dados públicos do WFCD: a ficha de cada item vem de api.warframestat.us
(descrição, receita, peças e onde cada uma cai); relíquias e recompensas de
missão vêm de drops.warframestat.us. A wiki em si não é consultada (regra 5); o
link dela vai junto para o jogador abrir no navegador, se quiser.

As chamadas bloqueiam: use CodexLookup (thread própria), nunca a thread da UI.
"""

from __future__ import annotations

import difflib
import json
import os
import queue
import re
import threading
import time
import urllib.parse
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from pathlib import Path

from core.drops import DropTable, Mission
from core.files import write_atomic
from core.http import HttpError, http_get
from core.item_names import ref_key
from core.market import ItemPrice, MarketClient
from core.resources import PlanetResources

INDEX_URL = "https://api.warframestat.us/items?language=en&only=name,category,type,systemName,imageName,uniqueName"
ITEM_URL = "https://api.warframestat.us/items/search/{query}?language=en"
RELICS_URL = "https://drops.warframestat.us/data/relics.json"
INDEX_CACHE = "codexIndex3.json"  # 3: com a imagem e o identificador interno de cada item
RELICS_CACHE = "relics.json"
CACHE_MAX_AGE_SECONDS = 7 * 24 * 3600

# Categorias que entram na busca. Skins, glifos, sigilos e afins ficam de fora.
CATEGORIES: dict[str, str] = {
    "Warframes": "Warframe",
    "Primary": "Primária",
    "Secondary": "Secundária",
    "Melee": "Corpo a corpo",
    "Arch-Gun": "Arch-gun",
    "Arch-Melee": "Arch-melee",
    "Archwing": "Archwing",
    "Sentinels": "Sentinela",
    "Pets": "Companheiro",
    "Mods": "Mod",
    "Arcanes": "Arcano",
    "Relics": "Relíquia",
    "Resources": "Recurso",
    "Misc": "Item",
    "Gear": "Equipamento",
    "Fish": "Peixe",
    "Enemy": "Inimigo",
    "Node": "Missão",
}
# O que relíquias, Baro, Varzia, invasões e alertas podem dar: só isso entra na lista de desejos.
WISHABLE = frozenset({
    "Warframes", "Primary", "Secondary", "Melee", "Arch-Gun", "Arch-Melee", "Archwing", "Sentinels", "Pets",
    "Mods", "Relics", "Resources", "Misc",
})
RELIC_STATES = ("Intact", "Exceptional", "Flawless", "Radiant")
TOP_SOURCES = 4
TOP_LIST = 8
_LOCATION = re.compile(r"\s*Location:\s*(.+)$", re.DOTALL)
_NOT_ALNUM = re.compile(r"[^a-z0-9]+")
_REFINEMENT = re.compile(r"\s*\((?:Intact|Exceptional|Flawless|Radiant)\)$")


class CodexError(Exception):
    """Falha ao obter dados. Mensagem curta, própria para a janela."""


def _normalize(text: str) -> str:
    return _NOT_ALNUM.sub("", text.casefold())


# --- índice (busca) ---


@dataclass(frozen=True)
class IndexEntry:
    """Uma linha da busca.

    name: nome exibido ("Neo C7 Relic", "Hydron (Sedna)").
    query: nome usado na API ("Neo C7 Intact", "Hydron").
    image: arquivo da imagem no WFCD ("BurstonPrime.png"), ou "".
    """

    name: str
    category: str
    query: str
    image: str = ""

    @property
    def kind(self) -> str:
        return CATEGORIES.get(self.category, self.category)


class CodexIndex:
    """names: identificador interno do jogo -> nome exibido."""

    def __init__(self, entries: list[IndexEntry], names: dict[str, str] | None = None) -> None:
        self.entries = tuple(entries)
        self.names = names or {}
        self._by_key: dict[str, IndexEntry] = {}
        for entry in entries:
            self._by_key.setdefault(_normalize(entry.name), entry)

    def __len__(self) -> int:
        return len(self.entries)

    def find(self, name: str) -> IndexEntry | None:
        return self._by_key.get(_normalize(name))

    def search(self, text: str, limit: int = 10) -> list[IndexEntry]:
        """Começo do nome primeiro, depois os mais curtos; sem acerto, os parecidos."""
        key = _normalize(text)
        if len(key) < 2:
            return []
        hits = [
            (not norm.startswith(key), len(norm), entry.name, entry)
            for norm, entry in self._by_key.items()
            if key in norm
        ]
        if not hits:
            close = difflib.get_close_matches(key, self._by_key, n=limit, cutoff=0.75)
            return [self._by_key[k] for k in close]
        hits.sort(key=lambda hit: hit[:3])
        return [hit[3] for hit in hits[:limit]]

    def resolve(self, name: str) -> IndexEntry | None:
        """Item do índice citado por um nome de drop.

        "Neo C7 Relic (Radiant)" -> a relíquia; "Nikana Prime Blade" -> a Nikana
        Prime (tirando palavras do fim); "750X Alloy Plate" -> Alloy Plate.
        """
        name = _REFINEMENT.sub("", name.strip())
        name = re.sub(r"^\d+X\s+", "", name)
        words = name.split()
        for size in range(len(words), 0, -1):
            entry = self.find(" ".join(words[:size]))
            if entry is not None and (size > 1 or len(words) == 1):
                return entry
        return None


def _image(item: dict) -> str:
    name = item.get("imageName")
    return name if isinstance(name, str) else ""


def parse_index(body: bytes) -> CodexIndex:
    """Interpreta a lista de itens (só nome, categoria, tipo e planeta)."""
    try:
        raw = json.loads(body)
        if not isinstance(raw, list):
            raise TypeError
    except (ValueError, TypeError) as exc:
        raise CodexError("lista de itens inesperada") from exc
    entries: list[IndexEntry] = []
    names: dict[str, str] = {}
    for item in raw:
        if not isinstance(item, dict):
            continue
        name, category, ref = item.get("name"), item.get("category"), item.get("uniqueName")
        if not isinstance(name, str):
            continue
        if isinstance(ref, str):  # até o que não entra na busca: a Varzia também vende enfeites
            names[ref_key(ref)] = f"{name.removesuffix(' Intact')} Relic" if category == "Relics" else name
        if category not in CATEGORIES:
            continue
        image = _image(item)
        if category == "Relics":
            if not name.endswith(" Intact"):
                continue  # uma entrada por relíquia, não uma por refinamento
            entries.append(IndexEntry(name.removesuffix(" Intact") + " Relic", category, name, image))
        elif category == "Node":
            planet = item.get("systemName")
            label = f"{name} ({planet})" if isinstance(planet, str) else name
            entries.append(IndexEntry(label, category, name, image))
        else:
            entries.append(IndexEntry(name, category, name, image))
    if not entries:
        raise CodexError("lista de itens inesperada")
    return CodexIndex(entries, names)


# --- relíquias ---


@dataclass(frozen=True)
class RelicReward:
    item_name: str
    rarity: str
    chances: dict[str, float]  # refinamento -> chance (%)


def parse_relics(body: bytes) -> dict[str, tuple[RelicReward, ...]]:
    """relics.json do WFCD -> "Neo C7 Relic" -> recompensas (com chance por refinamento)."""
    try:
        relics = json.loads(body)["relics"]
        if not isinstance(relics, list):
            raise TypeError
    except (ValueError, KeyError, TypeError) as exc:
        raise CodexError("lista de relíquias inesperada") from exc
    grouped: dict[str, dict[str, RelicReward]] = {}
    for relic in relics:
        try:
            name = f"{relic['tier']} {relic['relicName']} Relic"
            state = str(relic["state"])
            rewards = grouped.setdefault(name, {})
            for reward in relic["rewards"]:
                item = str(reward["itemName"])
                old = rewards.get(item)
                chances = dict(old.chances) if old else {}
                chances[state] = float(reward["chance"])
                # a raridade muda com o refinamento; vale a da relíquia intacta
                rarity = str(reward["rarity"]) if state == "Intact" or old is None else old.rarity
                rewards[item] = RelicReward(item, rarity, chances)
        except (KeyError, TypeError, ValueError):
            continue
    order = {"Common": 0, "Uncommon": 1, "Rare": 2}
    return {
        name: tuple(sorted(rewards.values(), key=lambda r: (order.get(r.rarity, 3), r.item_name)))
        for name, rewards in grouped.items()
    }


# --- ficha ---


@dataclass(frozen=True)
class Source:
    """Onde conseguir: lugar e chance (%), ou só o lugar."""

    place: str
    chance: float | None = None


@dataclass(frozen=True)
class Row:
    """Uma linha de seção: peça, recurso, recompensa, drop.

    link: nome de um item do índice para abrir ao clicar.
    """

    title: str
    tags: tuple[str, ...] = ()
    text: str = ""
    sources: tuple[Source, ...] = ()
    link: str | None = None
    image: str = ""  # arquivo da imagem no WFCD


@dataclass(frozen=True)
class Section:
    title: str
    rows: tuple[Row, ...]
    empty: str = ""  # texto quando não há linhas


@dataclass(frozen=True)
class CodexCard:
    name: str
    kind: str
    summary: str = ""
    facts: tuple[tuple[str, str], ...] = ()
    sections: tuple[Section, ...] = ()
    wiki_url: str | None = None
    market_name: str | None = None  # nome a procurar no warframe.market


@dataclass
class CodexContext:
    """Dados extras usados por algumas fichas. Qualquer um pode faltar."""

    index: CodexIndex | None = None
    relics: dict[str, tuple[RelicReward, ...]] | None = None
    drops: DropTable | None = None
    resources: PlanetResources | None = None
    _relic_missions: dict[str, list[tuple[Mission, str, float]]] | None = field(
        default=None, repr=False
    )

    def link(self, name: str) -> str | None:
        entry = self.index.resolve(name) if self.index else None
        return entry.name if entry else None

    def relic_missions(self, relic: str) -> list[tuple[Mission, str, float]]:
        """Missões em que a relíquia cai: (missão, rotação, chance), maior chance primeiro."""
        if self.drops is None:
            return []
        if self._relic_missions is None:
            found: dict[str, list[tuple[Mission, str, float]]] = {}
            for mission in self.drops.missions:
                for rotation in mission.rotations:
                    for drop in rotation.drops:
                        if drop.item_name.endswith(" Relic"):
                            found.setdefault(drop.item_name, []).append(
                                (mission, rotation.name, drop.chance)
                            )
            for entries in found.values():
                entries.sort(key=lambda e: (-e[2], e[0].label))
            self._relic_missions = found
        return self._relic_missions.get(relic, [])


def _fmt_int(value: object) -> str:
    return f"{int(value):,}".replace(",", ".") if isinstance(value, (int, float)) else "?"


def _fmt_time(seconds: object) -> str:
    if not isinstance(seconds, (int, float)) or seconds <= 0:
        return "na hora"
    minutes = int(seconds) // 60
    if minutes < 60:
        return f"{max(minutes, 1)} min"
    hours, minutes = divmod(minutes, 60)
    if hours < 24:
        return f"{hours}h" + (f" {minutes:02d}min" if minutes else "")
    days, hours = divmod(hours, 24)
    return f"{days}d" + (f" {hours}h" if hours else "")


def _fmt_chance(chance: float) -> str:
    return f"{chance:.2f}".rstrip("0").rstrip(".") + "%"


def split_location(description: str) -> tuple[str, str]:
    """ "Texto.\\n\\nLocation: Ceres, Saturn" -> ("Texto.", "Ceres, Saturn")."""
    match = _LOCATION.search(description)
    if not match:
        return description.strip(), ""
    return description[: match.start()].strip(), " ".join(match[1].split())


def _short(text: str, limit: int = 180) -> str:
    text = " ".join(text.split())
    return text if len(text) <= limit else text[: limit - 1].rsplit(" ", 1)[0] + "…"


def _sources(drops: object, limit: int = TOP_SOURCES) -> tuple[Source, ...]:
    """Melhores drops (maior chance), um por lugar."""
    if not isinstance(drops, list):
        return ()
    best: dict[str, float] = {}
    for drop in drops:
        if not isinstance(drop, dict) or not isinstance(drop.get("location"), str):
            continue
        chance = drop.get("chance")
        chance = float(chance) if isinstance(chance, (int, float)) else 0.0
        place = drop["location"]
        best[place] = max(best.get(place, 0.0), chance)
    ordered = sorted(best.items(), key=lambda item: (-item[1], item[0]))
    return tuple(Source(place, chance or None) for place, chance in ordered[:limit])


_PLACE = re.compile(
    r"^(?P<planet>[^/()]+)/(?P<node>[^()]+?) \((?P<mode>[^)]+)\)(?:, Rotation (?P<rot>\w+))?$"
)


def pretty_place(place: str) -> tuple[str, str | None]:
    """ "Ceres/Hapke (Spy), Rotation C" -> ("Hapke (Ceres) · Spy · rotação C", "Hapke (Ceres)").

    O segundo valor é o nome da missão, para virar link; None se não for missão.
    """
    match = _PLACE.match(place)
    if not match:
        return place, None
    mission = f"{match['node']} ({match['planet']})"
    text = f"{mission} · {match['mode']}"
    if match["rot"]:
        text += f" · rotação {match['rot']}"
    return text, mission


def _drop_rows(drops: object, ctx: CodexContext, skip: str = "") -> tuple[Row, ...]:
    rows = []
    for source in _sources(drops, TOP_LIST):
        if source.place == skip:
            continue
        text, mission = pretty_place(source.place)
        link = ctx.link(mission) if mission else ctx.link(source.place)
        rows.append(Row(text, (_fmt_chance(source.chance),) if source.chance else (), link=link))
    return tuple(rows)


def _yes_no(value: object) -> str:
    return "sim" if value else "não"


def _common_facts(item: dict) -> list[tuple[str, str]]:
    facts = []
    if isinstance(item.get("type"), str):
        facts.append(("Tipo", item["type"]))
    if isinstance(item.get("masteryReq"), int) and item["masteryReq"] > 0:
        facts.append(("Maestria", f"MR {item['masteryReq']}"))
    if item.get("vaulted") is True:
        facts.append(("Vaulted", "sim (relíquias fora das missões)"))
    return facts


def _craft_card(item: dict, kind: str, ctx: CodexContext) -> CodexCard:
    name = item["name"]
    summary, _ = split_location(str(item.get("description", "")))
    components = [c for c in item.get("components", []) if isinstance(c, dict)]
    parts_tradable = any(c.get("tradable") for c in components)
    facts = _common_facts(item)
    facts.append(
        ("Comercializável", "só as peças" if parts_tradable and not item.get("tradable") else _yes_no(item.get("tradable")))
    )
    facts.append(
        ("Fabricação", f"{_fmt_int(item.get('buildPrice'))} créditos · {_fmt_time(item.get('buildTime'))}")
    )
    if isinstance(item.get("bpCost"), (int, float)):
        facts.append(("Blueprint", f"Mercado do jogo, {_fmt_int(item['bpCost'])} créditos"))
    if isinstance(item.get("marketCost"), (int, float)):
        facts.append(("Pronto", f"Mercado do jogo, {_fmt_int(item['marketCost'])} platina"))

    def order(component: dict) -> tuple[int, str]:
        cname = component.get("name", "")
        if cname == "Blueprint":
            return (0, cname)
        return (1 if component.get("drops") or component.get("tradable") else 2, cname)

    rows = []
    for component in sorted(components, key=order):
        cname = str(component.get("name", "?"))
        count = component.get("itemCount", 1)
        tags = []
        if isinstance(count, int) and count > 1:
            tags.append(f"×{_fmt_int(count)}")
        if component.get("tradable"):
            tags.append("comercializável")
        if isinstance(component.get("ducats"), int):
            tags.append(f"{component['ducats']} ducats")
        text, location = split_location(str(component.get("description", "")))
        if summary and (text == summary or text.startswith(summary[:40])):
            text = ""  # a blueprint repete a descrição do item
        sources = list(_sources(component.get("drops")))
        if location and cname != "Blueprint":
            sources.append(Source(location))
        if cname == "Blueprint" and not sources and isinstance(item.get("bpCost"), (int, float)):
            sources.append(Source(f"Mercado do jogo ({_fmt_int(item['bpCost'])} créditos)"))
        is_part = bool(component.get("drops")) and not location
        link = None if is_part or cname == "Blueprint" else ctx.link(cname)
        rows.append(Row(cname, tuple(tags), _short(text), tuple(sources), link, _image(component)))
    section = Section("Como construir", tuple(rows), "Sem receita nos dados.")
    market = f"{name} Set" if parts_tradable and not item.get("tradable") else name
    return CodexCard(
        name,
        kind,
        _short(summary, 320),
        tuple(facts),
        (section,),
        item.get("wikiaUrl"),
        market if item.get("tradable") or parts_tradable else None,
    )


def _mod_card(item: dict, kind: str, ctx: CodexContext) -> CodexCard:
    facts = _common_facts(item)
    for label, key in (("Raridade", "rarity"), ("Polaridade", "polarity")):
        if isinstance(item.get(key), str):
            facts.append((label, item[key].capitalize()))
    if isinstance(item.get("baseDrain"), int):
        facts.append(("Custo", f"{item['baseDrain']} (rank 0)"))
    if isinstance(item.get("fusionLimit"), int):
        facts.append(("Rank máximo", str(item["fusionLimit"])))
    facts.append(("Comercializável", _yes_no(item.get("tradable"))))
    summary = str(item.get("description", "")).strip()
    levels = item.get("levelStats")
    if isinstance(levels, list) and levels and isinstance(levels[-1], dict):
        effect = "; ".join(str(s) for s in levels[-1].get("stats", []))
        if effect:
            summary = f"{summary} No rank máximo: {effect}".strip()
    section = Section("Onde conseguir", _drop_rows(item.get("drops"), ctx), "Sem drops conhecidos nos dados.")
    return CodexCard(
        item["name"], kind, _short(summary, 320), tuple(facts), (section,),
        item.get("wikiaUrl"), item["name"] if item.get("tradable") else None,
    )


def _relic_card(entry: IndexEntry, item: dict | None, ctx: CodexContext) -> CodexCard:
    name = entry.name
    rewards = (ctx.relics or {}).get(name, ())
    missions = ctx.relic_missions(name)
    facts = [("Era", name.split()[0]), ("Comercializável", "sim")]
    if ctx.drops is not None:
        facts.append(("Vaulted", "não" if missions else "sim (não cai em missões)"))
    rows = []
    for reward in rewards:
        intact, radiant = reward.chances.get("Intact"), reward.chances.get("Radiant")
        tags = [reward.rarity]
        if intact is not None:
            tags.append(_fmt_chance(intact) + (f" → {_fmt_chance(radiant)} radiant" if radiant else ""))
        rows.append(Row(reward.item_name, tuple(tags), link=ctx.link(reward.item_name)))
    where = tuple(
        Row(mission.label, (mission.game_mode, *((f"rotação {rot}",) if rot else ()), _fmt_chance(chance)),
            link=ctx.link(mission.label))
        for mission, rot, chance in missions[:TOP_LIST]
    )
    summary = str((item or {}).get("description", "")).strip()
    return CodexCard(
        name, entry.kind, summary, tuple(facts),
        (
            Section("Recompensas", tuple(rows), "Recompensas indisponíveis."),
            Section("Onde cai", where, "Não cai em missões (vaulted) ou sem dados."),
        ),
        None, name,
    )


def _node_card(entry: IndexEntry, item: dict, ctx: CodexContext) -> CodexCard:
    planet = str(item.get("systemName", ""))
    facts = [("Planeta", planet)] if planet else []
    low, high = item.get("minEnemyLevel"), item.get("maxEnemyLevel")
    if isinstance(low, int) and isinstance(high, int):
        facts.append(("Nível dos inimigos", f"{low}–{high}"))
    mission = ctx.drops.find(entry.name) if ctx.drops else None
    if mission is not None:
        facts.append(("Modo", mission.game_mode))
    sections = []
    resources = ctx.resources.for_place(planet) if ctx.resources and planet else []
    sections.append(
        Section(
            "Recursos do planeta",
            tuple(Row(r, link=ctx.link(r)) for r in resources),
            "Sem recursos conhecidos.",
        )
    )
    if mission is None:
        sections.append(Section("Recompensas", (), "Esta missão não tem tabela de recompensas."))
    else:
        for rotation in mission.rotations:
            title = f"Recompensas, rotação {rotation.name}" if rotation.name else "Recompensas"
            rows = tuple(
                Row(d.item_name, (d.rarity, _fmt_chance(d.chance)), link=ctx.link(d.item_name))
                for d in rotation.drops[:TOP_LIST]
            )
            sections.append(Section(title, rows))
    return CodexCard(entry.name, entry.kind, "", tuple(facts), tuple(sections))


def _enemy_card(item: dict, kind: str, ctx: CodexContext) -> CodexCard:
    facts = _common_facts(item)
    for label, key in (("Vida", "health"), ("Armadura", "armor"), ("Escudo", "shield")):
        if isinstance(item.get(key), (int, float)) and item[key] > 0:
            facts.append((label, _fmt_int(item[key])))
    rows = _drop_rows(item.get("drops"), ctx, skip=item["name"])
    return CodexCard(
        item["name"], kind, _short(str(item.get("description", "")), 320), tuple(facts),
        (Section("Drops", rows, "Sem drops conhecidos."),), item.get("wikiaUrl"),
    )


def _generic_card(item: dict, kind: str, ctx: CodexContext) -> CodexCard:
    summary, location = split_location(str(item.get("description", "")))
    facts = _common_facts(item)
    facts.append(("Comercializável", _yes_no(item.get("tradable"))))
    rows = []
    if location:
        rows.append(Row("Planetas", text=location))
    rows.extend(_drop_rows(item.get("drops"), ctx))
    return CodexCard(
        item["name"], kind, _short(summary, 320), tuple(facts),
        (Section("Onde conseguir", tuple(rows), "Sem fonte conhecida nos dados."),),
        item.get("wikiaUrl"), item["name"] if item.get("tradable") else None,
    )


def pick_item(items: object, entry: IndexEntry) -> dict | None:
    """O item certo entre os resultados da busca por nome.

    Homônimos (ex.: Serration comum e as versões de iniciante) são desempatados
    pela categoria, depois pelo maior rank e pela ficha mais completa.
    """
    if not isinstance(items, list):
        return None
    exact = [
        i for i in items
        if isinstance(i, dict) and str(i.get("name", "")).casefold() == entry.query.casefold()
    ]
    if not exact:
        return None
    exact.sort(
        key=lambda i: (
            i.get("category") != entry.category,
            -(i.get("fusionLimit") or 0),
            -len(i),
        )
    )
    return exact[0]


def build_card(entry: IndexEntry, item: dict | None, ctx: CodexContext) -> CodexCard:
    """Monta a ficha conforme o tipo do item."""
    if entry.category == "Relics":
        return _relic_card(entry, item, ctx)
    if item is None:
        raise CodexError("item não encontrado")
    if entry.category == "Node":
        return _node_card(entry, item, ctx)
    if entry.category in ("Mods", "Arcanes"):
        return _mod_card(item, entry.kind, ctx)
    if entry.category == "Enemy":
        return _enemy_card(item, entry.kind, ctx)
    if item.get("components") and entry.category not in ("Resources", "Misc"):
        return _craft_card(item, entry.kind, ctx)
    if item.get("components"):  # recurso fabricável (ex.: Orokin Cell)
        card = _generic_card(item, entry.kind, ctx)
        craft = _craft_card(item, entry.kind, ctx)
        recipe = Section("Também dá para fabricar", craft.sections[0].rows)
        return CodexCard(
            card.name, card.kind, card.summary,
            card.facts + tuple(f for f in craft.facts if f[0] == "Fabricação"),
            card.sections + (recipe,), card.wiki_url, card.market_name,
        )
    return _generic_card(item, entry.kind, ctx)


# --- acesso à rede, com cache ---


def _cached(
    path: Path, url: str, fetch: Callable[[str, float], bytes], timeout: float, now: float
) -> tuple[bytes | None, str]:
    """Corpo do cache em disco (até 7 dias) ou da rede. Nunca levanta exceção."""
    cached: bytes | None = None
    try:
        cached = path.read_bytes()
        if now - os.path.getmtime(path) < CACHE_MAX_AGE_SECONDS:
            return cached, ""
    except OSError:
        pass
    try:
        body = fetch(url, timeout)
    except HttpError as exc:
        return cached, (f"dados do cache ({exc})" if cached else str(exc))
    try:
        write_atomic(path, body)
    except OSError:
        pass
    return body, ""


@dataclass(frozen=True)
class CardResult:
    """price: menor venda no warframe.market, quando o item é comercializável."""

    entry: IndexEntry
    card: CodexCard | None
    error: str | None = None
    price: ItemPrice | None = None
    tax: int | None = None  # taxa de troca em créditos (warframe.market)


class CodexClient:
    """Índice, relíquias e fichas, com cache em disco (índice e relíquias) e em memória."""

    def __init__(
        self,
        cache_dir: Path,
        context: CodexContext | None = None,
        fetch: Callable[[str, float], bytes] = http_get,
        timeout_seconds: float = 15.0,
        now: Callable[[], float] = time.time,
    ) -> None:
        self._cache_dir = cache_dir
        self.context = context or CodexContext()
        self._fetch = fetch
        self._timeout = timeout_seconds
        self._now = now
        self._cards: dict[str, CardResult] = {}

    def load_index(self) -> tuple[CodexIndex | None, str]:
        body, note = _cached(
            self._cache_dir / INDEX_CACHE, INDEX_URL, self._fetch, self._timeout, self._now()
        )
        if body is None:
            return None, f"sem lista de itens ({note})"
        try:
            self.context.index = parse_index(body)
        except CodexError as exc:
            return None, str(exc)
        return self.context.index, note

    def _load_relics(self) -> None:
        if self.context.relics is not None:
            return
        body, _ = _cached(
            self._cache_dir / RELICS_CACHE, RELICS_URL, self._fetch, self._timeout, self._now()
        )
        try:
            self.context.relics = parse_relics(body) if body else {}
        except CodexError:
            self.context.relics = {}

    def card(self, entry: IndexEntry) -> CardResult:
        """Ficha do item. Não levanta exceção; resultados ficam em memória."""
        hit = self._cards.get(entry.name)
        if hit is not None:
            return hit
        try:
            if entry.category == "Relics":
                self._load_relics()
            url = ITEM_URL.format(query=urllib.parse.quote(entry.query))
            try:
                item = pick_item(json.loads(self._fetch(url, self._timeout)), entry)
            except ValueError as exc:
                raise CodexError("resposta inesperada") from exc
            result = CardResult(entry, build_card(entry, item, self.context))
        except (HttpError, CodexError) as exc:
            return CardResult(entry, None, str(exc))  # erro não fica em cache
        self._cards[entry.name] = result
        return result


class CodexLookup(threading.Thread):
    """Carrega o índice e atende pedidos de ficha numa thread própria.

    Pedidos acumulados são descartados: só o mais recente é atendido. Os
    callbacks rodam NESTA thread; para a interface, emita sinais Qt.
    prepare roda uma vez, antes de tudo (ex.: carregar drops e recursos).
    """

    def __init__(
        self,
        client: CodexClient,
        on_index: Callable[[CodexIndex | None, str], None],
        on_card: Callable[[CardResult], None],
        prepare: Callable[[CodexContext], None] | None = None,
        market: MarketClient | None = None,
    ) -> None:
        super().__init__(name="wf-overlay-codex", daemon=True)
        self._client = client
        self._market = market
        self._market_items = None
        self._on_index = on_index
        self._on_card = on_card
        self._prepare = prepare
        self._requests: queue.Queue[IndexEntry | None] = queue.Queue()

    def request(self, entry: IndexEntry) -> None:
        self._requests.put(entry)

    def stop(self) -> None:
        self._requests.put(None)

    def run(self) -> None:
        self._on_index(*self._client.load_index())
        if self._prepare is not None:
            self._prepare(self._client.context)
        while True:
            request = self._requests.get()
            while request is not None and not self._requests.empty():
                request = self._requests.get_nowait()
            if request is None:
                return
            self._on_card(self._with_price(self._client.card(request)))

    def _with_price(self, result: CardResult) -> CardResult:
        """Acrescenta o preço do market (mesmo cliente e limite de 3 req/s do resto)."""
        if self._market is None or result.card is None or not result.card.market_name:
            return result
        if self._market_items is None:
            self._market_items = self._market.load_items().items or False
        item = self._market_items.find(result.card.market_name) if self._market_items else None
        if item is None:
            return result
        return CardResult(
            result.entry,
            result.card,
            result.error,
            replace(self._market.lowest_sell(item), sales=self._market.sales(item)),
            self._market.trading_tax(item),
        )
