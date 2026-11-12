from datetime import UTC, datetime, timedelta

from PySide6.QtCore import Qt

from core.drops import Drop, Mission, Rotation
from core.game_window import Rect
from core.market import ItemPrice
from core.riven import RivenGrade, StatGrade
from core.worldstate import BaroStatus, WorldCycle
from ui.overlay import OverlayWindow
from ui.signals import OverlaySignals
from ui.tracker import GameWindowTracker
from ui.tray import TrayIcon


def test_window_is_frameless_topmost_and_click_through(qapp) -> None:
    flags = OverlayWindow().windowFlags()
    assert flags & Qt.WindowType.FramelessWindowHint
    assert flags & Qt.WindowType.WindowStaysOnTopHint
    assert flags & Qt.WindowType.WindowTransparentForInput
    assert flags & Qt.WindowType.WindowDoesNotAcceptFocus


def test_window_is_transparent(qapp) -> None:
    overlay = OverlayWindow()
    assert overlay.testAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
    assert overlay.testAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)


def test_has_one_panel_per_module_hidden_until_data(qapp) -> None:
    overlay = OverlayWindow()
    assert [p.title for p in overlay.panels()] == [
        "Riven",
        "Preço",
        "Mapa e drops",
        "Ciclos",
        "Baro Ki'Teer",
    ]
    assert all(p.isHidden() for p in overlay.panels())


def test_signals_fill_panels(qapp) -> None:
    overlay = OverlayWindow()
    signals = OverlaySignals()
    overlay.connect_signals(signals)

    stats = (
        StatGrade("Critical Chance", "%", 200.5, False, 180.4, 220.5, 50.1),
        StatGrade("Damage to Grineer", "", -0.05, True, 0.04, 0.05, 0.0),
    )
    signals.riven_changed.emit(RivenGrade("Braton", 1.35, 1.21, False, 8, True, stats, 25.05))
    signals.price_changed.emit(ItemPrice("Item X", 15))
    signals.drops_changed.emit(
        Mission("Planeta", "Nó", "Modo", False, (Rotation("A", (Drop("Item A", "Rare", 7.69),)),))
    )
    now = datetime.now(UTC)
    signals.cycles_changed.emit([WorldCycle("Cetus", "night", now + timedelta(minutes=26, seconds=30))])
    signals.baro_changed.emit(
        BaroStatus("Relay", now - timedelta(hours=1), now + timedelta(hours=5, minutes=30))
    )

    assert overlay.riven.text() == (
        "Braton · rank 8 (deduzido) · nota ~25\n"
        "⚠ disposição oficial 1.35 não bate com o card; usei 1.21 (nota aproximada)\n"
        "+200.5% Critical Chance: 50  (bônus, 180.4 a 220.5)\n"
        "-0.05 Damage to Grineer: 0  (maldição, 0.04 a 0.05)"
    )
    assert overlay.market.text() == "Item X: 15p"
    assert overlay.drops.text() == "Nó (Planeta) · Modo\nRotação A\n  Item A  7.69%"
    assert overlay.cycles.text() == "Cetus: night · 26m"
    assert overlay.baro.text() == "Relay · sai em 5h 29m"
    assert not any(p.isHidden() for p in overlay.panels())


def test_baro_not_arrived_yet(qapp) -> None:
    overlay = OverlayWindow()
    now = datetime.now(UTC)
    overlay.baro.update_baro(
        BaroStatus("Relay", now + timedelta(days=1, hours=2, minutes=30), now + timedelta(days=3))
    )
    assert overlay.baro.text() == "Relay · chega em 1d 2h"


def test_world_note_shows_below_data_and_alone(qapp) -> None:
    overlay = OverlayWindow()
    signals = OverlaySignals()
    overlay.connect_signals(signals)

    signals.world_note_changed.emit("⚠ sem conexão")
    assert overlay.cycles.text() == "⚠ sem conexão"
    assert not overlay.cycles.isHidden()

    now = datetime.now(UTC)
    signals.cycles_changed.emit([WorldCycle("Cetus", "day", now + timedelta(minutes=5, seconds=30))])
    assert overlay.cycles.text() == "Cetus: day · 5m\n⚠ sem conexão"

    signals.world_note_changed.emit("")
    assert overlay.cycles.text() == "Cetus: day · 5m"


def test_none_clears_panel(qapp) -> None:
    overlay = OverlayWindow()
    signals = OverlaySignals()
    overlay.connect_signals(signals)
    signals.price_changed.emit(ItemPrice("Item X", None))
    assert overlay.market.text() == "Item X: sem vendedores online"
    signals.price_changed.emit(ItemPrice("Item X", None, "tempo esgotado"))
    assert overlay.market.text() == "Item X: ⚠ tempo esgotado"
    signals.price_changed.emit(None)
    assert overlay.market.isHidden()


def test_follows_game_window_and_hides_without_it(qapp) -> None:
    overlay = OverlayWindow()
    assert not overlay.isVisible()

    overlay.set_game_rect(Rect(100, 50, 1280, 720))
    assert overlay.isVisible()
    geo = overlay.geometry()
    assert (geo.x(), geo.y(), geo.width(), geo.height()) == (100, 50, 1280, 720)

    overlay.set_game_rect(None)
    assert not overlay.isVisible()


def test_user_toggle_wins_over_game_window(qapp) -> None:
    overlay = OverlayWindow()
    overlay.set_game_rect(Rect(0, 0, 800, 600))
    overlay.toggle()
    assert not overlay.isVisible()
    overlay.set_game_rect(Rect(10, 10, 800, 600))
    assert not overlay.isVisible()
    overlay.toggle()
    assert overlay.isVisible()


def test_tray_toggles_overlay_and_updates_label(qapp) -> None:
    overlay = OverlayWindow()
    overlay.set_game_rect(Rect(0, 0, 800, 600))
    tray = TrayIcon(overlay)
    assert tray.toggle_action.text() == "Ocultar overlay"
    tray.toggle_action.trigger()
    assert not overlay.isVisible()
    assert tray.toggle_action.text() == "Mostrar overlay"


def test_tray_requests_mission_pick(qapp) -> None:
    tray = TrayIcon(OverlayWindow())
    requests: list[bool] = []
    tray.pick_mission_requested.connect(lambda: requests.append(True))
    tray.pick_mission_action.trigger()
    assert requests == [True]


def test_tracker_emits_only_on_change(qapp) -> None:
    rects = [Rect(0, 0, 800, 600), Rect(0, 0, 800, 600), None, None, Rect(5, 5, 800, 600)]
    tracker = GameWindowTracker(lambda: rects.pop(0), 500)
    seen: list[object] = []
    tracker.rect_changed.connect(seen.append)
    for _ in range(5):
        tracker.poll()
    assert seen == [Rect(0, 0, 800, 600), None, Rect(5, 5, 800, 600)]
