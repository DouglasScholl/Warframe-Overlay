import pytest

from config import DEFAULT_CONFIG, Config, Region


def test_default_config() -> None:
    assert DEFAULT_CONFIG.reads_per_second == 2.0
    assert DEFAULT_CONFIG.regions == {"riven": Region(0.03, 0.36, 0.94, 0.52)}
    assert DEFAULT_CONFIG.hide_from_capture
    assert DEFAULT_CONFIG.hover_box == (0.22, 0.34)


@pytest.mark.parametrize(
    "args",
    [(-0.1, 0, 0.5, 0.5), (0, 1.0, 0.5, 0.5), (0, 0, 0, 0.5), (0.6, 0, 0.5, 0.5), (0, 0.6, 0.5, 0.5)],
)
def test_region_rejects_values_outside_screen(args: tuple[float, float, float, float]) -> None:
    with pytest.raises(ValueError):
        Region(*args)


@pytest.mark.parametrize("rate", [1.9, 3.1])
def test_read_rate_must_be_between_two_and_three(rate: float) -> None:
    with pytest.raises(ValueError):
        Config(reads_per_second=rate)


def test_read_rate_accepts_limits() -> None:
    assert Config(reads_per_second=3.0).reads_per_second == 3.0


def test_window_tracking_defaults_and_validation() -> None:
    assert DEFAULT_CONFIG.game_window_title == "Warframe"
    assert DEFAULT_CONFIG.window_poll_ms == 500
    with pytest.raises(ValueError):
        Config(game_window_title="")
    with pytest.raises(ValueError):
        Config(window_poll_ms=10)


def test_mission_patterns_are_calibrated_by_default() -> None:
    assert DEFAULT_CONFIG.eelog_mission_pattern is not None
    assert DEFAULT_CONFIG.eelog_mission_end_pattern is not None
    assert DEFAULT_CONFIG.eelog_path is None
    assert Config(eelog_mission_pattern=None).eelog_mission_pattern is None


def test_mission_pattern_is_validated() -> None:
    Config(eelog_mission_pattern=r"x (?P<mission>.+)")
    with pytest.raises(ValueError):
        Config(eelog_mission_pattern=r"sem grupo (.+)")
    with pytest.raises(ValueError):
        Config(eelog_mission_end_pattern=r"(sem fechar")
