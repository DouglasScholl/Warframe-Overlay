"""Calibração manual: ajustar sobre um print parado onde o overlay lê cada coisa.

A janela mostra o print em tela cheia, com uma caixa por área. A cada ajuste ela
pede uma prévia (core/calibration_preview.py, na thread do leitor) e desenha o
que foi lido. Nada aqui toca no jogo: tudo acontece sobre a imagem.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path

from PySide6.QtCore import QObject, QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QGuiApplication, QImage, QKeyEvent, QMouseEvent, QPainter, QPaintEvent, QPen
from PySide6.QtWidgets import QFileDialog, QFrame, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from config import Region
from core.calibration import AREAS, CalibrationStore, Profile
from core.calibration_preview import CalibrationFrame, Preview, load_frame
from core.screens import ScreenWorker
from ui.theme import EMBER, LIGHT, MIST, VOID, load_fonts, window_scale, window_style
from ui.window import Pick

log = logging.getLogger(__name__)

GRAB = 8  # px na tela: distância da borda que ainda pega a borda
MIN_BOX_PX = 12  # menor lado de uma caixa, em pixels do print
PREVIEW_DELAY_MS = 250
ARROWS = {
    Qt.Key.Key_Left: (-1, 0),
    Qt.Key.Key_Right: (1, 0),
    Qt.Key.Key_Up: (0, -1),
    Qt.Key.Key_Down: (0, 1),
}

Edges = tuple[bool, bool, bool, bool]  # esquerda, topo, direita, baixo


def drag_box(box: QRectF, edges: Edges, dx: float, dy: float, bounds: QRectF) -> QRectF:
    """Move (todas as bordas) ou redimensiona a caixa, em pixels do print, sem sair dele."""
    if all(edges):
        moved = box.translated(dx, dy)
        moved.moveLeft(min(max(moved.left(), 0), bounds.width() - box.width()))
        moved.moveTop(min(max(moved.top(), 0), bounds.height() - box.height()))
        return moved
    left, top, right, bottom = box.left(), box.top(), box.right(), box.bottom()
    if edges[0]:
        left = min(max(left + dx, 0), right - MIN_BOX_PX)
    if edges[1]:
        top = min(max(top + dy, 0), bottom - MIN_BOX_PX)
    if edges[2]:
        right = max(min(right + dx, bounds.width()), left + MIN_BOX_PX)
    if edges[3]:
        bottom = max(min(bottom + dy, bounds.height()), top + MIN_BOX_PX)
    return QRectF(QPointF(left, top), QPointF(right, bottom))


class CalibrationWindow(QWidget):
    """`preview_requested` sai a cada ajuste; `saved` com o tamanho do print e o perfil."""

    preview_requested = Signal(object, object, str)  # CalibrationFrame, Profile, área
    saved = Signal(int, int, object)  # largura, altura, Profile
    recapture_requested = Signal()
    file_requested = Signal()
    closed = Signal()

    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("WF Overlay - calibrar leitura")
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.Tool
        )
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        load_fonts()
        self._k = k = window_scale()
        self.setStyleSheet(window_style(k))
        self._frame: CalibrationFrame | None = None
        self._picture = QImage()
        self._profile = Profile()
        self._box = QRectF()  # caixa da área atual, em pixels do print
        self._edges: Edges | None = None  # arrasto em andamento
        self._last = QPointF()
        self._preview: Preview | None = None
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(PREVIEW_DELAY_MS)
        self._timer.timeout.connect(self._ask_preview)

        self.bar = QFrame(self)
        self.bar.setObjectName("card")
        self.bar.setCursor(Qt.CursorShape.ArrowCursor)
        layout = QVBoxLayout(self.bar)
        layout.setContentsMargins(round(26 * k), round(16 * k), round(26 * k), round(18 * k))
        layout.setSpacing(round(10 * k))
        top = QHBoxLayout()
        top.setSpacing(round(16 * k))
        title = QLabel("Calibrar leitura")
        title.setObjectName("title")
        self.area = Pick(k)
        self.area.setMinimumWidth(round(260 * k))
        self.area.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        for key, area in AREAS.items():
            self.area.addItem(area.label, key)
        self.area.currentIndexChanged.connect(self._select_area)
        self.size_label = QLabel()
        self.size_label.setObjectName("hint")
        top.addWidget(title)
        top.addWidget(self.area)
        top.addStretch(1)
        top.addWidget(self.size_label)
        layout.addLayout(top)
        self.hint = QLabel()
        self.hint.setObjectName("hint")
        self.hint.setWordWrap(True)
        layout.addWidget(self.hint)
        self.result = QLabel()
        self.result.setTextFormat(Qt.TextFormat.PlainText)
        self.result.setWordWrap(True)
        self.result.setMinimumHeight(round(28 * k))
        layout.addWidget(self.result)
        buttons = QHBoxLayout()
        buttons.setSpacing(round(10 * k))
        self.recapture = self._button("Capturar de novo", "", self.recapture_requested.emit)
        self.open_file = self._button("Abrir print…", "", self.file_requested.emit)
        self.default = self._button("Voltar ao padrão", "", self._reset_area)
        self.cancel = self._button("Cancelar", "", self.close)
        self.save = self._button("Salvar", "main", self._save)
        for button in (self.recapture, self.open_file, self.default):
            buttons.addWidget(button)
        buttons.addStretch(1)
        buttons.addWidget(self.cancel)
        buttons.addWidget(self.save)
        layout.addLayout(buttons)

    def _button(self, text: str, style: str, on_click: Callable[[], None]) -> QPushButton:
        button = QPushButton(text)
        button.setObjectName(style)
        button.setFocusPolicy(Qt.FocusPolicy.NoFocus)  # as setas são da caixa
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        button.clicked.connect(lambda: on_click())
        return button

    # --- dados ---

    @property
    def key(self) -> str:
        return self.area.currentData()

    def profile(self) -> Profile:
        return self._profile

    def open(self, frame: CalibrationFrame, profile: Profile) -> None:
        self._frame, self._profile = frame, profile
        height, width = frame.image.shape[:2]
        # copy: o QImage não pode depender da memória do numpy.
        self._picture = QImage(frame.image.tobytes(), width, height, width * 3, QImage.Format.Format_BGR888).copy()
        self.size_label.setText(f"{width}x{height}")
        self.area.setCurrentIndex(self.area.findData(frame.suggested))
        self._select_area()
        self.setGeometry(QGuiApplication.primaryScreen().geometry())
        self.show()
        self.raise_()
        self.activateWindow()
        self.setFocus()

    def show_preview(self, result: Preview, profile: Profile) -> None:
        """Resultado do leitor. Se a caixa já mudou de novo, é velho e não vale."""
        if profile is not self._profile or result.key != self.key:
            return
        self._preview = result
        self._set_result(("✓ " if result.ok else "⚠ ") + result.text, LIGHT if result.ok else EMBER)
        self.update()

    def _set_result(self, text: str, color: str) -> None:
        self.result.setText(text)
        self.result.setStyleSheet(f"color: {color};")
        self._place_bar()

    def _select_area(self) -> None:
        if self._frame is None:
            return
        self.hint.setText(
            AREAS[self.key].hint + " Arraste as bordas, ou use as setas para ajuste fino (com Shift, muda o tamanho)."
        )
        self._load_box()
        self._changed()

    def _load_box(self) -> None:
        region, w, h = self._profile.box(self.key), self._picture.width(), self._picture.height()
        self._box = QRectF(region.x * w, region.y * h, region.w * w, region.h * h)

    def _reset_area(self) -> None:
        boxes = {key: box for key, box in self._profile.boxes.items() if key != self.key}
        self._profile = Profile(boxes)
        self._load_box()
        self._changed()

    def _edit(self, box: QRectF) -> None:
        """Caixa nova, já dentro do print: guarda no perfil."""
        self._box = box
        w, h = self._picture.width(), self._picture.height()
        x, y = box.left() / w, box.top() / h
        region = Region(x, y, min(box.width() / w, 1 - x), min(box.height() / h, 1 - y))
        self._profile = replace(self._profile, boxes={**self._profile.boxes, self.key: region})
        self._changed()

    def _changed(self) -> None:
        self._preview = None
        self._set_result("Lendo…", MIST)
        self._timer.start()
        self.update()

    def _ask_preview(self) -> None:
        if self._frame is not None and self.isVisible():
            self.preview_requested.emit(self._frame, self._profile, self.key)

    def _save(self) -> None:
        self.saved.emit(self._picture.width(), self._picture.height(), self._profile)

    # --- desenho e mouse ---

    def _view(self) -> tuple[float, QPointF]:
        """Zoom e origem do print na janela: tamanho real se couber, senão reduzido."""
        if self._picture.isNull():
            return 1.0, QPointF()
        zoom = min(
            1 / self.devicePixelRatioF(),
            self.width() / self._picture.width(),
            self.height() / self._picture.height(),
        )
        return zoom, QPointF(
            (self.width() - self._picture.width() * zoom) / 2, (self.height() - self._picture.height() * zoom) / 2
        )

    def _to_window(self, box: QRectF) -> QRectF:
        zoom, origin = self._view()
        return QRectF(box.topLeft() * zoom + origin, box.size() * zoom)

    def _to_picture(self, point: QPointF) -> QPointF:
        zoom, origin = self._view()
        return (point - origin) / zoom

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802 (nome do Qt)
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor(VOID))
        if self._picture.isNull():
            return
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        picture = self._to_window(QRectF(self._picture.rect()))
        painter.drawImage(picture, self._picture)
        box = self._to_window(self._box)
        shade = QColor(0, 0, 0, 130)
        painter.fillRect(QRectF(picture.topLeft(), QPointF(picture.right(), box.top())), shade)
        painter.fillRect(QRectF(QPointF(picture.left(), box.bottom()), picture.bottomRight()), shade)
        painter.fillRect(QRectF(QPointF(picture.left(), box.top()), box.bottomLeft()), shade)
        painter.fillRect(QRectF(box.topRight(), QPointF(picture.right(), box.bottom())), shade)
        w, h = self._picture.width(), self._picture.height()
        painter.setPen(QPen(QColor(MIST), 1.2))
        for mark in self._preview.marks if self._preview else ():
            painter.drawRect(self._to_window(QRectF(mark.x * w, mark.y * h, mark.w * w, mark.h * h)))
        painter.setPen(QPen(QColor(LIGHT), 2))
        painter.drawRect(box)
        # Alças redondas nos cantos: é por ali que se puxa.
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(QPen(QColor(VOID), 1.5))
        painter.setBrush(QColor(LIGHT))
        for corner in (box.topLeft(), box.topRight(), box.bottomLeft(), box.bottomRight()):
            painter.drawEllipse(corner, 6 * self._k, 6 * self._k)

    def _edges_at(self, pos: QPointF) -> Edges | None:
        """Bordas sob o cursor; todas = dentro (mover); None = fora (desenhar outra)."""
        box = self._to_window(self._box)
        if not box.adjusted(-GRAB, -GRAB, GRAB, GRAB).contains(pos):
            return None
        # Numa caixa fina, as bordas não podem tomar o meio inteiro.
        gx, gy = min(GRAB, box.width() / 4), min(GRAB, box.height() / 4)
        edges = (pos.x() < box.left() + gx, pos.y() < box.top() + gy,
                 pos.x() > box.right() - gx, pos.y() > box.bottom() - gy)
        return edges if any(edges) else (True, True, True, True)

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802 (nome do Qt)
        if event.button() != Qt.MouseButton.LeftButton or self._picture.isNull():
            return
        self.setFocus()
        self._last = self._to_picture(event.position())
        self._edges = self._edges_at(event.position())
        if self._edges is None:  # fora da caixa: começa outra a partir daqui
            w, h = self._picture.width() - MIN_BOX_PX, self._picture.height() - MIN_BOX_PX
            x, y = min(max(self._last.x(), 0), w), min(max(self._last.y(), 0), h)
            self._edges = (False, False, True, True)
            self._last = QPointF(x + MIN_BOX_PX, y + MIN_BOX_PX)
            self._edit(QRectF(x, y, MIN_BOX_PX, MIN_BOX_PX))

    def mouseMoveEvent(self, event: QMouseEvent) -> None:  # noqa: N802 (nome do Qt)
        if not event.buttons() & Qt.MouseButton.LeftButton:
            self._edges = None  # outro programa (ex.: recorte de tela) ficou com o "soltar" do mouse
        if self._edges is None:
            self.setCursor(self._cursor(self._edges_at(event.position())))
            return
        point = self._to_picture(event.position())
        delta = point - self._last
        self._last = point
        self._edit(drag_box(self._box, self._edges, delta.x(), delta.y(), QRectF(self._picture.rect())))

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:  # noqa: N802 (nome do Qt)
        self._edges = None

    @staticmethod
    def _cursor(edges: Edges | None) -> Qt.CursorShape:
        if edges is None:
            return Qt.CursorShape.CrossCursor
        if all(edges):
            return Qt.CursorShape.SizeAllCursor
        left, top, right, bottom = edges
        if (left or right) and (top or bottom):
            return Qt.CursorShape.SizeFDiagCursor if left == top else Qt.CursorShape.SizeBDiagCursor
        return Qt.CursorShape.SizeHorCursor if left or right else Qt.CursorShape.SizeVerCursor

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802 (nome do Qt)
        if event.key() == Qt.Key.Key_Escape:
            self.close()
        elif event.key() in ARROWS and not self._picture.isNull():
            resize = bool(event.modifiers() & Qt.KeyboardModifier.ShiftModifier)
            edges = (False, False, True, True) if resize else (True, True, True, True)
            self._edit(drag_box(self._box, edges, *ARROWS[event.key()], QRectF(self._picture.rect())))
        else:
            super().keyPressEvent(event)

    def resizeEvent(self, event) -> None:  # noqa: N802 (nome do Qt)
        super().resizeEvent(event)
        self._place_bar()

    def _place_bar(self) -> None:
        """Barra embaixo, onde nenhuma das áreas padrão fica; sobe se a caixa estiver lá."""
        width = min(round(860 * self._k), self.width() - 24)
        self.bar.setFixedWidth(width)
        self.bar.adjustSize()
        y = self.height() - self.bar.height() - 12
        if self._edges is None and self._to_window(self._box).bottom() > y and self._to_window(self._box).top() > self.bar.height() + 24:
            y = 12
        self.bar.move((self.width() - width) // 2, y)

    def closeEvent(self, event) -> None:  # noqa: N802 (nome do Qt)
        self._timer.stop()
        self._edges = None
        super().closeEvent(event)
        self.closed.emit()


class CalibrationController(QObject):
    """Liga o menu, a janela, o leitor de tela e o arquivo de perfis."""

    # A thread do leitor emite; o Qt entrega na thread da interface.
    _captured = Signal(object, str)  # CalibrationFrame | None, erro
    _previewed = Signal(object, object)  # Preview, Profile a que ela se refere

    def __init__(
        self,
        worker: ScreenWorker,
        store: CalibrationStore,
        notify: Callable[[str], None],
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self._worker, self._store, self._notify = worker, store, notify
        self.window = CalibrationWindow()
        self.window.preview_requested.connect(self._request_preview)
        self.window.saved.connect(self._save)
        self.window.recapture_requested.connect(self.start)
        self.window.file_requested.connect(self._open_file)
        self.window.closed.connect(lambda: worker.set_paused(False))
        self._captured.connect(self._on_captured)
        self._previewed.connect(self.window.show_preview)

    def start(self) -> None:
        """Menu da bandeja: dá tempo de voltar ao jogo e captura a tela."""
        self.window.close()
        self._notify(
            "Volte para o jogo e deixe na tela o que quer calibrar (buffs, riven ou recompensas). Captura em 5 segundos."
        )
        self._worker.request_frame(self._captured.emit)

    def _on_captured(self, frame: CalibrationFrame | None, error: str) -> None:
        if frame is None:
            self._notify(error)
        else:
            self._show(frame)

    def _show(self, frame: CalibrationFrame) -> None:
        # A janela cobre o jogo: sem pausar, o overlay leria a própria calibração.
        self._worker.set_paused(True)
        self.window.open(frame, self._store.profile(frame.rect))

    def _open_file(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self.window, "Abrir print do jogo", "", "Imagens (*.png *.jpg *.jpeg)")
        if path:
            self.load_file(Path(path))

    def load_file(self, path: Path) -> None:
        try:
            self._show(load_frame(path))
        except ValueError as exc:
            self._notify(str(exc))

    def _request_preview(self, frame: CalibrationFrame, profile: Profile, key: str) -> None:
        self._worker.request_preview(frame, profile, key, lambda result: self._previewed.emit(result, profile))

    def _save(self, width: int, height: int, profile: Profile) -> None:
        try:
            self._store.save(width, height, profile)
        except OSError:
            log.exception("não foi possível salvar a calibração")
            self._notify("Não foi possível salvar a calibração (veja o overlay.log).")
            return
        self.window.close()
        self._notify(f"Calibração salva para {width}x{height}. Já está valendo.")
