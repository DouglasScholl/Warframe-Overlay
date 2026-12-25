"""Fendas do Void: leitura da resposta do warframestat.us e o filtro do jogador."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime

TIERS = ("Lith", "Meso", "Neo", "Axi", "Requiem", "Omnia")
KINDS: dict[str, str] = {"normal": "Normal", "steel": "Steel Path", "storm": "Tempestade do Void"}
# Nomes do WFCD (missionTypes.json) e das respostas reais. Outro que a API mandar entra sozinho na janela.
MISSIONS = (
    "Alchemy", "Assault", "Capture", "Defense", "Disruption", "Excavation", "Extermination", "Interception",
    "Mobile Defense", "Rescue", "Sabotage", "Skirmish", "Spy", "Survival", "Void Cascade", "Void Flood", "Volatile",
)  # fmt: skip


@dataclass(frozen=True)
class Fissure:
    """Uma fenda. place fica vazio quando a API só sabe o código interno do nó."""

    id: str
    tier: str
    mission: str
    place: str
    starts_at: datetime
    expires_at: datetime
    hard: bool = False
    storm: bool = False

    @property
    def name(self) -> str:
        return f"{self.tier}, {self.mission}"

    @property
    def kind(self) -> str:
        return "storm" if self.storm else "steel" if self.hard else "normal"

    @property
    def where(self) -> str:
        """ "Ares (Mars), Steel Path": o lugar e o que muda na missão."""
        return ", ".join(t for t in (self.place, KINDS[self.kind] if self.kind != "normal" else "") if t)

    def is_open(self, now: datetime) -> bool:
        return self.starts_at <= now < self.expires_at


@dataclass(frozen=True)
class FissureFilter:
    """O que o jogador quer ver. Grupo vazio = qualquer um."""

    tiers: tuple[str, ...] = ()
    missions: tuple[str, ...] = ()
    kinds: tuple[str, ...] = ("normal",)
    notify: bool = False  # avisar quando abrir uma destas

    def accepts(self, fissure: Fissure) -> bool:
        return (
            (not self.tiers or fissure.tier in self.tiers)
            and (not self.missions or fissure.mission in self.missions)
            and (not self.kinds or fissure.kind in self.kinds)
        )


def _parse_fissure(data: object) -> Fissure:
    if not isinstance(data, dict):
        raise ValueError("fenda inválida")
    texts = [data.get(key) for key in ("id", "tier", "missionType", "node", "activation", "expiry")]
    if not all(isinstance(text, str) and text for text in texts):
        raise ValueError("fenda incompleta")
    ident, tier, mission, node, start, end = texts
    if "_" in mission:  # "Convoy_defense": nome interno, ainda sem tradução na API
        mission = mission.replace("_", " ").title()
    return Fissure(
        ident,
        tier,
        mission,
        node if "(" in node else "",  # "TauNode124" não é nome de lugar
        datetime.fromisoformat(start),
        datetime.fromisoformat(end),
        hard=data.get("isHard") is True,
        storm=data.get("isStorm") is True,
    )


def parse_fissures(data: object) -> tuple[Fissure, ...]:
    """Converte a lista "fissures" da API. Itens malformados são ignorados um a um."""
    found = []
    for entry in data if isinstance(data, list) else ():
        try:
            found.append(_parse_fissure(entry))
        except ValueError:
            continue
    return tuple(found)


def open_fissures(fissures: Iterable[Fissure], wanted: FissureFilter, now: datetime) -> list[Fissure]:
    """As abertas agora que passam no filtro; primeiro as que duram mais."""
    found = [f for f in fissures if f.is_open(now) and wanted.accepts(f)]
    return sorted(found, key=lambda f: f.expires_at, reverse=True)


def filter_from(raw: object) -> FissureFilter:
    """O filtro guardado no settings.json. Campo ausente ou de tipo errado fica com o padrão."""
    default = FissureFilter()
    if not isinstance(raw, dict):
        return default

    def names(key: str, known: Iterable[str] | None) -> tuple[str, ...]:
        value = raw.get(key)
        if not isinstance(value, list):
            return getattr(default, key)
        return tuple(v for v in value if isinstance(v, str) and (known is None or v in known))

    return FissureFilter(
        names("tiers", TIERS), names("missions", None), names("kinds", KINDS), raw.get("notify") is True
    )
