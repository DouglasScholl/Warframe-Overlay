from pathlib import Path

import pytest

from core.buff_catalog import load_catalog, merge, parse_effect
from core.buffs import EFFECTS_FILE, Effect, Registry, _key, read_effects_table, save_effects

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
    assert len(catalog) > 1000
    assert catalog["Galvanized Chamber"] == Effect("Multishot", None, "30%", 5)
    assert catalog["Molt Augmented"].attribute == "Ability Strength"
    assert "Roar" in catalog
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


# --- descrições curtas e buffs que o WFCD não lista ---


def test_arcane_revive_is_not_the_effect_of_the_arcane() -> None:
    """Todo arcano no rank máximo termina com "+1 Arcane Revive"; não é o que o buff faz."""
    from core.buff_catalog import keyword_attribute

    assert parse_effect("On Pistol Weak Point Kill:\\n60% chance for Infinite Ammo for 12s\\n+1 Arcane Revive") == Effect()
    assert keyword_attribute("On Finisher Kill:\\n15% chance to become invisible for 30s\\n+1 Arcane Revive") == "Invisibility"


def test_stack_limit_given_as_a_percentage() -> None:
    # Cascadia Flare: 12% por stack até 480% são 40 stacks, não 480.
    assert parse_effect("On Heat Status Effect:\\n+12% Damage for 10s. Stacks up to 480%.") == Effect("Damage", None, "12%", 40)
    assert parse_effect("When Damaged:\\n+10% Resistance to that Damage Type for 20s.\\nStacks up to 90%.") == Effect(
        "Resistance", None, "10%", 9
    )


def test_notes_describe_known_buffs_and_add_the_missing_ones() -> None:
    from core.buff_catalog import with_notes

    catalog = {"Smoke Screen": Effect("Invisibility"), "Shuriken": Effect(), "Molt Augmented": Effect("X", None, "0.24%", 250)}
    notes = {
        "habilidades": {"Shuriken": "Estrela com Slash", "Molt Augmented": "Ability Strength"},
        "evoluções Incarnon": {"Kill Joy": ["Attack Speed", "10%", 5], "Deadly Pace": "Fire Rate"},
    }
    assert with_notes(catalog, notes) == {
        "Smoke Screen": Effect("Invisibility"),
        "Shuriken": Effect("Estrela com Slash"),
        "Molt Augmented": Effect("Ability Strength", None, "0.24%", 250),  # o que veio da descrição continua
        "Kill Joy": Effect("Attack Speed", None, "10%", 5),
        "Deadly Pace": Effect("Fire Rate"),
    }


def test_every_buff_says_in_a_few_words_what_it_does() -> None:
    catalog = load_catalog()
    assert [name for name, e in catalog if not e.attribute.strip()] == []
    assert [(name, e.attribute) for name, e in catalog if len(e.attribute) > 40] == []
    assert [name for name, e in catalog if "Arcane Revive" in e.attribute] == []


def test_names_do_not_repeat_or_collide() -> None:
    keys = [_key(name) for name, _ in load_catalog()]
    assert len(keys) == len(set(keys))


@pytest.mark.parametrize("name", [
    # Update 45: Brysko, arcanos e mods novos
    "Deadman's Hand", "Takedown", "Blood Gambit", "Corecracker", "Arcane Barricade", "Arcane Excision", "Arcane Glacier",
    "Arcane Investment", "Arcane Rapport", "Arcane Thermodynamic", "Arcane Transposition", "Magus Phase", "Melee Scourge",
    "Primary Darkshot", "Secondary Dauntless", "Secondary Targe", "Shotgun Chipflip", "Evasive Recovery",
    # nomes que o WFCD não lista como buff
    "Topaz Archon Shard",
    "Critical Chance", "Corrosive", "Magnetic", "Financial Stress", "Hoplite", "Geoluminesence", "Heavenly Cloak", "Vivace",
    "Thorns", "Smoke Shadow", "Energy Conversion", "Tripled Affinity", "Shared Affinity", "Tauron Boost", "Justice", "Gale Force", "Evensong Devotion",
    "Reaper's Plenty", "Ready Retaliation", "Tamm's Fortune", "Void Stalker",
    # saíram do WFCD, mas continuam no jogo ou no cadastro de alguém
    "Combat Reload", "Metamorphic Magazine", "Shock Mote", "Haste Mote", "Vitality Mote",
])
def test_catalog_covers(name: str) -> None:
    assert dict(load_catalog())[name].attribute


def test_wrong_attributes_of_older_catalogs_are_corrected() -> None:
    """Quem importou o catálogo antigo tem "Arcane Revive" no Arcane Pistoleer; ninguém escreveu isso à mão."""
    from core.buff_catalog import with_limits

    known = dict(load_catalog())
    rows = dict(with_limits([
        ("Arcane Pistoleer", Effect("Arcane Revive")),
        ("Freeze", Effect("Energy", True)),
        ("Roar", Effect("meu texto")),
    ]))
    assert rows["Arcane Pistoleer"] == known["Arcane Pistoleer"]
    assert rows["Freeze"] == Effect(known["Freeze"].attribute, True)
    assert rows["Roar"].attribute == "meu texto"


def test_saving_the_catalog_remembers_what_it_used_to_say(tmp_path: Path) -> None:
    from core.buff_catalog import old_attributes, save_catalog

    path = tmp_path / "catalogo.json"
    save_catalog(path, {"Freeze": Effect("Energy"), "Roar": Effect("Damage")})
    assert old_attributes(path) == {}
    save_catalog(path, {"Freeze": Effect("Cold"), "Roar": Effect("Damage")})
    save_catalog(path, {"Freeze": Effect("Congela o alvo"), "Roar": Effect("Damage")})
    assert old_attributes(path) == {"freeze": {"Energy", "Cold"}}
    assert dict(load_catalog(path))["Freeze"] == Effect("Congela o alvo")


def test_editor_shows_the_descriptions_without_asking(qapp, tmp_path: Path) -> None:
    from ui.buff_editor import BuffEditorWindow

    save_effects(tmp_path / EFFECTS_FILE, [("Shuriken", Effect()), ("Roar", Effect("dano", False))])
    editor = BuffEditorWindow(tmp_path, lambda: None)
    rows = dict(editor.rows())
    assert rows["Shuriken"].attribute == dict(load_catalog())["Shuriken"].attribute
    assert rows["Roar"].attribute == "dano"
    assert editor.table.item(0, 1).toolTip() == rows["Shuriken"].attribute  # o texto inteiro, se a coluna cortar
    missing = len(load_catalog()) - 2
    assert f"mais {missing}" in editor.status.text()  # avisa que há buffs novos para trazer
    editor.fill_from_catalog()
    editor.reload()
    assert "mais" not in editor.status.text()


def test_descriptions_fit_the_column_of_the_editor(qapp, tmp_path: Path) -> None:
    from ui.buff_editor import BuffEditorWindow

    save_effects(tmp_path / EFFECTS_FILE, load_catalog())
    editor = BuffEditorWindow(tmp_path, lambda: None)
    editor.show()
    qapp.processEvents()
    text = editor.table.fontMetrics().horizontalAdvance
    room = [editor.table.columnWidth(col) - 24 for col in (0, 1)]  # 24: as margens da célula
    cut = [name for name, e in load_catalog() if text(name) > room[0] or text(e.attribute) > room[1]]
    editor.close()
    assert cut == []


# --- buffs novos entram sozinhos ---


def names_in(folder: Path) -> list[str]:
    return [name for name, _ in read_effects_table(folder / EFFECTS_FILE)]


def of_edition(number: int) -> list[tuple[str, Effect]]:
    from core.buff_catalog import editions

    born = editions()
    return [(name, e) for name, e in load_catalog() if born[_key(name)] == number]


def test_new_install_starts_with_the_whole_catalog(tmp_path: Path) -> None:
    from core.buff_catalog import sync_catalog

    assert sync_catalog(tmp_path) == len(load_catalog())
    assert len(names_in(tmp_path)) == len(load_catalog())
    assert sync_catalog(tmp_path) == 0


def test_update_brings_only_what_is_new_and_removed_buffs_stay_removed(tmp_path: Path) -> None:
    from core.buff_catalog import sync_catalog

    # Quem importou os 650 da 0.1.20, apagou o Roar e escreveu um buff próprio.
    old = [(name, e) for name, e in of_edition(1) if name != "Roar"]
    assert len(old) == 649
    save_effects(tmp_path / EFFECTS_FILE, [("Meu Buff", Effect("meu texto")), *old])
    assert sync_catalog(tmp_path) == len(load_catalog()) - 650 >= 374  # todas as edições depois da primeira
    names = names_in(tmp_path)
    assert "Roar" not in names and "Kill Joy" in names and names[0] == "Meu Buff"

    # Apagou um dos novos: na próxima abertura ele não volta.
    save_effects(tmp_path / EFFECTS_FILE, [r for r in read_effects_table(tmp_path / EFFECTS_FILE) if r[0] != "Kill Joy"])
    assert sync_catalog(tmp_path) == 0
    assert "Kill Joy" not in names_in(tmp_path)


def test_who_already_has_the_newest_catalog_gets_nothing_back(tmp_path: Path) -> None:
    from core.buff_catalog import sync_catalog

    save_effects(tmp_path / EFFECTS_FILE, [(name, e) for name, e in load_catalog() if name not in ("Roar", "Kill Joy")])
    assert sync_catalog(tmp_path) == 0
    assert not {"Roar", "Kill Joy"} & set(names_in(tmp_path))


def test_a_short_list_made_by_hand_is_left_alone(tmp_path: Path) -> None:
    from core.buff_catalog import sync_catalog

    save_effects(tmp_path / EFFECTS_FILE, [("Roar", Effect("dano")), ("Meu Buff", Effect())])
    assert sync_catalog(tmp_path) == 0
    assert names_in(tmp_path) == ["Roar", "Meu Buff"]


@pytest.mark.parametrize("text", ["{quebrado", "{}"])
def test_a_broken_or_emptied_register_is_never_overwritten(tmp_path: Path, text: str) -> None:
    from core.buff_catalog import sync_catalog

    (tmp_path / EFFECTS_FILE).write_text(text, encoding="utf-8")
    assert sync_catalog(tmp_path) == 0
    assert (tmp_path / EFFECTS_FILE).read_text(encoding="utf-8") == text


def test_catalog_button_counts_as_having_the_catalog(qapp, tmp_path: Path) -> None:
    from core.buff_catalog import sync_catalog
    from ui.buff_editor import BuffEditorWindow

    save_effects(tmp_path / EFFECTS_FILE, [("Roar", Effect("dano"))])
    editor = BuffEditorWindow(tmp_path, lambda: None)
    editor.fill_from_catalog()
    save_effects(tmp_path / EFFECTS_FILE, [("Roar", Effect("dano"))])  # apagou quase tudo depois
    assert sync_catalog(tmp_path) == 0 and names_in(tmp_path) == ["Roar"]


def test_saving_the_catalog_numbers_what_came_in(tmp_path: Path) -> None:
    from core.buff_catalog import editions, save_catalog

    path = tmp_path / "catalogo.json"
    save_catalog(path, {"Roar": Effect("Damage")})
    assert editions(path) == {"roar": 1}
    save_catalog(path, {"Roar": Effect("Damage"), "Kill Joy": Effect("Attack Speed")})
    save_catalog(path, {"Roar": Effect("Damage"), "Kill Joy": Effect("Attack Speed")})  # gerar de novo não muda
    assert editions(path) == {"roar": 1, "killjoy": 2}
