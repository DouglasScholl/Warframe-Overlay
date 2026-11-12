"""Painéis do overlay: um por módulo. Só mostram dados já prontos."""

from __future__ import annotations

from PySide6.QtCore import Qt, Slot
from PySide6.QtWidgets import QFrame, QLabel, QVBoxLayout, QWidget

from core.drops import Drop
from core.market import ItemPrice
from core.riven import RivenGrade
from core.worldstate import BaroStatus, WorldCycle


class Panel(QFrame):
    """Caixa com título e texto. Fica oculta enquanto não tem conteúdo."""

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
        self.hide()

    def text(self) -> str:
        return self._body.text()

    def set_text(self, text: str) -> None:
        self._body.setText(text)
        self.setVisible(bool(text))

    @Slot()
    def clear(self) -> None:
        self.set_text("")


class RivenPanel(Panel):
    """Nota do roll de riven."""

    title = "Riven"

    @Slot(object)
    def update_grade(self, grade: RivenGrade | None) -> None:
        self.set_text(grade.summary if grade else "")


class MarketPanel(Panel):
    """Menor preço de venda do item sob o cursor."""

    title = "Preço"

    @Slot(object)
    def update_price(self, price: ItemPrice | None) -> None:
        if price is None:
            self.clear()
        elif price.lowest_sell is None:
            self.set_text(f"{price.item_name}: sem ofertas")
        else:
            self.set_text(f"{price.item_name}: {price.lowest_sell}p")


class DropsPanel(Panel):
    """Drops do mapa atual."""

    title = "Mapa e drops"

    @Slot(str, list)
    def update_drops(self, mission: str, drops: list[Drop]) -> None:
        if not mission:
            self.clear()
            return
        lines = [mission] + [f"{d.item_name}  {d.chance:.1%}" for d in drops]
        self.set_text("\n".join(lines))


class CyclesPanel(Panel):
    """Ciclos do mundo."""

    title = "Ciclos"

    @Slot(list)
    def update_cycles(self, cycles: list[WorldCycle]) -> None:
        self.set_text("\n".join(f"{c.name}: {c.state} (até {c.expires_at})" for c in cycles))


class BaroPanel(Panel):
    """Baro Ki'Teer."""

    title = "Baro Ki'Teer"

    @Slot(object)
    def update_baro(self, baro: BaroStatus | None) -> None:
        if baro is None:
            self.clear()
        elif baro.active:
            self.set_text(f"Em {baro.location} até {baro.changes_at}")
        else:
            self.set_text(f"Chega em {baro.location}: {baro.changes_at}")
