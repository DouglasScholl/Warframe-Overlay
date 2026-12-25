"""Esconder de prints vale para toda janela do programa, não só para os painéis."""

import pytest
from PySide6.QtWidgets import QComboBox, QLabel, QVBoxLayout, QWidget

import ui.capture
from ui.capture import CaptureShield


@pytest.fixture
def affinity(monkeypatch: pytest.MonkeyPatch) -> dict[int, bool]:
    """Id da janela -> escondida dos prints? (no lugar da chamada ao Windows)"""
    windows: dict[int, bool] = {}
    monkeypatch.setattr(ui.capture, "set_hidden_from_capture", windows.__setitem__)
    return windows


@pytest.fixture
def shield(qapp):
    made = CaptureShield(qapp, hide=True)
    yield made
    qapp.removeEventFilter(made)


def test_any_window_is_hidden_as_soon_as_it_shows(qapp, shield, affinity) -> None:
    window, other = QWidget(), QWidget()
    child = QLabel("dentro", window)
    window.show()
    assert affinity == {int(window.winId()): True}
    other.show()
    assert affinity[int(other.winId())] is True
    assert child.isVisible() and len(affinity) == 2  # só janelas, não cada peça


def test_open_lists_are_hidden_too(qapp, shield, affinity) -> None:
    window = QWidget()
    pick = QComboBox()
    pick.addItems(["a", "b"])
    QVBoxLayout(window).addWidget(pick)
    window.show()
    pick.showPopup()
    assert affinity[int(pick.view().window().winId())] is True
    pick.hidePopup()


def test_changing_the_option_reaches_the_windows_already_open(qapp, shield, affinity) -> None:
    window = QWidget()
    window.show()
    shield.set_hide(False)
    assert affinity[int(window.winId())] is False
    shield.set_hide(True)
    assert affinity[int(window.winId())] is True


def test_saving_the_options_does_not_touch_a_closed_list(qapp, shield, affinity) -> None:
    """Numa lista já fechada, o Windows 11 deixava a moldura dela vazia na tela até sair do overlay."""
    window = QWidget()
    pick = QComboBox()
    pick.addItems(["Automática", "1920 x 1080"])
    QVBoxLayout(window).addWidget(pick)
    window.show()
    pick.showPopup()
    pick.hidePopup()
    affinity.clear()
    shield.set_hide(True)
    assert affinity == {int(window.winId()): True}


@pytest.mark.parametrize("hide", [True, False])
def test_a_closed_window_gets_the_new_option_when_it_opens_again(qapp, shield, affinity, hide: bool) -> None:
    closed = QWidget()
    shield.set_hide(not hide)
    closed.show()
    closed.hide()
    shield.set_hide(hide)
    assert affinity[int(closed.winId())] is (not hide)
    closed.show()
    assert affinity[int(closed.winId())] is hide
