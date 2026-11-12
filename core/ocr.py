"""OCR local com RapidOCR. Nada sai da máquina (os modelos vêm no pacote).

Fluxo de uma leitura: captura -> hash (pula se não mudou) -> pré-processamento
(cinza, contraste, ampliação) -> OCR -> linhas de texto com posição.
OcrWorker faz isso em uma thread própria, para não travar a interface.
"""

from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Protocol

import cv2
import numpy as np

from config import Region
from core.game_window import Rect
from core.screen import ChangeDetector, Image, ScreenGrabber

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Preprocess:
    """Parâmetros do pré-processamento.

    scale: fator de ampliação (texto pequeno lê melhor ampliado).
    contrast: ganho de contraste em torno do cinza médio (1.0 = sem mudança).
    """

    scale: float = 2.0
    contrast: float = 1.5

    def __post_init__(self) -> None:
        if self.scale < 1 or self.contrast <= 0:
            raise ValueError("scale deve ser >= 1 e contrast > 0")


@dataclass(frozen=True)
class TextLine:
    """Uma linha lida. A posição é em pixels da imagem original (antes de ampliar)."""

    text: str
    score: float
    box: Rect


@dataclass(frozen=True)
class OcrResult:
    """Resultado de uma leitura de região, com os tempos medidos em ms."""

    region: str
    lines: list[TextLine]
    capture_ms: float
    preprocess_ms: float
    ocr_ms: float

    @property
    def total_ms(self) -> float:
        return self.capture_ms + self.preprocess_ms + self.ocr_ms


def preprocess(image: Image, settings: Preprocess = Preprocess()) -> Image:
    """Escala de cinza, contraste e ampliação. Devolve imagem de 1 canal."""
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY) if image.ndim == 3 else image
    if settings.contrast != 1.0:
        gray = cv2.convertScaleAbs(
            gray, alpha=settings.contrast, beta=128 * (1 - settings.contrast)
        )
    if settings.scale != 1.0:
        gray = cv2.resize(
            gray, None, fx=settings.scale, fy=settings.scale, interpolation=cv2.INTER_CUBIC
        )
    return gray


def _box_to_rect(points: list[list[float]], scale: float) -> Rect:
    xs = [p[0] / scale for p in points]
    ys = [p[1] / scale for p in points]
    left, top = min(xs), min(ys)
    return Rect(round(left), round(top), round(max(xs) - left), round(max(ys) - top))


def parse_rapidocr(raw: list | None, scale: float = 1.0) -> list[TextLine]:
    """Converte a saída do RapidOCR ([[4 pontos], texto, score], ...) em linhas.

    Ordena de cima para baixo e, na mesma altura, da esquerda para a direita.
    """
    lines = [
        TextLine(str(text), float(score), _box_to_rect(points, scale))
        for points, text, score in raw or []
    ]
    return sorted(lines, key=lambda line: (line.box.top, line.box.left))


class OcrEngine:
    """Wrapper do RapidOCR. Carregar os modelos leva um tempo: crie uma vez só."""

    def __init__(self, settings: Preprocess = Preprocess()) -> None:
        from rapidocr_onnxruntime import RapidOCR

        self.settings = settings
        self._engine = RapidOCR()

    def read_lines(self, image: Image) -> list[TextLine]:
        """Pré-processa a imagem e devolve as linhas de texto com posição."""
        return self.read_preprocessed(preprocess(image, self.settings))

    def read_preprocessed(self, image: Image) -> list[TextLine]:
        """OCR de uma imagem já pré-processada com self.settings."""
        raw, _ = self._engine(image)
        return parse_rapidocr(raw, self.settings.scale)


class LineReader(Protocol):
    settings: Preprocess

    def read_preprocessed(self, image: Image) -> list[TextLine]: ...


class RegionGrabber(Protocol):
    def capture_region(self, region: Region, bounds: Rect | None = None) -> Image: ...

    def close(self) -> None: ...


def read_region(
    name: str,
    region: Region,
    bounds: Rect | None,
    grabber: RegionGrabber,
    engine: LineReader,
    detector: ChangeDetector,
) -> OcrResult | None:
    """Uma leitura: captura e, se a imagem mudou, faz OCR. None = sem mudança."""
    t0 = time.perf_counter()
    image = grabber.capture_region(region, bounds)
    t1 = time.perf_counter()
    if not detector.changed(name, image):
        return None
    prepared = preprocess(image, engine.settings)
    t2 = time.perf_counter()
    lines = engine.read_preprocessed(prepared)
    t3 = time.perf_counter()
    return OcrResult(name, lines, (t1 - t0) * 1000, (t2 - t1) * 1000, (t3 - t2) * 1000)


class OcrWorker(threading.Thread):
    """Lê as regiões periodicamente em uma thread separada.

    locate: devolve o retângulo de referência em pixels nativos (janela do
        jogo) ou None quando o jogo não está visível; nesse caso nada é lido.
    on_result: chamado NA THREAD DO WORKER a cada região que mudou. Para
        atualizar a interface, emita um sinal Qt dentro dele.
    """

    def __init__(
        self,
        regions: dict[str, Region],
        locate: Callable[[], Rect | None],
        on_result: Callable[[OcrResult], None],
        reads_per_second: float = 2.0,
        engine_factory: Callable[[], LineReader] = OcrEngine,
        grabber_factory: Callable[[], RegionGrabber] = ScreenGrabber,
    ) -> None:
        super().__init__(name="wf-overlay-ocr", daemon=True)
        self._regions = dict(regions)
        self._locate = locate
        self._on_result = on_result
        self._interval = 1.0 / reads_per_second
        self._engine_factory = engine_factory
        self._grabber_factory = grabber_factory
        self._stop_event = threading.Event()

    def stop(self) -> None:
        """Pede o encerramento; use join() para esperar."""
        self._stop_event.set()

    def run(self) -> None:
        # mss e o motor de OCR são criados aqui para pertencerem a esta thread.
        grabber = self._grabber_factory()
        engine = self._engine_factory()
        detector = ChangeDetector()
        try:
            while not self._stop_event.is_set():
                started = time.perf_counter()
                try:
                    self._read_all(grabber, engine, detector)
                except Exception:
                    log.exception("falha na leitura de tela")
                elapsed = time.perf_counter() - started
                self._stop_event.wait(max(0.0, self._interval - elapsed))
        finally:
            grabber.close()

    def _read_all(
        self, grabber: RegionGrabber, engine: LineReader, detector: ChangeDetector
    ) -> None:
        bounds = self._locate()
        if bounds is None:
            return
        for name, region in self._regions.items():
            if self._stop_event.is_set():
                return
            result = read_region(name, region, bounds, grabber, engine, detector)
            if result is not None:
                self._on_result(result)
