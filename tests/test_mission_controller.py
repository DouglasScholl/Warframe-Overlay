from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

from PySide6.QtCore import QObject, Signal

from config import Config
from core.drops import DropTableResult, parse_mission_rewards
from core.eelog import LogStatus
from core.resources import ResourcesResult, parse_resources
from ui.mission import MissionController
from ui.overlay import OverlayWindow
from ui.signals import OverlaySignals

FIXTURES = Path(__file__).parent / "fixtures"
RESOURCES = parse_resources((FIXTURES / "item_descriptions_sample.json").read_bytes())
TABLE = parse_mission_rewards((FIXTURES / "mission_rewards_sample.json").read_bytes())
HINT = "Escolha a missão pelo ícone da bandeja."


def make(qapp, calibrated: bool, ask=lambda labels, current, choose: None):
    signals = OverlaySignals()
    overlay = OverlayWindow()
    overlay.connect_signals(signals)
    controller = MissionController(signals, log_calibrated=calibrated, ask=ask)
    return overlay, controller


def load(controller: MissionController, note: str = "") -> None:
    controller.resources_loaded.emit(ResourcesResult(RESOURCES, note))
    controller.table_loaded.emit(DropTableResult(TABLE))


def test_uncalibrated_log_points_to_manual_choice(qapp) -> None:
    overlay, controller = make(qapp, calibrated=False)
    assert overlay.drops.text() == (
        "⚠ carregando recursos…\n⚠ EE.log: regex da missão não calibrada. " + HINT
    )
    load(controller)
    assert overlay.drops.text() == "⚠ EE.log: regex da missão não calibrada. " + HINT


def test_mission_from_log_shows_planet_resources_not_relics(qapp) -> None:
    overlay, controller = make(qapp, calibrated=True)
    load(controller)
    assert overlay.drops.isHidden()  # sem missão, o painel nem aparece

    controller.mission_detected.emit("Yuvarium (Lua)")
    assert overlay.drops.text() == (
        "Yuvarium · Lua\n"
        "★ Lua Thrax Plasm · Copernics · Detonite Ampule · Ferrite · Neurodes · Oxium · Rubedo"
    )
    assert "Relic" not in overlay.drops.text()


def test_missions_without_reward_table_still_show_resources(qapp) -> None:
    # Mariana (extermínio) não tem tabela de recompensas, mas a Terra tem recursos.
    overlay, controller = make(qapp, calibrated=True)
    load(controller)
    controller.mission_detected.emit("Mariana (Earth)")
    text = overlay.drops.text()
    assert text.startswith("Mariana · Earth\n")
    assert "Ferrite" in text


def test_mission_detected_before_data_loads(qapp) -> None:
    overlay, controller = make(qapp, calibrated=True)
    controller.mission_detected.emit("Yuvarium (Lua)")
    assert overlay.drops.text() == "⚠ carregando recursos…"
    load(controller)
    assert overlay.drops.text().startswith("Yuvarium · Lua")


def test_returning_to_ship_clears_the_panel(qapp) -> None:
    overlay, controller = make(qapp, calibrated=True)
    load(controller)
    controller.mission_detected.emit("Yuvarium (Lua)")
    controller.mission_detected.emit("")
    assert overlay.drops.isHidden()


def test_unknown_planet_and_odd_names(qapp) -> None:
    overlay, controller = make(qapp, calibrated=True)
    load(controller)
    controller.mission_detected.emit("Algum Nó (Planeta X)")
    assert overlay.drops.text() == "Algum Nó · Planeta X\nsem recursos conhecidos"
    controller.mission_detected.emit("sem parênteses")
    assert overlay.drops.text() == "⚠ missão em formato inesperado: sem parênteses"


def test_missing_log_falls_back_to_manual_hint(qapp) -> None:
    overlay, controller = make(qapp, calibrated=True)
    load(controller)
    controller.log_status_changed.emit(LogStatus.MISSING)
    assert overlay.drops.text() == "⚠ EE.log não encontrado. " + HINT
    controller.log_status_changed.emit(LogStatus.OK)
    assert overlay.drops.isHidden()


def test_manual_choice_sets_and_clears_mission(qapp) -> None:
    asked: list[tuple[list[str], str]] = []
    answers = ["Elion (Mercury)", "", None]

    def ask(labels: list[str], current: str, choose) -> None:
        asked.append((labels, current))
        answer = answers.pop(0)
        if answer is not None:
            choose(answer)

    overlay, controller = make(qapp, calibrated=False, ask=ask)
    load(controller)

    controller.choose_manually()
    assert overlay.drops.text().startswith("Elion · Mercury\n")
    assert asked[0][0][0] == "Cephalon Capture (Neptune)"

    controller.choose_manually()  # "Limpar missão"
    assert asked[1][1] == "Elion (Mercury)"
    assert overlay.drops.text().startswith("⚠ EE.log: regex")

    controller.set_mission("Hydron (Sedna)")
    controller.choose_manually()  # cancela: mantém
    assert overlay.drops.text().startswith("Hydron · Sedna")


def test_cache_note_stays_with_resources(qapp) -> None:
    overlay, controller = make(qapp, calibrated=True)
    load(controller, note="recursos do cache (sem conexão)")
    controller.set_mission("Yuvarium (Lua)")
    text = overlay.drops.text()
    assert text.startswith("Yuvarium · Lua")
    assert text.endswith("⚠ recursos do cache (sem conexão)")


def test_manual_choice_turns_buff_reading_on(qapp, monkeypatch, tmp_path) -> None:
    # Com o EE.log a leitura começa "fora de missão": sem isto, a escolha manual mostrava
    # os recursos do planeta, mas nunca os buffs.
    import main

    def loader(result: object):
        return lambda folder: SimpleNamespace(load=lambda: result)

    monkeypatch.setattr(main, "ResourcesLoader", loader(ResourcesResult(None, "")))
    monkeypatch.setattr(main, "DropTableLoader", loader(DropTableResult(None)))
    monkeypatch.setattr(main.MissionWatcher, "start", lambda self: None)
    answers, in_mission = ["Elion (Mercury)", ""], []

    class Window:
        def ask(self, labels, current, choose) -> None:
            choose(answers.pop(0))

    class Tray(QObject):
        pick_mission_requested = Signal()

    tray = Tray()
    main.start_mission_tracking(
        replace(Config(), eelog_path=tmp_path / "EE.log"), OverlaySignals(), tray, qapp, Window(),
        on_new_mission=in_mission.append,
    )
    assert in_mission == [False]
    tray.pick_mission_requested.emit()
    assert in_mission == [False, True]
    tray.pick_mission_requested.emit()  # "Limpar missão" só tira os recursos da tela
    assert in_mission == [False, True]
