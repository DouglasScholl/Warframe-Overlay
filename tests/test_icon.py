import struct
from pathlib import Path


def test_app_icon_has_every_size(qapp) -> None:
    from ui.tray import ICON_SIZES, icon_image, make_icon

    icon = make_icon()
    assert sorted(s.width() for s in icon.availableSizes()) == sorted(ICON_SIZES)
    image = icon_image(32)
    assert image.width() == 32 and image.pixelColor(16, 16).alpha() == 255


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
