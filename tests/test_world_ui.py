"""Painel de fendas, janela do filtro e os avisos no canto."""

from datetime import timedelta

import pytest

from core.fissures import FissureFilter
from core.game_window import Rect
from core.notices import Notice
from core.settings import UserSettings, load_settings, save_settings
from tests.test_fissures import FIXTURE, NOW, fissure
from ui import panels
from ui.overlay import READ_BOTTOM, OverlayWindow
from ui.signals import OverlaySignals


@pytest.fixture
def overlay(qapp, monkeypatch) -> OverlayWindow:
    monkeypatch.setattr(panels, "_now", lambda: NOW)
    window = OverlayWindow()
    window.signals = OverlaySignals()
    window.connect_signals(window.signals)
    window.set_game_rect(Rect(0, 0, 1920, 1080))
    return window


def notice(kind: str = "baro", title: str = "Baro chegou", minutes: int = 60) -> Notice:
    return Notice(kind, title, "Orcus Relay (Pluto)", NOW, NOW + timedelta(minutes=minutes))


# --- painel ---


def test_panel_shows_the_filtered_fissures(overlay) -> None:
    overlay.signals.fissures_changed.emit([fissure(), fissure("b", "Neo", "Spy", hard=True), fissure("c", "Lith", "Rescue")])
    assert overlay.fissures.text() == "Axi, Capture · Ares (Mars) · 50m\nLith, Rescue · Ares (Mars) · 50m"
    overlay.fissures.set_filter(FissureFilter(kinds=("steel",)))
    assert overlay.fissures.text() == "Neo, Spy · Ares (Mars), Steel Path · 50m"
    overlay.fissures.set_filter(FissureFilter(tiers=("Requiem",)))
    assert "Nenhuma fenda" in overlay.fissures.text()


def test_panel_shows_a_few_and_counts_the_rest(overlay) -> None:
    overlay.signals.fissures_changed.emit([fissure(str(i)) for i in range(9)])
    lines = overlay.fissures.text().splitlines()
    assert len(lines) == panels.MAX_FISSURES + 1 and lines[-1] == f"e mais {9 - panels.MAX_FISSURES}"


def test_fissures_give_way_to_the_resources_in_a_mission(overlay) -> None:
    from ui.mission_loot import MissionLoot

    overlay.signals.fissures_changed.emit([fissure()])
    assert not overlay.fissures.isHidden()
    overlay.signals.drops_changed.emit(MissionLoot("Ares (Mars)", "Mars", ("Morphics",), ()))
    assert overlay.fissures.isHidden()
    overlay.signals.drops_changed.emit(None)
    assert not overlay.fissures.isHidden()


@pytest.mark.parametrize("size", [(1280, 720), (1440, 900), (1920, 1080), (1920, 1200), (3840, 2160)])
def test_right_column_fits_with_everything_on(overlay, size) -> None:
    overlay.set_game_rect(Rect(0, 0, *size))
    fill_right_column(overlay)
    assert overlay.baro.geometry().bottom() < 0.92 * size[1]


def fill_right_column(overlay: OverlayWindow) -> None:
    from core.worldstate import CYCLE_NAMES, BaroStatus, WorldCycle

    later = NOW + timedelta(hours=1)
    overlay.signals.fissures_changed.emit([fissure(str(i)) for i in range(20)])
    overlay.signals.cycles_changed.emit([WorldCycle(name, "day", later, NOW) for name in CYCLE_NAMES.values()])
    overlay.signals.baro_changed.emit(BaroStatus(
        "Orcus Relay (Pluto)", NOW - timedelta(days=1), later, ("Prisma Grakata", "Prisma Skana"),
        ("Primed Continuity", "Primed Flow", "Primed Reach")))


# --- avisos ---


def test_notice_shows_in_the_top_right_corner_and_leaves(overlay) -> None:
    overlay.signals.notice.emit(notice())
    shown = overlay.notices
    assert shown.isVisible() and shown.text() == "Baro chegou · Orcus Relay (Pluto) · 1h 00m"
    corner = shown.mapTo(overlay, shown.rect().topRight())
    assert corner.x() > 0.95 * overlay.width() and corner.y() < 0.15 * overlay.height()
    assert shown.parentWidget()._shade_box.top() >= READ_BOTTOM * overlay.height() - 1  # a área que o leitor olha
    assert 5000 <= shown.timer.interval() <= 10000 and shown.timer.isActive()
    shown.timer.timeout.emit()
    assert shown.isHidden()


@pytest.mark.parametrize("size", [(1280, 720), (1440, 900), (1920, 1200), (3840, 2160)])
def test_notice_does_not_cover_the_right_column(overlay, size) -> None:
    overlay.set_game_rect(Rect(0, 0, *size))
    overlay.signals.notice.emit(notice())
    bottom = overlay.notices.mapTo(overlay, overlay.notices.rect().bottomRight()).y()
    from ui.overlay import RIGHT_TOP_MIN

    assert bottom <= RIGHT_TOP_MIN * size[1]


def test_notice_does_not_darken_the_panel_below(overlay) -> None:
    def brightest() -> int:
        image, first = overlay.grab().toImage(), overlay.fissures
        corner = first.mapTo(overlay, first.rect().topLeft())
        return max(image.pixelColor(corner.x() + x, corner.y() + y).lightness()
                   for x in range(0, first.width(), 2) for y in range(0, 40, 2))

    fill_right_column(overlay)  # a coluna cheia sobe até perto do aviso
    before = brightest()
    overlay.signals.notice.emit(notice())
    assert brightest() == before


def test_filter_window_fits_a_small_laptop(qapp, monkeypatch) -> None:
    from ui import window as window_module
    from ui.fissures import FissuresWindow

    monkeypatch.setattr(window_module, "window_scale", lambda: 0.8)  # a menor escala, em 768 linhas
    window = FissuresWindow(FissureFilter())
    window.set_fissures([fissure(str(i), mission="Missão Nova") for i in range(30)], NOW)
    assert window.height() <= 768 - 48  # menos a barra de tarefas


def test_notices_take_turns(overlay) -> None:
    overlay.signals.notice.emit(notice())
    overlay.signals.notice.emit(notice("cetus", "Anoiteceu em Cetus"))
    overlay.signals.notice.emit(notice("fissure", "Abriu Axi, Capture"))
    overlay.signals.notice.emit(notice("fissure", "Abriu Neo, Spy"))  # a mais nova do mesmo tipo vale
    seen = []
    while not overlay.notices.isHidden():
        seen.append(overlay.notices.text().split(" · ")[0])
        overlay.notices.timer.timeout.emit()
    assert seen == ["Baro chegou", "Anoiteceu em Cetus", "Abriu Neo, Spy"]


def test_notice_waits_for_the_end_of_the_fight(overlay, monkeypatch) -> None:
    overlay.set_combat(True)
    overlay.signals.notice.emit(notice(minutes=30))
    assert not overlay.notices.isVisible() and not overlay.notices.timer.isActive()
    monkeypatch.setattr(panels, "_now", lambda: NOW + timedelta(minutes=10))
    overlay._show_panels()
    assert overlay.notices.isVisible() and overlay.notices.timer.isActive()
    assert overlay.notices.text().endswith("20m")


def test_notice_that_expired_while_waiting_is_dropped(overlay, monkeypatch) -> None:
    overlay.set_game_rect(None)  # jogo minimizado
    overlay.signals.notice.emit(notice(minutes=5))
    overlay.signals.notice.emit(notice("cetus", "Anoiteceu em Cetus", minutes=30))
    monkeypatch.setattr(panels, "_now", lambda: NOW + timedelta(minutes=10))
    overlay.set_game_rect(Rect(0, 0, 1920, 1080))
    assert overlay.notices.isVisible() and overlay.notices.text().startswith("Anoiteceu em Cetus")


# --- filtro e preferências ---


def test_filter_window_applies_at_once(qapp) -> None:
    from core.worldstate import parse_worldstate
    from ui.fissures import FissuresWindow

    window, changed = FissuresWindow(FissureFilter()), []
    window.changed.connect(changed.append)
    window.set_fissures(list(parse_worldstate(FIXTURE, NOW).fissures), NOW)
    everything = len(window.list.views())
    window.tier_boxes["Neo"].setChecked(True)
    assert changed[-1] == FissureFilter(tiers=("Neo",)) and 0 < len(window.list.views()) < everything
    window.mission_boxes["Excavation"].setChecked(True)
    window.kind_boxes["normal"].setChecked(False)
    window.notify_box.setChecked(True)
    assert changed[-1] == FissureFilter(("Neo",), ("Excavation",), (), True)
    window.tier_boxes["Neo"].setChecked(False)
    window.tier_boxes["Requiem"].setChecked(True)
    assert window.list.views() == [] and "Nenhuma" in window.status.text()


def test_filter_window_offers_a_mission_it_did_not_know(qapp) -> None:
    from ui.fissures import FissuresWindow

    window = FissuresWindow(FissureFilter(missions=("Missão Guardada",)))
    assert window.mission_boxes["Missão Guardada"].isChecked()
    window.set_fissures([fissure(mission="Missão Nova")], NOW)
    assert not window.mission_boxes["Missão Nova"].isChecked()


def test_filter_and_notices_are_saved(tmp_path) -> None:
    path = tmp_path / "s.json"
    settings = UserSettings(fissures=FissureFilter(("Axi",), ("Capture",), ("normal", "steel"), True))
    settings.notices["cetus"] = False
    save_settings(settings, path)
    assert load_settings(path) == settings
    path.write_text('{"notices": {"baro": "x", "cetus": false, "outro": true}, "fissures": 3}', encoding="utf-8")
    loaded = load_settings(path)
    assert loaded.notices == {"baro": True, "cetus": False, "wish": True} and loaded.fissures == FissureFilter()


def test_settings_window_has_the_notices(qapp) -> None:
    from ui.settings import SettingsWindow

    window, saved = SettingsWindow(UserSettings(), lambda key, on: None), []
    window.saved.connect(saved.append)
    window.notice_boxes["cetus"].setChecked(False)
    window.save()
    assert saved[-1].notices == {"baro": True, "cetus": False, "wish": True}


def test_saving_one_window_keeps_what_the_other_saved(tmp_path) -> None:
    from main import Preferences

    path = tmp_path / "s.json"
    preferences = Preferences(UserSettings(), path)
    preferences.save_fissures(FissureFilter(tiers=("Axi",)))
    preferences.save(UserSettings(read_buffs=False))  # a janela de configurações não conhece o filtro
    loaded = load_settings(path)
    assert loaded.read_buffs is False and loaded.fissures.tiers == ("Axi",)


def test_tray_opens_the_fissures(qapp) -> None:
    from ui.tray import TrayIcon

    tray, asked = TrayIcon(OverlayWindow()), []
    tray.fissures_requested.connect(lambda: asked.append(True))
    tray.fissures_action.trigger()
    assert asked == [True]


def test_poller_result_reaches_the_screen(overlay) -> None:
    from core.notices import NoticeWatcher
    from core.worldstate import BaroStatus, WorldState
    from main import publish_world

    watcher = NoticeWatcher()
    baro = BaroStatus("Orcus Relay (Pluto)", NOW + timedelta(minutes=1), NOW + timedelta(days=2))
    state = WorldState(baro=baro, fissures=(fissure(),))
    publish_world(overlay.signals, state, watcher, NOW)
    assert not overlay.fissures.isHidden() and overlay.notices.isHidden()
    publish_world(overlay.signals, state, watcher, NOW + timedelta(minutes=2))
    assert overlay.notices.text().startswith("Baro chegou")
