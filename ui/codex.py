"""Janela do codex: guia de itens, mods, relíquias, recursos, inimigos e missões.

Aberta por atalho. Recebe foco e teclado como a janela do market: o jogador
busca um nome e vê a ficha. Nomes sublinhados na ficha (peças, recursos,
relíquias, missões) abrem a ficha deles; "◀" volta. Os dados vêm prontos do
core (CodexLookup); esta janela só pede e exibe.
"""

from __future__ import annotations

from html import escape

from PySide6.QtCore import QSize, Qt, QUrl, Signal, Slot
from PySide6.QtGui import QDesktopServices, QGuiApplication, QKeyEvent
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from core.codex import CardResult, CodexCard, CodexIndex, IndexEntry, Row, Source, pretty_place
from ui.overlay import exclude_from_capture, include_in_capture
from ui.style import BRIGHT, GOLD, MUTED, PLAT, ROLE_STYLE, TEXT, icon_pixmap, icon_uri
from ui.trade import TRADE_STYLE

WIDTH = 620
LINK = "codex:"
CODEX_STYLE = TRADE_STYLE + f"""
QScrollArea {{ background: transparent; border: none; }}
QScrollArea > QWidget > QWidget {{ background: transparent; }}
QPushButton#nav {{
    color: {TEXT}; background: rgba(120, 170, 220, 30);
    border: 1px solid rgba(120, 170, 220, 70); border-radius: 4px;
    padding: 2px 10px; font-size: 12px;
}}
QPushButton#nav:hover {{ border: 1px solid {GOLD}; color: #ffffff; }}
QPushButton#nav:disabled {{ color: rgba(142, 165, 194, 90); border-color: rgba(120, 170, 220, 30); }}
"""


def _text(text: str, wrap: bool) -> str:
    """Escapa o texto; sem wrap, a linha não quebra no meio dele."""
    body = escape(text)
    return body if wrap else body.replace(" ", "&nbsp;")


def _span(text: str, role: str = "", wrap: bool = True) -> str:
    return f'<span style="{ROLE_STYLE.get(role, ROLE_STYLE[""])}">{_text(text, wrap)}</span>'


def _link(text: str, target: str | None, role: str = "name") -> str:
    if not target:
        return _span(text, role, wrap=False)
    color = BRIGHT if role == "name" else PLAT
    return (
        f'<a href="{LINK}{escape(target)}" style="color:{color}; text-decoration:underline">'
        f"{_text(text, False)}</a>"
    )


def _img(name: str, size: int = 13) -> str:
    return f'<img src="{icon_uri(name)}" width="{size}" height="{size}" style="vertical-align:middle">'


def _tag(tag: str) -> str:
    if tag.endswith(" ducats"):
        return _span(tag.removesuffix(" ducats"), "gold") + "&nbsp;" + _img("ducat", 12)
    role = {"Common": "muted", "Uncommon": "", "Rare": "gold"}.get(tag, "muted")
    if tag == "comercializável":
        role = "good"
    return _span(tag, role)


def _source_html(source: Source, index: CodexIndex | None) -> str:
    text, mission = pretty_place(source.place)
    target = None
    if index is not None:
        entry = index.find(mission) if mission else index.resolve(source.place)
        target = entry.name if entry else None
    html = _link(text, target, "plat") if target else _span(text, wrap=False)
    if source.chance:
        html += "&nbsp;" + _span(f"{source.chance:.2f}".rstrip("0").rstrip(".") + "%", "muted")
    return html


def _row_html(row: Row, index: CodexIndex | None) -> str:
    head = _link(row.title, row.link)
    dot = '<span style="color:%s">&nbsp;·&nbsp;</span>' % MUTED
    if row.tags:
        head += dot + dot.join(_tag(t) for t in row.tags)
    parts = [f'<div style="margin-top:9px">▸ {head}</div>']
    if row.text:
        parts.append(f'<div style="margin-left:14px; color:{MUTED}">{escape(row.text)}</div>')
    if row.sources:
        where = '<span style="color:%s"> · </span>' % MUTED
        joined = where.join(_source_html(s, index) for s in row.sources)
        parts.append(
            f'<div style="margin-left:14px">{_span("Onde: ", "label")}{joined}</div>'
        )
    elif row.title == "Blueprint":
        parts.append(f'<div style="margin-left:14px">{_span("Sem fonte nos dados.", "muted")}</div>')
    return "".join(parts)


def card_html(result: CardResult, index: CodexIndex | None) -> str:
    """A ficha inteira em HTML (cabeçalho, resumo, ficha técnica, preço e seções)."""
    card: CodexCard = result.card
    out = [
        f'<div>{_span(card.name, "heading")}&nbsp;&nbsp;'
        f'<span style="color:{GOLD}; font-size:11px">{escape(card.kind.upper())}</span></div>'
    ]
    if card.summary:
        out.append(f'<div style="margin-top:6px; color:{TEXT}">{escape(card.summary)}</div>')
    if card.facts:
        cells = [
            f'<td style="padding:2px 14px 2px 0">{_span(label, "muted")}<br>{_span(value, "name")}</td>'
            for label, value in card.facts
        ]
        rows = ["".join(cells[i : i + 3]) for i in range(0, len(cells), 3)]
        out.append(
            '<table style="margin-top:8px" cellspacing="0">'
            + "".join(f"<tr>{r}</tr>" for r in rows)
            + "</table>"
        )
    price = result.price
    if price is not None:
        if price.lowest_sell is not None:
            value = _span(str(price.lowest_sell), "plat") + "&nbsp;" + _img("plat")
        else:
            value = _span(price.error or "ninguém online vendendo", "muted")
        if result.tax is not None:
            amount = f"{result.tax:,}".replace(",", ".")
            value += (
                f'<span style="color:{MUTED}">&nbsp;&nbsp;·&nbsp; taxa de troca&nbsp;</span>'
                + _span(amount, "name") + "&nbsp;" + _img("credits")
            )
        out.append(
            f'<div style="margin-top:8px">{_span("WARFRAME.MARKET  ", "label")}'
            f'{_span(price.item_name + ": ", "muted")}{value}</div>'
        )
    for section in card.sections:
        out.append(f'<div style="margin-top:14px">{_span(section.title.upper(), "label")}</div>')
        if not section.rows:
            out.append(f'<div style="margin-top:4px">{_span(section.empty, "muted")}</div>')
        elif all(not (r.tags or r.text or r.sources) for r in section.rows):
            # só nomes (ex.: recursos do planeta): em linha corrida
            dot = '<span style="color:%s">&nbsp;&nbsp;·&nbsp; </span>' % MUTED
            names = dot.join(_link(r.title, r.link) for r in section.rows)
            out.append(f'<div style="margin-top:6px">{names}</div>')
        else:
            out.extend(_row_html(row, index) for row in section.rows)
    return "".join(out)


class _SuggestionRow(QWidget):
    def __init__(self, entry: IndexEntry) -> None:
        super().__init__()
        name = QLabel(entry.name)
        kind = QLabel(entry.kind)
        kind.setStyleSheet(f"color: {MUTED}; font-size: 11px;")
        layout = QHBoxLayout(self)
        layout.setContentsMargins(6, 0, 6, 0)
        layout.addWidget(name)
        layout.addStretch(1)
        layout.addWidget(kind)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)


class CodexWindow(QWidget):
    """Busca -> ficha, com links entre fichas e histórico para voltar. Esc fecha."""

    card_requested = Signal(object)  # IndexEntry

    def __init__(self, hide_from_capture: bool = False) -> None:
        super().__init__()
        self._hide_from_capture = hide_from_capture
        self._index: CodexIndex | None = None
        self._history: list[IndexEntry] = []
        self._current: IndexEntry | None = None
        self._wiki: str | None = None

        self.setWindowTitle("WF Overlay - codex")
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setStyleSheet(CODEX_STYLE)
        self.setFixedWidth(WIDTH)

        card = QFrame()
        card.setObjectName("tradeCard")
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(card)

        badge = QLabel()
        badge.setPixmap(icon_pixmap("codex"))
        title = QLabel("CODEX")
        title.setObjectName("panelTitle")
        mode = QLabel("guia de itens, drops e missões")
        mode.setObjectName("panelAside")
        self.back = QPushButton("◀ voltar")
        self.back.setObjectName("nav")
        self.back.clicked.connect(self.go_back)
        self.wiki = QPushButton("wiki ↗")
        self.wiki.setObjectName("nav")
        self.wiki.setToolTip("Abre a página da wiki no navegador")
        self.wiki.clicked.connect(self._open_wiki)
        close = QPushButton("✕")
        close.setObjectName("close")
        close.clicked.connect(self.hide)
        for button in (self.back, self.wiki, close):
            button.setCursor(Qt.CursorShape.PointingHandCursor)
        header = QHBoxLayout()
        header.setSpacing(6)
        for widget in (badge, title, mode):
            header.addWidget(widget)
        header.addStretch(1)
        for widget in (self.back, self.wiki, close):
            header.addWidget(widget)

        self.search = QLineEdit()
        self.search.setPlaceholderText("Buscar…  arma, warframe, mod, relíquia, recurso, inimigo ou missão")
        self.suggestions = QListWidget()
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
        self.status = QLabel()
        self.status.setWordWrap(True)
        self.status.setObjectName("hint")
        hint = QLabel("Enter abre  ·  nomes sublinhados abrem a ficha deles  ·  Esc fecha")
        hint.setObjectName("hint")

        layout = QVBoxLayout(card)
        layout.setContentsMargins(16, 10, 16, 10)
        layout.setSpacing(8)
        layout.addLayout(header)
        layout.addWidget(self.search)
        layout.addWidget(self.suggestions)
        layout.addWidget(self.scroll)
        layout.addWidget(self.status)
        layout.addWidget(hint)

        self.search.textChanged.connect(self._update_suggestions)
        self.search.returnPressed.connect(self._choose_first)
        self.suggestions.itemActivated.connect(self._choose)
        self.suggestions.itemClicked.connect(self._choose)
        self.scroll.hide()
        self._set_status("Digite o nome em inglês, como no jogo.")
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
        if index is None:
            self._set_status(f"⚠ {note or 'sem lista de itens'}")
        elif note:
            self._set_status(f"⚠ {note}")
        self._update_suggestions(self.search.text())

    @Slot(object)
    def show_card(self, result: CardResult) -> None:
        if result.entry != self._current:
            return  # resposta de uma ficha anterior
        if result.card is None:
            self.content.setText(_span(f"⚠ {result.error or 'ficha indisponível'}", "warn"))
            self._wiki = None
        else:
            self.content.setText(card_html(result, self._index))
            self._wiki = result.card.wiki_url
        self._set_status("")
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
        screen = QGuiApplication.screenAt(self.cursor().pos()) or QGuiApplication.primaryScreen()
        geo = screen.availableGeometry()
        self._max_scroll = int(geo.height() * 0.62)
        self._fit()
        self.move(geo.x() + (geo.width() - WIDTH) // 2, geo.y() + geo.height() // 10)
        self.show()
        self.raise_()
        self.activateWindow()
        self.search.setFocus()
        self.search.selectAll()

    def open_entry(self, entry: IndexEntry, remember: bool = True) -> None:
        if remember and self._current is not None and self._current != entry:
            self._history.append(self._current)
        self._current = entry
        self.suggestions.hide()
        self.scroll.show()
        self.content.setText(_span(f"Carregando {entry.name}…", "muted"))
        self._wiki = None
        self._update_buttons()
        self._fit()
        self.card_requested.emit(entry)

    @Slot()
    def go_back(self) -> None:
        if self._history:
            self.open_entry(self._history.pop(), remember=False)

    def showEvent(self, event) -> None:  # noqa: N802 (nome do Qt)
        super().showEvent(event)
        if self._hide_from_capture:
            exclude_from_capture(int(self.winId()))

    def set_hide_from_capture(self, hide: bool) -> None:
        self._hide_from_capture = hide
        if self.isVisible():
            (exclude_from_capture if hide else include_in_capture)(int(self.winId()))

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802 (nome do Qt)
        if event.key() == Qt.Key.Key_Escape:
            self.hide()
        elif event.key() == Qt.Key.Key_Down and self.search.hasFocus() and self.suggestions.isVisible():
            self.suggestions.setFocus()
            self.suggestions.setCurrentRow(0)
        elif event.key() == Qt.Key.Key_Backspace and event.modifiers() & Qt.KeyboardModifier.AltModifier:
            self.go_back()
        else:
            super().keyPressEvent(event)

    # --- interno ---

    _max_scroll = 520

    def _set_status(self, text: str) -> None:
        self.status.setText(text)
        self.status.setVisible(bool(text))

    def _update_buttons(self) -> None:
        self.back.setEnabled(bool(self._history))
        self.wiki.setVisible(bool(self._wiki))

    def _open_wiki(self) -> None:
        if self._wiki:
            QDesktopServices.openUrl(QUrl(self._wiki))

    def _follow(self, href: str) -> None:
        if not href.startswith(LINK) or self._index is None:
            return
        entry = self._index.find(href.removeprefix(LINK))
        if entry is not None:
            self.open_entry(entry)

    def _update_suggestions(self, text: str) -> None:
        self.suggestions.clear()
        if self._index is None:
            if text:
                self._set_status("Carregando a lista de itens…")
            self.suggestions.hide()
            self._fit()
            return
        for entry in self._index.search(text):
            row = QListWidgetItem()
            row.setData(Qt.ItemDataRole.UserRole, entry)
            row.setSizeHint(QSize(WIDTH - 60, 26))
            self.suggestions.addItem(row)
            self.suggestions.setItemWidget(row, _SuggestionRow(entry))
        visible = self.suggestions.count() > 0
        self.suggestions.setVisible(visible)
        if visible:
            self.scroll.hide()
        elif self._current is not None:
            self.scroll.show()
        self._fit()

    def _choose_first(self) -> None:
        if not self.suggestions.isHidden() and self.suggestions.count():
            self._choose(self.suggestions.item(0))

    def _choose(self, row: QListWidgetItem) -> None:
        self.open_entry(row.data(Qt.ItemDataRole.UserRole))

    def _fit(self) -> None:
        rows = sum(self.suggestions.sizeHintForRow(i) for i in range(self.suggestions.count()))
        self.suggestions.setFixedHeight(min(rows + 4, 290) if self.suggestions.count() else 0)
        self.content.setFixedWidth(WIDTH - 50)
        wanted = self.content.heightForWidth(WIDTH - 50)
        self.scroll.setFixedHeight(max(60, min(wanted + 8, self._max_scroll)))
        self.adjustSize()
