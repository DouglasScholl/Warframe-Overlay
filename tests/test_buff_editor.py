from pathlib import Path

import numpy as np

from core.buffs import EFFECTS_FILE, BuffLibrary, Effect, load_effects, read_effects_table, save_effects
from core.wiki_icons import ATLAS_FILE, BuffAtlas
from tests.test_buffs import blank, draw, find_icons, signature
from tests.test_wiki_icons import SAMPLE, white_icon


def learned_library(folder: Path) -> list[np.ndarray]:
    image = blank()
    draw(image, 20, "box")
    draw(image, 60, "cross")
    sigs = [signature(image, slot) for slot in find_icons(image)]
    library = BuffLibrary(folder)
    library.learn("wellspring", sigs[0])  # o OCR leu em minúsculas
    library.learn("shared Affinity", sigs[1])  # lixo aprendido por engano
    return sigs


def test_editor_renames_removes_and_saves_effects(qapp, tmp_path: Path) -> None:
    from ui.buff_editor import BuffEditorWindow

    sigs = learned_library(tmp_path)
    save_effects(tmp_path / EFFECTS_FILE, [("Roar", Effect("dano", False))])
    saved = []
    editor = BuffEditorWindow(tmp_path, lambda: saved.append(True))
    assert [r[0] for r in editor.rows()] == ["shared Affinity", "wellspring", "Roar"]

    editor.table.item(1, 0).setText("Wellspring")  # corrige o nome
    editor.table.item(1, 1).setText("energia")
    editor.table.selectRow(0)
    editor.remove_selected()  # apaga o lixo
    editor.add_row()
    editor.table.item(2, 0).setText("Corrosivo")
    editor.table.item(2, 1).setText("armadura")
    editor.table.cellWidget(2, 3).setCurrentIndex(2)  # debuff
    editor.table.item(2, 2).setText("2%")
    editor.save()

    assert saved == [True]
    library = BuffLibrary(tmp_path)
    assert library.names() == ["Wellspring"]
    assert library.match(sigs[0]) == "Wellspring" and library.match(sigs[1]) is None
    assert dict(read_effects_table(tmp_path / EFFECTS_FILE)) == {
        "Wellspring": Effect("energia", None),
        "Roar": Effect("dano", False),
        "Corrosivo": Effect("armadura", True, "2%"),
    }
    assert "Salvo" in editor.status.text()


def test_editor_imports_wiki_page(qapp, tmp_path: Path) -> None:
    import cv2

    from ui.buff_editor import BuffEditorWindow

    pages = tmp_path / "salvo"
    files = pages / "Buff & Debuff_Icons - WARFRAME Wiki_files"
    files.mkdir(parents=True)
    cv2.imwrite(str(files / "40px-CritChanceBuff(xWhite).png"), white_icon("plus"))
    (pages / "icons.html").write_text(SAMPLE, encoding="utf-8")
    saved = []
    editor = BuffEditorWindow(tmp_path / "buffs", lambda: saved.append(True))
    editor.import_wiki(pages / "icons.html")
    assert "1 ícones da wiki importados (3 sem imagem)" in editor.status.text()
    assert len(BuffAtlas.load(tmp_path / "buffs" / ATLAS_FILE)) == 1 and saved

    editor.import_wiki(tmp_path / "nao_existe.html")
    assert editor.status.text().startswith("⚠")


def test_reader_reload_applies_edits(tmp_path: Path) -> None:
    from core.buffs import BuffReader, BuffView
    from tests.test_buffs import GAME, FakeEngine, FakeGrabber

    sigs = learned_library(tmp_path)
    shown: list[list[BuffView]] = []
    reader = BuffReader(FakeGrabber(), FakeEngine(), BuffLibrary(tmp_path), shown.append)
    reader.board.update([(sigs[0], None, "36%", "", False)])
    assert reader.board.views()[0].name == "wellspring"

    library = BuffLibrary(tmp_path)
    library.rename("wellspring", "Wellspring")
    library.save()
    save_effects(tmp_path / EFFECTS_FILE, [("Wellspring", Effect("energia", None))])
    reader.reload(BuffLibrary(tmp_path), load_effects(tmp_path / EFFECTS_FILE), BuffAtlas())
    reader.board.update([(sigs[0], None, "36%", "", False)])
    view = reader.board.views()[0]
    assert (view.name, view.attribute) == ("Wellspring", "energia")
