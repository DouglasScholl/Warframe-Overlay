import json
from pathlib import Path

from config import DEFAULT_CONFIG
from core.settings import PANELS, UserSettings, load_settings, save_settings


def test_missing_or_broken_file_gives_defaults(tmp_path: Path) -> None:
    assert load_settings(tmp_path / "nao_existe.json") == UserSettings()
    broken = tmp_path / "s.json"
    broken.write_text("{oops", encoding="utf-8")
    assert load_settings(broken) == UserSettings()
    broken.write_text("[1, 2]", encoding="utf-8")
    assert load_settings(broken) == UserSettings()


def test_round_trip_and_apply(tmp_path: Path) -> None:
    path = tmp_path / "wf" / "settings.json"
    settings = UserSettings()
    settings.panels["baro"] = False
    settings.hide_in_combat = False
    settings.codex_hotkey = None
    save_settings(settings, path)
    loaded = load_settings(path)
    assert loaded == settings
    assert not loaded.panel_enabled("baro") and loaded.panel_enabled("riven")
    config = loaded.apply(DEFAULT_CONFIG)
    assert config.hide_in_combat is False and config.codex_hotkey is None


def test_wrong_types_and_bad_hotkeys_fall_back(tmp_path: Path) -> None:
    path = tmp_path / "settings.json"
    path.write_text(
        json.dumps(
            {
                "panels": {"baro": "não", "riven": False, "inventado": False},
                "hide_in_combat": "sim",
                "toggle_hotkey": "Ctrl+Shift+M",  # igual ao do market: inválido
            }
        ),
        encoding="utf-8",
    )
    loaded = load_settings(path)
    assert loaded.panels == {**{k: True for k in PANELS}, "riven": False}
    assert loaded.hide_in_combat is True
    assert loaded.toggle_hotkey == "Ctrl+Shift+O"
    assert loaded.validate() is None


def test_settings_window_toggles_panels_live_and_validates(qapp) -> None:
    from ui.overlay import OverlayWindow
    from ui.settings import SettingsWindow
    from ui.signals import OverlaySignals
    from core.market import ItemPrice

    overlay = OverlayWindow()
    signals = OverlaySignals()
    overlay.connect_signals(signals)
    window = SettingsWindow(UserSettings(), overlay.set_panel_enabled)
    saved = []
    window.saved.connect(saved.append)

    signals.price_changed.emit(ItemPrice("Item X", 15))
    assert not overlay.market.isHidden()
    window.panel_boxes["market"].setChecked(False)
    assert overlay.market.isHidden()
    signals.price_changed.emit(ItemPrice("Item Y", 20))
    assert overlay.market.isHidden()  # desligado continua escondido com dados novos
    window.panel_boxes["market"].setChecked(True)
    assert not overlay.market.isHidden()

    window.hotkey_edits["codex_hotkey"].setText("Ctrl+Shift+O")
    window.save()
    assert saved == [] and "diferentes" in window.error.text()

    window.hotkey_edits["codex_hotkey"].setText("")
    window.behavior_boxes["read_buffs"].setChecked(False)
    window.save()
    assert saved[-1].codex_hotkey is None and saved[-1].read_buffs is False


def test_rewards_can_be_turned_off(qapp) -> None:
    from core.market import ItemPrice
    from core.screens import RewardTag
    from ui.overlay import OverlayWindow

    overlay = OverlayWindow()
    overlay.set_panel_enabled("rewards", False)
    overlay.rewards.set_tags([RewardTag("X", ItemPrice("X", 3), 15, 0.5, 0.5)])
    assert overlay.rewards.texts() == []


def test_resolution_is_chosen_from_the_list(qapp, tmp_path: Path) -> None:
    from core.game_window import RESOLUTIONS, Rect
    from ui.settings import SettingsWindow

    path = tmp_path / "s.json"
    path.write_text('{"resolution": "7x7"}', encoding="utf-8")
    assert load_settings(path).resolution == ""  # fora da lista: automático
    saved = []
    window = SettingsWindow(UserSettings(), lambda key, on: None)
    window.saved.connect(saved.append)
    assert window.resolution.count() == len(RESOLUTIONS) + 1 and window.current().resolution == ""
    window.set_window(Rect(0, 0, 1920, 1200))
    assert window.resolution.itemText(0) == "Automática (janela de 1920 x 1200)"
    window.resolution.setCurrentIndex(window.resolution.findData("1920x1080"))
    window.save()
    save_settings(saved[-1], path)
    assert load_settings(path).resolution == "1920x1080"
    assert SettingsWindow(load_settings(path), lambda key, on: None).resolution.currentData() == "1920x1080"


def test_ducat_limit_is_saved_and_tolerates_a_bad_file(tmp_path: Path) -> None:
    path = tmp_path / "settings.json"
    save_settings(UserSettings(ducat_limit=15), path)
    assert load_settings(path).ducat_limit == 15
    for bad in (True, "10", -1, 1000, None):
        path.write_text(json.dumps({"ducat_limit": bad}), encoding="utf-8")
        assert load_settings(path).ducat_limit == UserSettings().ducat_limit


def test_ducat_limit_is_chosen_in_the_settings_window(qapp) -> None:
    from ui.settings import SettingsWindow

    window = SettingsWindow(UserSettings(ducat_limit=8), lambda key, on: None)
    assert window.current().ducat_limit == 8
    window.ducats.setCurrentIndex(window.ducats.findData(0))
    assert window.current().ducat_limit == 0
    hand_made = SettingsWindow(UserSettings(ducat_limit=7), lambda key, on: None)  # editado no arquivo
    assert hand_made.current().ducat_limit == 7


def test_look_is_saved_and_tolerates_a_bad_file(tmp_path: Path) -> None:
    path = tmp_path / "settings.json"
    save_settings(UserSettings(hud_size=70, hud_background=0), path)
    assert (load_settings(path).hud_size, load_settings(path).hud_background) == (70, 0)
    for size, background in ((True, False), ("70", "0"), (59, -1), (101, 101), (None, None), (70.5, 0.5)):
        path.write_text(json.dumps({"hud_size": size, "hud_background": background}), encoding="utf-8")
        assert (load_settings(path).hud_size, load_settings(path).hud_background) == (100, 100)


def test_look_changes_while_dragging_and_is_kept_on_save(qapp) -> None:
    from ui.settings import SettingsWindow

    window = SettingsWindow(UserSettings(hud_size=80, hud_background=35), lambda key, on: None)
    seen, saved = [], []
    window.look_changed.connect(lambda size, background: seen.append((size, background)))
    window.saved.connect(saved.append)
    assert (window.current().hud_size, window.current().hud_background) == (80, 35)
    assert [text.text() for text in window.look_values.values()] == ["80%", "35%"]
    window.look_bars["hud_size"].setValue(60)
    window.look_bars["hud_background"].setValue(0)
    assert seen == [(60, 35), (60, 0)]
    assert [text.text() for text in window.look_values.values()] == ["60%", "0%"]
    window.save()
    assert (saved[-1].hud_size, saved[-1].hud_background) == (60, 0)


def test_bar_follows_the_mouse_in_steps_of_five(qapp) -> None:
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtTest import QTest
    from ui.window import Slide

    bar = Slide(0, 100, 100, 1.0)
    bar.resize(300, bar.sizeHint().height())
    left = Qt.MouseButton.LeftButton
    QTest.mouseClick(bar, left, pos=QPoint(0, 10))
    assert bar.value() == 0
    QTest.mouseClick(bar, left, pos=QPoint(299, 10))
    assert bar.value() == 100
    QTest.mousePress(bar, left, pos=QPoint(150, 10))
    assert bar.value() == 50
    QTest.mouseMove(bar, QPoint(113, 10))
    assert bar.value() % 5 == 0 and 30 <= bar.value() <= 40
    QTest.mouseRelease(bar, left, pos=QPoint(113, 10))
    before = bar.value()
    QTest.keyClick(bar, Qt.Key.Key_Right)
    assert bar.value() == before + 5
