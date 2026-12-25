"""Abre as Configurações com a lista de resolução aberta e o mouse em cima, para testar o quem.ps1."""
import ctypes
import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ["LOCALAPPDATA"] = tempfile.mkdtemp()
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication

from core.settings import UserSettings
from ui.settings import SettingsWindow

app = QApplication([])
window = SettingsWindow(UserSettings(), lambda *a: None)
window.open()
window.resolution.showPopup()
center = window.resolution.view().window().geometry().center()
QTimer.singleShot(800, lambda: ctypes.windll.user32.SetCursorPos(center.x(), center.y()))
QTimer.singleShot(40000, app.quit)
app.exec()
