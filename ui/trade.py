"""Janela de consulta de compra (warframe.market), aberta por atalho.

Diferente do overlay, esta janela recebe foco e teclado: o jogador digita o nome
do item, escolhe na lista e vê os vendedores online mais baratos. Clicar em um
vendedor copia o whisper para a área de transferência; o jogador cola no chat do
jogo. Nada é enviado ao jogo. As consultas de rede ficam no core (TradeLookup):
esta janela só pede e exibe.
"""

from __future__ import annotations

from PySide6.QtCore import QSize, Qt, Signal, Slot
from PySide6.QtGui import QGuiApplication, QKeyEvent
from PySide6.QtWidgets import (
    QCheckBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from core.market import MarketItem, MarketItems, OffersResult, SellOffer
from core.whisper import whisper
from ui.overlay import STYLE, exclude_from_capture, include_in_capture
from ui.style import GOLD, MUTED, Line, icon, icon_pixmap, to_html, to_plain

TRADE_STYLE = STYLE + f"""
#tradeCard {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 rgba(16, 28, 50, 245), stop:1 rgba(8, 15, 28, 245));
    border: 1px solid rgba(120, 170, 220, 80);
    border-top: 2px solid rgba(214, 180, 106, 230);
    border-radius: 6px;
}}
QLineEdit {{
    background: rgba(4, 10, 20, 200);
    color: #ffffff;
    border: 1px solid rgba(120, 170, 220, 80);
    border-radius: 4px;
    font-size: 14px;
    padding: 6px 8px;
    selection-background-color: rgba(214, 180, 106, 140);
}}
QLineEdit:focus {{ border: 1px solid {GOLD}; }}
QListWidget {{
    background: transparent;
    border: none;
    outline: none;
    font-size: 13px;
    color: #dcebff;
}}
QListWidget::item {{ padding: 4px 6px; border-radius: 4px; }}
QListWidget::item:hover {{ background: rgba(120, 170, 220, 35); }}
QListWidget::item:selected {{ background: rgba(214, 180, 106, 60); color: #ffffff; }}
QCheckBox {{ color: #dcebff; font-size: 12px; spacing: 6px; }}
QPushButton#close {{
    color: {MUTED}; background: transparent; border: none; font-size: 14px; padding: 0 2px;
}}
QPushButton#close:hover {{ color: #ffffff; }}
QLabel#hint {{ color: {MUTED}; font-size: 10px; }}
QScrollBar:vertical {{ background: transparent; width: 6px; margin: 0; }}
QScrollBar::handle:vertical {{ background: rgba(120, 170, 220, 90); border-radius: 3px; min-height: 20px; }}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{ background: transparent; }}
"""

WIDTH = 400
PLAIN_ROLE = Qt.ItemDataRole.UserRole + 1


def offer_lines(offer: SellOffer) -> tuple[Line, Line]:
    """(vendedor e detalhes, preço) de uma linha da lista."""
    who: Line = [icon("online" if offer.ingame else "offline"), (f" {offer.user}", "name")]
    details = [f"x{offer.quantity}"]
    if offer.rank is not None:
        details.append(f"R{offer.rank}")
    if not offer.ingame:
        details.append("no site")
    who.append(("   " + " · ".join(details), "muted"))
    return who, [(str(offer.platinum), "plat"), icon("plat")]


def offer_line(offer: SellOffer) -> str:
    """ "70p · Player0 · x2 · R10 · no site" (status só quando não está no jogo)."""
    parts = [f"{offer.platinum}p", offer.user, f"x{offer.quantity}"]
    if offer.rank is not None:
        parts.append(f"R{offer.rank}")
    if not offer.ingame:
        parts.append("no site")
    return " · ".join(parts)


class _OfferRow(QWidget):
    """Linha de vendedor: bolinha de status, nome e detalhes; preço à direita."""

    def __init__(self, offer: SellOffer) -> None:
        super().__init__()
        who, price = offer_lines(offer)
        left = QLabel(to_html([who]))
        right = QLabel(to_html([price], icon_size=14))
        for label in (left, right):
            label.setTextFormat(Qt.TextFormat.RichText)
            label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        right.setStyleSheet("font-size: 15px;")
        layout = QHBoxLayout(self)
        layout.setContentsMargins(6, 2, 6, 2)
        layout.addWidget(left)
        layout.addStretch(1)
        layout.addWidget(right)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)


class TradeWindow(QWidget):
    """Busca de item -> vendedores -> copiar whisper. Esc fecha."""

    offers_requested = Signal(object, object)  # MarketItem, rank (int | None)

    def __init__(self, whisper_template: str, hide_from_capture: bool = False) -> None:
        super().__init__()
        self._template = whisper_template
        self._hide_from_capture = hide_from_capture
        self._items: MarketItems | None = None
        self._item: MarketItem | None = None
        self._status: list[Line] = []

        self.setWindowTitle("WF Overlay - consulta de compra")
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setStyleSheet(TRADE_STYLE)
        self.setFixedWidth(WIDTH)

        card = QFrame()
        card.setObjectName("tradeCard")
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(card)

        badge = QLabel()
        badge.setPixmap(icon_pixmap("plat"))
        title = QLabel("WARFRAME.MARKET")
        title.setObjectName("panelTitle")
        mode = QLabel("comprar")
        mode.setObjectName("panelAside")
        close = QPushButton("✕")
        close.setObjectName("close")
        close.setCursor(Qt.CursorShape.PointingHandCursor)
        close.clicked.connect(self.hide)
        header = QHBoxLayout()
        header.setSpacing(6)
        for widget in (badge, title, mode):
            header.addWidget(widget)
        header.addStretch(1)
        header.addWidget(close)

        self.search = QLineEdit()
        self.search.setPlaceholderText("Buscar item…  ex.: Primed Flow, Ash Prime Set")
        self.suggestions = QListWidget()
        self.heading = QLabel()
        self.heading.setTextFormat(Qt.TextFormat.RichText)
        self.max_rank = QCheckBox()
        heading_row = QHBoxLayout()
        heading_row.addWidget(self.heading)
        heading_row.addStretch(1)
        heading_row.addWidget(self.max_rank)
        self.tax = QLabel()
        self.tax.setTextFormat(Qt.TextFormat.RichText)
        self.tax.hide()
        self.offers = QListWidget()
        self.offers.setCursor(Qt.CursorShape.PointingHandCursor)
        self.status = QLabel()
        self.status.setTextFormat(Qt.TextFormat.RichText)
        self.status.setWordWrap(True)
        hint = QLabel("Enter escolhe  ·  clique no vendedor copia o whisper  ·  Esc fecha")
        hint.setObjectName("hint")

        layout = QVBoxLayout(card)
        layout.setContentsMargins(14, 10, 14, 10)
        layout.setSpacing(8)
        layout.addLayout(header)
        layout.addWidget(self.search)
        layout.addWidget(self.suggestions)
        layout.addLayout(heading_row)
        layout.addWidget(self.tax)
        layout.addWidget(self.offers)
        layout.addWidget(self.status)
        layout.addWidget(hint)

        self.search.textChanged.connect(self._update_suggestions)
        self.search.returnPressed.connect(self._choose_first)
        self.suggestions.itemActivated.connect(self._choose)
        self.suggestions.itemClicked.connect(self._choose)
        self.max_rank.toggled.connect(lambda _checked: self._request())
        self.offers.itemActivated.connect(self._copy)
        self.offers.itemClicked.connect(self._copy)
        self.max_rank.hide()
        self._show_offers_area(False)
        self._set_status([[("Digite o nome do item em inglês.", "muted")]])
        self._update_suggestions("")

    # --- leitura (testes) ---

    def status_text(self) -> str:
        return to_plain(self._status)

    def offer_texts(self) -> list[str]:
        return [self.offers.item(i).data(PLAIN_ROLE) for i in range(self.offers.count())]

    # --- entrada de dados (thread da interface) ---

    @Slot(object, str)
    def set_items(self, items: MarketItems | None, note: str) -> None:
        self._items = items
        if items is None:
            self._set_status([[(f"⚠ {note or 'sem lista de itens'}", "warn")]])
        elif note:
            self._set_status([[(f"⚠ {note}", "warn")]])
        self._update_suggestions(self.search.text())

    @Slot(object)
    def show_offers(self, result: OffersResult) -> None:
        if self._item is None or result.item != self._item or result.rank != self._rank():
            return  # resposta de uma busca anterior
        self.offers.clear()
        self._show_tax(result.tax)
        if result.error:
            self._set_status([[(f"⚠ {result.error}", "warn")]])
        elif not result.offers:
            self._set_status([[("Ninguém online vendendo agora.", "muted")]])
        else:
            for offer in result.offers:
                row = QListWidgetItem()
                row.setData(Qt.ItemDataRole.UserRole, offer)
                row.setData(PLAIN_ROLE, offer_line(offer))
                row.setSizeHint(QSize(WIDTH - 40, 30))
                self.offers.addItem(row)
                self.offers.setItemWidget(row, _OfferRow(offer))
            self._set_status([[("Clique em um vendedor para copiar o whisper.", "muted")]])
        self._fit_lists()

    # --- abrir e fechar ---

    @Slot()
    def toggle(self) -> None:
        if self.isVisible():
            self.hide()
        else:
            self.open()

    def open(self) -> None:
        screen = QGuiApplication.screenAt(self.cursor().pos()) or QGuiApplication.primaryScreen()
        geo = screen.availableGeometry()
        self.adjustSize()
        self.move(geo.x() + (geo.width() - WIDTH) // 2, geo.y() + geo.height() // 5)
        self.show()
        self.raise_()
        self.activateWindow()
        self.search.setFocus()
        self.search.selectAll()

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
        elif event.key() == Qt.Key.Key_Down and self.search.hasFocus():
            target = self.suggestions if self.suggestions.isVisible() else self.offers
            target.setFocus()
            target.setCurrentRow(0)
        else:
            super().keyPressEvent(event)

    # --- fluxo ---

    def _set_status(self, lines: list[Line]) -> None:
        self._status = lines
        self.status.setText(to_html(lines))

    def _update_suggestions(self, text: str) -> None:
        self.suggestions.clear()
        if self._items is None:
            if text:
                self._set_status([[("Carregando a lista de itens…", "muted")]])
            self.suggestions.hide()
            return
        for item in self._items.search(text):
            row = QListWidgetItem(item.name)
            row.setData(Qt.ItemDataRole.UserRole, item)
            self.suggestions.addItem(row)
        self.suggestions.setVisible(self.suggestions.count() > 0)
        self._fit_lists()

    def _choose_first(self) -> None:
        if self.suggestions.count():
            self._choose(self.suggestions.item(0))

    def _choose(self, row: QListWidgetItem) -> None:
        self._item = row.data(Qt.ItemDataRole.UserRole)
        self.suggestions.hide()
        self.max_rank.blockSignals(True)
        self.max_rank.setChecked(False)
        self.max_rank.blockSignals(False)
        if self._item.max_rank:
            self.max_rank.setText(f"rank máximo (R{self._item.max_rank})")
        self.max_rank.setVisible(bool(self._item.max_rank))
        self.heading.setText(to_html([[(self._item.name, "heading")]]))
        self._show_offers_area(True)
        self._request()
        self.offers.setFocus()

    def _rank(self) -> int | None:
        if self._item is None or not self._item.max_rank:
            return None
        return self._item.max_rank if self.max_rank.isChecked() else 0

    def _request(self) -> None:
        if self._item is None:
            return
        self.offers.clear()
        self._show_tax(None)
        self._set_status([[("Buscando vendedores…", "muted")]])
        self._fit_lists()
        self.offers_requested.emit(self._item, self._rank())

    def _copy(self, row: QListWidgetItem) -> None:
        offer: SellOffer = row.data(Qt.ItemDataRole.UserRole)
        if self._item is None or not offer.user:
            return
        text = whisper(self._template, offer.user, self._item.name, offer.platinum, offer.rank)
        QGuiApplication.clipboard().setText(text)
        self._set_status(
            [
                [("✓ Whisper copiado.", "good"), (" Cole no chat do jogo (Ctrl+V).", "")],
                [(text, "note")],
            ]
        )

    def tax_text(self) -> str:
        return to_plain(self._tax_lines) if self.tax.isVisibleTo(self) else ""

    _tax_lines: list[Line] = []

    def _show_tax(self, tax: int | None) -> None:
        """Taxa de troca em créditos, paga por quem envia o item na troca."""
        if tax is None:
            self.tax.hide()
            return
        amount = f"{tax:,}".replace(",", ".")
        self._tax_lines = [[("Taxa de troca: ", "muted"), (amount, "name"), icon("credits")]]
        self.tax.setText(to_html(self._tax_lines))
        self.tax.show()

    def _show_offers_area(self, visible: bool) -> None:
        self.heading.setVisible(visible)
        self.offers.setVisible(visible)
        if not visible:
            self.tax.hide()
        self._fit_lists()

    def _fit_lists(self) -> None:
        """Listas do tamanho do conteúdo, sem barra de rolagem nem espaço vazio."""
        for widget in (self.suggestions, self.offers):
            rows = sum(widget.sizeHintForRow(i) for i in range(widget.count()))
            widget.setFixedHeight(min(rows + 4, 240) if widget.count() else 0)
        self.adjustSize()
