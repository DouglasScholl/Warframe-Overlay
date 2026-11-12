from datetime import UTC, datetime, timedelta

from PySide6.QtCore import Qt

from core.game_window import Rect
from core.market import ItemPrice
from core.riven import RivenGrade, StatGrade
from core.screens import RewardTag
from ui.mission_loot import MissionLoot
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
        "Mapa e recursos",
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
    signals.riven_changed.emit([RivenGrade("Braton", 8, True, stats, 25.05)])
    signals.price_changed.emit(ItemPrice("Item X", 15))
    signals.drops_changed.emit(MissionLoot("Nó (Lua)", "Lua", ("Ferrite", "Rubedo"), ("Lua Thrax Plasm",)))
    now = datetime.now(UTC)
    signals.cycles_changed.emit([WorldCycle("Cetus", "night", now + timedelta(minutes=26, seconds=30))])
    signals.baro_changed.emit(
        BaroStatus("Relay", now - timedelta(hours=1), now + timedelta(hours=5, minutes=30))
    )

    assert overlay.riven.text() == (
        "Braton · rank 8 (deduzido) · nota 25\n"
        "+200.5% Critical Chance: 50  (bônus, 180.4 a 220.5)\n"
        "-0.05 Damage to Grineer: 0  (maldição, 0.04 a 0.05)"
    )
    assert overlay.market.text() == "Item X: 15p"
    assert overlay.drops.text() == (
        "Nó (Lua)\nSó neste nó: Lua Thrax Plasm\nRecursos de Lua:\n  Ferrite\n  Rubedo"
    )
    assert overlay.cycles.text() == "Cetus: night · 26m"
    assert overlay.baro.text() == "Relay · sai em 5h 29m"
    assert not any(p.isHidden() for p in overlay.panels())


def test_two_rivens_are_compared(qapp) -> None:
    overlay = OverlayWindow()
    signals = OverlaySignals()
    overlay.connect_signals(signals)
    acri = RivenGrade(
        "Torid", 8, True,
        (StatGrade("Critical Damage", "%", 147.0, False, 121.5, 148.5, 94.4),
         StatGrade("Ammo Maximum", "%", -41.5, True, 40.5, 49.5, 88.4)),
        78.0, "Torid Acri-cronicron",
    )
    zeti = RivenGrade(
        "Torid", 8, True, (StatGrade("Weapon Recoil", "%", -87.3, False, 72.9, 89.1, 88.9),),
        60.0, "Torid Zeti-cronitron",
    )
    signals.riven_changed.emit([acri, zeti])
    assert overlay.riven.text() == (
        "Melhor roll: Torid Acri-cronicron (+18)\n"
        "Selecionado: Torid Acri-cronicron · rank 8 (deduzido) · nota 78\n"
        "  +147% Critical Damage: 94\n"
        "  -41.5% Ammo Maximum: 88  (maldição)\n"
        "Outro: Torid Zeti-cronitron · rank 8 (deduzido) · nota 60\n"
        "  -87.3% Weapon Recoil: 89"
    )
    signals.riven_changed.emit([zeti, zeti])
    assert overlay.riven.text().startswith("Empate nas notas")
    signals.riven_changed.emit([])
    assert overlay.riven.isHidden()


def test_reward_labels_sit_under_each_reward(qapp) -> None:
    overlay = OverlayWindow()
    signals = OverlaySignals()
    overlay.connect_signals(signals)
    overlay.set_game_rect(Rect(0, 0, 1440, 900))
    signals.rewards_changed.emit(
        [
            RewardTag("Burston Prime Receiver", ItemPrice("Burston Prime Receiver", 3), 15, 0.31, 0.5),
            RewardTag("Paris Prime String", ItemPrice("Paris Prime String", None), 15, 0.69, 0.5),
            RewardTag("Outro", ItemPrice("Outro", None, "tempo esgotado"), None, 0.5, 0.5),
        ]
    )
    assert overlay.rewards.texts() == ["3p\n15 ducats", "sem vendedor online\n15 ducats", "preço: tempo esgotado"]
    first, second = overlay.rewards._labels[0], overlay.rewards._labels[1]
    assert abs((first.x() + first.width() / 2) - 0.31 * 1440) <= 1
    assert abs((second.x() + second.width() / 2) - 0.69 * 1440) <= 1
    assert first.y() == second.y() == 450

    signals.rewards_changed.emit([])
    assert overlay.rewards.texts() == []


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
