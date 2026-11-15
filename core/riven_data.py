"""Dados públicos para avaliar rivens: armas que aceitam riven e valores-base dos stats.

Fonte: api.warframestat.us (dados WFCD, extraídos dos arquivos públicos do jogo).
- /weapons: nome, categoria e tipo de cada arma. O campo `omegaAttenuation`
  (a antiga disposição, aposentada no Hotfix 44.1.3) só serve para saber se a
  arma aceita riven; o valor não é usado.
- /mods/search/riven: para cada tipo de riven, os stats possíveis, o valor-base
  por rank e o texto que o jogo usa para exibi-los (`locTag`).

Esses dados mudam pouco (armas novas a cada atualização), então ficam em cache
no disco por 24 horas.
"""

from __future__ import annotations

import difflib
import json
import os
import re
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from core.http import HttpError, http_get

WEAPONS_URL = (
    "https://api.warframestat.us/weapons?language=en"
    "&only=name,omegaAttenuation,type,category,productCategory"
)
MODS_URL = "https://api.warframestat.us/mods/search/riven?language=en&only=name,upgradeEntries"
CACHE_WEAPONS = "rivenWeapons.json"
CACHE_MODS = "rivenMods.json"
CACHE_MAX_AGE_SECONDS = 24 * 3600

# "|val|% <DT_FIRE_COLOR>Heat" -> unidade "%" e nome "Heat".
_TEMPLATE = re.compile(r"^\|\w+\|(?P<unit>[%s]?)\s*(?:<[^>]+>)?\s*(?P<name>.+)$")
_PARENTHETICAL = re.compile(r"\s*[(（].*$")
_NOT_ALNUM = re.compile(r"[^a-z0-9]+")


MIN_SUFFIX_LENGTH = 3  # o título é "<arma> <sufixo>": tem de sobrar um sufixo
SHORT_WEAPON_NAME = 3
MIN_STAT_PREFIX = 6


def _longest_prefix(key: str, names) -> str | None:
    """Maior nome conhecido que inicia a chave ("fireratex2for" -> "firerate").

    Cobre o caso em que o cursor esconde o parêntese e o resto da linha gruda
    no nome do stat.
    """
    found = [n for n in names if len(n) >= MIN_STAT_PREFIX and key.startswith(n)]
    return max(found, key=len) if found else None


SHORT_KEY = 4  # nomes lidos com até 4 letras ("zod") passam pelo palpite abaixo


def _short_guess(key: str, names) -> str | None:
    """Palpite para nome curto e corrompido pelo OCR ("zod" -> "zoom").

    Só aceita se exatamente um nome conhecido começa com as mesmas duas letras e
    é parecido o bastante; com dúvida, nada.
    """
    if not 2 < len(key) <= SHORT_KEY:
        return None
    found = [
        n for n in names
        if n[:2] == key[:2] and difflib.SequenceMatcher(None, key, n).ratio() >= 0.5
    ]
    return found[0] if len(found) == 1 else None


def normalize(text: str) -> str:
    """Só letras e dígitos, em minúsculas: o OCR come espaços e pontuação."""
    return _NOT_ALNUM.sub("", text.casefold())


class RivenDataError(Exception):
    """Dados de riven inutilizáveis. Mensagem curta, própria para o overlay."""


@dataclass(frozen=True)
class StatInfo:
    """Um stat possível em um tipo de riven.

    base: valor-base por rank, como vem do jogo (fração; pode ser negativo).
    name: nome exibido, sem o valor nem o ícone (ex.: "Critical Chance").
    unit: "%" , "s" ou "".
    buff_sign: sinal (+1 ou -1) com que o stat aparece quando é um bônus.
    """

    tag: str
    base: float
    name: str
    unit: str
    buff_sign: int

    @property
    def display_base(self) -> float:
        """Módulo do valor-base na unidade exibida (porcentagem ou valor puro)."""
        return abs(self.base) * (100 if self.unit == "%" else 1)


@dataclass(frozen=True)
class WeaponInfo:
    name: str
    riven_type: str


def riven_type_for(category: str, weapon_type: str, product_category: str = "") -> str | None:
    """Tipo de riven de uma arma, pelas categorias do WFCD. None = sem riven conhecido."""
    if product_category == "OperatorAmps":
        return None  # amps não têm riven
    if category == "Primary":
        return "Shotgun Riven Mod" if weapon_type == "Shotgun" else "Rifle Riven Mod"
    if category == "Secondary":
        return "Pistol Riven Mod"
    if category == "Melee":
        return "Zaw Riven Mod" if weapon_type == "Zaw Component" else "Melee Riven Mod"
    if category == "Arch-Gun":
        return "Archgun Riven Mod"
    return None


def _parse_stat(entry: dict) -> StatInfo:
    first = entry["upgradeValues"][0]
    match = _TEMPLATE.match(first["locTag"])
    if not match:
        raise ValueError("locTag inesperado")
    base = float(first["value"])
    if base == 0:
        raise ValueError("valor-base zero")
    sign = 1 if base > 0 else -1
    if first.get("reverseValueSymbol"):
        sign = -sign
    return StatInfo(str(entry["tag"]), base, match["name"].strip(), match["unit"], sign)


class RivenData:
    """Armas e stats indexados para consulta."""

    def __init__(
        self, weapons: dict[str, WeaponInfo], stats: dict[str, dict[str, StatInfo]]
    ) -> None:
        self._weapons = weapons
        self._stats = stats
        # Por tipo de riven: nome exibido (e variante sem parênteses) -> stat.
        self._names: dict[str, dict[str, StatInfo]] = {}
        self._all_names: set[str] = set()
        for riven_type, by_tag in stats.items():
            names: dict[str, StatInfo] = {}
            for stat in by_tag.values():
                names.setdefault(normalize(stat.name), stat)
                names.setdefault(normalize(_PARENTHETICAL.sub("", stat.name)), stat)
            self._names[riven_type] = names
            self._all_names.update(names)
        self._weapon_keys = sorted(
            ((normalize(w.name), w) for w in weapons.values()), key=lambda kv: -len(kv[0])
        )

    def weapon_names(self) -> list[str]:
        return sorted(w.name for w in self._weapons.values())

    def find_weapon(self, name: str) -> WeaponInfo | None:
        return self._weapons.get(" ".join(name.split()).casefold())

    def stats_for(self, riven_type: str) -> dict[str, StatInfo]:
        return self._stats.get(riven_type, {})

    def find_weapon_prefix(self, text: str) -> WeaponInfo | None:
        """Arma cujo nome inicia o texto (título do card: "Torid Acri-cronicron").

        Fica com o nome mais longo e exige que sobre texto depois dele (o
        sufixo do riven).
        """
        key = normalize(text)
        words = text.split()
        first_word = normalize(words[0]) if words else ""
        for name, weapon in self._weapon_keys:
            if not key.startswith(name) or len(key) - len(name) < MIN_SUFFIX_LENGTH:
                continue
            # Nomes curtos ("Bo") só valem como palavra inteira; senão casariam
            # com qualquer texto que comece igual ("Bows)").
            if len(name) <= SHORT_WEAPON_NAME and first_word != name:
                continue
            return weapon
        return None

    def find_stat(self, riven_type: str, text: str, cutoff: float = 0.8) -> StatInfo | None:
        """Acha o stat pelo nome exibido, tolerando erros de OCR (espaços
        comidos, letras trocadas, texto cortado depois de um parêntese)."""
        names = self._names.get(riven_type, {})
        for key in (normalize(text), normalize(_PARENTHETICAL.sub("", text))):
            if key in names:
                return names[key]
        key = normalize(_PARENTHETICAL.sub("", text))
        close = difflib.get_close_matches(key, names.keys(), n=1, cutoff=cutoff)
        if close:
            return names[close[0]]
        prefix = _longest_prefix(key, names.keys()) or _short_guess(key, names.keys())
        return names[prefix] if prefix else None

    def is_stat_name(self, text: str, cutoff: float = 0.8) -> bool:
        """Diz se o texto parece o nome de um stat de qualquer tipo de riven."""
        key = normalize(_PARENTHETICAL.sub("", text))
        if not key:
            return False
        return (
            key in self._all_names
            or bool(difflib.get_close_matches(key, self._all_names, n=1, cutoff=cutoff))
            or _longest_prefix(key, self._all_names) is not None
            or _short_guess(key, self._all_names) is not None
        )


def parse_riven_data(weapons_body: bytes, mods_body: bytes) -> RivenData:
    """Interpreta as duas respostas da API. Itens malformados são ignorados."""
    try:
        raw_weapons = json.loads(weapons_body)
        raw_mods = json.loads(mods_body)
    except ValueError as exc:
        raise RivenDataError("dados de riven inesperados") from exc
    if not isinstance(raw_weapons, list) or not isinstance(raw_mods, list):
        raise RivenDataError("dados de riven inesperados")

    stats: dict[str, dict[str, StatInfo]] = {}
    for mod in raw_mods:
        if not isinstance(mod, dict) or not mod.get("upgradeEntries"):
            continue  # as variantes "Raw" (riven velado) vêm sem tabela
        by_tag: dict[str, StatInfo] = {}
        for entry in mod["upgradeEntries"]:
            try:
                stat = _parse_stat(entry)
            except (KeyError, IndexError, TypeError, ValueError):
                continue
            by_tag[stat.tag] = stat
        if by_tag:
            stats[str(mod.get("name"))] = by_tag

    weapons: dict[str, WeaponInfo] = {}
    for item in raw_weapons:
        try:
            riven_type = riven_type_for(
                item["category"], item["type"], str(item.get("productCategory", ""))
            )
            if riven_type is None or riven_type not in stats:
                continue
            if item["omegaAttenuation"] is None:
                continue  # sem esse campo a arma não aceita riven
            info = WeaponInfo(str(item["name"]), riven_type)
        except (KeyError, TypeError, ValueError):
            continue
        weapons.setdefault(info.name.casefold(), info)

    if not weapons or not stats:
        raise RivenDataError("dados de riven inesperados")
    return RivenData(weapons, stats)


@dataclass(frozen=True)
class RivenDataResult:
    """data é None quando não há dados; note é um aviso curto para o overlay."""

    data: RivenData | None
    note: str = ""


class RivenDataLoader:
    """Carrega os dados de riven, com cache em disco de 24 horas.

    As chamadas bloqueiam: rode load() fora da thread da interface.
    """

    def __init__(
        self,
        cache_dir: Path,
        fetch: Callable[[str, float], bytes] = http_get,
        timeout_seconds: float = 15.0,
        now: Callable[[], float] = time.time,
    ) -> None:
        self._cache_dir = cache_dir
        self._fetch = fetch
        self._timeout = timeout_seconds
        self._now = now

    def load(self) -> RivenDataResult:
        """Nunca levanta exceção: sem dados, devolve data=None e o motivo em note."""
        cached, age = self._read_cache()
        if cached and age < CACHE_MAX_AGE_SECONDS:
            return RivenDataResult(cached)
        try:
            weapons_body = self._fetch(WEAPONS_URL, self._timeout)
            mods_body = self._fetch(MODS_URL, self._timeout)
            data = parse_riven_data(weapons_body, mods_body)
        except (HttpError, RivenDataError) as exc:
            if cached:
                return RivenDataResult(cached, f"dados de riven do cache ({exc})")
            return RivenDataResult(None, f"sem dados de riven ({exc})")
        self._write_cache(weapons_body, mods_body)
        return RivenDataResult(data)

    def _read_cache(self) -> tuple[RivenData | None, float]:
        weapons_path = self._cache_dir / CACHE_WEAPONS
        mods_path = self._cache_dir / CACHE_MODS
        try:
            data = parse_riven_data(weapons_path.read_bytes(), mods_path.read_bytes())
            oldest = min(os.path.getmtime(weapons_path), os.path.getmtime(mods_path))
            return data, self._now() - oldest
        except (OSError, RivenDataError):
            return None, float("inf")

    def _write_cache(self, weapons_body: bytes, mods_body: bytes) -> None:
        """Grava o cache; falha de disco não impede o uso dos dados."""
        try:
            self._cache_dir.mkdir(parents=True, exist_ok=True)
            for name, body in ((CACHE_WEAPONS, weapons_body), (CACHE_MODS, mods_body)):
                temp = self._cache_dir / (name + ".tmp")
                temp.write_bytes(body)
                temp.replace(self._cache_dir / name)
        except OSError:
            pass
