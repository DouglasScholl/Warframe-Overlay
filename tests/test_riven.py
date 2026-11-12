"""Testes do avaliador de riven.

Os dados (armas, disposições, valores-base, nomes dos stats) são respostas
reais do WFCD. Os cards são montados à mão a partir da fórmula: ainda NÃO há
riven real conferido contra estes ranges.
"""

from pathlib import Path

import pytest

from core.http import HttpError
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


def test_weapons_have_disposition_and_riven_type(data: RivenData) -> None:
    braton = data.find_weapon("  braton ")
    assert (braton.name, braton.disposition, braton.riven_type) == ("Braton", 1.35, "Rifle Riven Mod")
    assert data.find_weapon("Braton Prime").disposition == 1.25
    assert data.find_weapon("Hek").riven_type == "Shotgun Riven Mod"
    assert data.find_weapon("Paris").riven_type == "Rifle Riven Mod"
    assert data.find_weapon("Lato").riven_type == "Pistol Riven Mod"
    assert data.find_weapon("Skana").riven_type == "Melee Riven Mod"
    assert data.find_weapon("Balla").riven_type == "Zaw Riven Mod"
    assert data.find_weapon("Imperator").riven_type == "Archgun Riven Mod"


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
    # Critical Chance de rifle (base 1.6666001% por rank), Braton (disposição 1.35),
    # rank 8, 2 bônus e 0 maldições (x0.99): média 200.47%, ±10%.
    low, high = stat_range(1.6666001, 1.35, 8, 0.99)
    assert low == pytest.approx(180.42, abs=0.01)
    assert high == pytest.approx(220.52, abs=0.01)


def test_stat_range_scales_with_rank() -> None:
    low8, high8 = stat_range(1.0, 1.0, 8, 1.0)
    low0, high0 = stat_range(1.0, 1.0, 0, 1.0)
    assert (low8, high8) == pytest.approx((81.0, 99.0))
    assert (low0, high0) == pytest.approx((9.0, 11.0))


def test_grade_value() -> None:
    assert grade_value(100, 90, 110, is_curse=False) == pytest.approx(50)
    assert grade_value(110, 90, 110, is_curse=False) == 100
    assert grade_value(90, 90, 110, is_curse=False) == 0
    assert grade_value(90, 90, 110, is_curse=True) == 100  # penalidade mínima
    assert grade_value(110, 90, 110, is_curse=True) == 0
    assert grade_value(500, 90, 110, is_curse=False) == 100  # limitada ao range


def test_evaluate_two_buffs(data: RivenData) -> None:
    card = RivenCard("Braton", (RivenStat("Critical Chance", 220.5), RivenStat("Multishot", 108.3)))
    grade = evaluate(card, data)
    assert (grade.weapon, grade.disposition, grade.in_range) == ("Braton", 1.35, True)
    crit, multishot = grade.stats
    assert (crit.name, crit.unit, crit.is_curse) == ("Critical Chance", "%", False)
    assert crit.grade == pytest.approx(100, abs=0.2)
    # Multishot: 1% x 90 x 1.35 x 0.99 = 120.29 -> 108.26 a 132.31
    assert (multishot.low, multishot.high) == pytest.approx((108.26, 132.31), abs=0.01)
    assert multishot.grade == pytest.approx(0, abs=0.2)
    assert grade.overall == pytest.approx(50, abs=0.2)


def test_evaluate_three_buffs_one_curse(data: RivenData) -> None:
    # 3 bônus + 1 maldição: bônus x0.9375, maldição x0.75.
    card = RivenCard(
        "Braton",
        (
            RivenStat("Critical Chance", 189.8),  # média
            RivenStat("Multishot", 113.9),  # média
            RivenStat("Damage", 208.8),  # média
            RivenStat("Zoom", -54.7),  # mínimo da maldição
        ),
    )
    grade = evaluate(card, data)
    assert grade.in_range
    assert [s.is_curse for s in grade.stats] == [False, False, False, True]
    assert [round(s.grade) for s in grade.stats] == [50, 50, 50, 100]
    assert grade.overall == pytest.approx(62.5, abs=0.5)


def test_recoil_buff_is_negative_and_curse_is_positive(data: RivenData) -> None:
    buff = evaluate(
        RivenCard("Braton", (RivenStat("Weapon Recoil", -120.3), RivenStat("Damage", 220.5))), data
    )
    assert [s.is_curse for s in buff.stats] == [False, False]
    curse = evaluate(
        RivenCard(
            "Braton",
            (RivenStat("Damage", 275.6), RivenStat("Multishot", 150.4), RivenStat("Weapon Recoil", 60.1)),
        ),
        data,
    )
    assert [s.is_curse for s in curse.stats] == [False, False, True]
    assert curse.in_range


def test_rank_zero_values_are_one_ninth(data: RivenData) -> None:
    card = RivenCard("Braton", (RivenStat("Critical Chance", 22.3), RivenStat("Multishot", 13.4)), rank=0)
    grade = evaluate(card, data)
    assert grade.in_range
    assert grade.stats[0].grade == pytest.approx(50, abs=3)


def test_value_outside_range_is_flagged(data: RivenData) -> None:
    card = RivenCard("Braton", (RivenStat("Critical Chance", 500.0), RivenStat("Multishot", 120.0)))
    grade = evaluate(card, data)
    assert not grade.in_range
    assert [s.in_range for s in grade.stats] == [False, True]
    assert grade.stats[0].grade == 100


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


# --- gatilho ---------------------------------------------------------------


def test_trigger_fires_once_per_card(data: RivenData) -> None:
    card_a = RivenCard("Braton", (RivenStat("Critical Chance", 200.0), RivenStat("Multishot", 120.0)))
    card_b = RivenCard("Hek", (RivenStat("Damage", 180.0), RivenStat("Multishot", 130.0)))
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
        trigger.feed(["linhas do OCR"])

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
