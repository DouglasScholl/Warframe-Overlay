"""Gravador: guarda o que o leitor de buffs viu numa missão, para repassar a leitura depois."""

from __future__ import annotations

import json
import shutil
import time
from collections.abc import Callable
from pathlib import Path

import cv2
import numpy as np

from core.buff_recorder import SECONDS, BuffRecorder, read_recording
from core.buffs import BuffView
from core.calibration import BuffLayout
from tests.hud_scene import Engine, Scene
from tests.test_buffs import GAME, LEFT, REGISTRY, FakeGrabber, Harness


def recorded(tmp_path: Path) -> tuple[Harness, BuffRecorder]:
    h = Harness()
    h.reader.recorder = BuffRecorder(tmp_path / "gravacoes")
    return h, h.reader.recorder


def test_each_reading_leaves_its_image_and_what_was_understood(tmp_path: Path) -> None:
    h, recorder = recorded(tmp_path)
    h.frame([(300, "box", "25,8")], name="Wellspring", under=300)
    h.frame([(300, "box", "24,8")])
    notes = [json.loads(line) for line in (recorder.folder / "leitura.jsonl").read_text("utf-8").splitlines()]
    images = [note["image"] for note in notes if "image" in note]
    assert sorted(p.name for p in recorder.folder.glob("*.jpg")) == images == ["0001.jpg", "0002.jpg"]
    assert ["Wellspring"] in [note["names"] for note in notes if "names" in note]
    shown = [note["buffs"] for note in notes if "buffs" in note]
    assert [(b["name"], b["duration"]) for b in shown[-1]] == [("Wellspring", "24,8s")]
    assert [note["t"] for note in notes] == sorted(note["t"] for note in notes)
    assert notes[0]["t"] == 0  # o tempo conta da primeira leitura


def test_the_saved_image_is_the_strip_that_was_read(tmp_path: Path) -> None:
    h, recorder = recorded(tmp_path)
    h.frame([(300, "box", "25,8")])
    saved = cv2.imread(str(recorder.folder / "0001.jpg"))
    assert saved.shape == h.grabber.image.shape
    assert np.abs(saved.astype(int) - h.grabber.image).mean() < 2


def test_nothing_is_created_before_the_first_reading(tmp_path: Path) -> None:
    recorder = BuffRecorder(tmp_path / "gravacoes")
    recorder.note(0.0, clear=True)
    assert not (tmp_path / "gravacoes").exists()
    assert not recorder.over(10_000)  # esperando a missão: o tempo ainda não corre
    assert recorder.summary() == "Nada foi gravado: a leitura de buffs só acontece em missão."


def test_time_runs_from_the_first_reading(tmp_path: Path) -> None:
    recorder = BuffRecorder(tmp_path)
    recorder.frame(100.0, np.zeros((20, 20, 3), np.uint8), BuffLayout(), BuffLayout(), GAME)
    assert not recorder.over(100 + SECONDS - 1)
    assert recorder.over(100 + SECONDS)


def test_summary_tells_how_long_and_how_big(tmp_path: Path) -> None:
    recorder = BuffRecorder(tmp_path)
    noise = np.random.default_rng(0).integers(0, 255, (600, 800, 3), np.uint8)
    for t in (0.0, 40.0, 95.0):
        recorder.frame(t, noise, BuffLayout(), BuffLayout(), GAME)
    size = sum(p.stat().st_size for p in recorder.folder.iterdir()) / 1e6
    assert recorder.summary() == f"Gravação salva: 1min 35s, {size:.0f} MB."


def test_what_the_reader_already_knew_goes_along(tmp_path: Path) -> None:
    known = tmp_path / "desenhos.npz"
    known.write_bytes(b"desenhos")
    recorder = BuffRecorder(tmp_path / "gravacoes", known=(known, tmp_path / "nao_existe.json"))
    recorder.frame(0.0, np.zeros((20, 20, 3), np.uint8), BuffLayout(), BuffLayout(), GAME)
    assert (recorder.folder / "desenhos.npz").read_bytes() == b"desenhos"


def test_a_full_disk_does_not_stop_the_reading(tmp_path: Path) -> None:
    (tmp_path / "gravacoes").write_text("um arquivo no lugar da pasta")
    h, recorder = recorded(tmp_path)
    shown = h.frame([(300, "box", "25,8")], name="Wellspring", under=300)
    assert [b.name for b in shown] == ["Wellspring"]
    assert recorder.over(0)  # acaba na hora
    assert recorder.summary().startswith("Não foi possível gravar os buffs")


def test_a_folder_deleted_during_the_recording_is_only_a_message(tmp_path: Path) -> None:
    h, recorder = recorded(tmp_path)
    h.frame([(300, "box", "25,8")])
    shutil.rmtree(recorder.folder)
    assert recorder.summary().startswith("Não foi possível gravar os buffs")
    h.frame([(300, "box", "24,8")])
    assert recorder.over(0)


def test_the_recording_replays_the_same_mission(tmp_path: Path) -> None:
    """O que o leitor mostrou no jogo é o que ele mostra lendo a gravação."""
    from tools.replay_buffs import replay

    h, recorder = recorded(tmp_path)
    scenes: list[Scene] = []

    def step(*args, **kwargs) -> None:
        h.frame(*args, **kwargs)
        scenes.append(h.engine.scene)

    step([(300, "box", "25,8")], name="Wellspring", under=300)
    step([(260, "cross", "18,0"), (300, "box", "24,8")], name="Momentous Bulwark", under=260)
    h.reader.reset()  # outra missão
    step([(300, "cross", "9,0")], name="Momentous Bulwark", under=300)
    step([(300, "cross", "8,0")])

    engine, turn = Engine(), iter(scenes)

    def next_scene() -> None:
        engine.scene = next(turn)

    steps = list(replay(recorder.folder, engine, REGISTRY, before=next_scene))
    assert len(steps) == 4
    assert all(s.now == s.then for s in steps)
    assert {b.name for b in steps[1].now} == {"Momentous Bulwark", "Wellspring"}
    assert [(b.name, b.duration) for b in steps[3].now] == [("Momentous Bulwark", "8,0s")]


def test_a_recording_without_some_of_its_images_replays_the_rest(tmp_path: Path) -> None:
    """A que chegou em 2026-12-25 tinha 87 notas e 81 imagens."""
    from tools.replay_buffs import replay

    h, recorder = recorded(tmp_path)
    for value in ("25,8", "24,8", "23,8"):
        h.frame([(300, "box", value)])
    (recorder.folder / "0002.jpg").unlink()
    assert [step.image for step in replay(recorder.folder, Engine(), REGISTRY)] == ["0001.jpg", "0003.jpg"]


def test_the_clock_of_another_computer_is_not_a_difference() -> None:
    """O tempo mostrado desconta o que a leitura demorou, e isso muda de um PC para outro."""
    from tools.replay_buffs import same

    before = [BuffView("Wellspring", duration="12,8s"), BuffView("Roar", stacks=3)]
    assert same(before, [BuffView("Wellspring", duration="13,3s"), BuffView("Roar", stacks=3)])
    assert not same(before, [BuffView("Wellspring", duration="16,8s"), BuffView("Roar", stacks=3)])
    assert not same(before, [BuffView("Wellspring", duration="12,8s"), BuffView("Roar", stacks=4)])
    assert not same(before, before[:1]) and not same(None, before)


def test_a_recording_cut_in_the_middle_still_opens(tmp_path: Path) -> None:
    h, recorder = recorded(tmp_path)
    h.frame([(300, "box", "25,8")])
    notes = recorder.folder / "leitura.jsonl"
    whole = len(read_recording(recorder.folder))
    notes.write_text(notes.read_text("utf-8") + '{"t": 1.0, "ima', "utf-8")  # o PC desligou no meio da linha
    assert len(read_recording(recorder.folder)) == whole


# --- o leitor de tela liga e desliga ---


class Told:
    """O que o leitor avisou sobre a gravação."""

    def __init__(self) -> None:
        self.calls: list[tuple[bool, str, Path | None]] = []

    def __call__(self, on: bool, text: str, folder: Path | None) -> None:
        self.calls.append((on, text, folder))


def worker_with(tmp_path: Path, on_buffs: Callable | None = lambda buffs: None, engine_factory=None):
    from config import DEFAULT_CONFIG
    from core.screens import ScreenWorker

    engine, grabber = Engine(), FakeGrabber()
    engine.scene = Scene().row([(LEFT, "box", "25,8")])
    grabber.image = engine.scene.image
    grabber.close = lambda: None
    return ScreenWorker(
        DEFAULT_CONFIG, lambda: GAME, lambda: None, None, lambda: (None, None),
        lambda g, n: None, lambda t: None, lambda p: None, lambda n: None,
        on_buffs=on_buffs, buff_folder=tmp_path, tick_seconds=0.01,
        engine_factory=engine_factory or (lambda: engine), grabber_factory=lambda: grabber,
    )


def wait(condition: Callable[[], bool]) -> bool:
    until = time.monotonic() + 10
    while not condition() and time.monotonic() < until:
        time.sleep(0.02)
    return condition()


def test_worker_records_until_told_to_stop(tmp_path: Path) -> None:
    worker, told = worker_with(tmp_path), Told()
    worker.start()
    try:
        worker.set_recording(True, told)
        assert wait(lambda: any(tmp_path.glob("gravacoes/*/0001.jpg")))
        assert [on for on, _, _ in told.calls] == [True]
        worker.set_recording(False, told)
        assert wait(lambda: len(told.calls) == 2)
        on, text, folder = told.calls[1]
        assert not on and text.startswith("Gravação salva") and (folder / "leitura.jsonl").exists()
        count = len(list(folder.glob("*.jpg")))
        time.sleep(0.6)
        assert len(list(folder.glob("*.jpg"))) == count
    finally:
        worker.stop()
        worker.join(5)


def test_worker_stops_the_recording_by_itself(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr("core.buff_recorder.SECONDS", 0.05)
    worker, told = worker_with(tmp_path), Told()
    worker.start()
    try:
        worker.set_recording(True, told)
        assert wait(lambda: len(told.calls) == 2)
        assert told.calls[1][0] is False
    finally:
        worker.stop()
        worker.join(5)


def test_worker_without_buff_reading_says_so(tmp_path: Path) -> None:
    worker, told = worker_with(tmp_path, on_buffs=None), Told()
    worker.start()
    try:
        worker.set_recording(True, told)
        assert wait(lambda: len(told.calls) == 1)
        assert told.calls[0] == (False, "A leitura de buffs não está funcionando: veja Saúde do overlay.", None)
    finally:
        worker.stop()
        worker.join(5)


def test_worker_that_failed_to_start_says_so(tmp_path: Path) -> None:
    def broken():
        raise RuntimeError("sem OCR")

    worker, told = worker_with(tmp_path, engine_factory=broken), Told()
    worker.start()
    worker.join(5)
    worker.set_recording(True, told)
    assert [on for on, _, _ in told.calls] == [False]


def test_view_fields_are_the_ones_saved() -> None:
    """Mudar BuffView não pode deixar gravação antiga impossível de abrir."""
    from tools.replay_buffs import view_from

    assert view_from({"name": "Wellspring", "campo_de_outra_versao": 1}) == BuffView("Wellspring")
