"""Painéis do overlay: um por módulo. Só mostram dados já prontos."""

from __future__ import annotations

from datetime import UTC, datetime

from PySide6.QtCore import Qt, Slot
from PySide6.QtWidgets import QFrame, QLabel, QVBoxLayout, QWidget

from core.drops import Mission
from core.market import ItemPrice
from core.riven import RivenGrade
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


def format_riven(grade: RivenGrade) -> str:
    """Texto do painel: nota geral e, por stat, valor, nota e range possível."""
    rank = f"rank {grade.rank}" + (" (deduzido)" if grade.rank_inferred else "")
    approx = "" if grade.disposition_matches else "~"
    lines = [f"{grade.weapon} · {rank} · nota {approx}{grade.overall:.0f}"]
    if not grade.disposition_matches:
        lines.append(
            f"⚠ disposição oficial {grade.disposition:g} não bate com o card;"
            f" usei {grade.used_disposition:.2f} (nota aproximada)"
        )
    for stat in grade.stats:
        kind = "maldição" if stat.is_curse else "bônus"
        digits = 2 if stat.high < 1 else 1
        lines.append(
            f"{stat.value:+g}{stat.unit} {stat.name}: {stat.grade:.0f}"
            f"  ({kind}, {stat.low:.{digits}f} a {stat.high:.{digits}f})"
        )
    return "\n".join(lines)


class RivenPanel(Panel):
    """Nota do roll de riven."""

    title = "Riven"

    @Slot(object)
    def update_grade(self, grade: RivenGrade | None) -> None:
        self.set_text(format_riven(grade) if grade else "")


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


MAX_DROPS_PER_ROTATION = 6


def format_chance(chance: float) -> str:
    """Porcentagem sem zeros sobrando: 10 -> "10%", 7.69 -> "7.69%"."""
    return f"{chance:g}%"


def format_mission(mission: Mission) -> str:
    """Texto do painel: missão, modo e os drops mais prováveis de cada rotação."""
    lines = [f"{mission.label} · {mission.game_mode}"]
    for rotation in mission.rotations:
        if rotation.name:
            lines.append(f"Rotação {rotation.name}")
        if not rotation.drops:
            lines.append("  (sem recompensas)")
        for drop in rotation.drops[:MAX_DROPS_PER_ROTATION]:
            lines.append(f"  {drop.item_name}  {format_chance(drop.chance)}")
        hidden = len(rotation.drops) - MAX_DROPS_PER_ROTATION
        if hidden > 0:
            lines.append(f"  … +{hidden}")
    return "\n".join(lines)


class DropsPanel(Panel):
    """Drops do mapa atual."""

    title = "Mapa e drops"

    @Slot(object)
    def update_mission(self, mission: Mission | None) -> None:
        self.set_text(format_mission(mission) if mission else "")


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
