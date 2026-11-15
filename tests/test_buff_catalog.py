from pathlib import Path

from core.buff_catalog import load_catalog, merge, parse_effect
from core.buffs import EFFECTS_FILE, Effect, Registry, read_effects_table, save_effects

# Descrições reais do warframe-items (WFCD), no rank máximo.
GALVANIZED_CHAMBER = "On Kill:\\n+30% Multishot for 20s. Stacks up to 5x."
MOLT_AUGMENTED = "On Kill:\\n+0.24% Ability Strength. Stacks up to 250x.\\n+1 Arcane Revive"
ARCANE_AVENGER = "On Damaged:\\n21% chance for +45% Critical Chance for 12s\\n+1 Arcane Revive"
CATS_EYE = (
    "Adarza Kavat grants 60% increased critical chance for 10s to allies within 25m"
    " every <LOWER_IS_BETTER>20s."
)
WELLSPRING = "First Ability creates a well of energy for 8s. Allies passing through the well gain 5 Energy/s for 30s."


def test_parse_effect_from_wfcd_descriptions() -> None:
    assert parse_effect(GALVANIZED_CHAMBER) == Effect("Multishot", None, "30%", 5)
    assert parse_effect(MOLT_AUGMENTED) == Effect("Ability Strength", None, "0.24%", 250)
    assert parse_effect(ARCANE_AVENGER) == Effect("Critical Chance")
    assert parse_effect(CATS_EYE) == Effect("Critical Chance")
    assert parse_effect(WELLSPRING) == Effect("Energy")
    assert parse_effect("+80% Multishot") is None  # bônus fixo, não aparece no HUD


def test_bundled_catalog_has_known_buffs_and_still_matches_ocr() -> None:
    catalog = dict(load_catalog())
    assert len(catalog) > 400
    assert catalog["Galvanized Chamber"] == Effect("Multishot", None, "30%", 5)
    assert catalog["Molt Augmented"].attribute == "Ability Strength"
    assert "Roar" in catalog  # habilidades entram sem atributo
    registry = Registry(list(catalog.items()))
    assert registry.match("Welispfing")[0] == "Wellspring"
    assert registry.match("MoltAugmented")[0] == "Molt Augmented"
    assert registry.match("Galvanized Chamber")[0] == "Galvanized Chamber"


def test_old_registrations_get_the_stack_limit_from_the_catalog() -> None:
    from core.buff_catalog import with_limits

    rows = with_limits([("Galvanized Chamber", Effect("Multishot", False, "30%"))])
    assert rows == [("Galvanized Chamber", Effect("Multishot", False, "30%", 5))]


def test_empty_fields_are_filled_but_written_ones_are_kept() -> None:
    from core.buff_catalog import with_limits

    catalog = [("Warcry", Effect("Armor, Attack Speed")), ("Adaptation", Effect("Resistance", None, "10%", 10))]
    rows = with_limits([("Warcry", Effect()), ("Adaptation", Effect("resistência", True))], catalog)
    assert rows == [
        ("Warcry", Effect("Armor, Attack Speed")),
        ("Adaptation", Effect("resistência", True, "10%", 10)),
    ]


def test_keyword_attribute_from_ability_descriptions() -> None:
    from core.buff_catalog import keyword_attribute

    # Descrições reais do warframe-items.
    assert keyword_attribute("Grants all nearby Warframes increased damage for a short duration.") == "Damage"
    assert keyword_attribute(
        "Valkyr lets out a rallying cry that bolsters Armor and Attack Speed for allies while in"
        " <AFFINITY_SHARE>Affinity Range."
    ) == "Armor, Attack Speed"
    assert keyword_attribute("Slam the ground to create a wave of incinerating plasma that knocks back enemies and strips their armor.") == ""
    assert keyword_attribute("Gain 0.30 maximum Energy per Armor point, up to 1000 Energy.") == "Max Energy"


def test_merge_keeps_what_the_player_wrote() -> None:
    mine = [("Cat's Eye", Effect("crítico", False, "1%"))]
    rows, added = merge(mine, [("Cats Eye", Effect("Critical Chance")), ("Roar", Effect())])
    assert rows == [("Cat's Eye", Effect("crítico", False, "1%")), ("Roar", Effect())]
    assert added == 1


def test_editor_fills_from_catalog(qapp, tmp_path: Path) -> None:
    from ui.buff_editor import BuffEditorWindow

    save_effects(tmp_path / EFFECTS_FILE, [("Roar", Effect("dano", False))])
    saved = []
    editor = BuffEditorWindow(tmp_path, lambda: saved.append(True))
    editor.fill_from_catalog()
    rows = dict(read_effects_table(tmp_path / EFFECTS_FILE))
    assert rows["Roar"] == Effect("dano", False)
    assert rows["Galvanized Chamber"].per_stack == "30%"
    assert rows["Galvanized Chamber"].max_stacks == 5  # guardado pelo editor, mesmo sem coluna
    assert saved == [True] and "adicionados" in editor.status.text()
