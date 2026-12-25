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


def test_search_filters_by_name_and_by_what_the_buff_does(qapp, tmp_path: Path) -> None:
    from ui.buff_editor import BuffEditorWindow

    rows = [("Roar", Effect("dano")), ("Cat's Eye", Effect("Critical Chance")), ("Medi-Ray", Effect("Cura aos poucos, vida máxima"))]
    save_effects(tmp_path / EFFECTS_FILE, rows)
    editor = BuffEditorWindow(tmp_path, lambda: None)

    def visible() -> list[str]:
        return [editor.table.item(r, 0).text() for r in range(editor.table.rowCount()) if not editor.table.isRowHidden(r)]

    editor.search.setText("cat")
    assert visible() == ["Cat's Eye"]
    editor.search.setText("cats eye")  # sem apóstrofo
    assert visible() == ["Cat's Eye"]
    editor.search.setText("CRITICAL")
    assert visible() == ["Cat's Eye"]
    editor.search.setText("maxima")  # sem acento
    assert visible() == ["Medi-Ray"] and "1 de 3" in editor.status.text()
    editor.search.setText("zzz")
    assert visible() == [] and "Nada" in editor.status.text()
    editor.search.setText("")
    assert len(visible()) == 3 and "3 buffs" in editor.status.text()


def test_search_never_loses_or_removes_what_it_hides(qapp, tmp_path: Path) -> None:
    from ui.buff_editor import BuffEditorWindow

    rows = [("Roar", Effect("dano")), ("Cat's Eye", Effect("Critical Chance"))]
    save_effects(tmp_path / EFFECTS_FILE, rows)
    editor = BuffEditorWindow(tmp_path, lambda: None)
    editor.table.selectRow(0)
    editor.search.setText("cat")
    editor.remove_selected()  # Roar estava selecionado, mas não está à vista
    editor.save()
    assert read_effects_table(tmp_path / EFFECTS_FILE) == rows
    assert editor.search.text() == "cat" and editor.table.isRowHidden(0)  # a busca continua depois de salvar
    editor.add_row()
    assert editor.search.text() == "" and not editor.table.isRowHidden(editor.table.rowCount() - 1)


def test_new_row_is_brought_into_view(qapp, tmp_path: Path) -> None:
    from ui.buff_editor import BuffEditorWindow

    save_effects(tmp_path / EFFECTS_FILE, [(f"Buff {i}", Effect()) for i in range(60)])
    editor = BuffEditorWindow(tmp_path, lambda: None)
    editor.open()
    qapp.processEvents()
    editor.add_row()
    qapp.processEvents()
    last = editor.table.visualItemRect(editor.table.item(60, 0))
    editor.close()
    assert editor.table.viewport().rect().contains(last.center())
