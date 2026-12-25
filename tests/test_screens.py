"""Leitor de tela único: só lê o que a tela atual pede.

As linhas de OCR vêm de prints reais (1440x900, inglês), lidas com a
configuração leve do RapidOCR e guardadas como texto e posição.
"""

import json
from pathlib import Path

import numpy as np
import pytest

from config import DEFAULT_CONFIG, Region
from core.calibration import Profile
from core.game_window import Rect
from core.market import ItemPrice, MarketItem, parse_items
from core.ocr import Preprocess, TextLine
from core.riven_data import parse_riven_data
from core.sales import Sales
from core.screens import (
    HEADER_REGION,
    REWARD_NAMES_REGION,
    RewardTag,
    Screen,
    ScreenReader,
    classify_header,
)

FIXTURES = Path(__file__).parent / "fixtures"
GAME = Rect(0, 0, 1439, 899)
RIVEN_DATA = parse_riven_data(
    (FIXTURES / "riven_weapons_sample.json").read_bytes(), (FIXTURES / "riven_mods.json").read_bytes()
)
ITEMS = parse_items(
    json.dumps(
        {
            "data": [
                {"slug": "lex_prime_blueprint", "ducats": 25, "i18n": {"en": {"name": "Lex Prime Blueprint"}}},
                {"slug": "burston_prime_receiver", "ducats": 15, "i18n": {"en": {"name": "Burston Prime Receiver"}}},
                {"slug": "alternox_prime_receiver", "ducats": 45, "i18n": {"en": {"name": "Alternox Prime Receiver"}}},
                {"slug": "sybaris_prime_blueprint", "ducats": 15, "i18n": {"en": {"name": "Sybaris Prime Blueprint"}}},
                {"slug": "paris_prime_string", "ducats": 15, "i18n": {"en": {"name": "Paris Prime String"}}},
            ]
        }
    ).encode()
)


def ocr(name: str) -> list[TextLine]:
    raw = json.loads((FIXTURES / name).read_text())
    return [TextLine(item["text"], item["score"], Rect(*item["box"])) for item in raw]


@pytest.mark.parametrize(
    ("text", "screen"),
    [  # textos reais lidos do cabeçalho dos prints
        ("INVENTORY/MODS ", Screen.MODS),
        ("INVENTORY/MODS O'A AA", Screen.MODS),
        ("NVENTORY/MOOS", Screen.MODS),
        ("PEEVOID FISSuRE/rEWArDS E:", Screen.REWARDS),
        ("JID FISSURE/REWARDS", Screen.REWARDS),
        ("MISSIO", Screen.OTHER),
        ("CONJUNCT", Screen.OTHER),
        ("", Screen.OTHER),
        ("INVENTORY", Screen.INVENTORY),
    ],
)
def test_classify_header(text: str, screen: Screen) -> None:
    assert classify_header(text) is screen


class FakeGrabber:
    def __init__(self) -> None:
        self.frame = 0
        self.regions: list[object] = []

    def capture_region(self, region, bounds=None) -> np.ndarray:
        self.regions.append(region)
        return np.full((2, 2, 3), self.frame, np.uint8)

    def close(self) -> None:
        pass


class FakeEngine:
    settings = Preprocess()

    def __init__(self) -> None:
        self.header = ""
        self.lines: list[TextLine] = []
        self.header_reads = 0
        self.line_reads = 0

    def read_text(self, image) -> str:
        self.header_reads += 1
        return self.header

    def read_preprocessed(self, image) -> list[TextLine]:
        self.line_reads += 1
        return self.lines


class FakeClient:
    def __init__(self) -> None:
        self.asked: list[str] = []
        self.typical: dict[str, Sales] = {}

    def lowest_sell(self, item: MarketItem) -> ItemPrice:
        self.asked.append(item.slug)
        return ItemPrice(item.name, 7)

    def sales(self, item: MarketItem, rank: int | None = None) -> Sales | None:
        return self.typical.get(item.slug)


class Harness:
    def __init__(self) -> None:
        self.now = 100.0
        self.game: Rect | None = GAME
        self.grabber, self.engine, self.client = FakeGrabber(), FakeEngine(), FakeClient()
        self.rivens: list[tuple[list, str]] = []
        self.rewards: list[list[RewardTag]] = []
        self.prices: list[ItemPrice | None] = []
        self.reader = ScreenReader(
            DEFAULT_CONFIG, self.grabber, self.engine, lambda: self.game, lambda: None,
            RIVEN_DATA, ITEMS, self.client,
            lambda grades, note: self.rivens.append((grades, note)),
            self.rewards.append, self.prices.append, clock=lambda: self.now,
        )

    def tick(self, seconds: float = 1.0, new_frame: bool = True) -> None:
        self.now += seconds
        if new_frame:
            self.grabber.frame += 1
        self.reader.step()


def test_other_screens_only_cost_the_header_read() -> None:
    h = Harness()
    h.engine.header = "MISSIO"
    for _ in range(5):
        h.tick()
    assert h.reader.screen is Screen.OTHER
    assert h.engine.line_reads == 0  # nenhum OCR completo fora das telas de interesse
    assert set(h.grabber.regions) == {HEADER_REGION}
    assert (h.rivens, h.rewards, h.prices) == ([], [], [])


def test_header_is_not_reread_when_unchanged_or_too_soon() -> None:
    h = Harness()
    h.tick()
    assert h.engine.header_reads == 1
    h.tick(0.3, new_frame=False)  # antes de 1 s: nem captura o cabeçalho
    h.tick(1.0, new_frame=False)  # imagem igual: não relê
    assert h.engine.header_reads == 1
    h.tick()
    assert h.engine.header_reads == 2


def test_mods_screen_compares_the_two_real_cards() -> None:
    h = Harness()
    h.engine.header = "INVENTORY/MODS "
    h.engine.lines = ocr("ocr_riven_print8_two_cards.json")
    h.tick()
    assert h.reader.screen is Screen.MODS
    grades, note = h.rivens[-1]
    assert note == ""
    assert [g.name for g in grades] == ["Torid Acri-cronicron", "Torid Zeti-cronitron"]
    assert [round(g.overall) for g in grades] == [78, 70]
    zeti = grades[1]
    assert [(s.name, round(s.value, 2), s.is_curse) for s in zeti.stats] == [
        ("Damage to Corpus", 0.41, False),
        ("Fire Rate (x2 for Bows)", 55.6, False),
        ("Weapon Recoil", -87.3, False),  # recuo negativo é bônus
    ]

    h.tick(2.5)  # mesma leitura: não repete o aviso
    assert len(h.rivens) == 1


def test_a_worse_reading_of_the_same_rivens_does_not_replace_the_panel() -> None:
    h = Harness()
    h.engine.header = "INVENTORY/MODS "
    good = ocr("ocr_riven_print8_two_cards.json")
    h.engine.lines = good
    h.tick()
    assert len(h.rivens[-1][0]) == 2

    # Próxima leitura com um dígito errado em um dos cards ("+1U9,3%" no lugar de "+169,3%").
    bad = [
        TextLine(l.text.replace("+169,3%", "+1U9,3%"), l.score, l.box) for l in good
    ]
    assert bad != good
    h.engine.lines = bad
    h.tick(2.5)
    assert len(h.rivens) == 1  # o painel continua com a comparação boa

    h.engine.lines = good
    h.tick(2.5)
    assert len(h.rivens[-1][0]) == 2


def test_riven_reading_is_rate_limited() -> None:
    h = Harness()
    h.engine.header = "INVENTORY/MODS "
    h.engine.lines = ocr("ocr_riven_print8_two_cards.json")
    h.tick()
    h.tick(0.5)
    h.tick(0.5)
    assert h.engine.line_reads == 1  # no máximo uma leitura a cada 2 s
    h.tick(1.5)
    assert h.engine.line_reads == 2


def test_leaving_the_mods_screen_clears_the_riven_panel() -> None:
    h = Harness()
    h.engine.header = "INVENTORY/MODS "
    h.engine.lines = ocr("ocr_riven_print8_two_cards.json")
    h.tick()
    h.engine.header = "MISSIO"
    h.tick()
    assert h.rivens[-1][0]  # uma leitura só ainda não tira da tela
    h.tick()
    assert h.rivens[-1] == ([], "")


def test_one_bad_header_read_does_not_blink_the_riven_panel() -> None:
    """Na tela de reroll o cabeçalho fica escuro e o OCR erra uma leitura de vez em quando."""
    h = Harness()
    h.engine.header = "INVENTORY/MODS"
    h.engine.lines = ocr("ocr_riven_print8_two_cards.json")
    h.tick()
    shown = len(h.rivens)
    h.engine.header = "INVENTORY/M"  # leitura ruim
    h.tick()
    h.engine.header = "INVENTORY/MODS"
    h.tick()
    assert h.reader.screen is Screen.MODS
    assert all(grades for grades, _ in h.rivens[shown - 1 :])  # nunca apagou


def test_reward_screen_prices_every_reward_under_its_column() -> None:
    h = Harness()
    h.engine.header = "PEEVOID FISSuRE/rEWArDS E:"
    h.engine.lines = ocr("ocr_rewards_print4_region.json")
    h.tick()
    assert h.reader.screen is Screen.REWARDS
    assert REWARD_NAMES_REGION in h.grabber.regions
    tags = h.rewards[-1]
    assert [(t.name, t.price.lowest_sell, t.ducats) for t in tags] == [
        ("Burston Prime Receiver", 7, 15),
        ("Alternox Prime Receiver", 7, 45),
        ("Sybaris Prime Blueprint", 7, 15),
        ("Paris Prime String", 7, 15),
    ]
    # Centro de cada nome no print real: 447, 629, 810 e 992 px de 1439.
    assert [round(t.x * 1439) for t in tags] == pytest.approx([447, 629, 810, 992], abs=6)
    assert all(t.y == 0.5 for t in tags)


def test_reward_prices_come_first_and_the_typical_price_right_after() -> None:
    h = Harness()
    h.engine.header = "VOID FISSURE/REWARDS"
    h.engine.lines = ocr("ocr_rewards_print4_region.json")
    h.client.typical = {"paris_prime_string": Sales(12, 70)}
    h.tick()
    first, second = h.rewards
    assert [tag.price.lowest_sell for tag in first] == [7, 7, 7, 7]
    assert [tag.price.sales for tag in first] == [None] * 4  # não espera as estatísticas
    assert [tag.price.sales for tag in second] == [None, None, None, Sales(12, 70)]


def test_slow_statistics_do_not_hold_the_reader() -> None:
    """Cada resposta demora 2 s: a leitura desiste do resto em vez de prender os preços na tela."""
    h = Harness()
    h.engine.header = "VOID FISSURE/REWARDS"
    h.engine.lines = ocr("ocr_rewards_print4_region.json")
    asked = []

    def slow(item: MarketItem) -> Sales:
        asked.append(item.slug)
        h.now += 2
        return Sales(12, 70)

    h.client.sales = slow
    h.tick()
    assert len(asked) == 2
    assert [tag.price.sales is not None for tag in h.rewards[-1]] == [True, True, False, False]


def test_reward_prices_stay_until_the_screen_leaves() -> None:
    h = Harness()
    h.engine.header = "VOID FISSURE/REWARDS"
    h.engine.lines = ocr("ocr_rewards_print9.json")
    h.tick()
    assert [(t.name, t.ducats) for t in h.rewards[-1]] == [("Lex Prime Blueprint", 25)]

    h.engine.lines = []  # leitura falha (animação, cursor na frente...)
    h.tick()
    h.tick()
    assert len(h.rewards) == 1  # nada pisca
    assert h.client.asked == ["lex_prime_blueprint"]

    h.engine.header = "MISSIO"
    h.tick()
    h.tick()
    assert h.rewards[-1] == []


def test_recalibrating_moves_the_prices_already_shown() -> None:
    h = Harness()
    profiles = [Profile()]
    h.reader._profile = lambda game: profiles[0]
    h.engine.header = "VOID FISSURE/REWARDS"
    h.engine.lines = ocr("ocr_rewards_print9.json")
    h.tick()
    before = h.rewards[-1][0]
    profiles[0] = Profile({"rewards": Region(0.1, 0.5, 0.6, 0.055)})
    h.tick(new_frame=False)
    after = h.rewards[-1][0]
    assert after.name == before.name and after.y > before.y and after.x < before.x


def test_no_game_window_reads_nothing() -> None:
    h = Harness()
    h.game = None
    h.tick()
    assert h.grabber.regions == []


def test_log_opens_reward_screen_without_waiting_for_the_header() -> None:
    h = Harness()
    h.engine.header = "MISSIO"  # cabeçalho ainda não diz nada (animação, transição)
    h.engine.lines = ocr("ocr_rewards_print9.json")
    h.reader.log_rewards = True
    h.tick()
    assert h.reader.screen is Screen.REWARDS
    assert h.engine.header_reads == 0
    assert [(t.name, t.ducats) for t in h.rewards[-1]] == [("Lex Prime Blueprint", 25)]

    h.tick()
    assert h.engine.header_reads == 0  # enquanto o log diz "aberta", nada de OCR do cabeçalho

    h.reader.log_rewards = False
    h.tick()
    assert h.reader.screen is Screen.OTHER
    assert h.rewards[-1] == []  # etiquetas somem na hora
    assert h.reader.log_rewards is None
    h.tick()
    assert h.engine.header_reads >= 1  # volta a ler o cabeçalho


def test_buffs_are_only_read_in_a_mission() -> None:
    """Relato (v0.1.5): fora de missão o painel lia os ícones do mapa de navegação."""

    class Buffs:
        def __init__(self) -> None:
            self.steps = 0

        def step(self, game) -> None:
            self.steps += 1

        def clear(self) -> None:
            pass

    h = Harness()
    h.reader.buffs = Buffs()
    h.engine.header = "MISSIO"
    h.tick()
    assert h.reader.buffs.steps == 1  # sem EE.log: lê sempre
    h.reader.in_mission = False  # EE.log: voltou para a nave
    h.tick()
    assert h.reader.buffs.steps == 1
    h.reader.in_mission = True
    h.tick()
    assert h.reader.buffs.steps == 2


def test_time_without_the_game_does_not_count_as_stuck() -> None:
    h = Harness()
    h.tick()
    assert h.reader.read_at == h.now
    h.game = None  # minimizado por um bom tempo
    h.tick(1800)
    assert h.reader.read_at is None
