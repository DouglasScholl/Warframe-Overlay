"""Primeira abertura guiada: o jogo, o que mostrar e um teste rápido."""

from dataclasses import replace

import pytest

from core.game_window import Rect
from core.health import diagnose
from core.settings import PANELS, UserSettings
from tests.test_health import GOOD


@pytest.fixture
def window(qapp):
    from ui.welcome import WelcomeWindow

    out = WelcomeWindow(UserSettings(), lambda: diagnose(state["facts"]))
    state["facts"] = replace(GOOD, window=None, game_open=False)
    out.chosen_log = []
    out.chosen.connect(lambda panels, resolution: out.chosen_log.append((panels, resolution)))
    return out


state = {"facts": GOOD}


def test_three_steps_forward_and_back(window) -> None:
    window.open()
    assert window.step == 0 and window.section.text() == "O jogo" and not window.back.isVisibleTo(window)
    window.next.click()
    assert window.step == 1 and window.section.text() == "O que mostrar" and window.back.isVisibleTo(window)
    window.back.click()
    assert window.step == 0
    window.next.click()
    window.next.click()
    assert window.step == 2 and window.section.text() == "Teste rápido" and window.next.text() == "Pronto"
    window.next.click()
    assert not window.isVisible()


def test_choices_are_saved_on_each_step(window) -> None:
    window.open()
    window.resolution.setCurrentIndex(window.resolution.findData("1920x1080"))
    window.next.click()
    assert window.chosen_log[-1] == ({key: True for key in PANELS}, "1920x1080")
    window.panel_boxes["drops"].click()
    window.next.click()
    assert window.chosen_log[-1][0]["drops"] is False


def test_closing_in_the_middle_keeps_what_was_chosen_and_says_goodbye_once(window) -> None:
    goodbyes = []
    window.finished.connect(lambda: goodbyes.append(1))
    window.open()
    window.next.click()
    window.panel_boxes["riven"].click()
    window.dismiss()
    assert window.chosen_log[-1][0]["riven"] is False and goodbyes == [1]


def test_quick_test_follows_the_game(window) -> None:
    window.open()
    window.next.click()
    window.next.click()
    assert set(window.list.texts()) == {"game", "log", "reader", "buffs"}
    assert "Abra o jogo" in window.hint.text()
    state["facts"] = GOOD
    window.refresh()
    assert "Tudo funcionando" in window.hint.text()
    assert window.list.texts()["buffs"] == "Buffs: 5 na tela, 3 com nome."


def test_shows_the_window_it_found(window) -> None:
    window.set_window(Rect(0, 0, 1920, 1200))
    assert window.resolution.itemText(0) == "Automática (janela de 1920 x 1200)"


def test_reopening_starts_from_the_first_step_with_the_current_choices(window) -> None:
    window.open()
    window.next.click()
    window.dismiss()
    window.set_settings(UserSettings(panels={**{key: True for key in PANELS}, "baro": False}, resolution="1280x720"))
    window.open()
    assert window.step == 0 and window.resolution.currentData() == "1280x720"
    assert not window.panel_boxes["baro"].isChecked()


def test_guide_choices_enter_the_settings_form(qapp) -> None:
    """Sem isso, salvar as Configurações depois desfaria o que foi escolhido no passo a passo."""
    from ui.settings import SettingsWindow

    toggled, saved = [], []
    settings = SettingsWindow(UserSettings(hud_size=80), lambda key, on: toggled.append((key, on)))
    settings.saved.connect(saved.append)
    settings.choose({**{key: True for key in PANELS}, "drops": False}, "1920x1080")
    assert toggled == [("drops", False)]
    assert (saved[-1].panel_enabled("drops"), saved[-1].resolution, saved[-1].hud_size) == (False, "1920x1080", 80)
    settings.save()
    assert saved[-1].panel_enabled("drops") is False


def test_window_shrinks_when_a_line_loses_its_hint(window, qapp) -> None:
    window.open()
    window.next.click()
    window.next.click()
    qapp.processEvents()
    state["facts"] = GOOD  # a dica "Abra o Warframe..." some
    window.refresh()
    height = window.height()
    qapp.processEvents()
    window.refit()
    assert window.height() == height  # já estava certa, sem esperar o próximo evento
