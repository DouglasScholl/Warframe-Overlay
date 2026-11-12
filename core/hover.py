"""Fluxo de hover: item sob o cursor -> nome por OCR -> preço no market.

Só leitura: a posição do cursor vem do Qt (lida pela interface e guardada em
CursorState), a tela é capturada com mss e nada é enviado ao jogo.

Para não gastar CPU com o mouse em movimento, a leitura só acontece quando o
cursor está parado desde a leitura anterior e a imagem ao redor dele mudou.
"""

from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable

from config import FULL_SCREEN
from core.game_window import Rect
from core.market import ItemPrice, MarketClient, MarketItem, MarketItems
from core.ocr import LineReader, OcrEngine, RegionGrabber, preprocess
from core.screen import ChangeDetector, ScreenGrabber

log = logging.getLogger(__name__)

Point = tuple[int, int]

# Distância máxima, em fração da janela do jogo, entre o cursor e o centro do
# nome do item. Medido em prints 1440x900: o nome fica na mesma coluna do ícone
# (células de ~135 px) e até ~110 px abaixo do centro dele.
NAME_MAX_DX = 0.07
NAME_MAX_DY = 0.15


class CursorState:
    """Última posição do cursor em pixels nativos, compartilhada entre threads."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._position: Point | None = None

    def set(self, position: Point | None) -> None:
        with self._lock:
            self._position = position

    def get(self) -> Point | None:
        with self._lock:
            return self._position


def hover_box(cursor: Point, game: Rect, size: tuple[float, float]) -> Rect | None:
    """Retângulo ao redor do cursor, com tamanho em fração da janela do jogo.

    Fica sempre dentro da janela. None se o cursor está fora dela.
    """
    x, y = cursor
    inside = game.left <= x < game.left + game.width and game.top <= y < game.top + game.height
    if not inside:
        return None
    width = max(1, min(game.width, round(size[0] * game.width)))
    height = max(1, min(game.height, round(size[1] * game.height)))
    left = min(max(x - width // 2, game.left), game.left + game.width - width)
    top = min(max(y - height // 2, game.top), game.top + game.height - height)
    return Rect(left, top, width, height)


class HoverReader:
    """Uma leitura de hover por chamada de step(). Sem thread própria (testável)."""

    def __init__(
        self,
        items: MarketItems,
        client: MarketClient,
        grabber: RegionGrabber,
        engine: LineReader,
        cursor: Callable[[], Point | None],
        locate: Callable[[], Rect | None],
        on_price: Callable[[ItemPrice | None], None],
        box_size: tuple[float, float],
    ) -> None:
        self._items = items
        self._client = client
        self._grabber = grabber
        self._engine = engine
        self._cursor = cursor
        self._locate = locate
        self._on_price = on_price
        self._box_size = box_size
        self._detector = ChangeDetector()
        self._last_cursor: Point | None = None
        self._current: MarketItem | None = None

    def step(self) -> None:
        cursor = self._cursor()
        game = self._locate()
        box = hover_box(cursor, game, self._box_size) if cursor and game else None
        if box is None:
            self._last_cursor = None
            self._show(None)
            return
        if cursor != self._last_cursor:
            self._last_cursor = cursor  # ainda em movimento: espera parar
            return
        image = self._grabber.capture_region(FULL_SCREEN, box)
        if not self._detector.changed("hover", image):
            return
        lines = self._engine.read_preprocessed(preprocess(image, self._engine.settings))
        # As posições do OCR são relativas ao recorte; o cursor também.
        point = (cursor[0] - box.left, cursor[1] - box.top)
        self._show(
            self._items.nearest(
                lines, point, NAME_MAX_DX * game.width, NAME_MAX_DY * game.height
            )
        )

    def _show(self, item: MarketItem | None) -> None:
        if item == self._current:
            return
        self._current = item
        self._on_price(self._client.lowest_sell(item) if item else None)


class HoverWorker(threading.Thread):
    """Roda o fluxo de hover em uma thread própria, na frequência configurada.

    on_price e on_note são chamados NA THREAD DO WORKER: use sinais Qt.
    """

    def __init__(
        self,
        client: MarketClient,
        cursor: Callable[[], Point | None],
        locate: Callable[[], Rect | None],
        on_price: Callable[[ItemPrice | None], None],
        on_note: Callable[[str], None],
        box_size: tuple[float, float],
        reads_per_second: float = 2.0,
        engine_factory: Callable[[], LineReader] = OcrEngine,
        grabber_factory: Callable[[], RegionGrabber] = ScreenGrabber,
    ) -> None:
        super().__init__(name="wf-overlay-hover", daemon=True)
        self._client = client
        self._cursor = cursor
        self._locate = locate
        self._on_price = on_price
        self._on_note = on_note
        self._box_size = box_size
        self._interval = 1.0 / reads_per_second
        self._engine_factory = engine_factory
        self._grabber_factory = grabber_factory
        self._stop_event = threading.Event()

    def stop(self) -> None:
        self._stop_event.set()

    def run(self) -> None:
        result = self._client.load_items()
        self._on_note(result.note)
        if result.items is None:
            return
        try:
            grabber = self._grabber_factory()
            engine = self._engine_factory()
        except Exception:
            log.exception("captura de tela ou OCR indisponível")
            self._on_note("preço: captura de tela ou OCR indisponível")
            return
        reader = HoverReader(
            result.items,
            self._client,
            grabber,
            engine,
            self._cursor,
            self._locate,
            self._on_price,
            self._box_size,
        )
        try:
            while not self._stop_event.is_set():
                started = time.perf_counter()
                try:
                    reader.step()
                except Exception:
                    log.exception("falha na leitura de hover")
                self._stop_event.wait(max(0.0, self._interval - (time.perf_counter() - started)))
        finally:
            grabber.close()
