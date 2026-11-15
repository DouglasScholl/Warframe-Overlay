from pathlib import Path

import numpy as np
import pytest

from core.wiki_icons import (
    BuffAtlas,
    WikiPageError,
    icon_signature,
    import_wiki_page,
    parse_wiki_page,
)

# Recorte real da tabela "Buff & Debuff/Icons" da WARFRAME Wiki (CC BY-SA), 5 linhas.
SAMPLE = (Path(__file__).parent / "fixtures" / "wiki_buff_icons_sample.html").read_text(encoding="utf-8")


def test_parse_real_table() -> None:
    icons = parse_wiki_page(SAMPLE)
    by_name = {i.name: i for i in icons}
    assert set(by_name) == {"Ability Strength", "Critical Hit Chance", "Roar", "Toxin"}  # Corruption não tem ícone
    crit = by_name["Critical Hit Chance"]
    assert crit.kind == "Buff" and "Cat's Eye" in crit.sources
    assert crit.icon.endswith("40px-CritChanceBuff(xWhite).png")
    assert not by_name["Toxin"].debuff  # "Status Debuff / Buff" fica como buff
    assert by_name["Roar"].kind == "Ability Buff"


def test_parse_rejects_other_pages() -> None:
    with pytest.raises(WikiPageError):
        parse_wiki_page("<html><body>nada aqui</body></html>")


def white_icon(shape: str) -> np.ndarray:
    """Ícone 64x64 branco sobre transparente, como os "(xWhite)" da wiki."""
    image = np.zeros((64, 64, 4), np.uint8)
    if shape == "plus":
        image[28:36, 8:56] = (255, 255, 255, 255)
        image[8:56, 28:36] = (255, 255, 255, 255)
    else:
        for i in range(48):
            image[8 + i, 8 + i : 16 + i] = (255, 255, 255, 255)
    return image


def test_icon_signature_matches_hud_shape() -> None:
    from core.buffs import signature, similarity

    # O mesmo "+" desenhado em azul do HUD sobre fundo escuro, numa fileira de 60 px.
    row = np.zeros((60, 60, 3), np.uint8)
    row[:] = (40, 45, 50)
    row[12:16, 10:34] = (230, 210, 60)
    row[2:26, 20:24] = (230, 210, 60)
    hud = signature(row, (0, 60))
    plus, diag = icon_signature(white_icon("plus")), icon_signature(white_icon("diag"))
    assert similarity(hud, plus) > 0.8 > similarity(hud, diag)
    assert icon_signature(np.zeros((8, 8, 4), np.uint8)) is None


def test_import_saved_page_and_atlas_round_trip(tmp_path: Path) -> None:
    import cv2

    files = tmp_path / "Buff & Debuff_Icons - WARFRAME Wiki_files"
    files.mkdir()
    cv2.imwrite(str(files / "40px-CritChanceBuff(xWhite).png"), white_icon("plus"))
    cv2.imwrite(str(files / "RoarIcon(xWhite).png"), white_icon("diag"))
    page = tmp_path / "pagina.html"
    page.write_text(SAMPLE, encoding="utf-8")

    atlas, missing = import_wiki_page(page)
    assert {e.name for e in atlas.entries} == {"Critical Hit Chance", "Roar"}
    assert set(missing) == {"Ability Strength", "Toxin"}
    assert atlas.match(icon_signature(white_icon("plus"))).name == "Critical Hit Chance"

    atlas.save(tmp_path / "atlas.json")
    again = BuffAtlas.load(tmp_path / "atlas.json")
    assert len(again) == 2 and again.match(icon_signature(white_icon("diag"))).name == "Roar"
    assert len(BuffAtlas.load(tmp_path / "nao_existe.json")) == 0


def test_import_without_images_explains(tmp_path: Path) -> None:
    page = tmp_path / "pagina.html"
    page.write_text(SAMPLE, encoding="utf-8")
    with pytest.raises(WikiPageError, match="Página da Web, completa"):
        import_wiki_page(page)
