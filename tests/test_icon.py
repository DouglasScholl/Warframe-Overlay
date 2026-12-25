import math
import struct
from pathlib import Path

import pytest

SIZES = (16, 20, 24, 32, 40, 48, 64, 96, 128, 256)  # os que o Windows pede de 100% a 200% de escala


def test_app_icon_has_every_size(qapp) -> None:
    from ui.tray import ICON_SIZES, icon_image, make_icon

    icon = make_icon()
    assert tuple(sorted(s.width() for s in icon.availableSizes())) == ICON_SIZES == SIZES
    image = icon_image(32)
    assert image.width() == 32 and image.pixelColor(16, 16).alpha() == 255
    assert image.pixelColor(0, 0).alpha() == 0


@pytest.mark.parametrize("size", SIZES)
def test_the_ring_passes_in_front_of_the_planet(qapp, size: int) -> None:
    """Do planeta para fora, cortando o anel: planeta, vão, anel e fundo, mesmo com 16 px."""
    from ui.tray import icon_image

    image = icon_image(size)
    tilt = math.radians(28)

    def light(distance: float) -> int:
        x, y = 0.5 + distance * math.sin(tilt), 0.5 + distance * math.cos(tilt)
        return image.pixelColor(int(x * size), int(y * size)).lightness()

    line = [light(step / 200) for step in range(66)]
    planet, ring = light(-0.08), max(line[22:40])  # o planeta acima do centro, longe do vão
    gap = min(line[: 22 + line[22:40].index(ring)])
    assert planet > 230 and ring > 190
    assert gap < min(planet, ring) - 70
    assert line[-1] < 40


@pytest.mark.parametrize("size", SIZES)
def test_the_dark_disc_has_a_rim(qapp, size: int) -> None:
    """Sem o aro, o disco some no papel de parede escuro."""
    from ui.tray import icon_image

    image = icon_image(size)
    edge = max(image.pixelColor(size // 2, y).lightness() for y in range(max(1, size // 32) + 1))
    inside = image.pixelColor(size // 2, round(size * 0.12)).lightness()
    assert edge > inside + 35


def test_ico_file_lists_png_images(qapp, tmp_path: Path) -> None:
    import tools.make_icon as make

    from ui.tray import icon_image

    out = tmp_path / "wf.ico"
    make.write_ico(out, [(16, make.png_bytes(icon_image(16))), (256, make.png_bytes(icon_image(256)))])
    data = out.read_bytes()
    assert struct.unpack("<HHH", data[:6]) == (0, 1, 2)
    first = struct.unpack("<BBBBHHII", data[6:22])
    second = struct.unpack("<BBBBHHII", data[22:38])
    assert first[0] == 16 and second[0] == 0  # 0 = 256 px
    assert data[first[7] : first[7] + 8] == b"\x89PNG\r\n\x1a\n"
