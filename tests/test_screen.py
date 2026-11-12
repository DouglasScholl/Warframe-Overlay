import numpy as np

from config import FULL_SCREEN, Region
from core.game_window import Rect
from core.screen import ChangeDetector, image_hash, region_to_pixels


def test_region_to_pixels_on_base_resolution() -> None:
    bounds = Rect(0, 0, 1920, 1080)
    assert region_to_pixels(FULL_SCREEN, bounds) == bounds
    assert region_to_pixels(Region(0.25, 0.10, 0.50, 0.20), bounds) == Rect(480, 108, 960, 216)


def test_region_to_pixels_follows_window_offset_and_size() -> None:
    bounds = Rect(100, 50, 1280, 720)
    assert region_to_pixels(Region(0.25, 0.10, 0.50, 0.20), bounds) == Rect(420, 122, 640, 144)


def test_hash_depends_on_pixels_and_shape() -> None:
    image = np.zeros((4, 6, 3), np.uint8)
    other = image.copy()
    other[0, 0, 0] = 1
    assert image_hash(image) == image_hash(image.copy())
    assert image_hash(image) != image_hash(other)
    assert image_hash(image) != image_hash(image.reshape(6, 4, 3))


def test_change_detector_skips_identical_image() -> None:
    detector = ChangeDetector()
    image = np.zeros((4, 4, 3), np.uint8)
    assert detector.changed("a", image)
    assert not detector.changed("a", image.copy())
    assert detector.changed("b", image)
    image[1, 1] = 255
    assert detector.changed("a", image)
    detector.forget("a")
    assert detector.changed("a", image)
