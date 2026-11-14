"""Painéis do overlay: um por módulo. Só mostram dados já prontos."""

from __future__ import annotations

import re
from datetime import UTC, datetime

from PySide6.QtCore import Qt, Slot
from PySide6.QtWidgets import QFrame, QLabel, QVBoxLayout, QWidget

from core.market import ItemPrice
from core.riven import RivenGrade
from ui.mission_loot import MissionLoot
from core.worldstate import BaroStatus, WorldCycle, time_left


PANEL_MAX_WIDTH = 270
_PARENTHETICAL = re.compile(r"\s*\(.*\)$")


class Panel(QFrame):
    """Caixa com título, texto e um aviso opcional. Oculta enquanto vazia."""

    title: str = ""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("panel")
        self._title = QLabel(self.title.upper())
        self._title.setObjectName("panelTitle")
        self._body = QLabel()
        self._body.setTextFormat(Qt.TextFormat.PlainText)
        self._body.setWordWrap(True)
        self.setMaximumWidth(PANEL_MAX_WIDTH)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 6, 10, 7)
        layout.setSpacing(2)
        layout.addWidget(self._title)
        layout.addWidget(self._body)
        self._text = ""
        self._note = ""
        self.hide()

    def text(self) -> str:
        """Texto exibido (conteúdo e, se houver, o aviso na última linha)."""
        return self._body.text()

    def set_text(self, text: str) -> None:
        self._text = text
        self._render()

    @Slot(str)
    def set_note(self, note: str) -> None:
        """Aviso curto (ex.: erro de API) mostrado abaixo do conteúdo."""
        self._note = note
        self._render()

    def _render(self) -> None:
        shown = "\n".join(part for part in (self._text, self._note) if part)
        self._body.setText(shown)
        self.setVisible(bool(shown))

    @Slot()
    def clear(self) -> None:
        self.set_text("")


def _stat_line(stat) -> str:
    """ "76 · +71.1% Fire Rate": a nota primeiro, depois o stat. Maldição leva ▾."""
    name = _PARENTHETICAL.sub("", stat.name)
    if not stat.unit and name.startswith("Damage to"):
        value = f"x{1 + stat.value:.2f}"  # como o jogo mostra stats de facção
    else:
        value = f"{stat.value:+g}{stat.unit}"
    return f"{stat.grade:.0f} · {value} {name}" + (" ▾" if stat.is_curse else "")


def _short_name(grade: RivenGrade) -> str:
    """Só o sufixo do riven ("Acri-cronicron"), quando o título foi lido."""
    if grade.title.casefold().startswith(grade.weapon.casefold() + " "):
        return grade.title[len(grade.weapon) + 1 :]
    return grade.name


def _rank_note(grade: RivenGrade) -> str:
    return "" if grade.rank == 8 else f" · rank {grade.rank}"


def format_riven(grade: RivenGrade) -> str:
    """Um card: nome e nota geral, depois a nota de cada stat."""
    header = f"{grade.name} · {grade.overall:.0f}{_rank_note(grade)}"
    return "\n".join([header, *(_stat_line(s) for s in grade.stats)])


def format_riven_comparison(first: RivenGrade, second: RivenGrade) -> str:
    """Dois cards na tela de reroll: aponta o melhor roll e resume os dois.

    O primeiro é o card em destaque (o selecionado, marcado com ▸).
    """
    if round(first.overall) == round(second.overall):
        verdict = "Empate"
    else:
        best = first if first.overall > second.overall else second
        verdict = f"Melhor: {_short_name(best)} (+{abs(first.overall - second.overall):.0f})"
    lines = [verdict]
    for mark, grade in (("▸ ", first), ("", second)):
        lines.append(f"{mark}{_short_name(grade)} · {grade.overall:.0f}{_rank_note(grade)}")
        lines.extend("   " + _stat_line(stat) for stat in grade.stats)
    return "\n".join(lines)


class RivenPanel(Panel):
    """Nota do roll de riven; com dois cards na tela, compara os dois."""

    title = "Riven"

    @Slot(list)
    def update_grades(self, grades: list[RivenGrade]) -> None:
        if not grades:
            self.clear()
        elif len(grades) == 1:
            self.set_text(format_riven(grades[0]))
        else:
            self.set_text(format_riven_comparison(grades[0], grades[1]))


class MarketPanel(Panel):
    """Menor preço de venda do item sob o cursor."""

    title = "Preço"

    @Slot(object)
    def update_price(self, price: ItemPrice | None) -> None:
        if price is None:
            self.clear()
        elif price.error:
            self.set_text(f"{price.item_name}: ⚠ {price.error}")
        elif price.lowest_sell is None:
            self.set_text(f"{price.item_name}: sem vendedores online")
        else:
            self.set_text(f"{price.item_name}: {price.lowest_sell}p")


def format_loot(loot: MissionLoot) -> str:
    """ "Yuvarium · Lua" e, embaixo, os recursos em uma linha corrida."""
    node = loot.label.split(" (")[0]
    lines = [f"{node} · {loot.planet}"]
    if loot.planet_resources:
        lines.append(" · ".join(loot.planet_resources))
    if loot.node_resources:
        lines.append("★ " + " · ".join(loot.node_resources))
    if len(lines) == 1:
        lines.append("sem recursos conhecidos")
    return "\n".join(lines)


class DropsPanel(Panel):
    """Recursos do mapa atual."""

    title = "Recursos"

    @Slot(object)
    def update_loot(self, loot: MissionLoot | None) -> None:
        self.set_text(format_loot(loot) if loot else "")


def _now() -> datetime:
    return datetime.now(UTC)


SHORT_CYCLE_NAMES = {"Orb Vallis": "Vallis", "Cambion Drift": "Cambion"}


class CyclesPanel(Panel):
    """Ciclos do mundo."""

    title = "Ciclos"

    @Slot(list)
    def update_cycles(self, cycles: list[WorldCycle]) -> None:
        now = _now()
        self.set_text(
            "\n".join(
                f"{SHORT_CYCLE_NAMES.get(c.name, c.name)} {c.state} · {time_left(c.expires_at, now)}"
                for c in cycles
            )
        )


class BaroPanel(Panel):
    """Baro Ki'Teer."""

    title = "Baro"

    @Slot(object)
    def update_baro(self, baro: BaroStatus | None) -> None:
        now = _now()
        if baro is None:
            self.clear()
        elif baro.is_active(now):
            lines = [f"{baro.location}", f"sai em {time_left(baro.leaves_at, now)}"]
            if baro.weapons:
                lines.append("Armas: " + ", ".join(baro.weapons))
            if baro.primed:
                short = (name.removeprefix("Primed ") for name in baro.primed)
                lines.append("Primed: " + ", ".join(short))
            self.set_text("\n".join(lines))
        else:
            self.set_text(f"{baro.location}\nchega em {time_left(baro.arrives_at, now)}")
