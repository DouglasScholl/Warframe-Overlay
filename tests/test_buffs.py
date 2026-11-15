from pathlib import Path

import numpy as np
import pytest

from core.buffs import (
    BUFF_NAME_REGION,
    BUFF_ROW_REGION,
    BuffLibrary,
    BuffReader,
    BuffView,
    clean_name,
    find_icons,
    signature,
    similarity,
)
from core.game_window import Rect
from core.ocr import TextLine

# Imagens sintéticas: fundo escuro, ícones em azul do HUD (BGR 230, 210, 60),
# texto branco embaixo. As regiões reais ainda não foram calibradas com prints.
CYAN = (230, 210, 60)
GAME = Rect(0, 0, 1440, 900)


def blank(w: int = 300, h: int = 60) -> np.ndarray:
    image = np.zeros((h, w, 3), np.uint8)
    image[:] = (40, 45, 50)
    return image


def draw(image: np.ndarray, x: int, shape: str) -> None:
    """Ícone de 20x20 px a partir de x, no topo da fileira."""
    top = 6
    if shape == "box":
        image[top : top + 20, x : x + 20] = CYAN
        image[top + 4 : top + 16, x + 4 : x + 16] = (40, 45, 50)
    elif shape == "cross":
        image[top + 8 : top + 12, x : x + 20] = CYAN
        image[top : top + 20, x + 8 : x + 12] = CYAN
    elif shape == "diag":
        for i in range(20):
            image[top + i, x + i : x + min(20, i + 4)] = CYAN
    image[44:52, x + 2 : x + 18] = (250, 250, 250)  # número branco embaixo (não conta como ícone)


def line(text: str, x: int, y: int, w: int = 16, h: int = 8) -> TextLine:
    return TextLine(text, 0.9, Rect(x, y, w, h))


def test_find_icons_ignores_white_text_and_tiny_specks() -> None:
    image = blank()
    draw(image, 20, "box")
    draw(image, 60, "cross")
    image[10, 150] = CYAN  # um pixel solto
    assert find_icons(image) == [(20, 40), (60, 80)]


def test_signature_tells_icons_apart_and_matches_the_same_icon() -> None:
    a, b = blank(), blank()
    draw(a, 20, "box")
    draw(a, 60, "cross")
    draw(b, 100, "box")  # mesmo ícone, outra posição
    box, cross = (signature(a, s) for s in find_icons(a))
    assert similarity(box, signature(b, find_icons(b)[0])) > 0.99
    assert similarity(box, cross) < 0.5


def test_clean_name() -> None:
    assert clean_name(" Molt  Augmented ") == "Molt Augmented"
    assert clean_name("Arcane Energize") == "Arcane Energize"
    assert clean_name("25,8") is None and clean_name("") is None and clean_name("x3") is None


def test_library_persists_and_matches(tmp_path: Path) -> None:
    image = blank()
    draw(image, 20, "box")
    sig = signature(image, find_icons(image)[0])
    library = BuffLibrary(tmp_path)
    assert library.match(sig) is None
    assert library.learn("Molt Augmented", sig)
    assert not library.learn("Molt Augmented", sig)  # já conhecido
    again = BuffLibrary(tmp_path)
    assert len(again) == 1 and again.match(sig) == "Molt Augmented"


class FakeGrabber:
    def __init__(self) -> None:
        self.row = blank()
        self.name = np.zeros((10, 50, 3), np.uint8)

    def capture_region(self, region, bounds=None):
        return self.row if region == BUFF_ROW_REGION else self.name


class FakeEngine:
    def __init__(self) -> None:
        self.name_text = ""
        self.lines: list[TextLine] = []
        self.reads = 0

    def read_text(self, image) -> str:
        return self.name_text

    def read_preprocessed(self, image) -> list[TextLine]:
        if image.shape[0] == 10:  # faixa do nome (as fileiras dos testes têm outra altura)
            return [line(self.name_text, 0, 0)] if self.name_text else []
        self.reads += 1
        return self.lines


class Harness:
    def __init__(self, tmp_path: Path) -> None:
        self.now = 0.0
        self.grabber, self.engine = FakeGrabber(), FakeEngine()
        self.shown: list[list[BuffView]] = []
        self.samples: list[str] = []
        self.reader = BuffReader(
            self.grabber, self.engine, BuffLibrary(tmp_path), self.shown.append,
            clock=lambda: self.now, save_sample=lambda name, row, label: self.samples.append(name),
        )

    def frame(self, shapes: list[tuple[int, str]], name: str = "", lines=()) -> None:
        row = blank()
        for x, shape in shapes:
            draw(row, x, shape)
        self.grabber.row = row
        self.grabber.name = np.full((10, 50, 3), len(name), np.uint8)  # muda junto com o nome
        self.engine.name_text = name
        self.engine.lines = list(lines)
        self.now += 1.0
        self.reader.step(GAME)


def test_learns_a_new_icon_when_its_name_shows_up_then_recognizes_it(tmp_path: Path) -> None:
    h = Harness(tmp_path)
    h.frame([(20, "box")], lines=[line("12", 22, 44)])
    assert h.shown[-1] == [BuffView(None, "12")]

    h.frame([(20, "box"), (60, "cross")], name="Molt Augmented", lines=[line("25,8", 62, 44)])
    assert h.samples == ["Molt Augmented"]
    assert h.shown[-1] == [BuffView(None, ""), BuffView("Molt Augmented", "25,8")]

    # Mais tarde, o mesmo ícone em outra posição, sem nome escrito: reconhecido.
    h.frame([(100, "cross")], lines=[line("9,1", 102, 44), line("x2", 102, 0)])
    # O "box" acabou sem nunca ter nome: sai da lista ("?" que some não volta a ser reconhecido).
    assert h.shown[-1] == [BuffView("Molt Augmented", "9,1", "x2")]
    assert BuffLibrary(tmp_path).names() == ["Molt Augmented"]


def test_name_arriving_a_moment_after_the_icon_still_counts(tmp_path: Path) -> None:
    h = Harness(tmp_path)
    h.frame([(20, "box")])
    h.frame([(20, "box"), (60, "diag")])  # ícone novo, nome ainda não apareceu
    h.frame([(20, "box"), (60, "diag")], name="Arcane Energize")
    assert h.samples == ["Arcane Energize"]


def test_two_new_icons_at_once_are_not_learned(tmp_path: Path) -> None:
    h = Harness(tmp_path)
    h.frame([(20, "box"), (60, "cross")], name="Roar")
    assert h.samples == [] and len(h.reader.library) == 0


def test_named_buffs_stay_inactive_until_the_mission_changes(tmp_path: Path) -> None:
    h = Harness(tmp_path)
    h.frame([(20, "box")])
    h.frame([(20, "box"), (60, "cross")], name="Molt Augmented")
    h.frame([])
    assert h.shown[-1] == [BuffView("Molt Augmented", active=False)]  # o "?" do box sumiu
    reads = h.engine.reads
    h.frame([])
    assert h.engine.reads == reads  # imagem igual: nada de OCR
    h.reader.reset()
    assert h.shown[-1] == []


def test_one_noisy_buff_does_not_grow_the_list(tmp_path: Path) -> None:
    """Caso real (v0.1.3): um buff só, e a lista chegou a 17 "?" porque cada leitura,
    com o cenário mudando atrás do ícone, virava um buff novo."""
    rng = np.random.default_rng(7)
    h = Harness(tmp_path)
    for _ in range(20):
        row = blank()
        draw(row, 200, "cross")
        noise = rng.integers(-40, 41, row.shape)
        h.grabber.row = np.clip(row.astype(int) + noise, 0, 255).astype(np.uint8)
        h.now += 1.0
        h.reader.step(GAME)
    assert len(h.shown[-1]) == 1 and h.shown[-1][0].active


def test_board_keeps_order_names_and_reactivates(tmp_path: Path) -> None:
    from core.buffs import BuffBoard

    image = blank()
    for x, shape in ((20, "box"), (60, "cross"), (100, "diag")):
        draw(image, x, shape)
    box, cross, diag = (signature(image, slot) for slot in find_icons(image))
    board = BuffBoard(BuffLibrary(tmp_path), {"wellspring": "energia"})

    board.update([(box, "Wellspring", "36%", "", False), (cross, None, "12,3", "", True)])
    views = board.update([(cross, None, "11,3", "", True), (diag, None, "x3", "", False)])
    assert [(v.name, v.active, v.value) for v in views] == [
        ("Wellspring", False, ""),  # acabou: fica no lugar, sem número
        (None, True, "11,3"),
        (None, True, "x3"),  # novo entra embaixo
    ]
    assert views[1].debuff and views[0].attribute == "energia"

    views = board.update([(box, None, "40%", "", False)])  # voltou, nome não se perde
    assert (views[0].name, views[0].active, views[0].value) == ("Wellspring", True, "40%")
    assert [v.active for v in views] == [True]  # os "?" que sumiram saíram da lista


def test_effects_file_old_and_new_format(tmp_path: Path) -> None:
    from core.buffs import Effect, load_effects, read_effects_table, save_effects

    path = tmp_path / "efeitos.json"
    assert load_effects(path) == {}
    path.write_text('{"Molt Augmented": "força de habilidade", "x": 3}', encoding="utf-8")
    assert load_effects(path) == {"moltaugmented": Effect("força de habilidade")}
    save_effects(path, [("Wellspring", Effect("energia", False)), ("Corrosivo", Effect("armadura", True))])
    assert read_effects_table(path) == [("Wellspring", Effect("energia", False)), ("Corrosivo", Effect("armadura", True))]
    path.write_text("{quebrado", encoding="utf-8")
    assert load_effects(path) == {}


def test_board_uses_wiki_atlas_and_player_marks(tmp_path: Path) -> None:
    from core.buffs import BuffBoard, Effect
    from core.wiki_icons import AtlasEntry, BuffAtlas

    image = blank()
    draw(image, 20, "box")
    draw(image, 60, "cross")
    box, cross = (signature(image, slot) for slot in find_icons(image))
    atlas = BuffAtlas([AtlasEntry("Critical Hit Chance", False, box), AtlasEntry("Cold", True, cross)])
    board = BuffBoard(BuffLibrary(tmp_path), {"wellspring": Effect("energia", False)}, atlas)
    views = board.update([(box, None, "12,3", "", False), (cross, "Wellspring", "5,0", "", False)])
    assert (views[0].name, views[0].attribute, views[0].debuff) == (None, "Critical Hit Chance", False)
    # O jogador marcou Wellspring como buff de energia: vale mais que o ícone (Cold, debuff).
    assert (views[1].attribute, views[1].debuff) == ("energia", False)


def test_buff_panel_is_compact_and_survives_combat(qapp) -> None:
    from ui.overlay import OverlayWindow
    from ui.signals import OverlaySignals

    overlay = OverlayWindow()
    signals = OverlaySignals()
    overlay.connect_signals(signals)
    signals.buffs_changed.emit([BuffView("Molt Augmented", "25,8"), BuffView(None, "14%", "x2")])
    assert overlay.buffs.text() == "Molt Augmented · 25,8s\n? · +14% x2"
    assert overlay.buffs.aside() == "2 ativos · 1 a aprender"
    signals.combat_changed.emit(True)
    assert overlay.panels_hidden() and not overlay.buffs.isHidden()
    signals.buffs_changed.emit([])
    assert overlay.buffs.isHidden()


def test_diagnostic_saves_hud_crops_and_info(tmp_path: Path) -> None:
    import json

    from core.buffs import DIAGNOSTIC_REGION, save_diagnostic

    class Grabber:
        def capture_region(self, region, bounds=None):
            if region == BUFF_NAME_REGION:
                return np.zeros((10, 50, 3), np.uint8)
            image = blank(400, 80)
            if region == BUFF_ROW_REGION:
                draw(image, 20, "box")
            return image

    engine = FakeEngine()
    engine.name_text = "Molt Augmented"
    engine.lines = [line("25,8", 22, 44)]
    out = save_diagnostic(Grabber(), engine, GAME, tmp_path)
    assert {p.name for p in out.iterdir()} == {"hud.png", "row.png", "name.png", "row_mask.png", "info.json"}
    info = json.loads((out / "info.json").read_text(encoding="utf-8"))
    assert info["icons"] == [[20, 40]] and info["ocr_name"] == "Molt Augmented"
    assert info["ocr_row"][0]["text"] == "25,8"
    assert DIAGNOSTIC_REGION.x + DIAGNOSTIC_REGION.w <= 0.9  # nicks do squad ficam de fora


def test_worker_diagnostic_without_game_explains(tmp_path: Path) -> None:
    from config import DEFAULT_CONFIG
    from core.screens import ScreenWorker

    worker = ScreenWorker(
        DEFAULT_CONFIG, lambda: None, lambda: None, None, lambda: (None, None),
        lambda g, n: None, lambda t: None, lambda p: None, lambda n: None,
        buff_folder=tmp_path,
    )
    assert "Jogo não encontrado" in worker._save_diagnostic(FakeGrabber(), FakeEngine())


def test_capture_toggle_is_safe_outside_windows(qapp) -> None:
    from ui.overlay import OverlayWindow

    overlay = OverlayWindow(hide_from_capture=True)
    overlay.set_hide_from_capture(False)
    overlay.set_hide_from_capture(True)


# Saída real do OCR na fileira de buffs (print em 1440x900, 2026-11-15, 7 buffs).
# Só texto e posição; nenhuma imagem do jogo no repositório.
REAL_ROW = [
    TextLine(item["text"], item["score"], Rect(*item["box"]))
    for item in __import__("json").loads(
        (Path(__file__).parent / "fixtures" / "ocr_buff_row_print.json").read_text(encoding="utf-8")
    )
]


def test_value_tokens_split_numbers_the_ocr_glued_together() -> None:
    from core.buffs import value_tokens

    tokens = value_tokens(REAL_ROW, 63)
    assert [t for _, t in tokens] == ["27,0", "12,3", "18,3", "36%", "x10", "0,5", "24,5"]
    # Centro de cada ícone no print (x absoluto - 792 da região): 1011, 1049, 1086, 1132, 1172, 1216, 1260.
    expected = [219, 257, 294, 340, 380, 424, 468]
    assert [round(x) for x, _ in tokens] == pytest.approx(expected, abs=12)


def test_slots_come_from_numbers_and_badges_stay_apart(tmp_path: Path) -> None:
    from core.buffs import find_slots

    image = np.zeros((63, 494, 3), np.uint8)
    slots = find_slots(image, REAL_ROW)
    assert [v for _, _, v in slots] == ["27,0", "12,3", "18,3", "36%", "x10", "0,5", "24,5"]

    class Grabber:
        def capture_region(self, region, bounds=None):
            return image if region == BUFF_ROW_REGION else np.zeros((10, 50, 3), np.uint8)

    engine = FakeEngine()
    engine.lines = REAL_ROW
    shown: list[list[BuffView]] = []
    BuffReader(Grabber(), engine, BuffLibrary(tmp_path), shown.append).step(GAME)
    assert shown[-1][0] == BuffView(None, "27,0", "120%")
    assert [b.value for b in shown[-1]] == ["27,0", "12,3", "18,3", "36%", "x10", "0,5", "24,5"]



def test_panel_colors_and_amounts() -> None:
    from ui.panels import buff_amount, format_buffs

    assert [buff_amount(v) for v in ("36%", "24,5", "x10", "3", "+5%")] == ["+36%", "24,5s", "x10", "3", "+5%"]
    lines = format_buffs([
        BuffView("Wellspring", "36%", attribute="energia"),
        BuffView("Corrosivo", "6,0", debuff=True),
        BuffView("Roar", "12,0", active=False, attribute="dano"),
    ])
    assert lines[0] == [("Wellspring", "good"), (" ", ""), ("energia", ""), (" · ", "sep"), ("+36%", "plat")]
    assert lines[1][0] == ("Corrosivo", "bad")
    assert lines[2] == [("Roar", "muted"), (" ", ""), ("dano", "muted")]  # acabou: sem número


def test_same_name_written_differently_is_one_buff(tmp_path: Path) -> None:
    """Relato (v0.1.5): "InnerMight" e "Inner Might" viraram dois buffs no editor."""
    image = blank()
    draw(image, 20, "box")
    draw(image, 60, "cross")
    box, cross = (signature(image, slot) for slot in find_icons(image))
    library = BuffLibrary(tmp_path)
    library.learn("InnerMight", box)
    library.learn("Inner Might", cross)  # outra amostra (ícone visto de outro jeito)
    assert library.names() == ["Inner Might"]
    assert BuffLibrary(tmp_path).names() == ["Inner Might"]  # e assim fica salvo
    assert clean_name("MoltAugmented") == "Molt Augmented"


def test_icon_extent_ignores_the_neighbor() -> None:
    from core.buffs import icon_extent

    image = blank()
    draw(image, 100, "box")  # ícone de 20 px
    image[6:26, 128:131] = CYAN  # ponta do vizinho a 8 px de distância
    assert icon_extent(image, 112) == (100, 120)
    assert icon_extent(image, 300) is None


def test_total_bonus_by_stack(tmp_path: Path) -> None:
    from core.buffs import BuffBoard, Effect, stacks_of, total_bonus

    assert stacks_of("13,5", "x3") == 3 and stacks_of("x57", "") == 57 and stacks_of("12,3", "") is None
    assert total_bonus("2%", 3) == "+6%" and total_bonus("2%", None) == "+2%" and total_bonus("?", 2) == ""
    image = blank()
    draw(image, 20, "box")
    sig = signature(image, find_icons(image)[0])
    board = BuffBoard(BuffLibrary(tmp_path), {"catseye": Effect("Critical Chance", False, "2%")})
    view = board.update([(sig, "Cat's Eye", "13,5", "x3", False)])[0]
    assert (view.total, view.attribute, view.value) == ("+6%", "Critical Chance", "13,5")
