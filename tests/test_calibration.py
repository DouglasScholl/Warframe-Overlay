"""Calibração: perfis por resolução, escala dos buffs e a janela de ajuste."""

import json
from pathlib import Path

import cv2
import numpy as np
import pytest
from PySide6.QtCore import QEvent, QPointF, QRectF, Qt
from PySide6.QtGui import QKeyEvent, QMouseEvent

from config import Region
from core.buffs import BuffReader, Effect, Registry, find_slots, normalize_row
from core.calibration import (
    AREAS,
    BUFF_BOX,
    BUFF_NAME_REGION,
    BUFF_ROW_REGION,
    BuffLayout,
    CalibrationStore,
    Profile,
    buff_layout,
)
from core.calibration_preview import CalibrationFrame, Preview, load_frame, preview
from core.game_window import Rect
from core.ocr import Preprocess, TextLine
from core.screen import region_to_pixels
from tests.test_buffs import blank, draw, line
from ui.calibration import CalibrationController, CalibrationWindow, drag_box

BASE = Rect(0, 0, 1440, 900)
FULL_HD = Rect(0, 0, 1920, 1080)


def close(a: Region, b: Region) -> bool:
    return np.allclose((a.x, a.y, a.w, a.h), (b.x, b.y, b.w, b.h), atol=1e-6)


def test_default_box_gives_the_measured_regions() -> None:
    layout = buff_layout(BUFF_BOX)
    assert close(layout.row, BUFF_ROW_REGION) and close(layout.name, BUFF_NAME_REGION)
    assert layout.scale(BASE) == pytest.approx(1) and layout.cut_top == 0
    assert BuffLayout().scale(FULL_HD) == pytest.approx(1.2)
    assert Profile().reward_label_y == 0.5


def test_store_keeps_one_profile_per_size_and_ignores_garbage(tmp_path: Path) -> None:
    path = tmp_path / "wf" / "calibration.json"
    box = Region(0.5, 0.03, 0.4, 0.05)
    store = CalibrationStore(path)
    store.save(1920, 1080, Profile({"buffs": box, "riven": AREAS["riven"].default}))
    assert store.profile(FULL_HD).box("buffs") == box
    assert store.profile(BASE) == Profile()
    again = CalibrationStore(path)
    assert close(again.profile(FULL_HD).box("buffs"), box)
    assert "riven" not in again.profile(FULL_HD).boxes  # igual ao padrão não é guardado
    data = json.loads(path.read_text())
    data["1920x1080"].update({"riven": [2, 0, 1, 1], "rewards": "x", "nada": [0, 0, 1, 1]})
    data["abc"] = {}
    path.write_text(json.dumps(data))
    assert list(CalibrationStore(path).profile(FULL_HD).boxes) == ["buffs"]
    path.write_text("[quebrado")
    assert CalibrationStore(path).profile(FULL_HD) == Profile()
    store.save(1920, 1080, Profile())  # voltar ao padrão apaga o perfil
    assert json.loads(path.read_text()) == {}


@pytest.mark.parametrize("scale", [0.8, 1.2, 1.6, 2.4])
def test_buff_row_of_any_size_is_read_as_the_reference(scale: float) -> None:
    row = blank(494, 63)
    draw(row, 100, "box")
    draw(row, 160, "cross")
    big = cv2.resize(row, None, fx=scale, fy=scale, interpolation=cv2.INTER_LINEAR)
    lines = [
        TextLine(text, 0.9, Rect(*(round(v * scale) for v in (x, 48, 16, 8))))
        for text, x in (("12,5", 102), ("x3", 162))
    ]
    game = Rect(0, 0, round(1440 * scale), round(900 * scale))
    found = find_slots(*normalize_row(big, lines, BuffLayout(), game))
    assert [value for *_, value in found] == ["12,5", "x3"]
    for (x0, x1, _), (a, b) in zip(found, ((100, 120), (160, 180))):
        assert abs(x0 - a) <= 2 and abs(x1 - b) <= 2


def test_row_cut_by_the_top_of_the_screen_keeps_the_bands_in_place() -> None:
    layout = buff_layout(Region(0.55, 5 / 900, 0.343, 37 / 900))  # ícones colados no alto
    assert layout.row.y == 0 and layout.cut_top * 900 == pytest.approx(12.5)
    height = region_to_pixels(layout.row, BASE).height
    image, lines = normalize_row(blank(494, height), [line("12,5", 100, 30)], layout, BASE)
    assert abs(image.shape[0] - 63) <= 1 and lines[0].box.top == 42


class Grabber:
    def __init__(self, image: np.ndarray) -> None:
        self.frame = CalibrationFrame(image)

    def capture_region(self, region, bounds=None):
        return self.frame.crop(region)


class Engine:
    """Lê o que o teste mandar, em pixels da tela inteira da fileira ou da faixa do nome."""

    settings = Preprocess()

    def __init__(self) -> None:
        self.row: list[TextLine] = []
        self.name: list[TextLine] = []
        self.name_shape: tuple[int, int] = (0, 0)
        self.text = ""

    def read_preprocessed(self, image) -> list[TextLine]:
        return self.name if image.shape[:2] == self.name_shape else self.row

    def read_line(self, image) -> tuple[str, float]:
        return "", 0.0

    def read_text(self, image) -> str:
        return self.text


def hud(game: Rect, scale: float, left: int, top: int) -> tuple[np.ndarray, Engine, Profile]:
    """Tela com dois ícones a partir de (left, top) e a caixa que o jogador desenharia."""
    screen = np.full((game.height, game.width, 3), 45, np.uint8)
    row = blank(300, 63)
    draw(row, 100, "box")
    draw(row, 160, "cross")
    part = cv2.resize(row[6:55], None, fx=scale, fy=scale, interpolation=cv2.INTER_LINEAR)
    screen[top : top + part.shape[0], left : left + part.shape[1]] = part
    height = 37 * scale  # os ícones do desenho têm 20 px, como os do jogo
    box = Region(left / game.width, top / game.height, 300 * scale / game.width, height / game.height)
    profile = Profile({"buffs": box})
    layout, engine = profile.buffs, Engine()
    crop, name = region_to_pixels(layout.row, game), region_to_pixels(layout.name, game)
    engine.row = [
        TextLine(text, 0.9, Rect(round(left + x * scale) - crop.left, round(top + 26 * scale) - crop.top,
                                 round(16 * scale), round(9 * scale)))
        for text, x in (("12,5", 102), ("x3", 162))
    ]
    engine.name = [TextLine("Wellspring", 0.99, Rect(
        round(left + 80 * scale) - name.left, 5, round(60 * scale), round(12 * scale)))]
    engine.name_shape = (name.height, name.width)
    return screen, engine, profile


@pytest.mark.parametrize(("game", "scale"), [(FULL_HD, 1.2), (Rect(0, 0, 3440, 1440), 1.6), (FULL_HD, 0.9)])
def test_calibrated_hud_is_read_live_and_in_the_preview(game: Rect, scale: float) -> None:
    screen, engine, profile = hud(game, scale, left=round(game.width * 0.4), top=60)
    shown = []
    reader = BuffReader(
        Grabber(screen), engine, Registry([("Wellspring", Effect("Energy"))]), shown.append,
        clock=lambda: 10.0, layout=lambda g: profile.buffs,
    )
    reader.step(game)
    assert [(view.name, view.duration) for view in shown[-1]] == [("Wellspring", "12,5s")]
    result = preview(CalibrationFrame(screen), profile, "buffs", engine, None, None)
    assert result.ok and "2 ícones" in result.text and "12,5  x3" in result.text and "Wellspring" in result.text
    first = result.marks[0]
    assert first.x * game.width == pytest.approx(game.width * 0.4 + 100 * scale, abs=4)
    assert first.y * game.height == pytest.approx(60, abs=2)


def test_recalibrating_live_starts_the_list_again() -> None:
    screen, engine, profile = hud(FULL_HD, 1.2, 700, 60)
    shown, now, layouts = [], [10.0], [profile.buffs]
    reader = BuffReader(
        Grabber(screen), engine, Registry([("Wellspring", Effect())]), shown.append,
        clock=lambda: now[0], layout=lambda g: layouts[0],
    )
    reader.step(FULL_HD)
    assert len(shown[-1]) == 1
    layouts[0], engine.row, engine.name = BuffLayout(), [], []
    now[0] += 2
    reader.step(FULL_HD)
    assert shown[-1] == []


def test_preview_explains_what_is_missing() -> None:
    frame, engine = CalibrationFrame(np.zeros((900, 1440, 3), np.uint8)), Engine()
    engine.text = "INVENTORY/MODS"
    assert preview(frame, Profile(), "header", engine, None, None).ok
    assert "Nenhum buff" in preview(frame, Profile(), "buffs", engine, None, None).text
    assert "não carregaram" in preview(frame, Profile(), "riven", engine, None, None).text
    assert "não carregou" in preview(frame, Profile(), "rewards", engine, None, None).text


def test_load_frame(tmp_path: Path) -> None:
    good = tmp_path / "calibração.png"
    good.write_bytes(cv2.imencode(".png", np.zeros((900, 1440, 3), np.uint8))[1].tobytes())
    assert load_frame(good).rect == BASE
    small = tmp_path / "p.png"
    small.write_bytes(cv2.imencode(".png", np.zeros((50, 50, 3), np.uint8))[1].tobytes())
    with pytest.raises(ValueError, match="pequeno"):
        load_frame(small)
    (tmp_path / "x.png").write_text("não é imagem")
    for bad in ("x.png", "ausente.png"):
        with pytest.raises(ValueError, match="abrir"):
            load_frame(tmp_path / bad)


def test_drag_box_stays_inside_the_picture() -> None:
    bounds, box, every = QRectF(0, 0, 100, 100), QRectF(10, 10, 40, 40), (True,) * 4
    assert drag_box(box, every, -50, 500, bounds) == QRectF(0, 60, 40, 40)
    assert drag_box(box, (False, False, True, True), 999, 5, bounds) == QRectF(10, 10, 90, 45)
    assert drag_box(box, (True, False, False, False), 999, 0, bounds).width() == 12  # nunca vira do avesso


class Worker:
    def __init__(self) -> None:
        self.frames, self.previews, self.paused = [], [], False

    def request_frame(self, on_done) -> None:
        self.frames.append(on_done)

    def request_preview(self, frame, profile, key, on_done) -> None:
        self.previews.append((profile, key, on_done))

    def set_paused(self, paused: bool) -> None:
        self.paused = paused


def mouse(window: CalibrationWindow, kind: QEvent.Type, point: QPointF) -> None:
    left = Qt.MouseButton.LeftButton
    event = QMouseEvent(kind, point, point, left, left, Qt.KeyboardModifier.NoModifier)
    {
        QEvent.Type.MouseButtonPress: window.mousePressEvent,
        QEvent.Type.MouseMove: window.mouseMoveEvent,
        QEvent.Type.MouseButtonRelease: window.mouseReleaseEvent,
    }[kind](event)


def test_capture_adjust_and_save(qapp, tmp_path: Path) -> None:
    worker, notes = Worker(), []
    store = CalibrationStore(tmp_path / "calibration.json")
    controller = CalibrationController(worker, store, notes.append)
    window = controller.window
    controller.start()
    worker.frames[0](None, "Jogo não encontrado")
    assert notes[-1] == "Jogo não encontrado" and not window.isVisible()
    controller.start()
    worker.frames[1](CalibrationFrame(np.zeros((1080, 1920, 3), np.uint8), "riven"), "")
    assert window.isVisible() and worker.paused and window.key == "riven"

    old = window.profile()
    window._ask_preview()
    before = window._box
    window.keyPressEvent(QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Right, Qt.KeyboardModifier.NoModifier))
    assert window._box.left() == pytest.approx(before.left() + 1)
    worker.previews[0][2](Preview("riven", True, "velho"))
    assert "velho" not in window.result.text() and window.profile() is not old
    window._ask_preview()
    worker.previews[1][2](Preview("riven", True, "Torid", (Region(0.1, 0.1, 0.1, 0.1),)))
    assert "Torid" in window.result.text()
    window.grab()  # desenha sem erro

    window.area.setCurrentIndex(window.area.findData("buffs"))
    zoom, origin = window._view()
    corner = [origin + QPointF(x, y) * zoom for x, y in ((600, 700), (1200, 745))]
    mouse(window, QEvent.Type.MouseButtonPress, corner[0])
    mouse(window, QEvent.Type.MouseMove, corner[1])
    mouse(window, QEvent.Type.MouseButtonRelease, corner[1])
    window.save.click()
    assert not window.isVisible() and not worker.paused
    saved = store.profile(FULL_HD)
    assert set(saved.boxes) == {"buffs", "riven"}
    assert close(saved.box("buffs"), Region(600 / 1920, 700 / 1080, 600 / 1920, 45 / 1080))


def test_cancel_and_default_change_nothing_on_disk(qapp, tmp_path: Path) -> None:
    worker, store = Worker(), CalibrationStore(tmp_path / "calibration.json")
    store.save(1920, 1080, Profile({"header": Region(0.1, 0.1, 0.2, 0.2)}))
    controller = CalibrationController(worker, store, lambda text: None)
    window = controller.window
    controller._show(CalibrationFrame(np.zeros((1080, 1920, 3), np.uint8), "header"))
    window.default.click()
    assert window.profile() == Profile()
    window.close()
    assert not worker.paused and "header" in store.profile(FULL_HD).boxes


def test_box_touching_the_screen_edge_survives_a_restart(tmp_path: Path) -> None:
    path = tmp_path / "calibration.json"
    x = 27 / 1920
    box = Region(x, 0.5, min(1893 / 1920, 1 - x), 0.5)
    CalibrationStore(path).save(1920, 1080, Profile({"rewards": box}))
    assert CalibrationStore(path).profile(FULL_HD).box("rewards") == box
