import threading

import cv2
import numpy as np
import pytest

from config import FULL_SCREEN
from core.game_window import Rect
from core.ocr import (
    OcrResult,
    OcrWorker,
    Preprocess,
    TextLine,
    parse_rapidocr,
    preprocess,
    read_region,
)
from core.screen import ChangeDetector


class FakeGrabber:
    def __init__(self, images: list[np.ndarray]) -> None:
        self.images = images
        self.calls = 0
        self.closed = False

    def capture_region(self, region, bounds=None) -> np.ndarray:
        image = self.images[min(self.calls, len(self.images) - 1)]
        self.calls += 1
        return image

    def close(self) -> None:
        self.closed = True


class FakeEngine:
    settings = Preprocess()

    def __init__(self) -> None:
        self.calls = 0

    def read_preprocessed(self, image: np.ndarray) -> list[TextLine]:
        self.calls += 1
        return [TextLine(f"leitura {self.calls}", 1.0, Rect(0, 0, 1, 1))]


def frame(value: int) -> np.ndarray:
    return np.full((10, 20, 3), value, np.uint8)


def test_preprocess_gray_and_upscaled() -> None:
    out = preprocess(frame(100), Preprocess(scale=2.0, contrast=1.0))
    assert out.shape == (20, 40)
    assert out.dtype == np.uint8
    assert int(out[0, 0]) == 100


def test_preprocess_contrast_spreads_around_mid_gray() -> None:
    settings = Preprocess(scale=1.0, contrast=2.0)
    assert int(preprocess(frame(100), settings)[0, 0]) == 72
    assert int(preprocess(frame(160), settings)[0, 0]) == 192
    assert int(preprocess(frame(250), settings)[0, 0]) == 255


def test_preprocess_rejects_bad_settings() -> None:
    with pytest.raises(ValueError):
        Preprocess(scale=0.5)


def test_parse_rapidocr_maps_boxes_back_and_sorts() -> None:
    raw = [
        [[[20, 100], [220, 100], [220, 140], [20, 140]], "segunda", 0.9],
        [[[40, 20], [200, 20], [200, 60], [40, 60]], "primeira", 0.8],
    ]
    assert parse_rapidocr(raw, scale=2.0) == [
        TextLine("primeira", 0.8, Rect(20, 10, 80, 20)),
        TextLine("segunda", 0.9, Rect(10, 50, 100, 20)),
    ]


def test_parse_rapidocr_handles_no_text() -> None:
    assert parse_rapidocr(None) == []


def test_read_region_only_reprocesses_when_image_changes() -> None:
    grabber = FakeGrabber([frame(1), frame(1), frame(2)])
    engine = FakeEngine()
    detector = ChangeDetector()
    args = ("riven", FULL_SCREEN, None, grabber, engine, detector)

    first = read_region(*args)
    assert isinstance(first, OcrResult)
    assert first.region == "riven"
    assert first.lines[0].text == "leitura 1"
    assert first.total_ms == first.capture_ms + first.preprocess_ms + first.ocr_ms

    assert read_region(*args) is None
    assert engine.calls == 1

    assert read_region(*args).lines[0].text == "leitura 2"


def test_worker_runs_off_the_calling_thread_and_stops() -> None:
    grabber = FakeGrabber([frame(1), frame(2), frame(3)])
    got_two = threading.Event()
    results: list[OcrResult] = []
    threads: set[int] = set()

    def on_result(result: OcrResult) -> None:
        results.append(result)
        threads.add(threading.get_ident())
        if len(results) >= 2:
            got_two.set()

    worker = OcrWorker(
        {"riven": FULL_SCREEN},
        locate=lambda: Rect(0, 0, 20, 10),
        on_result=on_result,
        reads_per_second=200,
        engine_factory=FakeEngine,
        grabber_factory=lambda: grabber,
    )
    worker.start()
    assert got_two.wait(5)
    worker.stop()
    worker.join(5)

    assert not worker.is_alive()
    assert grabber.closed
    assert threads == {worker.ident}
    assert threading.get_ident() not in threads


def test_worker_reads_nothing_without_game_window() -> None:
    grabber = FakeGrabber([frame(1)])
    worker = OcrWorker(
        {"riven": FULL_SCREEN},
        locate=lambda: None,
        on_result=lambda result: pytest.fail("não devia ler"),
        reads_per_second=200,
        engine_factory=FakeEngine,
        grabber_factory=lambda: grabber,
    )
    worker.start()
    worker.join(0.1)
    worker.stop()
    worker.join(5)
    assert grabber.calls == 0


def test_wrong_rapidocr_version_gives_a_clear_instruction() -> None:
    from core.ocr import OcrSetupError, check_ocr_version

    check_ocr_version("1.4.4")
    for wrong in ("1.2.3", "1.3.24", "ausente"):
        with pytest.raises(OcrSetupError, match="Python 3.12"):
            check_ocr_version(wrong)


def test_rapidocr_reads_synthetic_text() -> None:
    """Texto desenhado em código (NÃO é print do jogo): valida só a integração."""
    pytest.importorskip("rapidocr_onnxruntime")
    from core.ocr import OcrEngine

    image = np.full((120, 520, 3), 20, np.uint8)
    cv2.putText(image, "Hello Overlay", (20, 50), cv2.FONT_HERSHEY_SIMPLEX, 1.0, (230, 230, 230), 2)
    cv2.putText(image, "Second Line 42", (20, 100), cv2.FONT_HERSHEY_SIMPLEX, 1.0, (230, 230, 230), 2)

    lines = OcrEngine().read_lines(image)

    assert [line.text for line in lines] == ["Hello Overlay", "Second Line 42"]
    first = lines[0].box
    assert 0 <= first.left < 60 and 0 <= first.top < 60
    assert first.left + first.width <= 520 and first.top + first.height <= 120
