import zlib
from pathlib import Path

import numpy as np
import pytest

from core.buffs import (
    BUFF_NAME_REGION,
    BUFF_ROW_REGION,
    BuffReader,
    BuffView,
    Effect,
    Registry,
    clean_name,
    describe,
    find_icons,
    icon_mask,
    signature,
    similarity,
)
from core.buff_icons import IconBank, reference_print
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


class FakeGrabber:
    def __init__(self) -> None:
        self.row = blank()
        self.name = np.zeros((10, 50, 3), np.uint8)

    def capture_region(self, region, bounds=None):
        return self.row if region == BUFF_ROW_REGION else self.name


class FakeEngine:
    """name_x: centro do nome na faixa do nome (a faixa começa 101 px à direita da fileira)."""

    def __init__(self) -> None:
        self.name_text = ""
        self.name_x = 0.0
        self.lines: list[TextLine] = []
        self.reads = 0

    def read_line(self, image) -> tuple[str, float]:
        return "", 0.0

    def read_text(self, image) -> str:
        return self.name_text

    def read_preprocessed(self, image) -> list[TextLine]:
        if image.shape[0] == 10:  # faixa do nome (as fileiras dos testes têm outra altura)
            return [line(self.name_text, round(self.name_x) - 8, 0)] if self.name_text else []
        self.reads += 1
        return self.lines


NAME_OFFSET = round(BUFF_NAME_REGION.x * 1440) - round(BUFF_ROW_REGION.x * 1440)  # 101 px
REGISTRY = Registry([
    ("Wellspring", Effect("Energy Recovery")),
    ("Momentous Bulwark", Effect("armadura")),
    ("Cat's Eye", Effect("Critical Chance", False, "2%")),
    ("Galvanized Chamber", Effect("Multishot")),
])


class Harness:
    def __init__(self, registry: Registry | None = None, icons: IconBank | None = None) -> None:
        self.now = 0.0
        self.grabber, self.engine = FakeGrabber(), FakeEngine()
        self.shown: list[list[BuffView]] = []
        self.reader = BuffReader(
            self.grabber, self.engine, registry or REGISTRY, self.shown.append,
            clock=lambda: self.now, icons=icons or IconBank([], np.zeros((0, 576), np.float32)),
        )

    def frame(self, icons: list[tuple[int, str, str]], name: str = "", under: int | None = None) -> list[BuffView]:
        """icons: (x, forma, número embaixo). name escrito embaixo do ícone em x=under."""
        row = blank()
        for x, shape, _ in icons:
            draw(row, x, shape)
        row[59, 0] = zlib.crc32("|".join(v for _, _, v in icons).encode()) % 256  # o número muda a imagem
        self.grabber.row = row
        self.engine.lines = [line(value, x + 2, 44) for x, _, value in icons if value]
        self.engine.name_text = name
        self.engine.name_x = (under + 10 - NAME_OFFSET) if under is not None else 0
        self.grabber.name = np.full((10, 50, 3), len(name) + (under or 0) % 7, np.uint8)
        self.now += 1.0
        self.reader.step(GAME)
        return self.shown[-1] if self.shown else []


def test_registry_tolerates_ocr_mistakes() -> None:
    assert REGISTRY.match("Wellspring")[0] == "Wellspring"
    assert REGISTRY.match("Welispfing")[0] == "Wellspring"  # visto no print
    assert REGISTRY.match("wellspring")[0] == "Wellspring"
    assert REGISTRY.match("Momentous Bu")[0] == "Momentous Bulwark"  # cortado
    assert REGISTRY.match("Cats Eye")[0] == "Cat's Eye"
    assert REGISTRY.match("Inner Might") is None  # não cadastrado
    assert REGISTRY.match("ab") is None
    twins = Registry([("Arcane Strike", Effect()), ("Arcane Strikes", Effect())])
    assert twins.match("Arcane Strik") is None  # ambíguo


def test_only_registered_buffs_whose_name_was_read_show_up() -> None:
    h = Harness()
    assert h.frame([(150, "box", "12,3"), (200, "cross", "x18")]) == []  # nenhum nome lido: nada
    views = h.frame([(150, "box", "12,3"), (200, "cross", "x18")], name="Welispfing", under=200)
    assert views == [BuffView("Wellspring", 18, "Energy Recovery")]
    views = h.frame([(150, "box", "11,3"), (200, "cross", "x19")])  # o nome sumiu: continua
    assert views == [BuffView("Wellspring", 19, "Energy Recovery")]
    h.frame([(150, "box", "10,3"), (200, "cross", "x19")], name="Inner Might", under=150)
    assert [v.name for v in h.shown[-1]] == ["Wellspring"]  # não cadastrado: ignorado


def test_tracked_buff_follows_its_icon_and_leaves_when_it_ends() -> None:
    h = Harness()
    h.frame([(200, "box", "4,5")], name="Cat's Eye", under=200)
    # Sem stacks lidos, nada de total chutado.
    assert h.shown[-1] == [BuffView("Cat's Eye", None, "Critical Chance", "", "4,5s")]
    # Outro buff entra e empurra o ícone 40 px: acompanhado pela assinatura.
    h.frame([(160, "box", "3,5"), (240, "cross", "5,0")])
    assert h.shown[-1][0].duration == "3,5s"
    h.frame([(240, "cross", "4,0")])  # ícone não achado, mas o relógio diz que ainda tem tempo
    assert h.shown[-1][0].active and h.shown[-1][0].duration == "2,5s"
    h.frame([(240, "cross", "3,0")])
    h.frame([(240, "cross", "2,0")])
    h.frame([(240, "cross", "1,0")])  # o tempo acabou e o ícone sumiu: cinza no lugar
    assert h.shown[-1] == [BuffView("Cat's Eye", attribute="Critical Chance", active=False)]


def test_timer_keeps_a_duration_buff_steady() -> None:
    h = Harness()
    h.frame([(200, "box", "19,3")], name="Wellspring", under=200)
    h.frame([(200, "box", "183")])  # OCR comeu a vírgula: continua tempo, não vira stacks
    view = h.shown[-1][0]
    assert view.stacks is None and view.duration == "18,3s"
    h.frame([(200, "box", "1,3")])  # dígito perdido: o relógio não acredita numa leitura só
    assert h.shown[-1][0].duration == "17,3s"
    h.frame([(200, "box", "")])  # sem número: conta regressiva pelo relógio
    assert h.shown[-1][0].duration == "16,3s"
    h.frame([(200, "box", "25,0")])  # recast: tempo maior vale na hora
    assert h.shown[-1][0].duration == "25,0s"
    for _ in range(6):  # ícone some por 6 leituras com tempo sobrando: segue ativo
        h.frame([(100, "cross", "x2")])
    assert h.shown[-1][0].active


def test_debuff_comes_only_from_the_registry() -> None:
    assert not describe("Roar", Effect("dano"), "19,3", "", True).debuff  # cor vermelha do cenário
    assert describe("Corrosivo", Effect("armadura", True), "6,0", "", False).debuff


def test_list_order_is_fixed_and_ended_buff_comes_back_in_place() -> None:
    h = Harness()
    h.frame([(200, "box", "3,5")], name="Cat's Eye", under=200)
    h.frame([(160, "box", "2,5"), (240, "cross", "x19")], name="Wellspring", under=240)
    assert [v.name for v in h.shown[-1]] == ["Cat's Eye", "Wellspring"]
    for t in ("x19", "x18", "x17", "x16"):  # Cat's Eye acaba; Wellspring anda 40 px para a esquerda
        h.frame([(200, "cross", t)])
    views = h.shown[-1]
    assert [(v.name, v.active) for v in views] == [("Cat's Eye", False), ("Wellspring", True)]
    assert views[1].stacks == 16
    # Cat's Eye volta (nome lido de novo): acende na mesma linha, não vai para o fim.
    h.frame([(160, "cross", "x15"), (240, "box", "14,0")], name="Cat's Eye", under=240)
    views = h.shown[-1]
    assert [(v.name, v.active) for v in views] == [("Cat's Eye", True), ("Wellspring", True)]
    assert views[0].duration == "14,0s" and views[1].stacks == 15


def test_row_order_survives_big_shifts_without_the_name() -> None:
    h = Harness()
    h.frame([(220, "box", "x3")], name="Cat's Eye", under=220)
    h.frame([(180, "box", "x3"), (260, "cross", "9,0")], name="Wellspring", under=260)
    # Dois buffs sem cadastro entram à esquerda e empurram tudo 80 px; nenhum nome na tela.
    h.frame([(20, "diag", "5,0"), (60, "diag", "4,0"), (100, "box", "x4"), (180, "cross", "8,0")])
    views = h.shown[-1]
    assert [(v.name, v.active, v.stacks, v.duration) for v in views] == [
        ("Cat's Eye", True, 4, ""), ("Wellspring", True, None, "8,0s"),
    ]
    # Mesmo número de ícones: casa em ordem mesmo se o desenho mudar (animação).
    h.frame([(20, "diag", "4,0"), (60, "diag", "3,0"), (100, "cross", "x5"), (180, "box", "7,0")])
    assert [v.stacks for v in h.shown[-1]] == [5, None]
    assert h.shown[-1][1].duration == "7,0s"


def test_stacks_above_the_game_limit_are_not_shown() -> None:
    chamber = Effect("Multishot", None, "30%", 5)
    assert describe("Galvanized Chamber", chamber, "x4", "", False).total == "+120%"
    view = describe("Galvanized Chamber", chamber, "x53", "", False)  # número de outro ícone
    assert view.stacks is None and view.total == ""


def test_a_missed_ocr_number_does_not_blink_the_line() -> None:
    h = Harness()
    # Um buff sem cadastro ao lado muda o tempo, para a imagem mudar a cada leitura.
    h.frame([(100, "diag", "9,0"), (200, "box", "x3")], name="Cat's Eye", under=200)
    h.frame([(100, "diag", "8,0"), (200, "box", "")])  # o OCR não leu o número desta vez
    assert h.shown[-1][0].stacks == 3
    h.frame([(100, "diag", "7,0"), (200, "box", "")])
    h.frame([(100, "diag", "6,0"), (200, "box", "")])  # três seguidas: aí sim fica sem número
    assert h.shown[-1][0].stacks is None


def test_plain_integer_under_icon_is_stacks() -> None:
    assert describe("Molt Augmented", Effect("Ability Strength"), "223", "", False).stacks == 223


def test_reset_and_reload() -> None:
    h = Harness()
    h.frame([(200, "box", "9,0")], name="Wellspring", under=200)
    h.reader.reload(Registry([("Wellspring", Effect("energia", True))]))
    assert h.shown[-1] == [BuffView("Wellspring", None, "energia", "", "9,0s", "", True)]
    h.reader.reload(Registry([]))  # descadastrado: sai
    assert h.shown[-1] == []
    h.frame([(200, "box", "8,0")], name="Wellspring", under=200)
    h.reader.reset()
    assert h.shown[-1] == []


def test_describe_reads_stacks_duration_and_amount() -> None:
    cat = Effect("Critical Chance", None, "2%")
    assert describe("Cat's Eye", cat, "13,5", "x3", False) == BuffView("Cat's Eye", 3, "Critical Chance", "+6%", "13,5s")
    assert describe("Galvanized", Effect("Multishot"), "x57", "", False).stacks == 57
    assert describe("Arcane", Effect(), "27,0", "120%", False).amount == "120%"
    assert describe("Corrosivo", Effect("armadura", True), "6,0", "", False).debuff


def test_panel_line_format(qapp) -> None:
    from ui.overlay import OverlayWindow
    from ui.signals import OverlaySignals

    overlay = OverlayWindow()
    signals = OverlaySignals()
    overlay.connect_signals(signals)
    signals.buffs_changed.emit([
        BuffView("Cat's Eye", 3, "Critical Chance", "+6%", "13,5s"),
        BuffView("Wellspring", 18, "Energy Recovery", "", "23,9s"),
        BuffView("Arcane", None, "", "", "27,0s", "120%"),
    ])
    assert overlay.buffs.text() == (
        "Cat's Eye · x3 · +6% Critical Chance · 13,5s\n"
        "Wellspring · x18 · Energy Recovery · 23,9s\n"
        "Arcane · +120% · 27,0s"
    )
    assert overlay.buffs.aside() == "3 ativos"
    signals.buffs_changed.emit([
        BuffView("Cat's Eye", attribute="Critical Chance", active=False),
        BuffView("Molt Augmented", 223, "Ability Strength", "", "", "", False),
    ])
    assert overlay.buffs.text() == "Cat's Eye · Critical Chance\nMolt Augmented · x223 · Ability Strength"
    assert overlay.buffs.aside() == "1 ativos"
    html = overlay.buffs._body.text()
    assert html.count("<tr>") == 2 and "<table" in html  # colunas alinhadas, uma linha por buff
    signals.combat_changed.emit(True)
    assert overlay.panels_hidden() and not overlay.buffs.isHidden()
    signals.buffs_changed.emit([])
    assert overlay.buffs.isHidden()


def test_clean_name_splits_glued_words() -> None:
    assert clean_name("MoltAugmented") == "Molt Augmented"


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


def test_icon_extent_ignores_the_neighbor() -> None:
    from core.buffs import icon_extent

    image = blank()
    draw(image, 100, "box")  # ícone de 20 px
    image[6:26, 128:131] = CYAN  # ponta do vizinho a 8 px de distância
    assert icon_extent(image, 112) == (100, 120)
    assert icon_extent(image, 300) is None




def reference(shape: str) -> np.ndarray:
    """Imagem do WFCD de mentira: o mesmo desenho, branco, 3x maior, com transparência."""
    canvas = blank(40, 40)
    draw(canvas, 10, shape)
    mask = icon_mask(canvas[:30]).astype(np.uint8) * 255
    mask = np.kron(mask, np.ones((3, 3), np.uint8))
    rgba = np.zeros(mask.shape + (4,), np.uint8)
    rgba[..., :3] = 255
    rgba[..., 3] = mask
    return reference_print(rgba)


ICON_REGISTRY = Registry([("Roar", Effect("Damage")), ("Eclipse", Effect("Damage")), ("Wellspring", Effect())])
ICONS = IconBank(["Roar", "Eclipse"], np.stack([reference("box"), reference("cross")]))


def test_registered_buff_with_wfcd_icon_appears_without_its_name() -> None:
    h = Harness(ICON_REGISTRY, ICONS)
    h.frame([(100, "diag", "5,0"), (200, "box", "19,3")])  # sem nome na tela
    assert [(v.name, v.duration) for v in h.shown[-1]] == [("Roar", "19,3s")]


def test_icon_beats_a_name_read_under_the_wrong_icon() -> None:
    h = Harness(ICON_REGISTRY, ICONS)
    # O nome "Eclipse" aparece embaixo do quadrado, mas o desenho de Eclipse é a cruz.
    h.frame([(160, "box", "9,0"), (240, "cross", "x3")], name="Eclipse", under=160)
    views = {v.name: v for v in h.shown[-1]}
    assert views["Eclipse"].stacks == 3 and views["Roar"].duration == "9,0s"


def test_icon_finds_its_buff_again_after_any_shift() -> None:
    h = Harness(ICON_REGISTRY, ICONS)
    h.frame([(200, "cross", "x3")])
    h.frame([(20, "diag", "1,0"), (60, "diag", "2,0"), (100, "diag", "3,0"), (140, "cross", "x4")])
    assert [(v.name, v.stacks, v.active) for v in h.shown[-1]] == [("Eclipse", 4, True)]
