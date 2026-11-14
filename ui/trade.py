"""Janela de consulta de compra (warframe.market), aberta por atalho.

Diferente do overlay, esta janela recebe foco e teclado: o jogador digita o nome
do item, escolhe na lista e vê os vendedores online mais baratos. Clicar em um
vendedor copia o whisper para a área de transferência; o jogador cola no chat do
jogo. Nada é enviado ao jogo. As consultas de rede ficam no core (TradeLookup):
esta janela só pede e exibe.
"""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal, Slot
from PySide6.QtGui import QGuiApplication, QKeyEvent
from PySide6.QtWidgets import (
    QCheckBox,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QVBoxLayout,
    QWidget,
)

from core.market import MarketItem, MarketItems, OffersResult, SellOffer
from core.whisper import whisper
from ui.overlay import STYLE, exclude_from_capture

TRADE_STYLE = STYLE + """
#trade {
    background: rgba(8, 16, 30, 240);
    border: 1px solid rgba(120, 170, 220, 90);
    border-left: 2px solid rgba(214, 180, 106, 220);
}
QLineEdit, QListWidget {
    background: rgba(20, 32, 52, 230);
    color: #cfe6ff;
    border: 1px solid rgba(120, 170, 220, 70);
    font-size: 13px;
    padding: 3px;
}
QListWidget::item:selected { background: rgba(214, 180, 106, 90); }
QCheckBox { color: #cfe6ff; font-size: 12px; }
"""

WIDTH = 380


def offer_line(offer: SellOffer) -> str:
    """ "20p · Player0 · x2 · R10 · no site" (status só quando não está no jogo)."""
    parts = [f"{offer.platinum}p", offer.user, f"x{offer.quantity}"]
    if offer.rank is not None:
        parts.append(f"R{offer.rank}")
    if not offer.ingame:
        parts.append("no site")
    return " · ".join(parts)


class TradeWindow(QWidget):
    """Busca de item -> vendedores -> copiar whisper. Esc fecha."""

    offers_requested = Signal(object, object)  # MarketItem, rank (int | None)

    def __init__(self, whisper_template: str, hide_from_capture: bool = False) -> None:
        super().__init__()
        self._template = whisper_template
        self._hide_from_capture = hide_from_capture
        self._items: MarketItems | None = None
        self._item: MarketItem | None = None
        self._result: OffersResult | None = None

        self.setObjectName("trade")
        self.setWindowTitle("WF Overlay - consulta de compra")
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        self.setStyleSheet(TRADE_STYLE)
        self.setFixedWidth(WIDTH)

        title = QLabel("COMPRAR NO WARFRAME.MARKET")
        title.setObjectName("panelTitle")
        self.search = QLineEdit()
        self.search.setPlaceholderText("Nome do item (em inglês)…")
        self.suggestions = QListWidget()
        self.suggestions.setMaximumHeight(150)
        self.max_rank = QCheckBox()
        self.max_rank.hide()
        self.heading = QLabel()
        self.heading.setWordWrap(True)
        self.offers = QListWidget()
        self.offers.setMaximumHeight(130)
        self.status = QLabel("Digite para buscar. Esc fecha.")
        self.status.setWordWrap(True)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 8, 12, 10)
        layout.setSpacing(6)
        for widget in (
            title, self.search, self.suggestions, self.max_rank,
            self.heading, self.offers, self.status,
        ):
            layout.addWidget(widget)

        self.search.textChanged.connect(self._update_suggestions)
        self.search.returnPressed.connect(self._choose_first)
        self.suggestions.itemActivated.connect(self._choose)
        self.suggestions.itemClicked.connect(self._choose)
        self.max_rank.toggled.connect(lambda _checked: self._request())
        self.offers.itemActivated.connect(self._copy)
        self.offers.itemClicked.connect(self._copy)
        self._update_suggestions("")
        self._show_offers_area(False)

    # --- entrada de dados (thread da interface) ---

    @Slot(object, str)
    def set_items(self, items: MarketItems | None, note: str) -> None:
        self._items = items
        if items is None:
            self.status.setText(f"⚠ {note or 'sem lista de itens'}")
        elif note:
            self.status.setText(f"⚠ {note}")
        self._update_suggestions(self.search.text())

    @Slot(object)
    def show_offers(self, result: OffersResult) -> None:
        if self._item is None or result.item != self._item or result.rank != self._rank():
            return  # resposta de uma busca anterior
        self._result = result
        self.offers.clear()
        if result.error:
            self.status.setText(f"⚠ {result.error}")
        elif not result.offers:
            self.status.setText("Ninguém online vendendo.")
        else:
            for offer in result.offers:
                row = QListWidgetItem(offer_line(offer))
                row.setData(Qt.ItemDataRole.UserRole, offer)
                self.offers.addItem(row)
            self.status.setText("Clique em um vendedor para copiar o whisper.")
        self.adjustSize()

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

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802 (nome do Qt)
        if event.key() == Qt.Key.Key_Escape:
            self.hide()
        elif event.key() == Qt.Key.Key_Down and self.search.hasFocus():
            self.suggestions.setFocus()
            self.suggestions.setCurrentRow(0)
        else:
            super().keyPressEvent(event)

    # --- fluxo ---

    def _update_suggestions(self, text: str) -> None:
        self.suggestions.clear()
        if self._items is None:
            if text:
                self.status.setText("Carregando a lista de itens…")
            self.suggestions.hide()
            return
        for item in self._items.search(text):
            row = QListWidgetItem(item.name)
            row.setData(Qt.ItemDataRole.UserRole, item)
            self.suggestions.addItem(row)
        self.suggestions.setVisible(self.suggestions.count() > 0)
        self.adjustSize()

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
            self.max_rank.setText(f"Rank máximo (R{self._item.max_rank})")
        self.max_rank.setVisible(bool(self._item.max_rank))
        self.heading.setText(self._item.name)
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
        self._result = None
        self.offers.clear()
        self.status.setText("Buscando vendedores…")
        self.offers_requested.emit(self._item, self._rank())

    def _copy(self, row: QListWidgetItem) -> None:
        offer: SellOffer = row.data(Qt.ItemDataRole.UserRole)
        if self._item is None or not offer.user:
            return
        text = whisper(self._template, offer.user, self._item.name, offer.platinum, offer.rank)
        QGuiApplication.clipboard().setText(text)
        self.status.setText(f"Copiado! Cole no chat do jogo (Ctrl+V).\n{text}")

    def _show_offers_area(self, visible: bool) -> None:
        self.heading.setVisible(visible)
        self.offers.setVisible(visible)
        self.adjustSize()
