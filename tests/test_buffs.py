from pathlib import Path

import numpy as np
import pytest

from core.buffs import (
    BuffReader,
    BuffView,
    Effect,
    Registry,
    Seen,
    _Tracked,
    clean_name,
    describe,
    sample_saver,
    total_bonus,
)
from core.buff_icons import IconBank, reference_print
from core.buff_look import SAME, is_debuff, likeness, portrait
from core.buff_memory import LookMemory
from core.game_window import Rect
from core.nameless import NamelessBuffs
from tests.hud_scene import RED, WIDTH, Y, Engine, Scene, blank, shape_of

GAME = Rect(0, 0, 1440, 900)
LEFT = 200  # posição, na área capturada, do x = 0 dos testes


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
    def __init__(
        self, registry: Registry | None = None, icons: IconBank | None = None, memory: LookMemory | None = None,
        nameless: NamelessBuffs | None = None,
    ) -> None:
        self.now = 0.0
        self.grabber, self.engine = FakeGrabber(), Engine()
        self.shown: list[list[BuffView]] = []
        self.unknown: list[str] = []
        self.lost: list[str] = []
        self.unnamed: list[int] = []
        self.reader = BuffReader(
            self.grabber, self.engine, registry or REGISTRY, self.shown.append,
            clock=lambda: self.now, icons=icons or IconBank([], np.zeros((0, 576), np.float32)),
            on_unknown=self.unknown.append, memory=memory, nameless=nameless, on_unnamed=self.unnamed.append,
            save_lost=lambda name, row, strip: self.lost.append(name),
        )

    def frame(
        self, icons: list[tuple[int, str, str]], name: str = "", under: int | None = None,
        below: list[tuple[int, str, str]] | None = None, after: float = 1.0,
        names: list[tuple[str, int]] = [],  # noqa: B006 (só é lido)
        arrow: bool = True,
    ) -> list[BuffView]:
        """icons: (x, desenho, número embaixo). name escrito embaixo do ícone em x=under; names: vários.
        below: segunda linha; se as duas têm um ícone em x=under, o nome é do de baixo.
        after: segundos desde a leitura anterior. arrow: com a seta que aponta o ícone."""
        scene = Scene()
        for y, row in ((Y, icons), (Y + 48, below or [])):
            scene.row([(LEFT + x, kind, value) for x, kind, value in row], y=y)
        for text, x in [(name, under)] if name and under is not None else names:
            rows = [(row, y) for row, y in ((below or [], Y + 48), (icons, Y)) if x in [icon[0] for icon in row]]
            row, y = rows[0] if rows else ([], Y)
            scene.write_name(text, LEFT + x, y, last=bool(row) and x == max(icon[0] for icon in row), arrow=arrow)
        return self.show(scene, after)

    def show(self, scene: Scene, after: float = 1.0) -> list[BuffView]:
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


def scene_look(kind: str) -> np.ndarray:
    return portrait(Scene().row([(300, kind, "60%")]).image, 300, Y)


def test_a_name_with_another_word_is_another_buff() -> None:
    """Visto em 2026-12-25: "Shared Affinity", que faltava no catálogo, virou "Tripled Affinity"."""
    names = Registry([(name, Effect()) for name in ("Tripled Affinity", "Magus Drive", "Galvanized Chamber")])
    assert names.match("Shared Affinity") is None
    assert names.match("Magus Drive Prime") is None  # palavra a mais
    assert names.match("Magus Revert") is None and names.match("Galvanized Crosshairs") is None
    assert names.match("Tripied Affinify")[0] == "Tripled Affinity"  # erro de leitura continua valendo
    assert names.match("TripledAffinlty")[0] == "Tripled Affinity"
    assert names.match("Galvanlzed Charnber")[0] == "Galvanized Chamber"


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


@pytest.mark.parametrize("eaten", [2, 6])
def test_a_lost_first_digit_does_not_end_the_buff(eaten: int) -> None:
    """Relato de 2026-12-25: o Wellspring contou como acabado com 22 s pela frente."""
    h = Harness()
    left = 28.0
    h.frame([(100, "cross", "60%"), (200, "box", "28,0")], name="Wellspring", under=200)
    for n in range(24):
        left -= 0.5
        text = f"{left:.1f}".replace(".", ",")
        seen = [(200, "box", text[1:] if 2 <= n < 2 + eaten else text)] if n < 2 + eaten else []  # e o ícone some
        h.frame([(100, "cross", "60%"), *seen], after=0.5)
        assert [(v.name, v.active, v.duration) for v in h.shown[-1]] == [("Wellspring", True, text + "s")]


def test_time_only_goes_down_faster_than_the_clock_after_many_readings() -> None:
    h = Harness()
    h.frame([(200, "box", "28,0")], name="Wellspring", under=200)
    h.frame([(200, "box", "27,5")], after=0.5)
    for text, shown in (("5,0", "27,0s"), ("4,5", "26,5s"), ("4,0", "26,0s"), ("3,5", "3,5s")):
        h.frame([(200, "box", text)], after=0.5)
        assert h.shown[-1][0].duration == shown


def test_a_wrong_first_reading_is_corrected_by_the_next_two() -> None:
    h = Harness()
    h.frame([(200, "box", "68,0")], name="Wellspring", under=200)  # era "8,0"
    h.frame([(200, "box", "7,5")], after=0.5)
    h.frame([(200, "box", "7,0")], after=0.5)
    assert h.shown[-1][0].duration == "7,0s"


def test_a_renewal_read_once_keeps_the_buff_when_the_icon_flickers() -> None:
    h = Harness()
    h.frame([(100, "cross", "60%"), (200, "box", "1,5")], name="Wellspring", under=200)
    h.frame([(100, "cross", "60%"), (200, "box", "30,0")], after=0.5)
    for _ in range(3):  # clarão da habilidade: o ícone some por 1,5 s
        h.frame([(100, "cross", "60%")], after=0.5)
    assert [(v.name, v.active) for v in h.shown[-1]] == [("Wellspring", True)]


def test_lone_debuff_is_tracked_by_its_name() -> None:
    h = Harness()
    h.engine.scene = scene = Scene().row([(LEFT + 200, "box", "6,0")], color=(40, 40, 225))
    scene.write_name("Cat's Eye", LEFT + 200)
    h.grabber.image = scene.image
    h.now += 1
    h.reader.step(GAME)
    assert [(v.name, v.duration) for v in h.shown[-1]] == [("Cat's Eye", "6,0s")]


def test_the_registry_has_the_last_word_on_what_is_a_debuff() -> None:
    assert describe("Slash", Effect("vida"), "6,0", "", True).debuff  # em "automático", a cor do ícone decide
    assert not describe("Slash", Effect("vida", False), "6,0", "", True).debuff
    assert describe("Corrosivo", Effect("armadura", True), "6,0", "", False).debuff


DEBUFFS = Registry([(name, Effect()) for name in ("Slash", "Heat", "Slash Dash", "Wellspring", "Inner Might", "Roar")])


def bleeding(value: str, *, below: bool = True, name: str = "", hidden: bool = True) -> Scene:
    """Dois buffs, o Slash no fim da fila e, embaixo dele, um ícone da segunda linha."""
    scene = Scene().row([(LEFT + 100, "cross", "60%"), (LEFT + 143, "grid", "x18")])
    scene.icon(LEFT + 186, Y, "diag", value, color=RED)
    if name:
        scene.write_name(name, LEFT + 186, last=True, color=RED, arrow=not hidden)
    if below:  # desenhado por cima do nome
        scene.icon(LEFT + 186, Y + 48, "box", "149%")
    return scene


def test_a_debuff_has_its_name_even_behind_the_second_row() -> None:
    """Gravação de 2026-12-25: o "Slash" ficava atrás do ícone de baixo, e ele virava "Sem nome"."""
    h = Harness(DEBUFFS, nameless=NamelessBuffs(None))
    h.show(bleeding("9,9"))
    views = h.show(bleeding("9,0", name="Slash"))
    assert [(v.name, v.duration, v.debuff) for v in views] == [("Slash", "9,0s", True)]
    for left in ("8,0", "7,0", "6,0", "5,0"):
        views = h.show(bleeding(left))
    assert [(v.name, v.duration) for v in views if v.debuff] == [("Slash", "5,0s")]


def test_a_debuff_that_was_cured_does_not_wait_for_its_time() -> None:
    """Na gravação, o Slash saiu da tela com 5 s, e o painel continuou contando."""
    h = Harness(DEBUFFS)
    h.show(bleeding("9,9", name="Slash"), after=0.5)
    clean = [(100, "cross", "60%"), (143, "grid", "x18")]
    for _ in range(4):  # clarão: nada foi lido, e não dá para saber
        assert [v.active for v in h.show(Scene(), after=0.5) if v.name == "Slash"] == [True]
    assert [v.active for v in h.frame(clean, after=0.5) if v.name == "Slash"] == [True]  # pode estar tapado
    for _ in range(3):
        views = h.frame(clean, after=0.5)
    assert [(v.active, v.debuff) for v in views if v.name == "Slash"] == [(False, True)]


def test_a_debuff_is_remembered_in_the_next_mission() -> None:
    memory = LookMemory()
    h = Harness(DEBUFFS, memory=memory)
    h.show(bleeding("9,9", name="Slash"))
    h.show(bleeding("9,0"))
    h = Harness(DEBUFFS, memory=memory)
    assert [(v.name, v.debuff) for v in h.show(bleeding("9,9"))] == [("Slash", True)]


def test_with_two_debuffs_the_hidden_name_is_of_the_one_above_it() -> None:
    h = Harness(DEBUFFS)
    scene = bleeding("9,9", name="Slash")
    scene.icon(LEFT + 57, Y, "blob", "6,0", color=RED)
    assert [(v.name, v.duration) for v in h.show(scene)] == [("Slash", "9,9s")]
    h = Harness(DEBUFFS)  # os dois em cima do nome, e nenhuma seta: não dá para saber
    scene = Scene().row([(LEFT + 57, "cross", "60%"), (LEFT + 100, "grid", "x18")])
    scene.row([(LEFT + 143, "blob", "6,0"), (LEFT + 186, "diag", "9,9")], color=RED)
    scene.write_name("Heat", LEFT + 164, color=RED, arrow=False)
    assert h.show(scene) == []


def test_a_nameless_debuff_can_be_named_by_the_player() -> None:
    store = NamelessBuffs(None)
    h = Harness(DEBUFFS, nameless=store)
    for left in ("9,0", "8,0", "7,0", "6,0", "5,0", "4,0"):
        views = h.show(bleeding(left, below=False))
    assert ("Sem nome", True) in [(v.name, v.debuff) for v in views]
    red = [one for one in store.waiting() if is_debuff(one.look)]
    assert len(red) == 1
    store.give(red[0].id, "Slash")
    h.reader.reload(DEBUFFS)
    assert ("Slash", True) in [(v.name, v.debuff) for v in h.show(bleeding("3,0", below=False))]


def test_a_lone_debuff_does_not_teach_that_the_hud_is_red() -> None:
    h = Harness(DEBUFFS)
    h.frame([(100, "cross", "60%")], name="Inner Might", under=100)
    for left in ("9,0", "8,0", "7,0", "6,0", "5,0"):  # um clarão esconde os buffs
        h.show(Scene().row([(LEFT + 186, "diag", left), (LEFT + 143, "blob", left)], color=RED))
    assert h.reader._hud.color is None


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

    mote = _Tracked("Haste Mote", Effect("Attack Speed"), None, 0.0)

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


def test_the_number_stays_while_the_icon_is_there() -> None:
    """No jogo todo ícone tem número: se o cenário claro o esconde, vale o último lido."""
    h = Harness()
    # Um buff sem cadastro ao lado muda o tempo, para a imagem mudar a cada leitura.
    h.frame([(100, "diag", "19,0"), (200, "box", "x3")], name="Cat's Eye", under=200)
    for left in range(18, 6, -1):
        h.frame([(100, "diag", f"{left},0"), (200, "box", "")])
        assert h.shown[-1][0].stacks == 3
    h.frame([(100, "diag", "6,0"), (200, "box", "x5")])
    assert h.shown[-1][0].stacks == 5


def test_endless_buff_survives_when_the_rows_change() -> None:
    """Visto em jogo: o Molt Augmented "acabava" quando a fila virava duas linhas."""
    h = Harness()
    h.frame([(100, "cross", "60%"), (143, "grid", "x80")], name="Wellspring", under=143)
    # A fila cresce, ele desce sozinho para a segunda linha e a cor só acha parte do desenho.
    for n in range(4):
        h.frame([(100, "blob", f"{9 - n},0"), (143, "cross", "60%")], below=[(143, "faint", f"x{81 + n}")], after=0.5)
    # Volta para uma linha só, em outro lugar e ao lado de um buff novo.
    for n in range(8):
        h.frame([(57, "faint", f"x{85 + n}"), (100, "diag", f"{9 - n},0"), (143, "cross", "60%")], after=0.5)
    assert h.shown[-1] == [BuffView("Wellspring", 92, "Energy Recovery")]


def test_buff_alone_in_a_row_is_seen_even_without_its_number() -> None:
    h = Harness()
    h.frame([(100, "cross", "60%"), (143, "box", "x80")], name="Wellspring", under=143)
    for n in range(10):  # o cenário claro atrás do número da segunda linha não deixa ler
        h.frame([(100, "diag", f"{19 - n},0"), (143, "cross", "60%")], below=[(143, "box", "?")], after=0.5)
    assert h.shown[-1] == [BuffView("Wellspring", 80, "Energy Recovery")]


def test_another_buff_in_the_same_place_does_not_take_the_name() -> None:
    h = Harness()
    h.frame([(100, "cross", "60%"), (200, "box", "x3")], name="Wellspring", under=200)
    for left in range(9, 1, -1):  # acabou, e um buff sem nome entrou no lugar dele
        h.frame([(100, "cross", "60%"), (200, "diag", f"{left},0")], after=0.5)
    assert [(v.name, v.active) for v in h.shown[-1]] == [("Wellspring", False)]


def test_a_drawing_saved_at_a_bad_moment_is_replaced() -> None:
    h = Harness()
    h.frame([(100, "cross", "60%"), (143, "diag", "x3")], name="Wellspring", under=143)  # borrão ao entrar
    for n in range(4):
        h.frame([(100, "cross", "60%"), (143, "blob", f"x{4 + n}")], after=0.5)
    for n in range(8):  # a fila anda: só o desenho certo o encontra
        h.frame([(14, "blob", f"x{8 + n}"), (57, "box", f"{20 - n},0"), (100, "cross", "60%")], after=0.5)
    assert [(v.name, v.active, v.stacks) for v in h.shown[-1]] == [("Wellspring", True, 15)]


def test_a_similar_icon_that_was_already_there_is_not_the_buff() -> None:
    h = Harness()
    h.frame([(100, "grid", "60%"), (143, "cross", "8")])
    h.frame([(57, "box", "x3"), (100, "grid", "60%"), (143, "cross", "8")], name="Wellspring", under=57)
    assert likeness(h.reader._tracked[0].look, h.reader._icons[1].look) > SAME  # parecidos de propósito
    for n in range(8):  # acabou; os outros dois continuam
        h.frame([(100, "grid", "60%"), (143, "cross", f"{8 - n % 2}")], after=0.5)
    assert [(v.name, v.active) for v in h.shown[-1]] == [("Wellspring", False)]


def test_ended_buff_leaves_the_list_after_ten_seconds() -> None:
    h = Harness()
    h.frame([(200, "box", "3,5")], name="Cat's Eye", under=200)
    h.frame([(157, "box", "2,5"), (200, "cross", "x19")], name="Wellspring", under=200)
    while h.shown[-1][0].active:
        h.frame([(200, "cross", "x19")], after=0.5)
    ended = h.now
    while h.now < ended + 9.5:
        h.frame([(200, "cross", "x19")], after=0.5)
        assert [v.name for v in h.shown[-1]] == ["Cat's Eye", "Wellspring"]
    h.frame([(200, "cross", "x19")], after=0.5)
    assert [v.name for v in h.shown[-1]] == ["Wellspring"]
    # Renovado depois disso, sem o nome na tela: o desenho basta, e ele volta no lugar de antes.
    h.frame([(157, "box", "14,0"), (200, "cross", "x20")])
    assert [(v.name, v.active) for v in h.shown[-1]] == [("Cat's Eye", True), ("Wellspring", True)]


def test_a_name_belongs_to_the_row_it_is_written_under() -> None:
    """Visto em 2026-12-25: "Galvanized Shot" embaixo da primeira linha, com a segunda na tela,
    nem era lido."""
    h = Harness()
    top = [(100, "cross", "x3"), (143, "box", "14,0"), (186, "diag", "60%"), (229, "blob", "x2")]
    h.frame(top, below=[(229, "grid", "9,0")], name="Galvanized Chamber", under=100)
    assert [(v.name, v.stacks) for v in h.shown[-1]] == [("Galvanized Chamber", 3)]
    h.frame(top, below=[(229, "grid", "8,0")], name="Cat's Eye", under=229)  # na mesma coluna: é o de baixo
    assert [(v.name, v.duration) for v in h.shown[-1]][1:] == [("Cat's Eye", "8,0s")]


def test_the_name_of_the_last_icon_ends_with_it() -> None:
    """Relato e gravação de 2026-12-25: o meio de "Inner Might", o último da fila, cai embaixo do
    vizinho, e o painel mostrava "Inner Might +60%". Quem diz de quem é o nome é a seta."""
    memory = LookMemory()
    h = Harness(memory=memory)
    h.frame([(100, "box", "60%"), (143, "cross", "1")], name="Cat's Eye", under=143, after=0.5)
    assert owners(h) == {"Cat's Eye": ("", 1)}
    h.frame([(100, "box", "60%"), (143, "cross", "1")], name="Wellspring", under=100, after=0.5)
    assert owners(h) == {"Cat's Eye": ("", 1), "Wellspring": ("60%", None)}
    h.frame([(100, "box", "60%"), (143, "cross", "1")], after=0.5)
    assert memory.recall(scene_look("box"), badge="") == "Wellspring"
    assert memory.recall(scene_look("cross"), badge="") == "Cat's Eye"


def test_a_name_without_its_arrow_is_not_given_to_anyone() -> None:
    h = Harness()
    h.frame([(100, "box", "60%"), (143, "cross", "1")], name="Cat's Eye", under=100, arrow=False)
    assert h.shown == [] and h.lost == ["Cat's Eye"]


def test_the_arrow_corrects_a_name_at_once() -> None:
    h = Harness()
    h.frame([(100, "box", "60%"), (143, "cross", "1")], name="Cat's Eye", under=100, after=0.5)
    assert owners(h) == {"Cat's Eye": ("60%", None)}
    h.frame([(100, "box", "60%"), (143, "cross", "1")], name="Cat's Eye", under=143, after=0.5)
    assert owners(h) == {"Cat's Eye": ("", 1)}


def test_the_name_on_screen_corrects_a_buff_recognized_by_its_drawing() -> None:
    """Mods diferentes podem usar o mesmo desenho: quem manda é o nome que o jogo escreve."""
    h = Harness()
    h.frame([(100, "cross", "60%"), (143, "box", "2,0")], name="Cat's Eye", under=143)
    for _ in range(16):
        h.frame([(143, "cross", "60%")])
    h.frame([(100, "cross", "60%"), (143, "box", "12,0")], name="Wellspring", under=143)
    h.frame([(100, "cross", "60%"), (143, "box", "11,0")], name="Wellspring", under=143)
    assert [(v.name, v.active, v.duration) for v in h.shown[-1]] == [("Wellspring", True, "11,0s")]


@pytest.mark.parametrize("first, second", [
    (("x3", "x4", "x5"), ("x40", "x41", "x42")),
    (("60%", "60%", "60%"), ("104%", "104%", "104%")),
    (("20,0", "19,0", "18,0"), ("9,0", "8,0", "7,0")),
    (("x3", "x3", "x3"), ("x3", "x3", "x4")),  # nem o número separa: vale a ordem da fila
])
def test_buffs_with_the_same_drawing_do_not_trade_names(first, second) -> None:
    """A fila anda uma casa, e o primeiro para onde o segundo estava."""
    h = Harness()
    h.frame([(143, "box", first[0])], name="Wellspring", under=143)
    h.frame([(100, "box", first[1]), (143, "box", second[1])], name="Cat's Eye", under=143, after=1.0)
    before = {v.name: (v.stacks, v.amount, v.duration) for v in h.shown[-1]}
    assert before["Cat's Eye"] != before["Wellspring"] or first[1] == second[1]
    h.frame([(57, "box", first[2]), (100, "box", second[2]), (143, "cross", "8")], after=1.0)
    h.frame([(57, "box", first[2]), (100, "box", second[2]), (143, "cross", "7")], after=0.5)
    icons = {icon.owner: icon.x for icon in h.reader._icons}
    assert (icons["Wellspring"], icons["Cat's Eye"]) == (pytest.approx(LEFT + 57, abs=2), pytest.approx(LEFT + 100, abs=2))


def test_half_a_name_is_not_a_short_name() -> None:
    names = Registry([("Molt", Effect()), ("Shock Mote", Effect()), ("Roar", Effect())])
    assert names.match("Mote") is None  # de "Shock Mote", lido pela metade
    assert names.match("Molt")[0] == "Molt"
    assert names.match("Rcar")[0] == "Roar"  # uma letra trocada ainda vale
    names = Registry([("Blood Gambit", Effect()), ("Shock Mote", Effect()), ("Haste Mote", Effect())])
    assert names.match("Gambit")[0] == "Blood Gambit"  # só o fim, mas só um termina assim
    assert names.match("d Gambit")[0] == "Blood Gambit"
    assert Registry([("Blood Gambit", Effect()), ("Dark Gambit", Effect())]).match("Gambit") is None


def test_a_name_that_may_be_half_of_another_needs_its_icon() -> None:
    """ "Shock Mote" lido só como "Shock" é igual ao nome de outro buff."""
    registry = Registry([("Shock", Effect("Status")), ("Shock Mote", Effect("Choque")), ("Roar", Effect())])
    bank = IconBank(["Shock", "Roar"], np.stack([reference("cross"), reference("diag")]))
    h = Harness(registry, bank)
    h.frame([(143, "box", "12,0")], name="Shock", under=143)
    assert h.shown == []
    h.frame([(100, "cross", "9,0"), (143, "box", "11,0")], name="Shock", under=100)
    assert [v.name for v in h.shown[-1]] == ["Shock"]


def test_the_name_finds_again_a_buff_whose_icon_was_lost() -> None:
    h = Harness()
    h.frame([(143, "box", "x3")], name="Wellspring", under=143)  # leu o nome, mas prendeu um borrão
    h.frame([(100, "cross", "x4")], name="Wellspring", under=100)
    h.frame([(100, "cross", "x5")])
    assert [(v.name, v.active, v.stacks) for v in h.shown[-1]] == [("Wellspring", True, 5)]


def test_name_is_tried_at_every_reading_while_an_icon_is_new() -> None:
    h = Harness()
    h.frame([(143, "box", "x3")], name="?", under=143, after=0.5)  # algo escrito, que o OCR não entendeu
    h.frame([(143, "box", "x3")], name="Wellspring", under=143, after=0.5)
    assert [v.name for v in h.shown[-1]] == ["Wellspring"]


def test_names_written_at_the_same_time_are_all_read() -> None:
    """No começo da missão entram vários buffs juntos: só o nome mais nítido era lido."""
    h = Harness()
    h.frame(
        [(60, "box", "12,3"), (125, "grid", "5,0"), (207, "cross", "x18")],
        names=[("Wellspring", 60), ("Inner Might", 125), ("Cat's Eye", 207)],
    )
    assert [(v.name, v.stacks) for v in h.shown[-1]] == [("Wellspring", None), ("Cat's Eye", 18)]
    assert h.unknown == ["Inner Might"]


def test_a_row_with_a_hole_in_it_is_still_one_row() -> None:
    """Sem achar três ícones do meio, a fila vira duas na mesma altura: o nome é um só."""
    h = Harness()
    icons = [(60, "box", "12,3"), (103, "cross", "x18"), (275, "diag", "60%"), (318, "grid", "5,0")]
    h.frame(icons, names=[("Cat's Eye", 60), ("Wellspring", 275), ("Inner Might", 146)])
    assert owners(h) == {"Cat's Eye": ("", None), "Wellspring": ("60%", None)}
    assert h.unknown == ["Inner Might"]


def test_names_side_by_side_are_told_apart() -> None:
    """Com menos de 20 px entre eles, dois nomes pareciam um só, que não existe."""
    h = Harness()
    icons = [(100, "box", "12,3"), (155, "cross", "x18"), (198, "diag", "60%")]  # os nomes ficam a 15 px um do outro
    h.frame(icons, names=[("Wellspring", 100), ("Cat's Eye", 155)])
    assert [v.name for v in h.shown[-1]] == ["Wellspring", "Cat's Eye"]
    assert h.unknown == []


def test_words_of_an_unknown_name_are_not_buffs() -> None:
    """"Wellspring" é um buff e "Mote" não: "Wellspring Mote" é outro, que falta no cadastro."""
    h = Harness()
    icons = [(100, "box", "12,3"), (155, "cross", "x18"), (198, "diag", "60%")]
    h.frame(icons, names=[("Wellspring", 100), ("Mote", 155)])
    assert h.unknown == ["Wellspring Mote"]
    assert h.shown == [] or h.shown[-1] == []


def test_a_whole_name_is_not_given_to_the_icon_beside_it() -> None:
    """Relato de 2026-12-25: o +60% do Reinforced Bond aparecia como Inner Might, que estava ao
    lado. Nos prints, o nome inteiro fica a 1 px do centro do ícone dele."""
    h = Harness()
    h.frame([(100, "box", "60%")], name="Wellspring", under=122)  # o ícone do Wellspring não foi achado
    assert h.shown == [] and h.lost == ["Wellspring"]
    h.frame([(100, "box", "60%")], name="Cat's Eye", under=100)
    assert [v.name for v in h.shown[-1]] == ["Cat's Eye"]


def test_time_shown_does_not_lag_behind_the_reading() -> None:
    """Ler a tela leva uns 0,3 s: o painel ficava esse tanto atrás do jogo."""
    h = Harness()
    h.frame([(200, "box", "28,0")], name="Wellspring", under=200)
    read = h.engine.read_line

    def slow(image: np.ndarray) -> tuple[str, float]:
        h.now += 0.1
        return read(image)

    h.engine.read_line = slow
    before = h.now + 1.0
    h.frame([(200, "box", "27,0")])
    assert h.now > before
    assert h.shown[-1][0].duration == f"{27.0 - (h.now - before):.1f}s".replace(".", ",")


def test_a_buff_named_once_is_known_in_the_next_mission() -> None:
    h = Harness()
    h.frame([(100, "box", "60%"), (200, "cross", "x18")], name="Wellspring", under=100)
    h.frame([(100, "box", "60%"), (200, "cross", "x18")])
    h.reader.reset()
    assert h.shown[-1] == []
    h.frame([(100, "grid", "5,0"), (200, "box", "60%")])  # outra missão, outro lugar, nenhum nome lido
    assert [(v.name, v.amount) for v in h.shown[-1]] == [("Wellspring", "60%")]


def test_the_name_on_screen_corrects_what_was_remembered() -> None:
    memory = LookMemory()
    memory.learn("Wellspring", scene_look("box"))
    h = Harness(memory=memory)
    h.frame([(100, "box", "60%")])
    assert [v.name for v in h.shown[-1]] == ["Wellspring"]
    h.frame([(100, "box", "60%")], name="Cat's Eye", under=100)
    assert [v.name for v in h.shown[-1] if v.active] == ["Cat's Eye"]
    h.frame([(100, "box", "60%")])
    h.reader.reset()
    h.frame([(100, "box", "60%")])  # dois buffs com o mesmo desenho: só o nome resolve
    assert h.shown[-1] == []


def test_what_was_remembered_can_be_corrected_until_a_name_confirms_it() -> None:
    """O nome pode só ser legível bem depois, quando o buff é renovado."""
    memory = LookMemory()
    memory.learn("Wellspring", scene_look("box"))
    h = Harness(memory=memory)
    for _ in range(8):  # bem mais que o tempo de um nome na tela
        h.frame([(100, "box", "60%")])
    h.frame([(100, "box", "60%")], name="Cat's Eye", under=100)
    assert [v.name for v in h.shown[-1] if v.active] == ["Cat's Eye"]


def test_a_confirmed_buff_does_not_lose_its_icon_to_a_passing_name() -> None:
    memory = LookMemory()
    memory.learn("Wellspring", scene_look("box"))
    h = Harness(memory=memory)
    h.frame([(100, "box", "60%")], name="Wellspring", under=100)
    for _ in range(8):
        h.frame([(100, "box", "60%")])
    h.frame([(100, "box", "60%")], name="Cat's Eye", under=100)
    assert [v.name for v in h.shown[-1] if v.active] == ["Wellspring"]


# Inner Might ("1") e Reinforced Bond ("60%") no começo da missão (print de 2026-12-25): o painel
# mostrava "Inner Might +60%". Os nomes abaixo são os do cadastro dos testes.


def owners(h: Harness) -> dict[str, tuple[str, int | None]]:
    return {view.name: (view.amount, view.stacks) for view in h.shown[-1] if view.active} if h.shown else {}


def test_the_name_moves_a_remembered_buff_to_the_right_icon() -> None:
    """O desenho guardado apontava o ícone errado: o nome escrito embaixo de outro resolve."""
    memory = LookMemory()
    memory.learn("Wellspring", scene_look("box"))
    h = Harness(memory=memory)
    h.frame([(100, "box", "60%"), (250, "cross", "x18")])
    assert [(v.name, v.stacks, v.amount) for v in h.shown[-1]] == [("Wellspring", None, "60%")]
    h.frame([(100, "box", "60%"), (250, "cross", "x18")], name="Wellspring", under=250)
    h.frame([(100, "box", "60%"), (250, "cross", "x18")])
    assert [(v.name, v.stacks) for v in h.shown[-1]] == [("Wellspring", 18)]
    assert memory.recall(scene_look("cross"), badge="") == "Wellspring"
    assert memory.recall(scene_look("box"), badge="") is None


@pytest.mark.parametrize("row", ["em cima", "embaixo"])
def test_the_name_confirms_a_remembered_buff_in_any_row(row: str) -> None:
    memory = LookMemory()
    memory.learn("Wellspring", scene_look("box"))
    h = Harness(memory=memory)
    rows = [(100, "box", "60%"), (250, "diag", "x3")], [(207, "cross", "x18"), (250, "grid", "5,0")]
    icons, below = rows if row == "em cima" else rows[::-1]
    h.frame(icons, below=below)
    assert [(v.name, v.amount) for v in h.shown[-1]] == [("Wellspring", "60%")]
    h.frame(icons, name="Wellspring", under=100, below=below)
    h.frame(icons, below=below)
    assert [(v.name, v.amount) for v in h.shown[-1]] == [("Wellspring", "60%")]


def badged_look(kind: str, text: str = "x3") -> np.ndarray:
    return portrait(badged(Scene(), 300, kind, text).image, 300, Y)


def badged(scene: Scene, x: float, kind: str, text: str, value: str = "12,5") -> Scene:
    """Ícone com o selo do jogo por cima do canto direito."""
    scene.row([(x, kind, value)])
    tone = 100 + len(scene.texts)
    scene.texts[tone] = text
    scene.image[Y - 19 : Y - 3, x - 7 : x + 22] = (60, 60, tone)
    scene.image[Y - 14 : Y - 8, x + 2 : x + 14] = 250
    return scene


def test_an_icon_with_a_badge_is_remembered_by_what_shows() -> None:
    memory = LookMemory()
    memory.learn("Wellspring", scene_look("box"))
    assert memory.recall(scene_look("box"), badge="") == "Wellspring"
    assert memory.recall(badged_look("box"), badge="x3") == "Wellspring"
    assert memory.recall(badged_look("cross"), badge="x3") is None
    memory.learn("Cat's Eye", badged_look("cross"), badge="x3")
    assert memory.recall(badged_look("cross", "x5"), badge="x5") == "Cat's Eye"
    assert memory.recall(scene_look("cross"), badge="") == "Cat's Eye"
    assert memory.recall(badged_look("cross"), badge="120%") is None  # selo de outro tipo: outro buff


def test_a_buff_with_a_badge_named_once_is_known_in_the_next_mission() -> None:
    h = Harness()

    def frame(kind: str, badge: str, name: str = "") -> None:
        scene = badged(Scene().row([(500, "blob", "60%")]), 400, kind, badge)
        if name:
            scene.write_name(name, 400)
        h.show(scene)

    frame("box", "x3", "Wellspring")
    frame("box", "x3")
    h.reader.reset()
    frame("box", "x5")
    assert [(v.name, v.stacks) for v in h.shown[-1]] == [("Wellspring", 5)]


def test_a_buff_that_ended_does_not_come_back_under_another_kind_of_badge() -> None:
    """Gravação de 2026-12-25: o Virtuos Fury ("30%") e o Galvanized Shot ("x1") têm o mesmo
    desenho. O primeiro acabou, o segundo entrou, e o painel dizia que o primeiro tinha voltado."""
    h = Harness()
    scene = badged(Scene(), 400, "box", "30%", "1,0")
    scene.write_name("Wellspring", 400)
    assert [(v.name, v.amount) for v in h.show(scene)] == [("Wellspring", "30%")]
    for _ in range(3):
        h.show(Scene())
    for badge in ("", "x1"):  # o selo pode não ser lido na primeira vez
        scene = badged(Scene(), 400, "box", badge, "13,4")
        assert [v.name for v in h.show(scene) if v.active] == []
    assert [(v.name, v.amount) for v in h.show(badged(Scene(), 400, "box", "30%", "9,0")) if v.active] == [
        ("Wellspring", "30%")  # e este é ele mesmo
    ]


def test_a_buff_with_time_left_does_not_take_an_icon_with_another_kind_of_badge() -> None:
    """Na mesma gravação: ao deixar o operador, a fila do Warframe volta antes de o buff dele acabar."""
    h = Harness()
    scene = badged(Scene(), 400, "box", "30%", "1,9")
    scene.write_name("Wellspring", 400)
    h.show(scene)
    views = h.show(badged(Scene(), 300, "box", "x3", "9,3"), after=0.5)
    assert [(v.name, v.stacks, v.duration) for v in views if v.active] == [("Wellspring", None, "1,4s")]
    views = h.show(badged(Scene(), 300, "box", "x3", "7,3"), after=2)
    assert [v.name for v in views if v.active] == []


def test_it_reads_at_every_turn_of_the_clock() -> None:
    """Gravação de 2026-12-25: a vez de ler chegava uns milésimos antes de 0,5 s e era pulada; a
    leitura, de 2 por segundo, caía para 1."""
    h = Harness()
    for value in ("12,0", "11,5", "11,0", "10,5"):
        reads = h.engine.reads
        h.frame([(100, "box", value)], after=0.495)
        assert h.engine.reads > reads


def test_a_name_that_could_not_be_used_leaves_a_sample() -> None:
    """Para descobrir por que um nome visto na tela não virou buff."""
    h = Harness()
    h.frame([(100, "box", "60%")], name="Inner Might", under=100)
    h.frame([(100, "box", "60%")], name="Inner Might", under=100)
    assert h.lost == ["Inner Might"]  # uma vez só


def test_below_a_badge_the_number_is_always_time() -> None:
    """O selo já diz as pilhas: "19" embaixo de "x1" é "1,9" sem a vírgula, e não 19 stacks."""
    item = _Tracked("Wellspring", Effect(), None, 0)
    item.observe("19", "x1", 100.0)
    assert item.remaining(100.0) == pytest.approx(1.9)
    item = _Tracked("Wellspring", Effect(), None, 0)
    item.observe("244", "", 100.0)
    assert item.remaining(100.0) is None and item.value == "244"


def test_a_number_that_becomes_a_time_is_believed_soon() -> None:
    """Gravação de 2026-12-25: perto do mote, o Wellspring mostra só "5"; ao sair, o tempo. Cada
    leitura do "5" era um voto, e o tempo levava outras tantas para aparecer."""
    item = _Tracked("Wellspring", Effect(), None, 0.0)
    for n in range(12):
        item.observe("5", "", n * 0.5)
    assert item.remaining(6.0) is None
    item.observe("29,9", "5", 6.0)  # uma vez só ainda pode ser erro do OCR
    assert item.remaining(6.0) is None
    for n in (1, 2):
        item.observe(f"{29.9 - n / 2:.1f}".replace(".", ","), "5", 6.0 + n / 2)
    assert item.remaining(7.0) == pytest.approx(28.9)


def test_the_same_number_is_not_shown_twice() -> None:
    """Na mesma hora o painel dizia "x5" e "5": o número de baixo e o selo que tinha acabado de sair."""
    assert describe("Wellspring", Effect(), "5", "5", False) == BuffView("Wellspring", 5)
    assert describe("Wellspring", Effect(), "12,0", "5", False).amount == "5"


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
    assert info["ocr_names"] == ["Molt Augmented"]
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


def test_almost_perfect_icon_beats_a_near_twin() -> None:
    """Molt Augmented no print real: 0,95 com a imagem dele e 0,88 com a de outro arcano."""
    box, cross = reference("box"), reference("cross")
    twin = 0.93 * box + 0.36 * cross
    h = Harness(ICON_REGISTRY, IconBank(["Roar", "Eclipse"], np.stack([box, twin / np.linalg.norm(twin)])))
    h.frame([(200, "box", "x119")])
    assert [(v.name, v.stacks) for v in h.shown[-1]] == [("Roar", 119)]


def test_ended_twin_does_not_come_back_on_the_icon_of_the_other() -> None:
    box, cross = reference("box"), reference("cross")
    twin = 0.93 * box + 0.36 * cross
    h = Harness(ICON_REGISTRY, IconBank(["Roar", "Eclipse"], np.stack([box, twin / np.linalg.norm(twin)])))
    h.frame([(200, "diag", "1,0")], name="Eclipse", under=200)
    for _ in range(4):
        h.frame([(100, "blob", "9,0")])
    h.frame([(100, "blob", "60%"), (143, "box", "x119")])
    assert [(v.name, v.active) for v in h.shown[-1]] == [("Eclipse", False), ("Roar", True)]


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


def test_blue_scenery_does_not_steal_a_buff() -> None:
    """Uma mancha azul sem número lembrava a imagem do WFCD mais que o próprio ícone."""
    h = Harness(ICON_REGISTRY, ICONS)
    h.frame([(100, "diag", "60%"), (143, "blob", "x3")], name="Roar", under=143)
    for n in range(8):
        h.frame([(100, "diag", "60%"), (143, "blob", f"x{4 + n}")], below=[(20, "box", "?")], after=0.5)
    assert [(v.name, v.stacks) for v in h.shown[-1]] == [("Roar", 11)]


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


def test_samples_keep_the_newest(tmp_path: Path, monkeypatch) -> None:
    clock = iter(range(1_800_000_000, 1_800_000_100))
    monkeypatch.setattr("core.buffs.time.time", lambda: next(clock))
    save, image = sample_saver(tmp_path, limit=2), np.zeros((4, 4, 3), np.uint8)
    for name in ("Roar", "Cat's Eye", "Wellspring"):
        save(name, image, image)
    assert sorted(file.name for file in tmp_path.iterdir()) == [
        "1800000001_Cat_s_Eye_name.png", "1800000001_Cat_s_Eye_row.png",
        "1800000002_Wellspring_name.png", "1800000002_Wellspring_row.png",
    ]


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
