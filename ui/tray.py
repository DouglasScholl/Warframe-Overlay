"""Ícone na bandeja do sistema: mostrar/ocultar o overlay e sair."""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import QObject, QRectF, Qt, Signal
from PySide6.QtGui import (
    QAction,
    QColor,
    QFont,
    QIcon,
    QImage,
    QLinearGradient,
    QPainter,
    QPen,
    QPixmap,
)
from PySide6.QtWidgets import QApplication, QMenu, QSystemTrayIcon

from ui.overlay import OverlayWindow


ICON_SIZES = (16, 24, 32, 48, 64, 128, 256)


def icon_image(size: int) -> QImage:
    """O "WF" dourado em fundo escuro, desenhado em código no tamanho pedido."""
    image = QImage(size, size, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setRenderHint(QPainter.RenderHint.TextAntialiasing)
    k = size / 64
    gradient = QLinearGradient(0, 0, 0, size)
    gradient.setColorAt(0, QColor(22, 34, 56))
    gradient.setColorAt(1, QColor(8, 12, 20))
    painter.setBrush(gradient)
    pen = QPen(QColor(212, 179, 106))
    pen.setWidthF(max(1.0, 2.5 * k))
    painter.setPen(pen)
    painter.drawRoundedRect(QRectF(3 * k, 3 * k, 58 * k, 58 * k), 12 * k, 12 * k)
    font = QFont()
    font.setPixelSize(max(7, round(27 * k)))
    font.setBold(True)
    painter.setFont(font)
    painter.setPen(QColor(232, 202, 128))
    painter.drawText(QRectF(0, 0, size, size), Qt.AlignmentFlag.AlignCenter, "WF")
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
    update_requested = Signal()

    def __init__(self, overlay: OverlayWindow, parent: QObject | None = None) -> None:
        super().__init__(make_icon(), parent)
        self._overlay = overlay
        self.setToolTip("WF Overlay")

        self._menu = QMenu()
        self.toggle_action = QAction(self._menu)
        self.toggle_action.triggered.connect(overlay.toggle)
        self._menu.addAction(self.toggle_action)
        self.pick_mission_action = QAction("Escolher missão…", self._menu)
        self.pick_mission_action.triggered.connect(self.pick_mission_requested)
        self._menu.addAction(self.pick_mission_action)
        self.settings_action = QAction("Configurações…", self._menu)
        self.settings_action.triggered.connect(self.settings_requested)
        self._menu.addAction(self.settings_action)
        self.buffs_action = QAction("Buffs…", self._menu)
        self.buffs_action.triggered.connect(self.buffs_requested)
        self._menu.addAction(self.buffs_action)
        self.calibration_action = QAction("Calibrar leitura da tela…", self._menu)
        self.calibration_action.triggered.connect(self.calibration_requested)
        self._menu.addAction(self.calibration_action)
        self.diagnostic_action = QAction("Salvar diagnóstico do HUD", self._menu)
        self.diagnostic_action.triggered.connect(self.diagnostic_requested)
        self._menu.addAction(self.diagnostic_action)
        self.update_action = QAction(self._menu)
        self.update_action.triggered.connect(self.update_requested)
        self.offer_update("")
        self._menu.addAction(self.update_action)
        self._menu.addSeparator()
        self.quit_action = QAction("Sair", self._menu)
        self.quit_action.triggered.connect(QApplication.quit)
        self._menu.addAction(self.quit_action)
        self.setContextMenu(self._menu)

        self._on_message_click: Callable[[], None] | None = None
        self.messageClicked.connect(self._message_clicked)
        self.activated.connect(self._on_activated)
        overlay.user_visible_changed.connect(self._update_label)
        self._update_label(overlay.user_visible())

    def offer_update(self, version: str) -> None:
        """Com uma versão, o item do menu a anuncia; com "", volta a ser a busca."""
        self.update_action.setText(
            f"Atualizar para v{version}…" if version else "Procurar atualizações…"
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
