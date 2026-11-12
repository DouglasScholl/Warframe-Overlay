from pathlib import Path

import numpy as np

from core.game_window import Rect, ScreenInfo, to_native
from core.hover import CursorState, HoverReader, HoverWorker, hover_box
from core.market import ItemPrice, MarketItem, MarketItemsResult, parse_items
from core.ocr import Preprocess, TextLine

ITEMS = parse_items((Path(__file__).parent / "fixtures" / "wfm_items_sample.json").read_bytes())
GAME = Rect(100, 50, 1000, 500)
SIZE = (0.3, 0.2)


class FakeGrabber:
    def __init__(self) -> None:
        self.frame = 0
        self.boxes: list[Rect] = []
        self.closed = False

    def capture_region(self, region, bounds=None) -> np.ndarray:
        self.boxes.append(bounds)
        return np.full((4, 4, 3), self.frame, np.uint8)

    def close(self) -> None:
        self.closed = True


class FakeEngine:
    settings = Preprocess()

    def __init__(self) -> None:
        self.texts: list[str] = []
        self.calls = 0

    def read_preprocessed(self, image) -> list[TextLine]:
        self.calls += 1
        # uma linha abaixo da outra, na mesma coluna
        return [TextLine(text, 1.0, Rect(100, 20 * i, 120, 18)) for i, text in enumerate(self.texts)]


class FakeClient:
    def __init__(self) -> None:
        self.asked: list[str] = []

    def load_items(self) -> MarketItemsResult:
        return MarketItemsResult(ITEMS)

    def lowest_sell(self, item: MarketItem) -> ItemPrice:
        self.asked.append(item.slug)
        return ItemPrice(item.name, 42)


def make_reader():
    state = {"cursor": (600, 300), "game": GAME}
    grabber, engine, client = FakeGrabber(), FakeEngine(), FakeClient()
    shown: list[ItemPrice | None] = []
    reader = HoverReader(
        ITEMS, client, grabber, engine, lambda: state["cursor"], lambda: state["game"], shown.append, SIZE
    )
    return reader, state, grabber, engine, client, shown


def test_hover_box_is_centered_and_clamped_to_game() -> None:
    assert hover_box((600, 300), GAME, SIZE) == Rect(450, 250, 300, 100)
    assert hover_box((100, 50), GAME, SIZE) == Rect(100, 50, 300, 100)
    assert hover_box((1099, 549), GAME, SIZE) == Rect(800, 450, 300, 100)
    assert hover_box((99, 300), GAME, SIZE) is None
    assert hover_box((600, 550), GAME, SIZE) is None


def test_to_native_is_inverse_of_dpi_scaling() -> None:
    screens = [ScreenInfo(0, 0, 2048, 1152, 1.25), ScreenInfo(2560, 0, 1280, 720, 1.5)]
    assert to_native((200, 100), screens) == (250, 125)
    assert to_native((2660, 100), screens) == (2710, 150)
    assert to_native((5, 5), []) == (5, 5)


def test_cursor_state_roundtrip() -> None:
    state = CursorState()
    assert state.get() is None
    state.set((1, 2))
    assert state.get() == (1, 2)


def test_waits_for_cursor_to_stop_then_prices_the_item() -> None:
    reader, state, grabber, engine, client, shown = make_reader()
    engine.texts = ["Braton Prime Barrel"]

    reader.step()  # primeira vez nessa posição: conta como movimento
    assert engine.calls == 0
    reader.step()  # parado: lê
    assert grabber.boxes == [Rect(450, 250, 300, 100)]
    assert shown == [ItemPrice("Braton Prime Barrel", 42)]

    reader.step()  # mesma imagem: não repete OCR nem consulta
    assert engine.calls == 1
    assert client.asked == ["braton_prime_barrel"]


def test_same_item_after_image_change_does_not_repeat_the_query() -> None:
    reader, state, grabber, engine, client, shown = make_reader()
    engine.texts = ["Braton Prime Barrel"]
    reader.step()
    reader.step()
    grabber.frame = 1  # imagem mudou, item é o mesmo
    reader.step()
    assert engine.calls == 2
    assert client.asked == ["braton_prime_barrel"]
    assert len(shown) == 1


def test_moving_to_another_item_and_to_nothing() -> None:
    reader, state, grabber, engine, client, shown = make_reader()
    engine.texts = ["Braton Prime Barrel"]
    reader.step()
    reader.step()

    state["cursor"] = (700, 300)
    grabber.frame = 1
    engine.texts = ["Mag Prime Chassis", "Blueprint"]
    reader.step()  # movimento
    reader.step()
    assert shown[-1] == ItemPrice("Mag Prime Chassis Blueprint", 42)

    grabber.frame = 2
    engine.texts = ["texto sem item"]
    reader.step()
    assert shown[-1] is None
    assert len(shown) == 3


def test_cursor_outside_game_or_no_game_clears_price() -> None:
    reader, state, grabber, engine, client, shown = make_reader()
    engine.texts = ["Vitality"]
    reader.step()
    reader.step()
    assert shown == [ItemPrice("Vitality", 42)]

    state["cursor"] = (5, 5)
    reader.step()
    assert shown[-1] is None

    state["cursor"] = (600, 300)
    state["game"] = None
    reader.step()
    assert len(shown) == 2
    assert len(grabber.boxes) == 1


def test_worker_reports_missing_item_list_and_stops() -> None:
    class NoItems(FakeClient):
        def load_items(self) -> MarketItemsResult:
            return MarketItemsResult(None, "sem lista de itens (sem conexão)")

    notes: list[str] = []
    worker = HoverWorker(
        NoItems(), lambda: None, lambda: None, lambda price: None, notes.append, SIZE,
        engine_factory=FakeEngine, grabber_factory=FakeGrabber,
    )
    worker.start()
    worker.join(5)
    assert not worker.is_alive()
    assert notes == ["sem lista de itens (sem conexão)"]


def test_worker_reports_unavailable_capture() -> None:
    def broken():
        raise RuntimeError("sem tela")

    notes: list[str] = []
    worker = HoverWorker(
        FakeClient(), lambda: None, lambda: None, lambda price: None, notes.append, SIZE,
        engine_factory=FakeEngine, grabber_factory=broken,
    )
    worker.start()
    worker.join(5)
    assert notes == ["", "preço: captura de tela ou OCR indisponível"]


def test_worker_loop_runs_and_stops() -> None:
    import threading

    grabber = FakeGrabber()
    engine = FakeEngine()
    engine.texts = ["Serration"]
    got = threading.Event()
    shown: list[ItemPrice | None] = []

    def on_price(price: ItemPrice | None) -> None:
        shown.append(price)
        got.set()

    worker = HoverWorker(
        FakeClient(), lambda: (600, 300), lambda: GAME, on_price, lambda note: None, SIZE,
        reads_per_second=200, engine_factory=lambda: engine, grabber_factory=lambda: grabber,
    )
    worker.start()
    assert got.wait(5)
    worker.stop()
    worker.join(5)
    assert shown == [ItemPrice("Serration", 42)]
    assert grabber.closed


def test_picks_item_nearest_to_cursor_inside_the_box() -> None:
    reader, state, grabber, engine, client, shown = make_reader()

    class TwoItems(FakeEngine):
        def read_preprocessed(self, image) -> list[TextLine]:
            self.calls += 1
            return [
                TextLine("Braton Prime Barrel", 1.0, Rect(0, 60, 120, 18)),
                TextLine("Vitality", 1.0, Rect(180, 60, 80, 18)),
            ]

    reader._engine = TwoItems()
    # hover_box de GAME com SIZE é 300x100; cursor (600, 300) cai em (150, 50) do
    # recorte, mais perto de "Vitality" (centro 220) do que de "Barrel" (centro 60).
    reader.step()
    reader.step()
    assert shown == [ItemPrice("Vitality", 42)]
