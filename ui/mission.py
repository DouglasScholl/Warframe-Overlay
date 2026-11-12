"""Mapa atual: junta a missão (EE.log ou escolha manual) com os recursos do planeta.

Este módulo não lê arquivo nem rede: recebe tudo pronto por sinais Qt, vindos
das threads do core, e repassa ao painel de drops.
"""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import QObject, Signal, Slot
from PySide6.QtWidgets import QInputDialog

from core.drops import DropTable, DropTableResult
from core.resources import PlanetResources, ResourcesResult, split_mission
from core.eelog import LogStatus
from ui.mission_loot import MissionLoot
from ui.signals import OverlaySignals

NO_MISSION = "(nenhuma)"
MANUAL_HINT = "Escolha a missão pelo ícone da bandeja."


def ask_mission(labels: list[str], current: str) -> str | None:
    """Janela comum (não é o overlay) para escolher a missão. None = cancelou."""
    items = [NO_MISSION, *labels]
    index = items.index(current) if current in items else 0
    text, accepted = QInputDialog.getItem(
        None, "WF Overlay", "Missão atual:", items, index, editable=True
    )
    return text if accepted else None


class MissionController(QObject):
    """Mantém a missão atual e publica os drops dela.

    Entradas (podem ser emitidas de outras threads):
        resources_loaded(ResourcesResult), table_loaded(DropTableResult),
        mission_detected(str), log_status_changed(LogStatus)
    Saídas: signals.drops_changed e signals.drops_note_changed.

    A tabela de drops só serve para listar as missões na escolha manual.
    """

    resources_loaded = Signal(object)
    table_loaded = Signal(object)
    mission_detected = Signal(str)
    log_status_changed = Signal(object)

    def __init__(
        self,
        signals: OverlaySignals,
        log_calibrated: bool,
        ask: Callable[[list[str], str], str | None] = ask_mission,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self._signals = signals
        self._ask = ask
        self._table: DropTable | None = None
        self._resources: PlanetResources | None = None
        self._resources_note = "carregando recursos…"
        self._log_note = "" if log_calibrated else "EE.log: regex da missão não calibrada."
        self._name = ""

        self.resources_loaded.connect(self._on_resources_loaded)
        self.table_loaded.connect(self._on_table_loaded)
        self.mission_detected.connect(self.set_mission)
        self.log_status_changed.connect(self._on_log_status)
        self._publish()

    @Slot(object)
    def _on_resources_loaded(self, result: ResourcesResult) -> None:
        self._resources = result.resources
        self._resources_note = result.note
        self._publish()

    @Slot(object)
    def _on_table_loaded(self, result: DropTableResult) -> None:
        self._table = result.table

    @Slot(object)
    def _on_log_status(self, status: LogStatus) -> None:
        self._log_note = f"{status.value}." if status is LogStatus.MISSING else ""
        self._publish()

    @Slot(str)
    def set_mission(self, name: str) -> None:
        """Define a missão atual pelo nome ("" limpa)."""
        self._name = name.strip()
        self._publish()

    @Slot()
    def choose_manually(self) -> None:
        """Plano B: o usuário escolhe a missão em uma janela."""
        labels = self._table.labels() if self._table else []
        current = self._current_label()
        chosen = self._ask(labels, current)
        if chosen is not None:
            self.set_mission("" if chosen.strip() == NO_MISSION else chosen)

    def _current_label(self) -> str:
        mission = self._table.find(self._name) if self._table and self._name else None
        return mission.label if mission else self._name

    def _loot(self) -> MissionLoot | None:
        parts = split_mission(self._name) if self._name else None
        if parts is None or self._resources is None:
            return None
        node, planet = parts
        return MissionLoot(
            f"{node} ({planet})",
            planet,
            tuple(self._resources.for_place(planet)),
            tuple(self._resources.for_place(node)),
        )

    def _publish(self) -> None:
        loot = self._loot()
        notes = [self._resources_note]
        if self._name and self._resources and loot is None:
            notes.append(f"missão em formato inesperado: {self._name}")
        if loot is None:
            # Sem missão na tela: explica por que o log não ajudou e o que fazer.
            if self._log_note:
                notes.append(f"{self._log_note} {MANUAL_HINT}")
            elif not self._name and self._resources:
                notes.append("aguardando missão")
        self._signals.drops_changed.emit(loot)
        self._signals.drops_note_changed.emit("\n".join(f"⚠ {n}" for n in notes if n))
