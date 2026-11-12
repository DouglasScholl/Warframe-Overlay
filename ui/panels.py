"""Painéis do overlay: um por módulo do core. Só mostram dados já prontos."""

from __future__ import annotations

from core.drops import Drop
from core.market import ItemPrice
from core.riven import RivenGrade
from core.worldstate import BaroStatus, WorldCycle


class Panel:
    """Base dos painéis."""

    title: str = ""


class RivenPanel(Panel):
    """Mostra a nota do roll de riven."""

    title = "Riven"

    def update(self, grade: RivenGrade) -> None:
        raise NotImplementedError


class MarketPanel(Panel):
    """Mostra o menor preço de venda do item sob o cursor."""

    title = "Market"

    def update(self, price: ItemPrice) -> None:
        raise NotImplementedError


class WorldPanel(Panel):
    """Mostra os ciclos do mundo e o Baro Ki'Teer."""

    title = "Mundo"

    def update(self, cycles: list[WorldCycle], baro: BaroStatus) -> None:
        raise NotImplementedError


class DropsPanel(Panel):
    """Mostra os drops do mapa atual."""

    title = "Drops"

    def update(self, mission: str, drops: list[Drop]) -> None:
        raise NotImplementedError
