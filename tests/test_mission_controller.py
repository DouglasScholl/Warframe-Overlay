from pathlib import Path

from core.drops import DropTableResult, parse_mission_rewards
from core.eelog import LogStatus
from ui.mission import NO_MISSION, MissionController
from ui.overlay import OverlayWindow
from ui.signals import OverlaySignals

SAMPLE = (Path(__file__).parent / "fixtures" / "mission_rewards_sample.json").read_bytes()


def make(qapp, calibrated: bool, ask=lambda labels, current: None):
    signals = OverlaySignals()
    overlay = OverlayWindow()
    overlay.connect_signals(signals)
    controller = MissionController(signals, log_calibrated=calibrated, ask=ask)
    return overlay, controller


def load(controller: MissionController, note: str = "") -> None:
    controller.table_loaded.emit(DropTableResult(parse_mission_rewards(SAMPLE), note))


def test_uncalibrated_log_points_to_manual_choice(qapp) -> None:
    overlay, controller = make(qapp, calibrated=False)
    assert overlay.drops.text() == (
        "⚠ carregando tabela de drops…\n"
        "⚠ EE.log: regex da missão não calibrada. Escolha a missão pelo ícone da bandeja."
    )
    load(controller)
    assert overlay.drops.text() == (
        "⚠ EE.log: regex da missão não calibrada. Escolha a missão pelo ícone da bandeja."
    )


def test_mission_from_log_shows_drops(qapp) -> None:
    overlay, controller = make(qapp, calibrated=True)
    load(controller)
    assert overlay.drops.text() == "⚠ aguardando missão"

    controller.mission_detected.emit("Hydron")
    lines = overlay.drops.text().split("\n")
    assert lines[0] == "Hydron (Sedna) · Defense"
    assert lines[1] == "Rotação A"
    assert "⚠" not in overlay.drops.text()


def test_mission_detected_before_table_loads(qapp) -> None:
    overlay, controller = make(qapp, calibrated=True)
    controller.mission_detected.emit("Hydron")
    assert overlay.drops.text() == "⚠ carregando tabela de drops…"
    load(controller)
    assert overlay.drops.text().startswith("Hydron (Sedna) · Defense")


def test_unknown_mission_name_is_reported(qapp) -> None:
    overlay, controller = make(qapp, calibrated=True)
    load(controller)
    controller.mission_detected.emit("Algo Estranho")
    assert overlay.drops.text() == "⚠ sem tabela de drops para: Algo Estranho"


def test_missing_log_falls_back_to_manual_hint(qapp) -> None:
    overlay, controller = make(qapp, calibrated=True)
    load(controller)
    controller.log_status_changed.emit(LogStatus.MISSING)
    assert overlay.drops.text() == (
        "⚠ EE.log não encontrado. Escolha a missão pelo ícone da bandeja."
    )
    controller.log_status_changed.emit(LogStatus.OK)
    assert overlay.drops.text() == "⚠ aguardando missão"


def test_manual_choice_sets_and_clears_mission(qapp) -> None:
    asked: list[tuple[list[str], str]] = []
    answers = ["Elion (Mercury)", NO_MISSION, None]

    def ask(labels: list[str], current: str) -> str | None:
        asked.append((labels, current))
        return answers.pop(0)

    overlay, controller = make(qapp, calibrated=False, ask=ask)
    load(controller)

    controller.choose_manually()
    assert overlay.drops.text().startswith("Elion (Mercury) · Capture")
    assert asked[0][0][0] == "Cephalon Capture (Neptune)"

    controller.choose_manually()  # escolhe "(nenhuma)"
    assert asked[1][1] == "Elion (Mercury)"
    assert overlay.drops.text().startswith("⚠ EE.log: regex")

    controller.set_mission("Hydron")
    controller.choose_manually()  # cancela: mantém
    assert overlay.drops.text().startswith("Hydron (Sedna)")


def test_cache_note_stays_with_drops(qapp) -> None:
    overlay, controller = make(qapp, calibrated=True)
    load(controller, note="drops do cache (sem conexão)")
    controller.set_mission("Hydron")
    text = overlay.drops.text()
    assert text.startswith("Hydron (Sedna)")
    assert text.endswith("⚠ drops do cache (sem conexão)")


def test_long_rotation_is_truncated(qapp) -> None:
    overlay, controller = make(qapp, calibrated=True)
    load(controller)
    controller.set_mission("Hydron")
    lines = overlay.drops.text().split("\n")
    rot_b = lines.index("Rotação B")
    assert lines[rot_b - 1] == "  … +4"  # rotação A tem 10 itens, mostra 6
