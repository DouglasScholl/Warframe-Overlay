import pytest

from core.codex import CardResult, CodexCard, Row, Section, Source
from core.market import ItemPrice
from core.sales import Sales
from tests.test_codex import INDEX, card_for


@pytest.fixture
def window(qapp):
    from ui.codex import CodexWindow

    window = CodexWindow()
    window.requests = []
    window.card_requested.connect(window.requests.append)
    window.set_index(INDEX, "")
    return window


def test_search_suggests_with_kind_and_opens_on_enter(window) -> None:
    window.search.setText("rhino")
    assert window.suggestion_names() == ["Rhino", "Rhino Prime"]
    window._choose_first()
    assert window.requests == [INDEX.find("Rhino")]
    assert window.current() == INDEX.find("Rhino")
    assert window.suggestions.isHidden() and "Carregando Rhino" in window.status_text()
    window.show_card(CardResult(INDEX.find("Rhino"), CodexCard("Rhino", "Warframe")))
    assert not window.scroll.isHidden() and window.status_text() == ""


def test_card_html_has_facts_price_parts_and_links(window) -> None:
    from ui.codex import card_html

    entry = INDEX.find("Nikana Prime")
    html = card_html(CardResult(entry, card_for("Nikana Prime", "nikana_prime"), None, ItemPrice("Nikana Prime Set", 43, sales=Sales(40, 231)), 6000), INDEX)
    assert "costuma sair por 40 (33 por dia)" in html
    assert "taxa de troca 6.000" in html
    for text in (">Nikana Prime<", "MR 12", "15.000 créditos · 12h", "Como construir", "Conjunto no Market: ", ">43<"):
        assert text in html
    assert 'href="codex:Orokin Cell"' in html  # recurso vira link
    assert "Axi&nbsp;S5&nbsp;Relic&nbsp;(Radiant)" in html  # nome de relíquia não quebra


def test_links_open_cards_and_back_returns(window) -> None:
    window.open_entry(INDEX.find("Nikana Prime"))
    window._follow("codex:Orokin Cell")
    assert window.current().name == "Orokin Cell"
    assert not window.back.isHidden()
    window.go_back()
    assert window.current().name == "Nikana Prime"
    assert window.back.isHidden()
    window._follow("codex:Nao Existe")
    assert window.current().name == "Nikana Prime"


def test_stale_and_failed_cards(window) -> None:
    window.open_entry(INDEX.find("Rhino"))
    old = CardResult(INDEX.find("Serration"), CodexCard("Serration", "Mod"))
    window.show_card(old)
    assert "Serration" not in window.content.text()
    window.show_card(CardResult(INDEX.find("Rhino"), None, "tempo esgotado"))
    assert window.status_text() == "Tempo esgotado" and window.scroll.isHidden()
    assert window.wiki.isHidden()


def test_name_only_sections_render_inline(window) -> None:
    from ui.codex import card_html

    card = CodexCard("X (Y)", "Missão", sections=(Section("Recursos do planeta", (Row("Ferrite"), Row("Rubedo"))),))
    html = card_html(CardResult(INDEX.find("Hydron (Sedna)"), card), INDEX)
    assert html.count("▸") == 0 and "Ferrite" in html and "Rubedo" in html


def test_index_error_is_shown(qapp) -> None:
    from ui.codex import CodexWindow

    window = CodexWindow()
    window.set_index(None, "sem lista de itens (sem conexão)")
    assert window.status_text() == "Sem lista de itens (sem conexão)"


def test_config_rejects_repeated_hotkeys() -> None:
    from config import Config

    assert Config().codex_hotkey == "Ctrl+Shift+I"
    with pytest.raises(ValueError):
        Config(codex_hotkey="Ctrl+Shift+M")


def open_card(window, name: str) -> None:
    window.open_entry(INDEX.find(name))
    window.show_card(CardResult(INDEX.find(name), CodexCard(name, "x")))


def test_mark_and_unmark_an_item(window) -> None:
    changes = []
    window.wishes_changed.connect(changes.append)
    assert window.wish.isHidden()  # sem ficha, nada a marcar
    open_card(window, "Nikana Prime")
    assert not window.wish.isHidden() and window.wish.text().strip() == "Quero este"
    window.wish.click()
    assert changes == [("Nikana Prime",)] and window.wish.text().strip() == "Na sua lista"
    assert window.wish.objectName() == "main"  # branco cheio: ligado
    open_card(window, "Rhino Prime")
    assert window.wish.text().strip() == "Quero este" and window.wish.objectName() == ""
    window.wish.click()
    open_card(window, "Nikana Prime")
    window.wish.click()
    assert changes[1:] == [("Nikana Prime", "Rhino Prime"), ("Rhino Prime",)]


def test_only_what_can_show_up_can_be_marked(window) -> None:
    open_card(window, "Lephantis")  # ninguém dá um inimigo de presente
    assert window.wish.isHidden()
    open_card(window, "Orokin Cell")  # alertas dão recursos
    assert not window.wish.isHidden()


def test_empty_search_shows_the_list(qapp) -> None:
    from ui.codex import CodexWindow

    window = CodexWindow(wishes=("Rhino Prime", "Item Que Sumiu", "Nikana Prime"))
    window.set_index(INDEX, "")
    assert window.suggestion_names() == ["Rhino Prime", "Nikana Prime"]
    assert "lista de desejos" in window.status_text()
    window._choose_first()
    assert window.current().name == "Rhino Prime" and window.suggestions.isHidden()
    assert not window.back.isHidden()
    window.go_back()  # sem ficha anterior: volta para a lista
    assert window.current() is None and window.suggestion_names() == ["Rhino Prime", "Nikana Prime"]
    assert window.scroll.isHidden() and window.wish.isHidden() and window.back.isHidden()
