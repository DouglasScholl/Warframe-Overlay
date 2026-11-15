from pathlib import Path

from core.buffs import EFFECTS_FILE, Effect, read_effects_table, save_effects


def test_editor_registers_edits_and_removes(qapp, tmp_path: Path) -> None:
    from ui.buff_editor import BuffEditorWindow

    save_effects(tmp_path / EFFECTS_FILE, [("Roar", Effect("dano", False)), ("Lixo", Effect())])
    saved = []
    editor = BuffEditorWindow(tmp_path, lambda: saved.append(True))
    assert [name for name, _ in editor.rows()] == ["Roar", "Lixo"]

    editor.table.selectRow(1)
    editor.remove_selected()
    editor.add_row()
    editor.table.item(1, 0).setText("Cat's Eye")
    editor.table.item(1, 1).setText("Critical Chance")
    editor.table.item(1, 2).setText("2%")
    editor.add_row()
    editor.table.item(2, 0).setText("Corrosivo")
    editor.table.cellWidget(2, 3).setCurrentIndex(2)  # debuff
    editor.add_row()  # linha sem nome: ignorada
    editor.save()

    assert saved == [True]
    assert read_effects_table(tmp_path / EFFECTS_FILE) == [
        ("Roar", Effect("dano", False)),
        ("Cat's Eye", Effect("Critical Chance", None, "2%")),
        ("Corrosivo", Effect("", True)),
    ]
    assert "Salvo" in editor.status.text()
