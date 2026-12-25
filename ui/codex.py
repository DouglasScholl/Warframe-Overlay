"""Janela do codex: guia de itens, mods, relíquias, recursos, inimigos e missões.

Aberta por atalho. Recebe foco e teclado como a janela do market: o jogador
busca um nome e vê a ficha. Nomes sublinhados na ficha (peças, recursos,
relíquias, missões) abrem a ficha deles; "Voltar" volta. A estrela marca o item na
lista de desejos, que aparece com a busca vazia. Os dados vêm prontos do core
(CodexLookup); esta janela só pede e exibe.
"""

from __future__ import annotations

from collections.abc import Callable
from html import escape

from PySide6.QtCore import QRectF, Qt, QTimer, QUrl, Signal, Slot
from PySide6.QtGui import QDesktopServices, QGuiApplication, QImage, QKeyEvent, QPainter
from PySide6.QtWidgets import QLabel, QListWidgetItem, QScrollArea

from core.codex import WISHABLE, CardResult, CodexCard, CodexIndex, IndexEntry, Row, Section, Source, pretty_place
from core.item_images import file_key
from ui.icons import icon_pixmap, icon_uri, image_uri
from ui.images import ImageStore
from ui.theme import ASH, BODY, EMBER, FALLBACK, LIGHT, STRONG, THIN, VOID
from ui.window import CardWindow, RowList, RowView, SearchField, draw_photo

WIDTH = 880
LINK = "codex:"
MAX_ROWS = 7.5
HINT = "Digite o nome em inglês, como no jogo."
LIST_HINT = "Sua lista de desejos. Digite para buscar outro item."
PHOTO, PART_PHOTO = 200, 62

Photo = Callable[[str, int], str]  # (chave, lado em px) -> data URI


class _Writer:
    """Monta o HTML da ficha nas letras e medidas do tema."""

    def __init__(self, index: CodexIndex | None, k: float, photo: Photo | None) -> None:
        self.index, self.k, self.photo = index, k, photo

    def px(self, value: float) -> int:
        return round(value * self.k)

    def span(self, text: str, size: float = 16, family: str = BODY, color: str = LIGHT, wrap: bool = True) -> str:
        body = escape(text) if wrap else escape(text).replace(" ", "&nbsp;")
        style = f"font-family:'{family}','{FALLBACK}'; font-size:{self.px(size)}px; color:{color}"
        return f'<span style="{style}">{body}</span>'

    def soft(self, text: str, size: float = 15, wrap: bool = True) -> str:
        return self.span(text, size, BODY, ASH, wrap)

    def link(self, text: str, target: str | None, size: float = 16) -> str:
        if not target:
            return self.span(text, size, STRONG, wrap=False)
        style = f"font-family:'{STRONG}','{FALLBACK}'; font-size:{self.px(size)}px; color:{LIGHT}; text-decoration:underline"
        return f'<a href="{LINK}{escape(target)}" style="{style}">{escape(text).replace(" ", "&nbsp;")}</a>'

    def icon(self, name: str, size: float = 18) -> str:
        side = self.px(size)
        return f'<img src="{icon_uri(name, side)}" width="{side}" height="{side}" style="vertical-align:middle">'

    def picture(self, key: str, size: float) -> str:
        """Foto redonda; "" quando a ficha é montada sem imagens."""
        side = self.px(size)
        return f'<img src="{self.photo(key, side)}" width="{side}" height="{side}">' if self.photo else ""

    # --- partes ---

    def head(self, result: CardResult, image: str) -> str:
        card: CodexCard = result.card
        words = [f"<div>{self.span(card.name, 36, THIN)}</div>", f"<div>{self.soft(card.kind, 16)}</div>"]
        if card.summary:
            words.append(f'<div style="margin-top:{self.px(8)}px">{self.span(card.summary)}</div>')
        price = self.price(result)
        if price:
            words.append(f'<div style="margin-top:{self.px(8)}px">{price}</div>')
        photo = self.picture(image, PHOTO) if image else ""
        if not photo:
            return "".join(words)
        return (
            f'<table width="100%" cellspacing="0" cellpadding="0"><tr><td width="{self.px(PHOTO + 26)}">{photo}</td>'
            f'<td valign="middle">{"".join(words)}</td></tr></table>'
        )

    def price(self, result: CardResult) -> str:
        price = result.price
        if price is None:
            return ""
        name = price.item_name.removeprefix(result.card.name).strip()
        where = f"{name if name and name != price.item_name else 'Preço'} no Market: " if name != "Set" else "Conjunto no Market: "
        if price.lowest_sell is not None:
            value = self.span(str(price.lowest_sell), 25, THIN) + "&nbsp;" + self.icon("plat")
        else:
            value = self.soft(price.error or "ninguém online vendendo", 16)
        out = self.span(where) + value
        if price.sales:
            out += f"<br>{self.soft(price.sales.text)}"
        if result.tax is not None:
            amount = f"{result.tax:,}".replace(",", ".")
            out += f'<br>{self.soft(f"taxa de troca {amount}")}&nbsp;{self.icon("credits", 16)}'
        return out

    def facts(self, facts: tuple[tuple[str, str], ...]) -> str:
        cells = [
            f'<td width="25%" style="padding:{self.px(5)}px {self.px(10)}px {self.px(5)}px 0">'
            f"{self.soft(label, 14.5)}<br>{self.span(value, 23 if len(value) < 14 else 17, THIN if len(value) < 14 else BODY)}</td>"
            for label, value in facts
        ]
        cells += ["<td></td>"] * (-len(cells) % 4)
        rows = "".join(f'<tr>{"".join(cells[i : i + 4])}</tr>' for i in range(0, len(cells), 4))
        return f'<table width="100%" style="margin-top:{self.px(10)}px" cellspacing="0" cellpadding="0">{rows}</table>'

    def source(self, source: Source) -> str:
        text, mission = pretty_place(source.place)
        target = None
        if self.index is not None:
            entry = self.index.find(mission) if mission else self.index.resolve(source.place)
            target = entry.name if entry else None
        html = self.link(text, target, 15) if target else self.span(text, 15, wrap=False)
        if source.chance:
            html += "&nbsp;" + self.soft(f"{source.chance:.2f}".rstrip("0").rstrip(".") + "%", 14.5)
        return html

    def row(self, row: Row) -> str:
        """Uma peça ou recompensa: nome, detalhes ao lado e onde conseguir."""
        head = self.link(row.title, row.link, 17)
        if row.tags:
            head += "&nbsp; " + self.soft(", ".join(row.tags), wrap=False)
        parts = [f"<div>{head}</div>"]
        if row.text:
            parts.append(f"<div>{self.soft(row.text)}</div>")
        if row.sources:
            parts.append(f'<div>{" &nbsp; ".join(self.source(s) for s in row.sources)}</div>')
        elif row.title == "Blueprint":
            parts.append(f'<div>{self.soft("Sem fonte nos dados.")}</div>')
        return "".join(parts)

    def section(self, section: Section) -> str:
        out = [f'<div style="margin-top:{self.px(20)}px">{self.span(section.title, 19, THIN)}</div>']
        if not section.rows:
            out.append(f"<div>{self.soft(section.empty)}</div>")
        elif all(not (r.tags or r.text or r.sources) for r in section.rows):
            names = " &nbsp;&nbsp; ".join(self.link(r.title, r.link) for r in section.rows)
            out.append(f'<div style="margin-top:{self.px(6)}px">{names}</div>')
        else:
            out.append(self.grid(section.rows))
        return "".join(out)

    def grid(self, rows: tuple[Row, ...]) -> str:
        """Linhas em duas colunas, cada uma com a foto quando a peça tem imagem."""
        photos = self.photo is not None and any(r.image for r in rows)
        pad = f"padding:{self.px(9)}px {self.px(14)}px {self.px(9)}px 0"
        cells = []
        for row in rows:
            if photos:
                cells.append(f'<td width="{self.px(PART_PHOTO + 14)}" style="{pad}">{self.picture(file_key(row.image), PART_PHOTO)}</td>')
            cells.append(f'<td width="{40 if photos else 50}%" style="{pad}">{self.row(row)}</td>')
        step = 4 if photos else 2
        cells += ["<td></td>"] * (-len(cells) % step)
        lines = "".join(f'<tr>{"".join(cells[i : i + step])}</tr>' for i in range(0, len(cells), step))
        return f'<table width="100%" cellspacing="0" cellpadding="0">{lines}</table>'


def card_html(result: CardResult, index: CodexIndex | None, k: float = 1.0, photo: Photo | None = None) -> str:
    """A ficha inteira em HTML (foto, resumo, preço, ficha técnica e seções)."""
    write = _Writer(index, k, photo)
    card: CodexCard = result.card
    out = [write.head(result, file_key(result.entry.image))]
    if card.facts:
        out.append(write.facts(card.facts))
    out.extend(write.section(section) for section in card.sections)
    return "".join(out)


class CodexWindow(CardWindow):
    """Busca -> ficha, com links entre fichas e histórico para voltar. Esc fecha."""

    card_requested = Signal(object)  # IndexEntry
    wishes_changed = Signal(object)  # tuple[str, ...]

    def __init__(self, images: ImageStore | None = None, wishes: tuple[str, ...] = ()) -> None:
        super().__init__("Codex", "codex", WIDTH)
        self._index: CodexIndex | None = None
        self._wishes = wishes
        self._history: list[IndexEntry] = []
        self._current: IndexEntry | None = None
        self._result: CardResult | None = None
        self._wiki: str | None = None
        self._images = images
        self._redraw = QTimer(self)  # várias fotos chegam juntas: redesenha uma vez só
        self._redraw.setSingleShot(True)
        self._redraw.setInterval(60)
        self._redraw.timeout.connect(self._draw_card)
        if images is not None:
            images.changed.connect(self._photo_arrived)

        self.back = self.button("Voltar", self.go_back, icon="back")
        self.wiki = self.button("Wiki", self._open_wiki, icon="external")
        self.wiki.setToolTip("Abre a página da wiki no navegador")
        self.wish = self.button("", self._toggle_wish, icon="star")
        self.wish.setToolTip("O overlay avisa quando ele sair numa relíquia, invasão ou alerta, ou vier com o Baro ou a Varzia")
        for i, button in enumerate((self.wish, self.back, self.wiki)):
            self.header.insertWidget(2 + i, button)

        self.search = SearchField("Arma, warframe, mod, relíquia, recurso, inimigo ou missão", self.k)
        self.suggestions = RowList(self.k)
        self.content = QLabel()
        self.content.setTextFormat(Qt.TextFormat.RichText)
        self.content.setWordWrap(True)
        self.content.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
        self.content.setTextInteractionFlags(Qt.TextInteractionFlag.LinksAccessibleByMouse)
        self.content.linkActivated.connect(self._follow)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.scroll.setWidget(self.content)
        self.status = self.label(name="hint", wrap=True)
        for part in (self.search, self.suggestions, self.scroll, self.status):
            self.body.addWidget(part)

        self.search.textChanged.connect(self._update_suggestions)
        self.search.returnPressed.connect(self._choose_first)
        self.suggestions.itemActivated.connect(self._choose)
        self.suggestions.itemClicked.connect(self._choose)
        self.scroll.hide()
        self._set_status(HINT)
        self._update_suggestions("")
        self._update_buttons()

    # --- leitura (testes) ---

    def suggestion_names(self) -> list[str]:
        return [
            self.suggestions.item(i).data(Qt.ItemDataRole.UserRole).name
            for i in range(self.suggestions.count())
        ]

    def status_text(self) -> str:
        return self.status.text()

    def current(self) -> IndexEntry | None:
        return self._current

    # --- entrada de dados (thread da interface) ---

    @Slot(object, str)
    def set_index(self, index: CodexIndex | None, note: str) -> None:
        self._index = index
        self._update_suggestions(self.search.text())
        if index is None:
            self._set_status(note or "Sem a lista de itens.", warns=True)
        elif note:
            self._set_status(note, warns=True)
        self._fit()

    @Slot(object)
    def show_card(self, result: CardResult) -> None:
        if result.entry != self._current:
            return  # resposta de uma ficha anterior
        self._set_status("")
        if result.card is None:
            self._result, self._wiki = None, None
            self.content.setText("")
            self.scroll.hide()
            self._set_status(result.error or "Ficha indisponível.", warns=True)
        else:
            self._result, self._wiki = result, result.card.wiki_url
            self._draw_card()
        self.scroll.verticalScrollBar().setValue(0)
        self._update_buttons()
        self._fit()

    # --- abrir, fechar, navegar ---

    @Slot()
    def toggle(self) -> None:
        if self.isVisible():
            self.hide()
        else:
            self.open()

    def open(self) -> None:
        self._max_scroll = int(QGuiApplication.primaryScreen().availableGeometry().height() * 0.66)
        self._fit()
        self.show_at(0.08)
        self.search.setFocus()
        self.search.selectAll()

    def open_entry(self, entry: IndexEntry, remember: bool = True) -> None:
        if remember and self._current is not None and self._current != entry:
            self._history.append(self._current)
        self._current, self._result, self._wiki = entry, None, None
        self.suggestions.hide()
        self.scroll.hide()
        self._set_status(f"Carregando {entry.name}…")
        self._update_buttons()
        self._fit()
        self.card_requested.emit(entry)

    @Slot()
    def go_back(self) -> None:
        if self._history:
            self.open_entry(self._history.pop(), remember=False)
        elif self._wishes:
            self._current, self._result, self._wiki = None, None, None
            self.search.clear()
            self._update_suggestions("")
            self._update_buttons()
            self.search.setFocus()

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802 (nome do Qt)
        if event.key() == Qt.Key.Key_Down and self.search.hasFocus() and self.suggestions.isVisible():
            self.suggestions.setFocus()
            self.suggestions.setCurrentRow(min(1, self.suggestions.count() - 1))
        elif event.key() == Qt.Key.Key_Backspace and event.modifiers() & Qt.KeyboardModifier.AltModifier:
            self.go_back()
        else:
            super().keyPressEvent(event)

    # --- interno ---

    _max_scroll = 620

    def _set_status(self, text: str, warns: bool = False) -> None:
        self.status.setText(text[:1].upper() + text[1:])
        self.status.setStyleSheet(f"color: {EMBER};" if warns else "")
        self.status.setVisible(bool(text))

    def _update_buttons(self) -> None:
        opened = self._current is not None
        self.back.setVisible(bool(self._history) or (opened and bool(self._wishes)))
        self.wiki.setVisible(bool(self._wiki))
        self.wish.setVisible(self._result is not None and opened and self._current.category in WISHABLE)
        if opened:
            marked = self._current.name in self._wishes
            self.wish.setText(" Na sua lista" if marked else " Quero este")
            self.wish.setIcon(icon_pixmap("star", self.px(18), VOID if marked else LIGHT))
            self.wish.setObjectName("main" if marked else "")
            self.wish.style().polish(self.wish)  # o estilo depende do nome

    def _toggle_wish(self) -> None:
        name = self._current.name
        others = tuple(wish for wish in self._wishes if wish != name)
        self._wishes = others if name in self._wishes else (*others, name)
        self._update_buttons()
        self.wishes_changed.emit(self._wishes)

    def _wished_entries(self) -> list[IndexEntry]:
        return [entry for entry in map(self._index.find, self._wishes) if entry is not None]

    def _open_wiki(self) -> None:
        if self._wiki:
            QDesktopServices.openUrl(QUrl(self._wiki))

    def _follow(self, href: str) -> None:
        if not href.startswith(LINK) or self._index is None:
            return
        entry = self._index.find(href.removeprefix(LINK))
        if entry is not None:
            self.open_entry(entry)

    def _photo(self, key: str, side: int) -> str:
        image = QImage(side * 2, side * 2, QImage.Format.Format_ARGB32_Premultiplied)
        image.fill(Qt.GlobalColor.transparent)
        p = QPainter(image)
        p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
        draw_photo(p, QRectF(image.rect()), self._images, key, "codex")
        p.end()
        return image_uri(image)

    def _photo_arrived(self, _key: str) -> None:
        if self._result is not None:
            self._redraw.start()

    def _draw_card(self) -> None:
        if self._result is not None:
            self.content.setText(card_html(self._result, self._index, self.k, self._photo if self._images else None))
            if self.suggestions.isHidden():
                self.scroll.show()
            self._fit()

    def _update_suggestions(self, text: str) -> None:
        self.suggestions.clear()
        if self._index is None:
            if text:
                self._set_status("Carregando a lista de itens…")
            self.suggestions.hide()
            self._fit()
            return
        wished = [] if text.strip() else self._wished_entries()
        if wished:
            self._set_status(LIST_HINT)
        elif self.status.text() == LIST_HINT:
            self._set_status(HINT)
        for entry in wished or self._index.search(text):
            self.suggestions.add(RowView(entry.name, entry.kind), entry)
        self.suggestions.setCurrentRow(0)  # a que o Enter escolhe
        visible = self.suggestions.count() > 0
        self.suggestions.setVisible(visible)
        self.scroll.setVisible(not visible and self._result is not None)
        self._fit()

    def _choose_first(self) -> None:
        if not self.suggestions.isHidden() and self.suggestions.count():
            self._choose(self.suggestions.currentItem() or self.suggestions.item(0))

    def _choose(self, row: QListWidgetItem) -> None:
        self.open_entry(row.data(Qt.ItemDataRole.UserRole))

    def _fit(self) -> None:
        self.suggestions.fit(MAX_ROWS)
        wide = self.width() - self.px(2 * 26 + 12)
        self.content.setFixedWidth(wide)
        self.scroll.setFixedHeight(max(self.px(60), min(self.content.heightForWidth(wide) + 8, self._max_scroll)))
        self.refit()
