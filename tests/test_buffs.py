from pathlib import Path

import numpy as np

from core.buffs import (
    BuffReader,
    BuffView,
    Effect,
    Registry,
    Seen,
    clean_name,
    describe,
    signature,
    similarity,
    total_bonus,
)
from core.buff_icons import IconBank, reference_print
from core.game_window import Rect
from tests.hud_scene import CYAN, WIDTH, Y, Engine, Scene, blank, shape_of

GAME = Rect(0, 0, 1440, 900)
LEFT = 200  # posição, na área capturada, do x = 0 dos testes


def drawing(kind: str) -> np.ndarray:
    image = blank(24, 24)
    image[2:22, 2:22][shape_of(kind)] = CYAN
    return image


def test_signature_tells_icons_apart_and_matches_the_same_icon() -> None:
    box, cross = signature(drawing("box")), signature(drawing("cross"))
    assert similarity(box, signature(drawing("box")[1:, 1:])) > 0.99
    assert similarity(box, cross) < 0.5
    assert similarity(box, signature(None)) == 0


def test_clean_name() -> None:
    assert clean_name(" Molt  Augmented ") == "Molt Augmented"
    assert clean_name("Arcane Energize") == "Arcane Energize"
    assert clean_name("25,8") is None and clean_name("") is None and clean_name("x3") is None


class FakeGrabber:
    def __init__(self) -> None:
        self.image = blank()

    def capture_region(self, region, bounds=None):
        return self.image


REGISTRY = Registry([
    ("Wellspring", Effect("Energy Recovery")),
    ("Momentous Bulwark", Effect("armadura")),
    ("Cat's Eye", Effect("Critical Chance", False, "2%")),
    ("Galvanized Chamber", Effect("Multishot")),
])


class Harness:
    def __init__(self, registry: Registry | None = None, icons: IconBank | None = None) -> None:
        self.now = 0.0
        self.grabber, self.engine = FakeGrabber(), Engine()
        self.shown: list[list[BuffView]] = []
        self.unknown: list[str] = []
        self.reader = BuffReader(
            self.grabber, self.engine, registry or REGISTRY, self.shown.append,
            clock=lambda: self.now, icons=icons or IconBank([], np.zeros((0, 576), np.float32)),
            on_unknown=self.unknown.append,
        )

    def frame(
        self, icons: list[tuple[int, str, str]], name: str = "", under: int | None = None,
        below: list[tuple[int, str, str]] | None = None, after: float = 1.0,
    ) -> list[BuffView]:
        """icons: (x, desenho, número embaixo). name escrito embaixo do ícone em x=under.
        below: segunda linha. after: segundos desde a leitura anterior."""
        scene = Scene()
        for y, row in ((Y, icons), (Y + 48, below or [])):
            scene.row([(LEFT + x, kind, value) for x, kind, value in row], y=y)
        if name and under is not None:
            scene.write_name(name, LEFT + under)
        self.now += after
        scene.image[0, 0] = int(self.now * 2) % 250  # o cenário muda sempre
        self.engine.scene, self.grabber.image = scene, scene.image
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
    assert [v.name for v in h.shown[-1]] == ["Wellspring"]  # não cadastrado: fora do painel
    assert h.unknown == ["Inner Might"]  # mas o nome é avisado, para a janela Meus buffs oferecer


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
    h.frame([(200, "box", "46,3")])  # "16,3" mal lido: também não
    assert h.shown[-1][0].duration == "15,3s"
    h.frame([(200, "box", "25,0")])  # recast: vale quando a leitura seguinte confirma
    h.frame([(200, "box", "24,5")], after=0.5)
    assert h.shown[-1][0].duration == "24,5s"
    for _ in range(6):  # ícone some por 6 leituras com tempo sobrando: segue ativo
        h.frame([(100, "cross", "x2")])
    assert h.shown[-1][0].active


def test_one_wrong_digit_does_not_shake_the_timer() -> None:
    h = Harness()
    h.frame([(200, "box", "19,3")], name="Wellspring", under=200)
    h.frame([(200, "box", "17,3")])  # "18,3" mal lido por 1 s: antes o relógio pulava
    assert h.shown[-1][0].duration == "18,3s"
    h.frame([(200, "box", "17,3")])
    assert h.shown[-1][0].duration == "17,3s"
    # Renovado a cada tiro ("12,0" parado): acompanha com uma leitura de atraso, no máximo.
    for _ in range(4):
        h.frame([(200, "box", "12,0")], after=0.5)
    assert h.shown[-1][0].duration in ("12,0s", "11,5s")


def test_lone_debuff_is_tracked_by_its_name() -> None:
    h = Harness()
    h.engine.scene = scene = Scene().row([(LEFT + 200, "box", "6,0")], color=(40, 40, 225))
    scene.write_name("Cat's Eye", LEFT + 200)
    h.grabber.image = scene.image
    h.now += 1
    h.reader.step(GAME)
    assert [(v.name, v.duration) for v in h.shown[-1]] == [("Cat's Eye", "6,0s")]


def test_debuff_comes_only_from_the_registry() -> None:
    assert not describe("Roar", Effect("dano"), "19,3", "", True).debuff  # cor vermelha do cenário
    assert describe("Corrosivo", Effect("armadura", True), "6,0", "", False).debuff


def test_list_order_is_fixed_and_ended_buff_comes_back_in_place() -> None:
    h = Harness()
    h.frame([(200, "box", "3,5")], name="Cat's Eye", under=200)
    h.frame([(160, "box", "2,5"), (240, "cross", "x19")], name="Wellspring", under=240)
    assert [v.name for v in h.shown[-1]] == ["Cat's Eye", "Wellspring"]
    for t in ("x19", "x19", "x19", "x18", "x17", "x16"):  # Cat's Eye acaba; Wellspring anda 40 px para a esquerda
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
    h.frame([(20, "diag", "4,0"), (60, "diag", "3,0"), (100, "blob", "x5"), (180, "cross", "7,0")])
    assert [v.stacks for v in h.shown[-1]] == [5, None]
    assert h.shown[-1][1].duration == "7,0s"


def test_buff_that_moves_to_the_second_row_keeps_its_line() -> None:
    h = Harness()
    h.frame([(220, "box", "x3")], name="Cat's Eye", under=220)
    h.frame([(180, "box", "x3"), (220, "cross", "9,0")], name="Wellspring", under=220)
    h.frame([(180, "diag", "5,0"), (220, "cross", "8,0")], below=[(220, "box", "x4")])
    assert [(v.name, v.stacks, v.duration) for v in h.shown[-1]] == [
        ("Cat's Eye", 4, ""), ("Wellspring", None, "8,0s"),
    ]
    h.frame([(140, "cross", "7,0"), (180, "box", "x5"), (220, "diag", "4,0")])  # volta, e trocados
    assert [(v.name, v.stacks, v.duration) for v in h.shown[-1]] == [
        ("Cat's Eye", 5, ""), ("Wellspring", None, "7,0s"),
    ]


def test_one_odd_reading_does_not_change_the_stacks() -> None:
    h = Harness()
    h.frame([(200, "box", "x18")], name="Wellspring", under=200)
    h.frame([(200, "box", "x78")])  # "18" mal lido
    assert h.shown[-1][0].stacks == 18
    h.frame([(200, "box", "x19")])
    assert h.shown[-1][0].stacks == 19
    h.frame([(200, "box", "x2")])  # zerou de verdade: a leitura seguinte confirma
    h.frame([(200, "box", "x3")])
    assert h.shown[-1][0].stacks == 3


def test_buff_without_an_end_shows_infinite_until_the_clock_starts() -> None:
    from core.buffs import _Tracked

    mote = _Tracked("Haste Mote", Effect("Attack Speed"), signature(None), 0.0)

    def shown(value: str, now: float) -> BuffView:
        mote.observe(value, "55%", now)
        left = mote.remaining(now)
        return describe(mote.name, mote.effect, f"{left:.1f}".replace(".", ",") if left else mote.value, mote.badge, False)

    assert shown("∞", 0) == BuffView("Haste Mote", None, "Attack Speed", "", "∞", "55%")
    assert shown("8", 1).duration == "∞"  # erro de leitura do ∞
    assert shown("20,0", 2).duration == "20,0s"  # saiu de perto do mote
    assert shown("∞", 3).duration == "19,0s"  # uma leitura só pode ser engano
    assert shown("∞", 4).duration == "∞"
    assert describe("Vitality Mote", Effect("Healing"), "∞", "82", False).amount == "82"


def test_small_totals_are_not_rounded_away() -> None:
    assert total_bonus("0.24%", 1) == "+0.24%"
    assert total_bonus("0.24%", 5) == "+1.2%"
    assert total_bonus("1.25%", 1) == "+1.25%"
    assert total_bonus("100%", 1) == "+100%"  # os zeros do número ficam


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
    for left in ("7,0", "6,0", "5,0", "4,0", "3,0"):  # seis seguidas: aí sim fica sem número
        h.frame([(100, "diag", left), (200, "box", "")])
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
        "Cat's Eye · +6% · Critical Chance, x3 · 13,5s\n"
        "Wellspring · Energy Recovery, x18 · 23,9s\n"
        "Arcane · +120% · 27,0s"
    )
    signals.buffs_changed.emit([
        BuffView("Cat's Eye", attribute="Critical Chance", active=False),
        BuffView("Molt Augmented", 223, "Ability Strength", "", "", "", False),
    ])
    assert overlay.buffs.text() == (
        "Cat's Eye · Critical Chance · acabou\nMolt Augmented · Ability Strength, x223"
    )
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

    from core.buffs import save_diagnostic
    from core.calibration import BuffLayout

    engine, grabber = Engine(), FakeGrabber()
    engine.scene = Scene().row([(LEFT, "box", "25,8")])
    engine.scene.write_name("Molt Augmented", LEFT)
    grabber.image = engine.scene.image
    out = save_diagnostic(grabber, engine, GAME, tmp_path)
    assert {p.name for p in out.iterdir()} == {"hud.png", "name.png", "info.json"}
    info = json.loads((out / "info.json").read_text(encoding="utf-8"))
    assert [(b["row"], b["x"], b["value"]) for b in info["buffs"]] == [(0, LEFT, "25,8")]
    assert info["ocr_name"] == "Molt Augmented"
    region = BuffLayout().region(GAME)
    assert abs(region.w * GAME.width - WIDTH) < 1
    assert region.x + region.w <= 0.9  # nicks do squad ficam de fora


def test_worker_diagnostic_without_game_explains(tmp_path: Path) -> None:
    from config import DEFAULT_CONFIG
    from core.screens import ScreenWorker

    worker = ScreenWorker(
        DEFAULT_CONFIG, lambda: None, lambda: None, None, lambda: (None, None),
        lambda g, n: None, lambda t: None, lambda p: None, lambda n: None,
        buff_folder=tmp_path,
    )
    assert "Jogo não encontrado" in worker._save_diagnostic(FakeGrabber(), Engine())


def test_worker_notes_the_names_that_are_not_registered(tmp_path: Path) -> None:
    """Do leitor de tela até o arquivo que a janela Meus buffs lê."""
    import time

    from config import DEFAULT_CONFIG
    from core.screens import ScreenWorker
    from core.unknown_buffs import UNKNOWN_FILE, UnknownBuffs

    engine, grabber = Engine(), FakeGrabber()
    engine.scene = Scene().row([(LEFT, "box", "25,8")])
    engine.scene.write_name("Void Lullaby", LEFT)
    grabber.image = engine.scene.image
    grabber.close = lambda: None
    worker = ScreenWorker(
        DEFAULT_CONFIG, lambda: GAME, lambda: None, None, lambda: (None, None),
        lambda g, n: None, lambda t: None, lambda p: None, lambda n: None,
        on_buffs=lambda buffs: None, buff_folder=tmp_path, tick_seconds=0.01,
        engine_factory=lambda: engine, grabber_factory=lambda: grabber,
    )
    worker.start()
    unknown, until = UnknownBuffs(tmp_path / UNKNOWN_FILE), time.monotonic() + 10
    while not (names := unknown.names(Registry([]))) and time.monotonic() < until:
        time.sleep(0.05)
        grabber.image = grabber.image.copy()
        grabber.image[0:3, 0:3] = (int(grabber.image[0, 0, 0]) + 90) % 250  # o cenário muda sempre
    worker.stop()
    worker.join(5)
    assert names == ["Void Lullaby"]


def reference(shape: str) -> np.ndarray:
    """Imagem do WFCD de mentira: o mesmo desenho, branco, 3x maior, com transparência."""
    mask = np.kron(shape_of(shape).astype(np.uint8) * 255, np.ones((3, 3), np.uint8))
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


def test_reader_remembers_what_it_saw_last() -> None:
    """A janela de saúde diz se o leitor vê ícones, mesmo sem nome."""
    h = Harness()
    assert h.reader.seen == Seen()
    h.frame([(100, "box", "25,8"), (200, "cross", "9,0")], name="Wellspring", under=100)
    at = h.now
    assert h.reader.seen == Seen(at, 2, 1)
    h.now += 1
    h.reader.step(GAME)  # imagem igual: continua vendo os mesmos
    assert h.reader.seen == Seen(h.now, 2, 1)
    last = h.now
    h.frame([])
    assert h.reader.seen == Seen(last, 0, 0)
    h.reader.reset()
    assert h.reader.seen == Seen()


def test_worker_tells_how_it_is(tmp_path: Path) -> None:
    import time

    from config import DEFAULT_CONFIG
    from core.ocr import OcrSetupError
    from core.screens import ReaderState, ScreenWorker

    def make(engine_factory, locate=lambda: GAME) -> ScreenWorker:
        grabber = FakeGrabber()
        grabber.image = Scene().image
        grabber.close = lambda: None
        return ScreenWorker(
            DEFAULT_CONFIG, locate, lambda: None, None, lambda: (None, None),
            lambda g, n: None, lambda t: None, lambda p: None, lambda n: None,
            on_buffs=lambda buffs: None, buff_folder=tmp_path, tick_seconds=0.01,
            engine_factory=engine_factory, grabber_factory=lambda: grabber,
        )

    def broken() -> Engine:
        raise OcrSetupError("sem modelos")

    failed = make(broken)
    assert failed.state() == ReaderState("loading")
    failed.run()
    assert failed.state().stage == "failed" and "OCR" in failed.state().problem

    windows = [GAME]
    worker = make(Engine, lambda: windows[0])
    worker.start()

    def wait(done) -> ReaderState:
        until = time.monotonic() + 10
        while not done(worker.state()) and time.monotonic() < until:
            time.sleep(0.02)
        return worker.state()

    state = wait(lambda s: s.read_ago is not None)
    assert state.stage == "ready" and state.problem == "" and state.read_ago < 5
    worker.reset_buffs(True)
    assert worker.state().in_mission is True
    worker.set_paused(True)
    assert worker.state().paused
    worker.set_paused(False)

    windows[0] = "isto não é uma janela"  # o passo falha
    assert wait(lambda s: s.problem).problem
    windows[0] = GAME
    assert wait(lambda s: not s.problem).problem == ""  # voltou sozinho
    worker.stop()
    worker.join(5)
