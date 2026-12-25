import sys

import pytest

from core.game_window import Rect, ScreenInfo, find_game_rect, game_area, to_logical


def test_no_scaling_keeps_rect() -> None:
    screens = [ScreenInfo(0, 0, 1920, 1080, 1.0)]
    assert to_logical(Rect(100, 50, 1280, 720), screens) == Rect(100, 50, 1280, 720)


def test_scaled_primary_screen() -> None:
    # Monitor 2560x1440 a 125%: o Qt enxerga 2048x1152.
    screens = [ScreenInfo(0, 0, 2048, 1152, 1.25)]
    assert to_logical(Rect(0, 0, 2560, 1440), screens) == Rect(0, 0, 2048, 1152)
    assert to_logical(Rect(250, 125, 1250, 750), screens) == Rect(200, 100, 1000, 600)


def test_second_screen_uses_its_own_scale() -> None:
    screens = [ScreenInfo(0, 0, 1920, 1080, 1.0), ScreenInfo(1920, 0, 1280, 720, 1.5)]
    assert to_logical(Rect(1920, 0, 1920, 1080), screens) == Rect(1920, 0, 1280, 720)
    assert to_logical(Rect(2220, 150, 600, 300), screens) == Rect(2120, 100, 400, 200)


def test_without_screens_returns_rect() -> None:
    assert to_logical(Rect(1, 2, 3, 4), []) == Rect(1, 2, 3, 4)


@pytest.mark.skipif(sys.platform == "win32", reason="fora do Windows não há janela do jogo")
def test_find_game_rect_outside_windows() -> None:
    assert find_game_rect("Warframe") is None


def test_chosen_resolution_gives_the_picture_inside_the_window() -> None:
    window = Rect(100, 0, 1920, 1200)
    assert game_area(window) == window
    assert game_area(window, "1280x800") == window  # mesma proporção: a imagem enche a janela
    assert game_area(window, "1920x1080") == Rect(100, 60, 1920, 1080)  # faixas em cima e embaixo
    assert game_area(Rect(0, 0, 3440, 1440), "2560x1440") == Rect(440, 0, 2560, 1440)  # e dos lados
    assert game_area(Rect(0, 0, 1366, 768), "1920x1080") == Rect(0, 0, 1366, 768)
    assert game_area(window, "lixo") == window


def test_minimized_game_is_running_even_without_a_visible_area(monkeypatch) -> None:
    """Overlay aberto com o jogo minimizado no meio da missão: ainda vale procurar a missão no log."""
    import ctypes
    import sys
    from types import SimpleNamespace

    from core.game_window import find_game_rect, is_game_running

    class Call:  # função do user32: aceita argtypes/restype e devolve sempre o mesmo
        def __init__(self, result: int) -> None:
            self.result = result

        def __call__(self, *args) -> int:
            return self.result

    def windows(handle: int) -> None:
        user32 = SimpleNamespace(
            FindWindowW=Call(handle), IsIconic=Call(1), GetClientRect=Call(0), ClientToScreen=Call(0)
        )
        monkeypatch.setattr(ctypes, "windll", SimpleNamespace(user32=user32), raising=False)

    monkeypatch.setattr(sys, "platform", "win32")
    windows(handle=7)
    assert find_game_rect("Warframe") is None and is_game_running("Warframe")
    windows(handle=0)
    assert not is_game_running("Warframe")
    monkeypatch.setattr(sys, "platform", "linux")
    assert not is_game_running("Warframe")
