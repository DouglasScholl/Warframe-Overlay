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
    window, closed = QWidget(), QWidget()
    window.show()
    closed.show()
    closed.hide()
    shield.set_hide(False)
    assert affinity[int(window.winId())] is affinity[int(closed.winId())] is False
    later = QWidget()
    later.show()
    assert int(later.winId()) not in affinity  # nada a fazer: já aparece em prints
    shield.set_hide(True)
    assert affinity[int(window.winId())] is affinity[int(later.winId())] is True
