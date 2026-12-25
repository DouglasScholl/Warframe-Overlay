"""Ícone na bandeja do sistema: mostrar/ocultar o overlay e sair."""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import QObject, QRectF, Qt, Signal
from PySide6.QtGui import QAction, QColor, QIcon, QImage, QPainter, QPen, QPixmap
from PySide6.QtWidgets import QApplication, QMenu, QSystemTrayIcon

from ui.icons import menu_icon
from ui.overlay import OverlayWindow
from ui.theme import LIGHT, VOID, load_fonts, menu_style, window_scale

ICON_SIZES = (16, 24, 32, 48, 64, 128, 256)


def draw_mark(p: QPainter, box: QRectF) -> None:
    """A marca do app: um anel que já andou três quartos da volta e o ponto que ele observa."""
    side = box.width()
    ring = box.adjusted(side * 0.23, side * 0.23, -side * 0.23, -side * 0.23)
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.setPen(QPen(QColor(LIGHT), side * 0.085, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
    p.drawArc(ring, 90 * 16, -290 * 16)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(LIGHT))
    dot = side * 0.115
    p.drawEllipse(box.center(), dot, dot)


def icon_image(size: int) -> QImage:
    """O ícone do app: a marca em branco sobre um círculo escuro."""
    image = QImage(size, size, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    box = QRectF(0, 0, size, size)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor(VOID))
    painter.drawEllipse(box)
    grow = size * (0.1 if size <= 24 else 0.04)  # pequeno, a marca ocupa mais do círculo
    draw_mark(painter, box.adjusted(-grow, -grow, grow, grow))
    painter.end()
    return image


def make_icon() -> QIcon:
    """Ícone do app (bandeja e janelas), em vários tamanhos para ficar nítido."""
    icon = QIcon()
    for size in ICON_SIZES:
        icon.addPixmap(QPixmap.fromImage(icon_image(size)))
    return icon


class TrayIcon(QSystemTrayIcon):
    """Clique no ícone alterna o overlay; o menu escolhe a missão e sai."""

    pick_mission_requested = Signal()
    settings_requested = Signal()
    diagnostic_requested = Signal()
    calibration_requested = Signal()
    buffs_requested = Signal()
    fissures_requested = Signal()
    update_requested = Signal()

    def __init__(self, overlay: OverlayWindow, parent: QObject | None = None) -> None:
        super().__init__(make_icon(), parent)
        self._overlay = overlay
        self.setToolTip("WF Overlay")

        load_fonts()
        k = window_scale()
        self._menu = QMenu()
        # Sem moldura nem sombra do Windows, para os cantos redondos aparecerem.
        self._menu.setWindowFlags(
            Qt.WindowType.Popup | Qt.WindowType.FramelessWindowHint | Qt.WindowType.NoDropShadowWindowHint
        )
        self._menu.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self._menu.setStyleSheet(menu_style(k))

        def add(icon: str, text: str, on_click: Callable[[], None]) -> QAction:
            action = QAction(menu_icon(icon, round(18 * k)), text, self._menu)
            action.triggered.connect(lambda: on_click())
            self._menu.addAction(action)
            return action

        self.toggle_action = add("eye", "", overlay.toggle)
        self.pick_mission_action = add("pin", "Escolher missão", self.pick_mission_requested.emit)
        self.fissures_action = add("fissure", "Fendas do Void", self.fissures_requested.emit)
        self.settings_action = add("gear", "Configurações", self.settings_requested.emit)
        self.buffs_action = add("buff", "Meus buffs", self.buffs_requested.emit)
        self.calibration_action = add("calibrate", "Calibrar leitura", self.calibration_requested.emit)
        self.diagnostic_action = add("file", "Salvar diagnóstico", self.diagnostic_requested.emit)
        self.update_action = add("update", "", self.update_requested.emit)
        self.offer_update("")
        self._menu.addSeparator()
        self.quit_action = add("power", "Sair", QApplication.quit)
        self.setContextMenu(self._menu)

        self._on_message_click: Callable[[], None] | None = None
        self.messageClicked.connect(self._message_clicked)
        self.activated.connect(self._on_activated)
        overlay.user_visible_changed.connect(self._update_label)
        self._update_label(overlay.user_visible())

    def offer_update(self, version: str) -> None:
        """Com uma versão, o item do menu a anuncia; com "", volta a ser a busca."""
        self.update_action.setText(
            f"Atualizar para v{version}" if version else "Procurar atualizações"
        )

    def notify(
        self,
        text: str,
        title: str = "WF Overlay",
        on_click: Callable[[], None] | None = None,
    ) -> None:
        """Aviso na bandeja. on_click vale só para este aviso."""
        self._on_message_click = on_click
        self.showMessage(title, text, make_icon(), 10000)

    def _message_clicked(self) -> None:
        if self._on_message_click is not None:
            self._on_message_click()

    def _on_activated(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        if reason == QSystemTrayIcon.ActivationReason.Trigger:
            self._overlay.toggle()

    def _update_label(self, visible: bool) -> None:
        self.toggle_action.setText("Ocultar overlay" if visible else "Mostrar overlay")
