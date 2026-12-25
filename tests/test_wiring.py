"""O main.py ligando as janelas novas: da bandeja e dos sinais até a tela."""

import threading
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from core.game_window import Rect
from core.health import Monitor
from core.marks import Marks
from core.notices import NoticeWatcher
from core.offers import Offer
from core.settings import UserSettings, load_settings
from core.today import Task
from core.worldstate import WorldState
from tests.test_health import READING
from ui.overlay import OverlayWindow
from ui.signals import OverlaySignals
from ui.tray import TrayIcon

NOW = datetime.now(UTC)
TASK = Task("sortie:1", "sortie", "Sortie", NOW - timedelta(hours=1), NOW + timedelta(hours=5))
ALERT = Offer("alert", "a1", "alerta em Olympus (Mars)", ("Orokin Cell",), NOW - timedelta(hours=1), NOW + timedelta(hours=1))


def test_world_answer_reaches_the_today_window(qapp) -> None:
    from main import publish_world, start_today

    signals, tray = OverlaySignals(), TrayIcon(OverlayWindow())
    window, set_wishes = start_today(signals, tray, Marks(), wishes=())
    publish_world(signals, WorldState(tasks=(TASK,), offers=(ALERT,)), NoticeWatcher(), NOW)
    assert list(window.rows) == ["sortie:1"] and window.wished_title.isHidden()
    set_wishes(("Orokin Cell",))  # marcou no Codex: aparece sem esperar a próxima consulta
    assert not window.wished_title.isHidden()
    set_wishes(())
    assert window.wished_title.isHidden()
    assert window.isHidden()
    tray.today_action.trigger()
    assert window.isVisible()
    window.dismiss()


class Help:
    def __init__(self, tmp_path: Path, first_run: bool) -> None:
        from main import Preferences, start_help
        from ui.settings import SettingsWindow

        self.path = tmp_path / "settings.json"
        self.overlay = OverlayWindow()
        self.tray = TrayIcon(self.overlay)
        self.preferences = Preferences(UserSettings(wishes=("Forma",)), self.path)
        self.settings = SettingsWindow(self.preferences.current, self.overlay.set_panel_enabled)
        self.settings.saved.connect(self.preferences.save)
        self.monitor = Monitor(
            window=lambda: Rect(0, 0, 1920, 1200), game_open=lambda: True, visible=self.overlay.user_visible)
        self.monitor.reader = lambda: READING
        self.goodbyes: list[int] = []
        self.health, self.welcome = start_help(
            self.monitor, self.tray, self.overlay, self.settings, self.preferences,
            window=lambda: Rect(0, 0, 1920, 1200), first_run=first_run, on_first_done=lambda: self.goodbyes.append(1),
        )


def test_health_opens_from_the_tray_and_its_buttons_work(qapp, tmp_path: Path) -> None:
    h = Help(tmp_path, first_run=False)
    assert h.welcome.isHidden()
    h.overlay.set_user_visible(False)
    h.tray.health_action.trigger()
    assert h.health.isVisible() and h.health.list.buttons["overlay"].isVisibleTo(h.health)
    h.health.list.buttons["overlay"].click()
    assert h.overlay.user_visible()
    asked = []
    for name in ("pick_mission", "settings", "calibration", "buffs"):
        getattr(h.tray, f"{name}_requested").connect(lambda name=name: asked.append(name))
    for action in ("mission", "settings", "calibrate", "buffs"):
        h.health.action_requested.emit(action)
    assert asked == ["pick_mission", "settings", "calibration", "buffs"]
    h.health.dismiss()


def test_every_button_leads_somewhere(qapp, tmp_path: Path) -> None:
    from main import help_actions
    from ui.health import ACTIONS

    h = Help(tmp_path, first_run=False)
    assert set(help_actions(h.tray, h.overlay)) == set(ACTIONS)


def test_first_run_opens_the_guide_and_saves_the_choices(qapp, tmp_path: Path) -> None:
    h = Help(tmp_path, first_run=True)
    assert h.welcome.isVisible() and h.goodbyes == []
    assert h.welcome.resolution.itemText(0) == "Automática (janela de 1920 x 1200)"
    h.welcome.next.click()
    h.welcome.panel_boxes["drops"].click()
    h.welcome.next.click()
    h.welcome.next.click()
    assert h.welcome.isHidden() and h.goodbyes == [1]
    saved = load_settings(h.path)
    assert saved.panel_enabled("drops") is False and saved.wishes == ("Forma",)
    # Reabrir pela janela de saúde: traz o que está valendo e não repete o aviso da bandeja.
    h.health.open()
    h.health.guide_requested.emit()
    assert h.welcome.isVisible() and h.health.isHidden() and h.welcome.step == 0
    assert not h.welcome.panel_boxes["drops"].isChecked()
    h.welcome.dismiss()
    assert h.goodbyes == [1]


def test_recording_goes_from_the_tray_to_the_reader_and_back(qapp, tmp_path: Path) -> None:
    from main import start_recording

    signals, tray = OverlaySignals(), TrayIcon(OverlayWindow())
    asked: list[bool] = []

    def set_recording(on: bool, tell) -> None:
        asked.append(on)
        # O leitor responde da thread dele; o menu só pode mudar na da interface.
        thread = threading.Thread(target=tell, args=(on, "Gravação salva: 12s, 1 MB.", None if on else tmp_path))
        thread.start()
        thread.join()

    start_recording(signals, tray, set_recording)
    tray.record_action.trigger()
    assert tray.record_action.text() == "Gravar buffs"
    qapp.processEvents()
    assert tray.record_action.text() == "Parar gravação"
    tray.record_action.trigger()
    qapp.processEvents()
    assert tray.record_action.text() == "Gravar buffs"
    assert asked == [True, False]


def test_index_is_loaded_once_for_everyone(monkeypatch) -> None:
    import main

    loads: list[int] = []
    answers = [None, "índice"]

    class Client:
        def __init__(self, folder) -> None:
            pass

        def load_index(self):
            loads.append(1)
            return answers.pop(0), ""

    monkeypatch.setattr(main, "CodexClient", Client)
    load = main.shared_index()
    assert load() is None  # sem rede: tenta de novo na próxima
    assert [load(), load(), len(loads)] == ["índice", "índice", 2]


def test_demo_fills_the_new_windows(qapp) -> None:
    from main import emit_demo_data

    signals, tasks, offers = OverlaySignals(), [], []
    signals.tasks_changed.connect(tasks.extend)
    signals.offers_changed.connect(offers.extend)
    emit_demo_data(signals)
    assert {task.kind for task in tasks} >= {"sortie", "archon", "daily", "steel"} and offers
