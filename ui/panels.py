"""Painéis do overlay: um por módulo. Só mostram dados já prontos."""

from __future__ import annotations

from datetime import UTC, datetime

from PySide6.QtCore import Qt, Slot
from PySide6.QtWidgets import QFrame, QLabel, QVBoxLayout, QWidget

from core.market import ItemPrice
from core.riven import RivenGrade
from ui.mission_loot import MissionLoot
from core.worldstate import BaroStatus, WorldCycle, time_left


class Panel(QFrame):
    """Caixa com título, texto e um aviso opcional. Oculta enquanto vazia."""

    title: str = ""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("panel")
        self._title = QLabel(self.title)
        self._title.setObjectName("panelTitle")
        self._body = QLabel()
        self._body.setTextFormat(Qt.TextFormat.PlainText)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 8, 10, 8)
        layout.setSpacing(4)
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


def _stat_line(stat, with_range: bool) -> str:
    kind = "maldição" if stat.is_curse else "bônus"
    line = f"{stat.value:+g}{stat.unit} {stat.name}: {stat.grade:.0f}"
    if with_range:
        digits = 2 if stat.high < 1 else 1
        line += f"  ({kind}, {stat.low:.{digits}f} a {stat.high:.{digits}f})"
    elif stat.is_curse:
        line += "  (maldição)"
    return line


def _riven_header(grade: RivenGrade) -> str:
    rank = f"rank {grade.rank}" + (" (deduzido)" if grade.rank_inferred else "")
    return f"{grade.name} · {rank} · nota {grade.overall:.0f}"


def format_riven(grade: RivenGrade) -> str:
    """Um card: nota geral e, por stat, valor, nota e range possível."""
    return "\n".join([_riven_header(grade), *(_stat_line(s, True) for s in grade.stats)])


def format_riven_comparison(first: RivenGrade, second: RivenGrade) -> str:
    """Dois cards lado a lado na tela de reroll: mostra os dois e aponta o melhor roll.

    O primeiro é o card em destaque (o selecionado); o segundo, o outro.
    """
    if round(first.overall) == round(second.overall):
        verdict = "Empate nas notas"
    else:
        best = first if first.overall > second.overall else second
        diff = abs(first.overall - second.overall)
        verdict = f"Melhor roll: {best.name} (+{diff:.0f})"
    lines = [verdict]
    for label, grade in (("Selecionado", first), ("Outro", second)):
        lines.append(f"{label}: {_riven_header(grade)}")
        lines.extend("  " + _stat_line(stat, False) for stat in grade.stats)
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
    """Texto do painel: a missão e os recursos que caem no planeta."""
    lines = [loot.label]
    if loot.node_resources:
        lines.append("Só neste nó: " + ", ".join(loot.node_resources))
    if loot.planet_resources:
        lines.append(f"Recursos de {loot.planet}:")
        lines.extend(f"  {name}" for name in loot.planet_resources)
    elif not loot.node_resources:
        lines.append(f"Sem recursos conhecidos para {loot.planet}")
    return "\n".join(lines)


class DropsPanel(Panel):
    """Recursos do mapa atual."""

    title = "Mapa e recursos"

    @Slot(object)
    def update_loot(self, loot: MissionLoot | None) -> None:
        self.set_text(format_loot(loot) if loot else "")


def _now() -> datetime:
    return datetime.now(UTC)


class CyclesPanel(Panel):
    """Ciclos do mundo."""

    title = "Ciclos"

    @Slot(list)
    def update_cycles(self, cycles: list[WorldCycle]) -> None:
        now = _now()
        self.set_text(
            "\n".join(f"{c.name}: {c.state} · {time_left(c.expires_at, now)}" for c in cycles)
        )


class BaroPanel(Panel):
    """Baro Ki'Teer."""

    title = "Baro Ki'Teer"

    @Slot(object)
    def update_baro(self, baro: BaroStatus | None) -> None:
        now = _now()
        if baro is None:
            self.clear()
        elif baro.is_active(now):
            self.set_text(f"{baro.location} · sai em {time_left(baro.leaves_at, now)}")
        else:
            self.set_text(f"{baro.location} · chega em {time_left(baro.arrives_at, now)}")
