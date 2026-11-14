import pytest

from config import Config
from core.hotkey import MOD_ALT, MOD_CONTROL, MOD_SHIFT, MOD_WIN, parse_hotkey


def test_parses_modifiers_and_letter() -> None:
    assert parse_hotkey("Ctrl+Shift+O") == (MOD_CONTROL | MOD_SHIFT, ord("O"))
    assert parse_hotkey(" alt + win + 7 ") == (MOD_ALT | MOD_WIN, ord("7"))


def test_parses_function_keys() -> None:
    assert parse_hotkey("Ctrl+F1") == (MOD_CONTROL, 0x70)
    assert parse_hotkey("Shift+F24") == (MOD_SHIFT, 0x87)


@pytest.mark.parametrize(
    "text", ["O", "Ctrl+", "Ctrl++O", "Hyper+O", "Ctrl+F25", "Ctrl+Space", "Ctrl+ç"]
)
def test_rejects_invalid(text: str) -> None:
    with pytest.raises(ValueError):
        parse_hotkey(text)


def test_config_validates_hotkey() -> None:
    assert Config().toggle_hotkey == "Ctrl+Shift+O"
    assert Config(toggle_hotkey=None).toggle_hotkey is None
    with pytest.raises(ValueError):
        Config(toggle_hotkey="O")


def test_global_hotkey_is_noop_outside_windows(qapp, monkeypatch) -> None:
    from ui.hotkey import GlobalHotkey

    monkeypatch.setattr("sys.platform", "linux")
    hotkey = GlobalHotkey("Ctrl+Shift+O")
    assert hotkey.register() is False
    hotkey.unregister()
