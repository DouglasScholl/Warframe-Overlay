"""Peças comuns das janelas: o cartão com título, a busca, as listas e os controles.

Toda janela do overlay herda de CardWindow, para abrir, fechar, arrastar e sumir
dos prints do mesmo jeito. As medidas são em pixels de 1080p, vezes self.k.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from PySide6.QtCore import QModelIndex, QPoint, QPointF, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QCursor, QGuiApplication, QKeyEvent, QMouseEvent, QPainter, QPaintEvent, QPen
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QSlider,
    QStyle,
    QStyledItemDelegate,
    QStyleOptionViewItem,
    QVBoxLayout,
    QWidget,
)

from ui.hud import Run, draw_icon, fit, run_width
from ui.icons import icon_pixmap
from ui.images import ImageStore
from ui.theme import ASH, BODY, FIELD, LIGHT, LINE, STRONG, THIN, VOID, font, load_fonts, pill, window_scale, window_style

MARGIN = 26


class CardWindow(QWidget):
    """Janela sem moldura do Windows: cartão escuro, título fino e X. Esc fecha."""

    def __init__(self, heading: str, window_title: str, width: int) -> None:
        super().__init__()
        load_fonts()
        self.k = window_scale()
        self._grab: QPoint | None = None
        self.setWindowTitle(f"WF Overlay - {window_title}")
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setStyleSheet(window_style(self.k))
        self.setFixedWidth(self.px(width))

        card = QFrame()
        card.setObjectName("card")
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(card)
        self.title = QLabel(heading)
        self.title.setObjectName("title")
        self.close_button = QPushButton()
        self.close_button.setObjectName("close")
        self.close_button.setIcon(icon_pixmap("close", self.px(20)))
        self.close_button.setIconSize(QSize(self.px(20), self.px(20)))
        self.close_button.setAccessibleName("Fechar")
        self.close_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.close_button.setFocusPolicy(Qt.FocusPolicy.NoFocus)  # no teclado, Esc fecha
        self.close_button.clicked.connect(self.dismiss)
        self.header = QHBoxLayout()
        self.header.setSpacing(self.px(8))
        self.header.addWidget(self.title)
        self.header.addStretch(1)
        self.header.addWidget(self.close_button)
        self.body = QVBoxLayout(card)
        m = self.px(MARGIN)
        self.body.setContentsMargins(m, self.px(18), m, self.px(22))
        self.body.setSpacing(self.px(12))
        self.body.addLayout(self.header)

    def px(self, value: float) -> int:
        return round(value * self.k)

    def button(self, text: str, on_click: Callable[[], None], main: bool = False, icon: str = "") -> QPushButton:
        out = QPushButton(f" {text}" if icon else text)
        if main:
            out.setObjectName("main")
        if icon:
            out.setIcon(icon_pixmap(icon, self.px(18), VOID if main else LIGHT))
            out.setIconSize(QSize(self.px(18), self.px(18)))
        out.setCursor(Qt.CursorShape.PointingHandCursor)
        out.clicked.connect(lambda: on_click())
        return out

    def label(self, text: str = "", name: str = "", wrap: bool = False) -> QLabel:
        out = QLabel(text)
        out.setObjectName(name)
        out.setWordWrap(wrap)
        return out

    def refit(self) -> None:
        """Altura do conteúdo. (adjustSize não serve: para em dois terços da tela.)"""
        for part in reversed(self.findChildren(QWidget)):  # de dentro para fora: a altura sobe até a janela
            if part.layout() is not None:
                part.layout().activate()
        self.body.activate()
        self.layout().activate()
        height = self.layout().heightForWidth(self.width())
        self.resize(self.width(), height if height > 0 else self.layout().sizeHint().height())

    # --- abrir e fechar ---

    def dismiss(self) -> None:
        """X ou Esc."""
        self.hide()

    def show_at(self, top: float) -> None:
        """Centrada na tela onde está o mouse, com o topo na fração dada da altura."""
        screen = QGuiApplication.screenAt(QCursor.pos()) or QGuiApplication.primaryScreen()
        geo = screen.availableGeometry()
        self.refit()
        y = min(geo.y() + round(geo.height() * top), geo.bottom() - self.height())
        self.move(geo.x() + (geo.width() - self.width()) // 2, max(geo.y(), y))
        self.show()
        self.raise_()
        self.activateWindow()

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802 (nome do Qt)
        if event.key() == Qt.Key.Key_Escape:
            self.dismiss()
        else:
            super().keyPressEvent(event)

    # --- arrastar pelo título ---

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802 (nome do Qt)
        if event.button() == Qt.MouseButton.LeftButton and event.position().y() < self.px(64):
            self._grab = event.globalPosition().toPoint() - self.pos()

    def mouseMoveEvent(self, event: QMouseEvent) -> None:  # noqa: N802 (nome do Qt)
        if self._grab is not None:
            self.move(event.globalPosition().toPoint() - self._grab)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:  # noqa: N802 (nome do Qt)
        self._grab = None


class SearchField(QLineEdit):
    """Campo de busca em cápsula, com a lupa."""

    def __init__(self, placeholder: str, k: float) -> None:
        super().__init__()
        self.setPlaceholderText(placeholder)
        self._k = k
        self.setStyleSheet(
            f"{pill(46, k)} padding-left: {round(48 * k)}px;"
        )

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802 (nome do Qt)
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        side = 20 * self._k
        draw_icon(painter, "search", QRectF(18 * self._k, (self.height() - side) / 2, side, side))


class Check(QCheckBox):
    """Caixa de opção redonda: cheia e branca quando ligada."""

    SIDE, SPACE = 23, 13

    def __init__(self, text: str, k: float) -> None:
        super().__init__(text)
        self._k = k
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def sizeHint(self) -> QSize:  # noqa: N802 (nome do Qt)
        wide = self.fontMetrics().horizontalAdvance(self.text())
        return QSize(round((self.SIDE + self.SPACE + 6) * self._k + wide), round(38 * self._k))

    minimumSizeHint = sizeHint  # noqa: N815 (nome do Qt)

    def hitButton(self, pos: QPoint) -> bool:  # noqa: N802 (nome do Qt)
        return self.rect().contains(pos)

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802 (nome do Qt)
        p, k = QPainter(self), self._k
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        side = self.SIDE * k
        box = QRectF(1.5 * k, (self.height() - side) / 2, side, side)
        on = self.isChecked()
        p.setPen(QPen(QColor(LIGHT if on or self.underMouse() or self.hasFocus() else "#8a9194"), 1.6 * k))
        p.setBrush(QColor(LIGHT) if on else Qt.BrushStyle.NoBrush)
        p.drawEllipse(box)
        if on:
            inset = side * 0.17
            draw_icon(p, "check", box.adjusted(inset, inset, -inset, -inset), VOID)
        p.setPen(QColor(LIGHT if on else ASH))
        p.setFont(self.font())
        text = QRectF(box.right() + self.SPACE * k, 0, self.width(), self.height())
        p.drawText(text, Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, self.text())
        if self.hasFocus():  # quem navega pelo teclado precisa ver onde está
            y = self.height() / 2 + self.fontMetrics().height() * 0.5
            wide = self.fontMetrics().horizontalAdvance(self.text())
            p.setPen(QPen(QColor(ASH), max(1.0, k)))
            p.drawLine(QPointF(text.left(), y), QPointF(text.left() + wide, y))


class Pick(QComboBox):
    """Lista de escolha com a seta do nosso traço."""

    def __init__(self, k: float) -> None:
        super().__init__()
        self._k = k
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802 (nome do Qt)
        super().paintEvent(event)
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        side = 18 * self._k
        draw_icon(p, "down", QRectF(self.width() - side - 12 * self._k, (self.height() - side) / 2, side, side))

    def wheelEvent(self, event) -> None:  # noqa: N802 (nome do Qt)
        event.ignore()  # rolar a página não pode trocar a escolha


class Slide(QSlider):
    """Barra de porcentagem: fio fino, cheio até a bolinha branca. Anda de 5 em 5."""

    STEP, SIDE = 5, 19

    def __init__(self, low: int, high: int, value: int, k: float) -> None:
        super().__init__(Qt.Orientation.Horizontal)
        self._k = k
        self.setRange(low, high)
        self.setSingleStep(self.STEP)
        self.setPageStep(2 * self.STEP)
        self.setValue(value)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def sizeHint(self) -> QSize:  # noqa: N802 (nome do Qt)
        return QSize(round(140 * self._k), round(30 * self._k))

    minimumSizeHint = sizeHint  # noqa: N815 (nome do Qt)

    def _follow(self, x: float) -> None:
        """O valor sob o mouse, no passo mais perto."""
        side = self.SIDE * self._k
        part = min(max((x - side / 2) / max(1.0, self.width() - side), 0.0), 1.0)
        value = self.minimum() + part * (self.maximum() - self.minimum())
        self.setValue(round(value / self.STEP) * self.STEP)

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802 (nome do Qt)
        if event.button() == Qt.MouseButton.LeftButton:
            self._follow(event.position().x())

    def mouseMoveEvent(self, event: QMouseEvent) -> None:  # noqa: N802 (nome do Qt)
        if event.buttons() & Qt.MouseButton.LeftButton:
            self._follow(event.position().x())

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:  # noqa: N802 (nome do Qt)
        event.accept()

    def wheelEvent(self, event) -> None:  # noqa: N802 (nome do Qt)
        event.ignore()  # rolar a página não pode trocar a escolha

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802 (nome do Qt)
        p, k = QPainter(self), self._k
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        side, middle = self.SIDE * k, self.height() / 2
        part = (self.value() - self.minimum()) / max(1, self.maximum() - self.minimum())
        x = side / 2 + part * (self.width() - side)
        for color, end in ((LINE, self.width() - 2 * k), (LIGHT, x if part else 0)):
            if not end:
                continue  # no mínimo, só a bolinha
            p.setPen(QPen(QColor(color), 4 * k, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            p.drawLine(QPointF(2 * k, middle), QPointF(end, middle))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(LIGHT))
        p.drawEllipse(QPointF(x, middle), side / 2 - 2 * k, side / 2 - 2 * k)
        if self.hasFocus():  # quem navega pelo teclado precisa ver onde está
            p.setPen(QPen(QColor(ASH), max(1.0, k)))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawEllipse(QPointF(x, middle), side / 2 - 0.5 * k, side / 2 - 0.5 * k)


# --- listas ---


@dataclass(frozen=True)
class RowView:
    """O que uma linha de lista mostra: número em destaque, nome e detalhe à direita."""

    title: str
    detail: str = ""
    number: str = ""
    icon: str = ""  # depois do número
    dim: bool = False


NUMBER_PX = 23
VIEW_ROLE = Qt.ItemDataRole.UserRole + 1


class _RowPainter(QStyledItemDelegate):
    def __init__(self, k: float, parent: QListWidget) -> None:
        super().__init__(parent)
        self._k = k

    def sizeHint(self, option: QStyleOptionViewItem, index: QModelIndex) -> QSize:  # noqa: N802 (nome do Qt)
        return QSize(0, round(RowList.PITCH * self._k))

    def paint(self, p: QPainter, option: QStyleOptionViewItem, index: QModelIndex) -> None:
        view: RowView | None = index.data(VIEW_ROLE)
        if view is None:
            return
        k = self._k
        box = QRectF(option.rect)
        active = bool(option.state & QStyle.StateFlag.State_Selected)
        p.save()
        p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.TextAntialiasing)
        if active:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(LIGHT))
            p.drawRoundedRect(box, box.height() / 2, box.height() / 2)
        ink = VOID if active else "#9ba2a5" if view.dim else LIGHT
        soft = "#454b4d" if active else "#9ba2a5" if view.dim else ASH
        middle, left, right = box.center().y(), box.left() + 18 * k, box.right() - 18 * k

        def write(run: Run, x: float) -> None:
            p.setFont(font(run.family, run.px * k))
            p.setPen(QColor(run.color))
            p.drawText(QPointF(x, middle + run.px * 0.35 * k), run.text)

        if view.number:
            number = Run(view.number, NUMBER_PX, BODY if active else THIN, ink)
            write(number, left)
            if view.icon:
                after = left + run_width([number], k) + 7 * k
                draw_icon(p, view.icon, QRectF(after, middle - 9 * k, 18 * k, 18 * k), ink)
            left += self.parent().column
        if view.detail:
            detail = Run(view.detail, 15, BODY, soft)
            wide = run_width([detail], k)
            write(detail, right - wide)
            right -= wide + 16 * k
        write(fit(Run(view.title, 16.5, STRONG if active else BODY, ink), right - left, k), left)
        p.restore()


class RowList(QListWidget):
    """Lista em que só a linha sob o mouse (ou escolhida no teclado) fica branca.

    column: espaço do número, igual em todas as linhas, para os nomes começarem juntos.
    """

    PITCH, COLUMN = 44, 94

    def __init__(self, k: float) -> None:
        super().__init__()
        self._k = k
        self.setItemDelegate(_RowPainter(k, self))
        self.setMouseTracking(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.itemEntered.connect(self.setCurrentItem)
        self.column = self.COLUMN * k

    def clear(self) -> None:
        super().clear()
        self.column = self.COLUMN * self._k

    def add(self, view: RowView, data: object) -> None:
        if view.number:
            # Na linha escolhida o número é mais grosso, e mais largo.
            wide = max(run_width([Run(view.number, NUMBER_PX, family)], self._k) for family in (THIN, BODY))
            needed = wide + (43 if view.icon else 18) * self._k
            if needed > self.column:
                self.column = needed
                self.viewport().update()  # as linhas de cima também andam
        row = QListWidgetItem()
        row.setData(Qt.ItemDataRole.UserRole, data)
        row.setData(VIEW_ROLE, view)
        row.setData(Qt.ItemDataRole.AccessibleTextRole, " ".join(t for t in (view.number, view.title, view.detail) if t))
        self.addItem(row)

    def views(self) -> list[RowView]:
        return [self.item(i).data(VIEW_ROLE) for i in range(self.count())]

    def fit(self, max_rows: float) -> None:
        """Do tamanho do conteúdo; passando de max_rows, rola."""
        self.setFixedHeight(round(min(self.count(), max_rows) * round(self.PITCH * self._k)))


class RoundPhoto(QWidget):
    """Imagem do item dentro de um círculo; sem imagem, o ícone da categoria."""

    def __init__(self, images: ImageStore | None, size: int) -> None:
        super().__init__()
        self._images, self._key, self._fallback = images, "", "codex"
        self.setFixedSize(size, size)
        if images is not None:
            images.changed.connect(lambda _key: self.update())

    def show_item(self, key: str, fallback: str = "codex") -> None:
        self._key, self._fallback = key, fallback
        self.update()

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802 (nome do Qt)
        p = QPainter(self)
        p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
        draw_photo(p, QRectF(self.rect()), self._images, self._key, self._fallback)


def draw_photo(p: QPainter, box: QRectF, images: ImageStore | None, key: str, fallback: str) -> None:
    """Círculo de fio fino com a imagem do item inteira dentro dele."""
    ring = box.adjusted(1, 1, -1, -1)
    p.setPen(QPen(QColor("#565d60"), max(1.0, box.width() / 110)))
    p.setBrush(QColor(FIELD).darker(135))
    p.drawEllipse(ring)
    image = images.get(key) if images else None
    if image is None:
        inset = box.width() * 0.34
        p.save()
        p.setOpacity(0.6)
        draw_icon(p, fallback, box.adjusted(inset, inset, -inset, -inset))
        p.restore()
        return
    inset = box.width() * 0.13  # o quadrado que cabe no círculo, com folga
    room = box.adjusted(inset, inset, -inset, -inset)
    size = image.size().scaled(room.size().toSize(), Qt.AspectRatioMode.KeepAspectRatio)
    place = QRectF(0, 0, size.width(), size.height())
    place.moveCenter(room.center())
    p.drawImage(place, image)
