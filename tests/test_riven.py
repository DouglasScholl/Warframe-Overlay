"""Testes do avaliador de riven.

Os dados (armas, disposições, valores-base, nomes dos stats) são respostas
reais do WFCD. Há dois tipos de card nos testes: os montados à mão a partir da
fórmula e os lidos de prints reais do jogo (fixtures ocr_riven_print*.json,
que guardam a saída do RapidOCR, não as imagens).
"""

import json
from pathlib import Path

import pytest

from core.game_window import Rect
from core.http import HttpError
from core.ocr import TextLine
from core.riven import (
    RivenCard,
    RivenError,
    RivenGrade,
    RivenStat,
    RivenTrigger,
    evaluate,
    grade_value,
    stat_range,
)
from core.riven_card import parse_cards, parse_main_card
from core.riven_data import (
    MODS_URL,
    WEAPONS_URL,
    RivenData,
    RivenDataError,
    RivenDataLoader,
    parse_riven_data,
    riven_type_for,
)

FIXTURES = Path(__file__).parent / "fixtures"
WEAPONS = (FIXTURES / "riven_weapons_sample.json").read_bytes()
MODS = (FIXTURES / "riven_mods.json").read_bytes()


@pytest.fixture(scope="module")
def data() -> RivenData:
    return parse_riven_data(WEAPONS, MODS)


# --- dados -----------------------------------------------------------------


def test_weapons_have_riven_type(data: RivenData) -> None:
    braton = data.find_weapon("  braton ")
    assert (braton.name, braton.riven_type) == ("Braton", "Rifle Riven Mod")
    assert data.find_weapon("Hek").riven_type == "Shotgun Riven Mod"
    assert data.find_weapon("Paris").riven_type == "Rifle Riven Mod"
    assert data.find_weapon("Lato").riven_type == "Pistol Riven Mod"
    assert data.find_weapon("Skana").riven_type == "Melee Riven Mod"
    assert data.find_weapon("Balla").riven_type == "Zaw Riven Mod"
    assert data.find_weapon("Imperator").riven_type == "Archgun Riven Mod"


def test_short_weapon_names_need_a_whole_word(data: RivenData) -> None:
    # Existe uma arma chamada "Bo". "Bows)" (resto de "Fire Rate (x2 for Bows)")
    # não pode ser lido como um riven de Bo: era a causa do erro
    # "stat desconhecido: Ammo Maximum" visto ao vivo.
    short = parse_riven_data(
        b'[{"name": "Bo", "omegaAttenuation": 1, "type": "Melee", "category": "Melee"},'
        b' {"name": "Torid", "omegaAttenuation": 1, "type": "Rifle", "category": "Primary"}]',
        MODS,
    )
    assert short.find_weapon_prefix("Bows)") is None
    assert short.find_weapon_prefix("Bo Visi-critatis").name == "Bo"
    assert short.find_weapon_prefix("Torid Acri-cronicron").name == "Torid"


def test_stat_name_with_text_glued_after_it(data: RivenData) -> None:
    # Com o cursor sobre o parêntese, o OCR lê "Fire Rate x2 for".
    assert data.find_stat("Rifle Riven Mod", "Fire Rate x2 for").tag == "WeaponFireRateMod"
    assert data.is_stat_name("FireRate x2for")
    assert not data.is_stat_name("Bows)")


def test_weapon_prefix_of_riven_title(data: RivenData) -> None:
    assert data.find_weapon_prefix("Torid Acri-cronicron").name == "Torid"
    assert data.find_weapon_prefix("Burston lgni ampiada").name == "Burston"
    assert data.find_weapon_prefix("Braton Prime Visi-critatis").name == "Braton Prime"
    assert data.find_weapon_prefix("Torid") is None  # só a arma, sem sufixo
    assert data.find_weapon_prefix("Serration") is None


def test_weapons_without_rivens_are_left_out(data: RivenData) -> None:
    assert data.find_weapon("Sirocco") is None  # amp
    assert data.find_weapon("Veritux") is None  # arch-melee
    assert data.find_weapon("Nao Existe") is None


def test_riven_type_mapping() -> None:
    assert riven_type_for("Primary", "Sniper") == "Rifle Riven Mod"
    assert riven_type_for("Secondary", "Throwing") == "Pistol Riven Mod"
    assert riven_type_for("Primary", "Pistol", "OperatorAmps") is None
    assert riven_type_for("Arch-Melee", "Arch-Melee") is None


def test_stats_come_from_game_templates(data: RivenData) -> None:
    rifle = data.stats_for("Rifle Riven Mod")
    assert len(rifle) == 38
    crit = rifle["WeaponCritChanceMod"]
    assert (crit.name, crit.unit, crit.buff_sign) == ("Critical Chance", "%", 1)
    assert crit.display_base == pytest.approx(1.6666001)
    heat = rifle["WeaponFireDamageMod"]
    assert (heat.name, heat.unit) == ("Heat", "%")  # ícone <DT_FIRE_COLOR> removido
    punch = rifle["WeaponPunctureDepthMod"]
    assert (punch.name, punch.unit, punch.display_base) == ("Punch Through", "", pytest.approx(0.03))
    assert data.stats_for("Melee Riven Mod")["ComboDurationMod"].unit == "s"


def test_buff_sign_follows_base_value_and_reverse_flag(data: RivenData) -> None:
    rifle = data.stats_for("Rifle Riven Mod")
    assert rifle["WeaponRecoilReductionMod"].buff_sign == -1  # bônus é "-recoil"
    assert rifle["WeaponAmmoEfficiency"].buff_sign == 1  # base negativa com sinal invertido


def test_find_stat_tolerates_ocr_noise_and_parentheses(data: RivenData) -> None:
    assert data.find_stat("Rifle Riven Mod", "critical chance").tag == "WeaponCritChanceMod"
    assert data.find_stat("Rifle Riven Mod", "Critical Chanoe").tag == "WeaponCritChanceMod"
    assert data.find_stat("Rifle Riven Mod", "Fire Rate").tag == "WeaponFireRateMod"
    assert data.find_stat("Rifle Riven Mod", "Fire Rate (x2 for Bows)").tag == "WeaponFireRateMod"
    assert data.find_stat("Rifle Riven Mod", "Melee Damage") is None  # não existe em rifle
    assert data.find_stat("Rifle Riven Mod", "xyz") is None


@pytest.mark.parametrize(
    ("weapons", "mods"), [(b"<html>", MODS), (b"{}", MODS), (b"[]", MODS), (WEAPONS, b"[]")]
)
def test_unusable_data_is_an_error(weapons: bytes, mods: bytes) -> None:
    with pytest.raises(RivenDataError):
        parse_riven_data(weapons, mods)


# --- fórmula ---------------------------------------------------------------


def test_stat_range_formula() -> None:
    # Critical Chance de rifle (base 1.6666001% por rank), rank 8, 2 bônus e
    # 0 maldições (x0.99), multiplicador único 1.2: média 178.19%, ±10%.
    low, high = stat_range(1.6666001, 8, 0.99)
    assert low == pytest.approx(160.37, abs=0.01)
    assert high == pytest.approx(196.01, abs=0.01)


def test_stat_range_scales_with_rank() -> None:
    low8, high8 = stat_range(1.0, 8, 1.0)
    low0, high0 = stat_range(1.0, 0, 1.0)
    assert (low8, high8) == pytest.approx((97.2, 118.8))
    assert (low0, high0) == pytest.approx((10.8, 13.2))


def test_grade_value() -> None:
    assert grade_value(100, 90, 110, is_curse=False) == pytest.approx(50)
    assert grade_value(110, 90, 110, is_curse=False) == 100
    assert grade_value(90, 90, 110, is_curse=False) == 0
    assert grade_value(90, 90, 110, is_curse=True) == 100  # penalidade mínima
    assert grade_value(110, 90, 110, is_curse=True) == 0
    assert grade_value(500, 90, 110, is_curse=False) == 100  # limitada ao range


def test_evaluate_two_buffs(data: RivenData) -> None:
    card = RivenCard("Braton", (RivenStat("Critical Chance", 196.0), RivenStat("Multishot", 96.3)))
    grade = evaluate(card, data)
    assert (grade.weapon, grade.rank, grade.rank_inferred) == ("Braton", 8, False)
    crit, multishot = grade.stats
    assert (crit.name, crit.unit, crit.is_curse) == ("Critical Chance", "%", False)
    assert crit.grade == pytest.approx(100, abs=0.2)
    # Multishot: 1% x 90 x 1.2 x 0.99 = 106.92 -> 96.23 a 117.61
    assert (multishot.low, multishot.high) == pytest.approx((96.23, 117.61), abs=0.01)
    assert multishot.grade == pytest.approx(0, abs=0.5)
    assert grade.overall == pytest.approx(50, abs=0.3)


def test_same_values_for_any_weapon_of_the_same_type(data: RivenData) -> None:
    # Sem disposição por arma, o range só depende do tipo de riven.
    stats = (RivenStat("Critical Chance", 180.0), RivenStat("Multishot", 105.0))
    grades = [evaluate(RivenCard(weapon, stats), data) for weapon in ("Braton", "Nataruk", "Torid")]
    assert len({g.stats for g in grades}) == 1


def test_evaluate_three_buffs_one_curse(data: RivenData) -> None:
    # 3 bônus + 1 maldição: bônus x0.9375, maldição x0.75.
    card = RivenCard(
        "Braton",
        (
            RivenStat("Critical Chance", 168.7),  # média
            RivenStat("Multishot", 101.3),  # média
            RivenStat("Damage", 185.6),  # média
            RivenStat("Zoom", -48.6),  # mínimo da maldição
        ),
    )
    grade = evaluate(card, data)
    assert [s.is_curse for s in grade.stats] == [False, False, False, True]
    assert [round(s.grade) for s in grade.stats] == [50, 50, 50, 100]
    assert grade.overall == pytest.approx(62.5, abs=0.5)


def test_recoil_buff_is_negative_and_curse_is_positive(data: RivenData) -> None:
    buff = evaluate(
        RivenCard("Braton", (RivenStat("Weapon Recoil", -106.9), RivenStat("Damage", 196.0))), data
    )
    assert [s.is_curse for s in buff.stats] == [False, False]
    curse = evaluate(
        RivenCard(
            "Braton",
            (RivenStat("Damage", 245.0), RivenStat("Multishot", 133.7), RivenStat("Weapon Recoil", 53.5)),
        ),
        data,
    )
    assert [s.is_curse for s in curse.stats] == [False, False, True]


def test_unknown_rank_prefers_max_then_unranked(data: RivenData) -> None:
    maxed = RivenCard("Braton", (RivenStat("Critical Chance", 178.0), RivenStat("Multishot", 107.0)), rank=None)
    grade = evaluate(maxed, data)
    assert (grade.rank, grade.rank_inferred) == (8, True)

    unranked = RivenCard("Braton", (RivenStat("Critical Chance", 19.8), RivenStat("Multishot", 11.9)), rank=None)
    grade = evaluate(unranked, data)
    assert (grade.rank, grade.rank_inferred) == (0, True)
    assert grade.stats[0].grade == pytest.approx(50, abs=3)

    rank_four = RivenCard("Braton", (RivenStat("Critical Chance", 99.0), RivenStat("Multishot", 59.4)), rank=None)
    assert evaluate(rank_four, data).rank == 4


def test_unsigned_stat_is_resolved_as_buff_or_curse(data: RivenData) -> None:
    # Sem sinal em Zoom: 4 bônus não existe, então só pode ser a maldição.
    card = RivenCard(
        "Braton",
        (
            RivenStat("Critical Chance", 168.7),
            RivenStat("Multishot", 101.3),
            RivenStat("Damage", 185.6),
            RivenStat("Zoom", 54.0, signed=False),
        ),
    )
    grade = evaluate(card, data)
    assert [s.is_curse for s in grade.stats] == [False, False, False, True]
    assert grade.stats[3].value == pytest.approx(-54.0)

    # Com 2 stats, o sem sinal fica como bônus quando isso é coerente.
    two = RivenCard("Braton", (RivenStat("Critical Chance", 178.0), RivenStat("Multishot", 107.0, signed=False)))
    assert [s.is_curse for s in evaluate(two, data).stats] == [False, False]


def test_impossible_values_are_an_error(data: RivenData) -> None:
    card = RivenCard("Braton", (RivenStat("Critical Chance", 500.0), RivenStat("Multishot", 20.0)))
    with pytest.raises(RivenError, match="valores não batem"):
        evaluate(card, data)


@pytest.mark.parametrize(
    ("card", "message"),
    [
        (RivenCard("Nao Existe", (RivenStat("Damage", 1), RivenStat("Zoom", 1))), "arma desconhecida: Nao Existe"),
        (RivenCard("Braton", (RivenStat("Xyz", 1), RivenStat("Zoom", 1))), "stat desconhecido: Xyz"),
        (RivenCard("Braton", (RivenStat("Damage", 1),)), "combinação inválida: 1 bônus, 0 maldições"),
        (RivenCard("Braton", (RivenStat("Damage", -1), RivenStat("Zoom", -1))), "combinação inválida: 0 bônus, 2 maldições"),
        (RivenCard("Braton", (RivenStat("Damage", 0), RivenStat("Zoom", 1))), "valor zero: Damage"),
        (RivenCard("Braton", (RivenStat("Damage", 1), RivenStat("Zoom", 1)), rank=9), "rank inválido: 9"),
    ],
)
def test_unusable_card_gives_short_error(data: RivenData, card: RivenCard, message: str) -> None:
    with pytest.raises(RivenError, match=message):
        evaluate(card, data)


# --- leitura do card (saída real do OCR nos prints) --------------------------


def ocr_lines(name: str) -> list[TextLine]:
    raw = json.loads((FIXTURES / name).read_text())
    return [TextLine(item["text"], item["score"], Rect(*item["box"])) for item in raw]


def stats_of(card: RivenCard) -> list[tuple[float, bool]]:
    return [(round(s.value, 2), s.signed) for s in card.stats]


def test_real_hovered_card_in_mod_grid_rank_zero(data: RivenData) -> None:
    # Tela de mods, mouse sobre o riven: "Burston lgni" + "ampiada" em duas linhas,
    # custo "10Y" no canto, stat de facção como multiplicador, ícone lido como letra.
    cards = parse_cards(ocr_lines("ocr_riven_print2.json"), data)
    assert len(cards) == 1
    card = cards[0].card
    assert (card.weapon, card.rank) == ("Burston", 0)
    assert stats_of(card) == [(0.05, True), (11.8, True), (6.3, True), (9.9, True)]
    grade = evaluate(card, data)
    assert [s.name for s in grade.stats] == ["Damage to Infested", "Heat", "Ammo Maximum", "Weapon Recoil"]
    assert [s.is_curse for s in grade.stats] == [False, False, False, True]
    assert (grade.rank, grade.rank_inferred) == (0, False)
    # +9,9% de recuo é exatamente o pior valor possível da maldição (8,1 a 9,9).
    assert grade.stats[3].high == pytest.approx(9.9)
    assert grade.stats[3].grade == pytest.approx(0, abs=0.5)


def test_real_reroll_screen_new_card(data: RivenData) -> None:
    # Tela de reroll com dois cards: o antigo (apagado, ilegível) e o novo.
    card = parse_main_card(ocr_lines("ocr_riven_print5.json"), data)
    assert (card.weapon, card.rank) == ("Torid", None)
    assert stats_of(card) == [(102.9, True), (119.7, True)]
    grade = evaluate(card, data)
    assert [s.name for s in grade.stats] == ["Multishot", "Status Duration"]
    assert (grade.rank, grade.rank_inferred) == (8, True)
    assert [round(s.grade) for s in grade.stats] == [31, 54]


def test_real_card_with_cursor_over_it_and_lost_minus_sign(data: RivenData) -> None:
    # "+169.3%" e "tical Chance" separados pelo cursor; "Fire Rate (x2 for" + "Bows)";
    # o sinal de menos de "-41,5% Ammo Maximum" não foi lido.
    card = parse_main_card(ocr_lines("ocr_riven_print6.json"), data)
    assert card.weapon == "Torid"
    assert stats_of(card) == [(71.1, True), (147.0, True), (169.3, True), (41.5, False)]
    grade = evaluate(card, data)
    assert [s.name for s in grade.stats] == [
        "Fire Rate (x2 for Bows)",
        "Critical Damage",
        "Critical Chance",
        "Ammo Maximum",
    ]
    assert [s.is_curse for s in grade.stats] == [False, False, False, True]
    assert grade.stats[3].value == pytest.approx(-41.5)
    assert grade.rank == 8


def test_real_card_read_from_the_configured_region(data: RivenData) -> None:
    # Mesmo print, mas com o OCR feito só na região configurada: aqui o cursor
    # deixa um vão de 11 px entre "+169,3%" e "tical Chance".
    lines = ocr_lines("ocr_riven_print6_region.json")
    assert "tical Chance" in [l.text for l in lines]
    card = parse_main_card(lines, data)
    assert stats_of(card) == [(71.1, True), (147.0, True), (169.3, True), (-41.5, True)]
    assert evaluate(card, data).rank == 8


def test_real_hovered_card_next_to_other_cards(data: RivenData) -> None:
    # O texto do card vizinho ("Shotgun Riven Mod") encosta na última linha, e os
    # custos lidos na grade pertencem a outros cards.
    card = parse_main_card(ocr_lines("ocr_riven_print7.json"), data)
    assert (card.weapon, card.rank) == ("Nataruk", None)
    assert stats_of(card) == [(101.2, True), (178.1, True)]


def test_all_real_cards_fit_the_single_multiplier(data: RivenData) -> None:
    # Os quatro cards reais (três armas com antigas disposições 1,45, 1,3 e 0,65)
    # cabem nos ranges do multiplicador único 1,2.
    for name in (
        "ocr_riven_print2.json",
        "ocr_riven_print5.json",
        "ocr_riven_print6.json",
        "ocr_riven_print7.json",
    ):
        grade = evaluate(parse_main_card(ocr_lines(name), data), data)
        for stat in grade.stats:
            assert stat.low - 0.06 <= abs(stat.value) <= stat.high + 0.06, (name, stat)


def test_real_reroll_screen_reads_both_cards(data: RivenData) -> None:
    # Print da tela de reroll com o card selecionado no centro e o outro, apagado,
    # à direita. Com a configuração leve do OCR os dois são lidos de uma vez.
    cards = [p.card for p in parse_cards(ocr_lines("ocr_riven_print8_two_cards.json"), data)]
    assert [c.title for c in cards] == ["Torid Acri-cronicron", "Torid Zeti-cronitron"]
    assert stats_of(cards[0]) == [(71.1, True), (147.0, True), (169.3, True), (-41.5, True)]
    assert stats_of(cards[1]) == [(0.41, True), (55.6, True), (-87.3, True)]
    grades = [evaluate(card, data) for card in cards]
    assert [round(g.overall) for g in grades] == [78, 70]


def test_title_is_found_above_an_unreadable_stat_line(data: RivenData) -> None:
    # A linha do primeiro stat ilegível (cursor na frente) e o "Bows)" ficam entre
    # o título e os stats lidos. Antes, "Bows)" virava a arma "Bo".
    lines = [
        TextLine("Torid Acri-cronicron", 1.0, Rect(629, 544, 189, 24)),
        TextLine("#71,1q Fire Rte", 0.5, Rect(630, 568, 186, 21)),
        TextLine("Bows)", 1.0, Rect(696, 586, 50, 20)),
        TextLine("+147%Critical Damage", 1.0, Rect(630, 603, 185, 21)),
        TextLine("+169,3%Critical Chance", 1.0, Rect(628, 622, 190, 19)),
        TextLine("-41,5%AmmoMaximum", 1.0, Rect(632, 638, 187, 22)),
    ]
    card = parse_main_card(lines, data)
    assert (card.weapon, card.title) == ("Torid", "Torid Acri-cronicron")
    assert len(card.stats) == 3


def test_locked_trait_line_with_icon_and_wrapped_name(data: RivenData) -> None:
    # Textos reais do console de um jogador (2026-11-13), na tela de reroll com um
    # stat travado (LOCK TRAIT): o cadeado vira "0" na frente do sinal e empurra
    # "Chance" para a linha de baixo. As posições são reconstruídas.
    def card(left: int, title: str, rows: list[str]) -> list[TextLine]:
        lines = [TextLine(title, 1.0, Rect(left, 500, 200, 24))]
        for index, text in enumerate(rows):
            width = 60 if text == "Chance" else 190
            lines.append(TextLine(text, 1.0, Rect(left + (200 - width) // 2, 526 + 18 * index, width, 19)))
        return lines

    lines = card(
        620, "Torid Zeti-critatox",
        ["-105,3% Weapon Recoil", "+93,2%Toxin", "+169,3%Critical", "Chance", "-43,9%Reload Speed"],
    ) + card(
        900, "Torid Toxi-critatis",
        ["+107,2%Toxin", "+122%Critical Damage", "0+169,3% Critical", "Chance", "+81,7% Weapon Recoil"],
    )
    cards = {p.card.title: p.card for p in parse_cards(lines, data)}
    assert stats_of(cards["Torid Zeti-critatox"]) == [(-105.3, True), (93.2, True), (169.3, True), (-43.9, True)]
    assert stats_of(cards["Torid Toxi-critatis"]) == [(107.2, True), (122.0, True), (169.3, True), (81.7, True)]

    zeti = evaluate(cards["Torid Zeti-critatox"], data)
    toxi = evaluate(cards["Torid Toxi-critatis"], data)
    assert [s.name for s in zeti.stats] == ["Weapon Recoil", "Toxin", "Critical Chance", "Reload Speed"]
    assert [s.is_curse for s in zeti.stats] == [False, False, False, True]  # -recuo é bônus
    assert [s.is_curse for s in toxi.stats] == [False, False, False, True]  # +recuo é maldição
    assert (round(zeti.overall), round(toxi.overall)) == (49, 45)


def test_text_without_riven_gives_no_card(data: RivenData) -> None:
    assert parse_cards([], data) == []
    lines = [
        TextLine("Serration", 1.0, Rect(100, 100, 120, 22)),
        TextLine("+165% Damage", 1.0, Rect(95, 124, 130, 18)),
        TextLine("+90% Multishot", 1.0, Rect(95, 142, 130, 18)),
    ]
    assert parse_cards(lines, data) == []  # "Serration" não é arma: é um mod comum


# --- gatilho ---------------------------------------------------------------


def test_trigger_fires_once_per_card(data: RivenData) -> None:
    card_a = RivenCard("Braton", (RivenStat("Critical Chance", 178.0), RivenStat("Multishot", 107.0)))
    card_b = RivenCard("Hek", (RivenStat("Damage", 196.0), RivenStat("Multishot", 142.0)))
    bad = RivenCard("Nao Existe", (RivenStat("Damage", 1.0), RivenStat("Zoom", 1.0)))
    readings = [None, card_a, card_a, card_a, None, None, card_b, bad, bad, card_a]
    events: list[object] = []

    trigger = RivenTrigger(
        parse=lambda lines: readings.pop(0),
        data=data,
        on_grade=events.append,
        on_error=events.append,
        on_clear=lambda: events.append("limpo"),
    )
    for _ in range(10):
        trigger.feed([])

    kinds = [e.weapon if isinstance(e, RivenGrade) else e for e in events]
    assert kinds == ["Braton", "limpo", "Hek", "arma desconhecida: Nao Existe", "Braton"]


# --- cache -----------------------------------------------------------------


class FakeFetch:
    def __init__(self, routes: dict[str, bytes | Exception]) -> None:
        self.routes = routes
        self.calls: list[str] = []

    def __call__(self, url: str, timeout: float) -> bytes:
        self.calls.append(url)
        response = self.routes[url]
        if isinstance(response, Exception):
            raise response
        return response


GOOD = {WEAPONS_URL: WEAPONS, MODS_URL: MODS}


def test_loader_downloads_then_uses_cache_for_a_day(tmp_path: Path) -> None:
    clock = [1_000_000.0]
    fetch = FakeFetch(GOOD)
    loader = RivenDataLoader(tmp_path, fetch, now=lambda: clock[0])
    import os

    assert loader.load().data.find_weapon("Braton") is not None
    assert fetch.calls == [WEAPONS_URL, MODS_URL]
    for name in ("rivenWeapons.json", "rivenMods.json"):
        os.utime(tmp_path / name, (clock[0], clock[0]))

    clock[0] += 23 * 3600
    assert loader.load().note == ""
    assert len(fetch.calls) == 2

    clock[0] += 2 * 3600
    loader.load()
    assert len(fetch.calls) == 4


def test_loader_offline_with_stale_cache_uses_it_with_note(tmp_path: Path) -> None:
    RivenDataLoader(tmp_path, FakeFetch(GOOD)).load()
    offline = FakeFetch({WEAPONS_URL: HttpError("sem conexão")})
    result = RivenDataLoader(tmp_path, offline, now=lambda: 9e12).load()
    assert result.data.find_weapon("Braton") is not None
    assert result.note == "dados de riven do cache (sem conexão)"


def test_loader_offline_without_cache(tmp_path: Path) -> None:
    result = RivenDataLoader(tmp_path, FakeFetch({WEAPONS_URL: HttpError("tempo esgotado")})).load()
    assert result.data is None
    assert result.note == "sem dados de riven (tempo esgotado)"


def test_short_stat_names_mangled_by_ocr(data: RivenData) -> None:
    """Caso real (2026-11-15, tela de reroll do Torid): "+74,1%Zoom" lido como "+74,1%Zod"."""
    assert data.find_stat("Rifle Riven Mod", "Zod").name == "Zoom"
    assert data.is_stat_name("Zod")
    for junk in ("Zo", "Chance", "CONFIRM", "MR13", "Bows)"):
        assert not data.is_stat_name(junk)
