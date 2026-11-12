"""Sinais Qt por onde a interface recebe dados já prontos do core."""

from __future__ import annotations

from PySide6.QtCore import QObject, Signal


class OverlaySignals(QObject):
    """Único canal de entrada de dados da UI. Emita None para limpar um painel."""

    riven_changed = Signal(object)  # RivenGrade | None
    riven_note_changed = Signal(str)  # aviso curto do riven; "" limpa
    price_changed = Signal(object)  # ItemPrice | None
    price_note_changed = Signal(str)  # aviso curto do preço; "" limpa
    drops_changed = Signal(object)  # Mission | None
    drops_note_changed = Signal(str)  # aviso curto de mapa/drops; "" limpa
    cycles_changed = Signal(list)  # list[WorldCycle]
    baro_changed = Signal(object)  # BaroStatus | None
    world_note_changed = Signal(str)  # aviso curto de ciclos/Baro; "" limpa
