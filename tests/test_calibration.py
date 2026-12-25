"""Calibração: perfis por resolução, escala dos buffs e a janela de ajuste."""

import json
from pathlib import Path

import cv2
import numpy as np
import pytest
from PySide6.QtCore import QEvent, QPointF, QRectF, Qt
from PySide6.QtGui import QKeyEvent, QMouseEvent

from config import Region
from core.buff_hud import HudReading, HudSlot, Icon, Row
from core.buff_search import Sight, look, measure_scale, search
from core.buffs import BuffReader, Effect, Registry
from core.calibration import (
    AREAS,
    BuffLayout,
    CalibrationStore,
    Profile,
)
from core.calibration_preview import CalibrationFrame, Preview, load_frame, preview
from core.game_window import Rect
from tests.hud_scene import Engine, Scene, blank, put
from ui.calibration import CalibrationController, CalibrationWindow, drag_box

BASE = Rect(0, 0, 1440, 900)
FULL_HD = Rect(0, 0, 1920, 1080)


def close(a: Region, b: Region) -> bool:
    return np.allclose((a.x, a.y, a.w, a.h), (b.x, b.y, b.w, b.h), atol=1e-6)


def test_default_area_covers_the_measured_hud() -> None:
    layout = BuffLayout()
    assert layout.scale(BASE) == 1 and layout.scale(FULL_HD) == pytest.approx(1.2)
    # Prints reais: buffs até x 1275 e y 77 em 1440x900; o placar começa em x ~1296.
    area = layout.region(BASE)
    assert (area.x * 1440, area.y, area.w * 1440, area.h * 900) == pytest.approx((646, 0, 640, 200), abs=0.5)
    wide = layout.region(FULL_HD)  # presa à borda direita, qualquer que seja a proporção
    assert (1 - wide.x - wide.w) * 1920 == pytest.approx(154 * 1.2, abs=0.5)
    assert Profile().buffs == layout and Profile().reward_label_y == 0.5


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


class Grabber:
    def __init__(self, image: np.ndarray) -> None:
        self.frame = CalibrationFrame(image)

    def capture_region(self, region, bounds=None):
        return self.frame.crop(region)


def hud(game: Rect, scale: float, left: int, top: int) -> tuple[np.ndarray, Engine, Profile]:
    """Tela com dois ícones (o topo deles em `top`) e a caixa que o jogador desenharia."""
    screen = np.full((game.height, game.width, 3), 45, np.uint8)
    engine = Engine()
    engine.scene = Scene().row([(100, "box", "12,5"), (143, "cross", "x3")])
    engine.scene.write_name("Wellspring", 100)
    engine.scene.image = engine.scene.image[:, :300]
    put(screen, engine.scene, left, top - 40 * scale, scale)
    box = Region(left / game.width, top / game.height, 300 * scale / game.width, 37 * scale / game.height)
    return screen, engine, Profile({"buffs": box})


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
    assert first.x * game.width == pytest.approx(game.width * 0.4 + 90 * scale, abs=4)
    assert first.y * game.height == pytest.approx(60 - 4 * scale, abs=3)


def test_recalibrating_live_starts_the_list_again() -> None:
    screen, engine, profile = hud(FULL_HD, 1.2, 700, 60)
    shown, now, layouts = [], [10.0], [profile.buffs]
    reader = BuffReader(
        Grabber(screen), engine, Registry([("Wellspring", Effect())]), shown.append,
        clock=lambda: now[0], layout=lambda g: layouts[0],
    )
    reader.step(FULL_HD)
    assert len(shown[-1]) == 1
    layouts[0] = BuffLayout(Region(0, 0.5, 0.3, 45 / 1080))  # caixa num lugar sem buffs
    now[0] += 2
    reader.step(FULL_HD)
    assert shown[-1] == []


LAPTOP = Rect(0, 0, 1920, 1200)  # tela do print em que o calibrador não achava os buffs
ICONS = [(460, "box", "3,7"), (503, "cross", "60%"), (546, "diag", "244"), (589, "blob", "1")]
LEAN = -0.07  # a fileira do jogo sobe para a direita


def mission(game: Rect, scale: float, icons=ICONS) -> tuple[np.ndarray, Engine]:
    """Tela em missão, com a fileira no lugar em que o jogo a desenha (preso ao canto direito)."""
    screen, engine = np.full((game.height, game.width, 3), 45, np.uint8), Engine()
    engine.scene = Scene().row(icons, slope=LEAN)
    x = icons[0][0]
    engine.scene.write_name("Wellspring", x, 50 + LEAN * (x - 640))
    put(screen, engine.scene, game.width - (154 + 640) * scale, 0, scale)
    return screen, engine


def around(game: Rect, scale: float, top: float, bottom: float, left: float = 446, right: float = 603) -> Region:
    """Caixa do jogador, dada em pixels de 1440x900 na área dos buffs."""
    x = game.width - (154 + 640 - left) * scale
    return Region(x / game.width, top * scale / game.height, (right - left) * scale / game.width,
                  (bottom - top) * scale / game.height)


class Live:
    """O leitor ao vivo sobre uma tela parada."""

    def __init__(self, screen: np.ndarray, engine: Engine, box: Region | None) -> None:
        self.grabber, self.now, self.shown = Grabber(screen), 10.0, [[]]
        self.profile = Profile({"buffs": box} if box else {})
        self.captures = 0
        self.unnamed: list[int] = []
        self.reader = BuffReader(
            self, engine, Registry([("Wellspring", Effect("Energy"))]), self.shown.append,
            clock=lambda: self.now, layout=lambda g: self.profile.buffs, on_unnamed=self.unnamed.append,
        )

    def capture_region(self, region, bounds=None):
        self.captures += 1
        return self.grabber.capture_region(region)

    def step(self, game: Rect, times: int = 1) -> list[tuple[str, str]]:
        for _ in range(times):
            self.now += 0.6
            self.grabber.frame.image[0, 0] = 255 - self.grabber.frame.image[0, 0]  # o jogo nunca para
            self.reader._detector.forget("buffs")
            self.reader.step(game)
        return [(view.name, view.duration) for view in self.shown[-1] if view.active]


# Do topo do ícone mais alto ao pé do número mais baixo são 45 px: apertada, justa, com folga e com muita.
@pytest.mark.parametrize(("top", "bottom"), [(54, 86), (52, 89), (43, 89), (36, 96), (20, 120), (0, 150)])
def test_any_box_around_the_buffs_reads_them(top: float, bottom: float) -> None:
    screen, engine = mission(LAPTOP, 4 / 3)
    box = around(LAPTOP, 4 / 3, top, bottom)
    assert Live(screen, engine, box).step(LAPTOP) == [("Wellspring", "3,7s")]
    result = preview(CalibrationFrame(screen), Profile({"buffs": box}), "buffs", engine, None, None)
    assert result.ok and "4 ícones" in result.text and "3,7  60%  244  1" in result.text
    assert len(result.marks) == 4


@pytest.mark.parametrize("box", [
    Region(0, 0, 1, 1),  # o arrasto do recorte de tela do Windows esticou a caixa
    Region(0.1, 0.6, 0.3, 0.05),  # num lugar sem buffs
    Region(0.7, 0.03, 0.2, 0.02),  # fina demais
])
def test_a_useless_box_does_not_turn_the_buffs_off(box: Region) -> None:
    screen, engine = mission(LAPTOP, 4 / 3)
    assert Live(screen, engine, box).step(LAPTOP) == [("Wellspring", "3,7s")]
    result = preview(CalibrationFrame(screen), Profile({"buffs": box}), "buffs", engine, None, None)
    assert result.ok and "4 ícones" in result.text


@pytest.mark.parametrize("size", [0.7, 0.85, 1.0, 1.2, 1.4])
def test_hud_size_is_measured_without_calibrating(size: float) -> None:
    screen, engine = mission(LAPTOP, 4 / 3 * size)
    assert Live(screen, engine, None).step(LAPTOP) == [("Wellspring", "3,7s")]


def test_a_buff_that_enters_to_the_left_of_a_tight_box_is_read() -> None:
    more = [(417, "blob", "9,1"), *ICONS]
    screen, engine = mission(LAPTOP, 4 / 3, more)
    live = Live(screen, engine, around(LAPTOP, 4 / 3, 43, 89))
    assert live.step(LAPTOP) == [("Wellspring", "9,1s")]


def test_the_measured_size_survives_when_only_one_buff_is_left() -> None:
    small = 4 / 3 * 0.7
    screen, engine = mission(LAPTOP, small)
    live = Live(screen, engine, None)
    live.step(LAPTOP)
    one, engine.scene = mission(LAPTOP, small, ICONS[:1])[0], mission(LAPTOP, small, ICONS[:1])[1].scene
    live.grabber.frame = CalibrationFrame(one)
    live.reader.reset()  # outra missão: precisa ler de novo, sem dois ícones para medir
    assert live.step(LAPTOP) == [("Wellspring", "3,7s")]


def test_blue_scenery_does_not_take_the_place_of_a_single_buff() -> None:
    """Dois desenhos azuis com um "número" só: não bastam para trocar o tamanho do HUD."""
    engine = Engine()
    engine.scene = Scene().row([(400, "box", "7"), (460, "cross", "")], y=100, gap=30, half=28)
    screen = np.full((1200, 1920, 3), 45, np.uint8)
    put(screen, engine.scene, 1920 - 794 * 4 / 3, 0, 4 / 3)
    capture = CalibrationFrame(screen).crop
    buff = HudSlot(589, 54, 20, blank(20, 20), "3,7")
    seen = Sight(BuffLayout(), screen, 4 / 3, HudReading([buff], [Row((Icon(589, 54, 20, 20),), 0, 0)]))
    fake = measure_scale(capture(BuffLayout().search_area(LAPTOP)), 4 / 3)
    assert fake is not None and look(capture, engine, LAPTOP, BuffLayout(measured=fake)).read == 1
    assert search(capture, engine, LAPTOP, seen) is seen


def test_looking_for_the_row_is_rare_when_there_is_nothing_to_find() -> None:
    live = Live(np.full((1200, 1920, 3), 45, np.uint8), Engine(), None)
    live.step(LAPTOP, 20)  # 12 segundos
    assert live.captures <= 20 + 5


def test_buffs_without_a_name_are_reported_after_a_while() -> None:
    screen, engine = mission(LAPTOP, 4 / 3)
    engine.scene.names = []  # o jogo já apagou o nome
    live = Live(screen, engine, None)
    assert live.step(LAPTOP, 2) == [] and not any(live.unnamed)  # o nome ainda pode aparecer
    live.step(LAPTOP, 10)
    assert live.unnamed[-1] == 4
    live.reader.reset()
    assert live.unnamed[-1] == 0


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


def test_a_lost_button_release_does_not_keep_stretching_the_box(qapp, tmp_path: Path) -> None:
    """O recorte de tela do Windows abre no meio do arrasto e fica com o "soltar" do mouse."""
    window = CalibrationController(Worker(), CalibrationStore(tmp_path / "c.json"), lambda text: None).window
    window.open(CalibrationFrame(np.zeros((1200, 1920, 3), np.uint8), "buffs"), Profile())
    zoom, origin = window._view()
    at = [origin + QPointF(x, y) * zoom for x, y in ((600, 700), (900, 760), (1900, 1190))]
    mouse(window, QEvent.Type.MouseButtonPress, at[0])
    mouse(window, QEvent.Type.MouseMove, at[1])
    box = window._box
    none = Qt.MouseButton.NoButton
    window.mouseMoveEvent(QMouseEvent(QEvent.Type.MouseMove, at[2], at[2], none, none, Qt.KeyboardModifier.NoModifier))
    assert window._box == box
    window.close()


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
