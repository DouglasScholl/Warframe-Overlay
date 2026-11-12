"""Ícone na bandeja do sistema: mostrar/ocultar o overlay e sair."""

from __future__ import annotations

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtGui import QAction, QColor, QFont, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import QApplication, QMenu, QSystemTrayIcon

from ui.overlay import OverlayWindow


def make_icon() -> QIcon:
    """Ícone desenhado em código, para não depender de arquivo de imagem."""
    pixmap = QPixmap(64, 64)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setBrush(QColor(10, 14, 20))
    painter.setPen(QColor(212, 179, 106))
    painter.drawRoundedRect(4, 4, 56, 56, 12, 12)
    font = QFont()
    font.setPixelSize(26)
    font.setBold(True)
    painter.setFont(font)
    painter.drawText(pixmap.rect(), Qt.AlignmentFlag.AlignCenter, "WF")
    painter.end()
    return QIcon(pixmap)


class TrayIcon(QSystemTrayIcon):
    """Clique no ícone alterna o overlay; o menu escolhe a missão e sai."""

    pick_mission_requested = Signal()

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
        self._menu.addSeparator()
        self.quit_action = QAction("Sair", self._menu)
        self.quit_action.triggered.connect(QApplication.quit)
        self._menu.addAction(self.quit_action)
        self.setContextMenu(self._menu)

        self.activated.connect(self._on_activated)
        overlay.user_visible_changed.connect(self._update_label)
        self._update_label(overlay.user_visible())

    def _on_activated(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        if reason == QSystemTrayIcon.ActivationReason.Trigger:
            self._overlay.toggle()

    def _update_label(self, visible: bool) -> None:
        self.toggle_action.setText("Ocultar overlay" if visible else "Mostrar overlay")
