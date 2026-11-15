"""Quanto um riven ajuda a arma, para comparar dois rolls na tela de reroll.

A nota de cada stat (0 a 100) diz só se o número saiu alto ou baixo dentro do
range: é sorte. Um Zoom no máximo não vale mais que um Critical Damage mediano.
Por isso a comparação usa primeiro a UTILIDADE dos stats (tabela abaixo) e só
desempata pela sorte.

A tabela é uma regra geral da comunidade, não um dado oficial: armas
específicas podem fugir dela (ex.: arma de status vive de Status Chance).
Pesos dos bônus: 3 = muito útil, 2 = útil, 1 = pouco, 0 = inútil.
Peso das maldições: quanto a maldição atrapalha (0 = inofensiva).
"""

from __future__ import annotations

from dataclasses import dataclass

from core.riven import RivenGrade, StatGrade

# Bônus: o que mais aumenta o dano da arma vale mais.
BUFF_WEIGHT: dict[str, int] = {
    "WeaponCritChanceMod": 3,
    "WeaponCritDamageMod": 3,
    "WeaponFireIterationsMod": 3,  # Multishot
    "WeaponDamageAmountMod": 3,  # Damage (armas de fogo)
    "WeaponMeleeDamageMod": 3,  # Melee Damage
    "WeaponToxinDamageMod": 3,
    "WeaponFireDamageMod": 3,  # Heat
    "WeaponFreezeDamageMod": 3,  # Cold
    "WeaponElectricityDamageMod": 3,
    "WeaponFireRateMod": 2,  # Fire Rate / Attack Speed
    "WeaponStunChanceMod": 2,  # Status Chance
    "WeaponSlashDamageMod": 2,
    "WeaponMeleeRangeIncMod": 2,  # Range
    "WeaponMeleeComboInitialBonusMod": 2,  # Initial Combo
    "WeaponFactionDamageCorpus": 1,
    "WeaponFactionDamageGrineer": 1,
    "WeaponFactionDamageInfested": 1,
    "WeaponFactionDamageOrokin": 1,
    "WeaponFactionDamageScaldra": 1,
    "WeaponFactionDamageTechrot": 1,
    "WeaponMeleeFactionDamageCorpus": 1,
    "WeaponMeleeFactionDamageGrineer": 1,
    "WeaponMeleeFactionDamageInfested": 1,
    "WeaponStatusDamage": 1,
    "WeaponProcTimeMod": 1,  # Status Duration
    "WeaponClipMaxMod": 1,  # Magazine Capacity
    "WeaponReloadSpeedMod": 1,
    "WeaponPunctureDepthMod": 1,  # Punch Through
    "WeaponWeakpointDamage": 1,
    "WeaponWeakpointCriticalChance": 1,
    "ComboDurationMod": 1,
    "SlideAttackCritChanceMod": 1,
    "WeaponMeleeComboEfficiencyMod": 1,
    "WeaponMeleeHeavyAttackDamageMod": 1,
    "WeaponMeleeHeavyAttackChargeMod": 1,
    "WeaponMeleeComboBonusOnHitMod": 1,
    "WeaponMeleeComboPointsOnHitMod": 1,
    "WeaponArmorPiercingDamageMod": 1,  # Puncture
    "WeaponImpactDamageMod": 0,
    "WeaponZoomFovMod": 0,
    "WeaponRecoilReductionMod": 0,
    "WeaponProjectileSpeedMod": 0,
    "WeaponAmmoMaxMod": 0,
    "WeaponAmmoEfficiency": 1,
    "WeaponMagazineReloadHolstered": 0,
    "WeaponMeleeFinisherDamageMod": 0,
    "WeaponMeleeParryAngleMod": 0,
    "WeaponMeleeSlamDamageMod": 0,
}
DEFAULT_BUFF_WEIGHT = 1

# Maldições: as que cortam dano doem; as que mexem em mira, munição e afins quase não.
CURSE_HARM: dict[str, int] = {
    "WeaponCritChanceMod": 3,
    "WeaponCritDamageMod": 3,
    "WeaponFireIterationsMod": 3,
    "WeaponDamageAmountMod": 3,
    "WeaponMeleeDamageMod": 3,
    "WeaponFireRateMod": 2,
    "WeaponStunChanceMod": 1,
    "WeaponToxinDamageMod": 1,
    "WeaponFireDamageMod": 1,
    "WeaponFreezeDamageMod": 1,
    "WeaponElectricityDamageMod": 1,
    "WeaponMeleeRangeIncMod": 1,
    "WeaponMeleeComboInitialBonusMod": 1,
    "WeaponClipMaxMod": 1,
    "WeaponReloadSpeedMod": 1,
    "WeaponSlashDamageMod": 1,
}
DEFAULT_CURSE_HARM = 0


def stat_value(stat: StatGrade) -> int:
    """Peso do stat: positivo se ajuda, negativo se a maldição atrapalha."""
    if stat.is_curse:
        return -CURSE_HARM.get(stat.tag, DEFAULT_CURSE_HARM)
    return BUFF_WEIGHT.get(stat.tag, DEFAULT_BUFF_WEIGHT)


def usefulness(grade: RivenGrade) -> int:
    return sum(stat_value(stat) for stat in grade.stats)


@dataclass(frozen=True)
class Verdict:
    """best None = empate. reason explica em poucas palavras."""

    best: RivenGrade | None
    reason: str


def compare(first: RivenGrade, second: RivenGrade) -> Verdict:
    """Melhor riven: mais útil; empatou na utilidade, o de roll melhor."""
    a, b = usefulness(first), usefulness(second)
    if a != b:
        best = first if a > b else second
        return Verdict(best, f"stats mais úteis ({max(a, b)} x {min(a, b)})")
    if round(first.overall) != round(second.overall):
        best = first if first.overall > second.overall else second
        diff = abs(first.overall - second.overall)
        return Verdict(best, f"mesma utilidade, roll melhor (+{diff:.0f})")
    return Verdict(None, "mesma utilidade e mesmo roll")
