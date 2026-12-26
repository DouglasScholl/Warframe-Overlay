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
        "Recursos",
        "Fendas",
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
        BaroStatus("Relay", now - timedelta(hours=1), now + timedelta(hours=5, minutes=30, seconds=30))
    )

    assert overlay.riven.text() == (
        "Braton · roll 25 · sorte do roll, de 0 a 100\n"
        "50 · +200.5% Critical Chance\n"
        "0 · x0.95 Damage to Grineer"
    )
    assert overlay.market.text() == "Item X · 15p"
    assert overlay.drops.text() == (
        "Nó · Lua\n★ Lua Thrax Plasm · Ferrite · Rubedo"
    )
    assert overlay.cycles.text() == "26m · Cetus, night"
    assert overlay.baro.text() == "5h 30m · Baro sai de Relay"
    assert not any(p.isHidden() for p in overlay.panels() if p is not overlay.fissures)  # sem dado de fenda aqui


def test_two_rivens_are_compared_by_usefulness_then_roll(qapp) -> None:
    overlay = OverlayWindow()
    signals = OverlaySignals()
    overlay.connect_signals(signals)
    acri = RivenGrade(
        "Torid", 8, True,
        (StatGrade("Critical Damage", "%", 147.0, False, 121.5, 148.5, 94.4, "WeaponCritDamageMod"),
         StatGrade("Ammo Maximum", "%", -41.5, True, 40.5, 49.5, 88.4, "WeaponAmmoMaxMod")),
        78.0, "Torid Acri-cronicron",
    )
    zeti = RivenGrade(
        "Torid", 8, True,
        (StatGrade("Weapon Recoil", "%", -87.3, False, 72.9, 89.1, 88.9, "WeaponRecoilReductionMod"),),
        60.0, "Torid Zeti-cronitron",
    )
    signals.riven_changed.emit([acri, zeti])
    assert overlay.riven.text() == (
        "Acri-cronicron · útil 3 · Melhor: stats mais úteis (3 x 0) · sorte do roll 78\n"
        "94 · +147% Critical Damage\n"
        "88 · -41.5% Ammo Maximum\n"
        "Zeti-cronitron · útil 0 · outro card · sorte do roll 60\n"
        "89 · -87.3% Weapon Recoil"
    )
    signals.riven_changed.emit([zeti, zeti])
    assert overlay.riven.text().count("Empate: mesma utilidade e mesmo roll") == 2
    signals.riven_changed.emit([])
    assert overlay.riven.isHidden()


def test_lucky_zoom_roll_does_not_beat_critical_damage(qapp) -> None:
    """Caso real do Torid (2026-11-15): o roll com Zoom alto não pode ganhar do de Critical Damage."""
    from core.riven_value import compare

    def stat(name, tag, grade, curse=False):
        return StatGrade(name, "%", 1.0, curse, 0, 1, grade, tag)

    zoom = RivenGrade("Torid", 8, False, (
        stat("Punch Through", "WeaponPunctureDepthMod", 95),
        stat("Zoom", "WeaponZoomFovMod", 98),
        stat("Critical Chance", "WeaponCritChanceMod", 90),
        stat("Fire Rate", "WeaponFireRateMod", 90, curse=True),
    ), 93.0, "Torid Hera-lexicron")
    crit = RivenGrade("Torid", 8, False, (
        stat("Toxin", "WeaponToxinDamageMod", 60),
        stat("Critical Damage", "WeaponCritDamageMod", 55),
        stat("Critical Chance", "WeaponCritChanceMod", 90),
        stat("Weapon Recoil", "WeaponRecoilReductionMod", 70, curse=True),
    ), 69.0, "Torid Toxi-critatis")
    verdict = compare(zoom, crit)
    assert verdict.best is crit and verdict.reason == "stats mais úteis (9 x 2)"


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
    assert overlay.rewards.texts() == ["3p\n15 ducats", "sem vendedor\n15 ducats", "preço: tempo esgotado"]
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
    assert overlay.baro.text() == "1d 2h · Baro chega em Relay"


def test_baro_active_lists_weapons_and_primed_mods(qapp) -> None:
    overlay = OverlayWindow()
    now = datetime.now(UTC)
    overlay.baro.update_baro(
        BaroStatus(
            "Relay",
            now - timedelta(hours=1),
            now + timedelta(hours=5, minutes=30, seconds=30),
            ("Prisma Grakata", "Supra Vandal"),
            ("Primed Flow", "Primed Bane of Corpus"),
        )
    )
    assert overlay.baro.text() == (
        "5h 30m · Baro sai de Relay\nArmas Prisma Grakata, Supra Vandal\nPrimed Flow, Bane of Corpus"
    )


def test_baro_items_hidden_before_arrival(qapp) -> None:
    overlay = OverlayWindow()
    now = datetime.now(UTC)
    overlay.baro.update_baro(
        BaroStatus("Relay", now + timedelta(days=1), now + timedelta(days=3), ("Prisma Grakata",))
    )
    assert "Armas" not in overlay.baro.text()


def test_world_note_shows_below_data_and_alone(qapp) -> None:
    overlay = OverlayWindow()
    signals = OverlaySignals()
    overlay.connect_signals(signals)

    signals.world_note_changed.emit("sem conexão")
    assert overlay.cycles.text() == "⚠ sem conexão"
    assert not overlay.cycles.isHidden()

    now = datetime.now(UTC)
    signals.cycles_changed.emit([WorldCycle("Cetus", "day", now + timedelta(minutes=5, seconds=30))])
    assert overlay.cycles.text() == "5m · Cetus, day\n⚠ sem conexão"

    signals.world_note_changed.emit("")
    assert overlay.cycles.text() == "5m · Cetus, day"


def test_none_clears_panel(qapp) -> None:
    overlay = OverlayWindow()
    signals = OverlaySignals()
    overlay.connect_signals(signals)
    signals.price_changed.emit(ItemPrice("Item X", None))
    assert overlay.market.text() == "Item X\nsem vendedor online"
    signals.price_changed.emit(ItemPrice("Item X", None, "tempo esgotado"))
    assert overlay.market.text() == "Item X\n⚠ tempo esgotado"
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


def test_tray_turns_the_recording_on_and_off(qapp, monkeypatch) -> None:
    tray = TrayIcon(OverlayWindow())
    asked: list[bool] = []
    told: list[str] = []
    opened: list[str] = []
    monkeypatch.setattr(tray, "showMessage", lambda title, text, *rest: told.append(text))
    monkeypatch.setattr("ui.tray.QDesktopServices.openUrl", lambda url: opened.append(url.toLocalFile()))
    tray.recording_requested.connect(asked.append)
    assert tray.record_action.text() == "Gravar buffs"
    tray.record_action.trigger()
    assert tray.record_action.text() == "Gravar buffs"  # só muda quando o leitor confirma
    tray.show_recording(True, "", "")
    assert tray.record_action.text() == "Parar gravação" and "5 minutos" in told[-1]
    tray.record_action.trigger()
    tray.show_recording(False, "Gravação salva: 12s, 1 MB.", "/pasta/gravacoes/1")
    assert tray.record_action.text() == "Gravar buffs" and told[-1].startswith("Gravação salva: 12s, 1 MB.")
    assert asked == [True, False]
    tray.messageClicked.emit()
    assert opened == ["/pasta/gravacoes/1"]
    tray.show_recording(False, "Nada foi gravado.", "")  # sem pasta, clicar não abre nada
    tray.messageClicked.emit()
    assert told[-1] == "Nada foi gravado." and len(opened) == 1


def test_tracker_emits_only_on_change(qapp) -> None:
    rects = [Rect(0, 0, 800, 600), Rect(0, 0, 800, 600), None, None, Rect(5, 5, 800, 600)]
    tracker = GameWindowTracker(lambda: rects.pop(0), 500)
    seen: list[object] = []
    tracker.rect_changed.connect(seen.append)
    for _ in range(5):
        tracker.poll()
    assert seen == [Rect(0, 0, 800, 600), None, Rect(5, 5, 800, 600)]


def test_combat_hides_panels_and_calm_brings_them_back(qapp) -> None:
    from PySide6.QtTest import QTest

    overlay = OverlayWindow(combat_show_delay_ms=50)
    signals = OverlaySignals()
    overlay.connect_signals(signals)
    signals.combat_changed.emit(True)
    assert overlay.panels_hidden()
    signals.combat_changed.emit(False)
    assert overlay.panels_hidden()  # ainda dentro do tempo de calma
    signals.combat_changed.emit(True)  # novo tiroteio cancela a volta
    QTest.qWait(120)
    assert overlay.panels_hidden()
    signals.combat_changed.emit(False)
    QTest.qWait(120)
    assert not overlay.panels_hidden()


def test_combat_hiding_can_be_turned_off(qapp) -> None:
    overlay = OverlayWindow(hide_in_combat=False)
    overlay.set_combat(True)
    assert not overlay.panels_hidden()


def test_reward_labels_say_what_to_do_with_each_piece(qapp) -> None:
    from core.sales import Sales

    overlay = OverlayWindow()
    overlay.set_game_rect(Rect(0, 0, 1920, 1080))
    tags = [
        RewardTag("Barata", ItemPrice("Barata", 3, sales=Sales(2, 70)), 45, 0.4, 0.5),
        RewardTag("Cara", ItemPrice("Cara", 20, sales=Sales(18, 3)), 45, 0.6, 0.5),
    ]
    overlay.rewards.set_tags(tags)
    assert overlay.rewards.texts() == [
        "3p\n45 ducats, melhor trocar\nsai por 2 (10 por dia)",
        "20p\n45 ducats\nsai por 18 (3 na semana)",
    ]
    assert [label.best for label in overlay.rewards._labels] == [False, True]
    overlay.rewards.set_ducat_limit(0)  # muda com os preços na tela
    assert "trocar" not in overlay.rewards.texts()[0]
