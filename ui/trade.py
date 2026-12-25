"""Janela de consulta de compra (warframe.market), aberta por atalho.

Diferente do overlay, esta janela recebe foco e teclado: o jogador digita o nome
do item, escolhe na lista e vê os vendedores online mais baratos. Clicar em um
vendedor copia a mensagem para a área de transferência; o jogador cola no chat do
jogo. Nada é enviado ao jogo. As consultas de rede ficam no core (TradeLookup):
esta janela só pede e exibe.
"""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal, Slot
from PySide6.QtGui import QGuiApplication, QKeyEvent
from PySide6.QtWidgets import QHBoxLayout, QListWidgetItem, QVBoxLayout, QWidget

from core.market import MarketItem, MarketItems, OffersResult, SellOffer
from core.sales import Sales
from core.whisper import whisper
from ui.icons import icon_pixmap
from ui.images import ImageStore
from ui.theme import EMBER, LIGHT
from ui.window import CardWindow, Check, RoundPhoto, RowList, RowView, SearchField

WIDTH = 480
MAX_ROWS = 6.5


def offer_view(offer: SellOffer) -> RowView:
    details = [f"x{offer.quantity}"]
    if offer.rank is not None:
        details.append(f"rank {offer.rank}")
    details.append("no jogo" if offer.ingame else "no site")
    return RowView(offer.user, "   ".join(details), str(offer.platinum), "plat", dim=not offer.ingame)


def offer_line(offer: SellOffer) -> str:
    """ "70p · Player0 · x2 · R10 · no site" (status só quando não está no jogo)."""
    parts = [f"{offer.platinum}p", offer.user, f"x{offer.quantity}"]
    if offer.rank is not None:
        parts.append(f"R{offer.rank}")
    if not offer.ingame:
        parts.append("no site")
    return " · ".join(parts)


class TradeWindow(CardWindow):
    """Busca de item -> vendedores -> copiar a mensagem. Esc fecha."""

    offers_requested = Signal(object, object)  # MarketItem, rank (int | None)

    def __init__(
        self, whisper_template: str, images: ImageStore | None = None
    ) -> None:
        super().__init__("Market", "consulta de compra", WIDTH)
        self._template = whisper_template
        self._items: MarketItems | None = None
        self._item: MarketItem | None = None
        mode = self.label("comprar", "aside")
        mode.setContentsMargins(0, self.px(8), 0, 0)  # na linha de base do título
        self.header.insertWidget(1, mode)

        self.search = SearchField("Nome do item, em inglês", self.k)
        self.suggestions = RowList(self.k)

        self.photo = RoundPhoto(images, self.px(100))
        self.heading = self.label(name="name", wrap=True)
        self.sales = self.label(name="aside", wrap=True)
        self.tax = self.label(name="aside")
        self.max_rank = Check("", self.k)
        words = QVBoxLayout()
        words.setSpacing(self.px(2))
        words.addStretch(1)
        for widget in (self.heading, self.sales, self.tax, self.max_rank):
            words.addWidget(widget)
        words.addStretch(1)
        self.item_area = QWidget()
        item_row = QHBoxLayout(self.item_area)
        item_row.setContentsMargins(0, 0, 0, 0)
        item_row.setSpacing(self.px(18))
        item_row.addWidget(self.photo)
        item_row.addLayout(words, 1)

        self.offers = RowList(self.k)
        self._status_icon = self.label()
        self.status = self.label(wrap=True)
        self.note = self.label(name="hint", wrap=True)  # segunda linha do aviso
        status_words = QVBoxLayout()
        status_words.setSpacing(self.px(2))
        status_words.addWidget(self.status)
        status_words.addWidget(self.note)
        status_row = QHBoxLayout()
        status_row.setSpacing(self.px(10))
        status_row.addWidget(self._status_icon, 0, Qt.AlignmentFlag.AlignTop)
        status_row.addLayout(status_words, 1)

        for part in (self.search, self.suggestions, self.item_area, self.offers):
            self.body.addWidget(part)
        self.body.addLayout(status_row)

        self.search.textChanged.connect(self._update_suggestions)
        self.search.returnPressed.connect(self._choose_first)
        self.suggestions.itemActivated.connect(self._choose)
        self.suggestions.itemClicked.connect(self._choose)
        self.max_rank.toggled.connect(lambda _checked: self._request())
        self.offers.itemActivated.connect(self._copy)
        self.offers.itemClicked.connect(self._copy)
        self.max_rank.hide()
        self._show_facts(None, None)
        self.item_area.hide()
        self.offers.hide()
        self._set_status("Busque o item e clique no vendedor para copiar a mensagem.")
        self._update_suggestions("")

    # --- leitura (testes) ---

    def status_text(self) -> str:
        return "\n".join(t for t in (self.status.text(), self.note.text()) if t)

    def offer_texts(self) -> list[str]:
        role = Qt.ItemDataRole.UserRole
        return [offer_line(self.offers.item(i).data(role)) for i in range(self.offers.count())]

    def sales_text(self) -> str:
        return self.sales.text() if self.sales.isVisibleTo(self) else ""

    def tax_text(self) -> str:
        return self.tax.text() if self.tax.isVisibleTo(self) else ""

    # --- entrada de dados (thread da interface) ---

    @Slot(object, str)
    def set_items(self, items: MarketItems | None, note: str) -> None:
        self._items = items
        if items is None:
            self._set_status(note or "Sem a lista de itens.", icon="warn")
        elif note:
            self._set_status(note, icon="warn")
        self._update_suggestions(self.search.text())

    @Slot(object)
    def show_offers(self, result: OffersResult) -> None:
        if self._item is None or result.item != self._item or result.rank != self._rank():
            return  # resposta de uma busca anterior
        self.offers.clear()
        self._show_facts(result.sales, result.tax)
        if result.error:
            self._set_status(result.error, icon="warn")
        elif not result.offers:
            self._set_status("Ninguém online vendendo agora.", "Tente de novo daqui a pouco.")
        else:
            for offer in result.offers:
                self.offers.add(offer_view(offer), offer)
            self._set_status("Clique em um vendedor para copiar a mensagem.")
        self._fit_lists()

    # --- abrir e fechar ---

    @Slot()
    def toggle(self) -> None:
        if self.isVisible():
            self.hide()
        else:
            self.open()

    def open(self) -> None:
        self.show_at(0.18)
        self.search.setFocus()
        self.search.selectAll()

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802 (nome do Qt)
        if event.key() == Qt.Key.Key_Down and self.search.hasFocus():
            target = self.suggestions if self.suggestions.isVisible() else self.offers
            target.setFocus()
            target.setCurrentRow(min(1, target.count() - 1) if target is self.suggestions else 0)
        else:
            super().keyPressEvent(event)

    # --- fluxo ---

    def _set_status(self, text: str, note: str = "", icon: str = "") -> None:
        self.status.setText(text[:1].upper() + text[1:])
        self.note.setText(note)
        self.note.setVisible(bool(note))
        self._status_icon.setVisible(bool(icon))
        if icon:
            self._status_icon.setPixmap(icon_pixmap(icon, self.px(21), EMBER if icon == "warn" else LIGHT))

    def _update_suggestions(self, text: str) -> None:
        self.suggestions.clear()
        if self._items is None:
            if text:
                self._set_status("Carregando a lista de itens…")
            self.suggestions.hide()
            return
        for item in self._items.search(text):
            self.suggestions.add(RowView(item.name), item)
        self.suggestions.setCurrentRow(0)  # a que o Enter escolhe
        self.suggestions.setVisible(self.suggestions.count() > 0)
        self._fit_lists()

    def _choose_first(self) -> None:
        if self.suggestions.count():
            self._choose(self.suggestions.currentItem() or self.suggestions.item(0))

    def _choose(self, row: QListWidgetItem) -> None:
        self._item = row.data(Qt.ItemDataRole.UserRole)
        self.suggestions.hide()
        self.max_rank.blockSignals(True)
        self.max_rank.setChecked(False)
        self.max_rank.blockSignals(False)
        if self._item.max_rank:
            self.max_rank.setText(f"rank máximo (R{self._item.max_rank})")
        self.max_rank.setVisible(bool(self._item.max_rank))
        self.heading.setText(self._item.name)
        self.photo.show_item(self._item.name, "plat")
        self.item_area.show()
        self.offers.show()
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
        self._show_facts(None, None)
        self._set_status("Buscando vendedores…")
        self._fit_lists()
        self.offers_requested.emit(self._item, self._rank())

    def _copy(self, row: QListWidgetItem) -> None:
        offer: SellOffer = row.data(Qt.ItemDataRole.UserRole)
        if self._item is None or not offer.user:
            return
        text = whisper(self._template, offer.user, self._item.name, offer.platinum, offer.rank)
        QGuiApplication.clipboard().setText(text)
        self._set_status("Mensagem copiada. Cole no chat com Ctrl+V.", text, icon="check")
        self._fit_lists()

    def _show_facts(self, sales: Sales | None, tax: int | None) -> None:
        """Por quanto costuma sair, e a taxa em créditos que paga quem envia o item na troca."""
        self.sales.setVisible(sales is not None)
        if sales is not None:
            self.sales.setText(sales.text[:1].upper() + sales.text[1:])
        self.tax.setVisible(tax is not None)
        if tax is not None:
            self.tax.setText(f"Taxa de troca: {tax:,} créditos".replace(",", "."))

    def _fit_lists(self) -> None:
        """Listas do tamanho do conteúdo, sem espaço vazio."""
        for widget in (self.suggestions, self.offers):
            widget.fit(MAX_ROWS)
        self.refit()
