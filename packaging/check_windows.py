"""Receita do dono: escolher uma resolução, voltar para Automática e salvar. Compara antes e depois."""
import base64
import ctypes
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "packaging")]
os.environ["LOCALAPPDATA"] = tempfile.mkdtemp()
import cv2
import numpy as np
from PIL import ImageGrab
from PySide6.QtCore import QEventLoop, Qt, QTimer
from PySide6.QtWidgets import QApplication, QWidget

import capture_antigo
import ui.capture
from core.settings import UserSettings
from ui.settings import SettingsWindow

app = QApplication([])
user32 = ctypes.windll.user32


def wait(ms):
    loop = QEventLoop()
    QTimer.singleShot(ms, loop.quit)
    loop.exec()


def shots():
    out = {}
    out["pil"] = np.array(ImageGrab.grab().convert("RGB"))
    try:
        import dxcam
        camera = shots.camera = getattr(shots, "camera", None) or dxcam.create()
        frame = None
        for _ in range(10):
            frame = camera.grab()
            if frame is not None:
                break
            wait(50)
        if frame is not None:
            shots.last = frame
        out["dxgi"] = getattr(shots, "last", None)
    except Exception as exc:
        out["dxgi"] = None
        print("   dxgi:", repr(exc)[:150])
    return out


def state(widget):
    handle, value = ctypes.c_void_p(int(widget.internalWinId())), ctypes.c_uint32()
    user32.GetWindowDisplayAffinity(handle, ctypes.byref(value))
    return f"visivel={bool(user32.IsWindowVisible(handle))} afinidade={value.value}"


def recipe(name, module):
    print(f"== {name}", flush=True)
    shield = module.CaptureShield(app, True)
    window = SettingsWindow(UserSettings(), lambda *a: None)
    window.saved.connect(lambda new: shield.set_hide(new.hide_from_capture))
    before = shots()
    window.open()
    wait(400)
    pick = window.resolution
    for choice in (3, 0):
        pick.showPopup()
        wait(500)
        pick.setCurrentIndex(choice)
        pick.hidePopup()
        wait(400)
    popup = pick.view().window()
    print("  lista fechada:", popup.size().toTuple(), state(popup), flush=True)
    window._save() if hasattr(window, "_save") else window.saved.emit(UserSettings())
    window.hide()
    wait(1500)
    print("  depois de salvar:", state(popup), flush=True)
    after = shots()
    for how, old in before.items():
        new = after[how]
        if old is None or new is None:
            print(f"  {how}: sem imagem")
            continue
        changed = np.abs(new.astype(int) - old).max(axis=2) > 6
        changed[-60:] = False  # relógio
        ys, xs = np.nonzero(changed)
        where = f"MUDOU x={xs.min()} y={ys.min()} {xs.max() - xs.min() + 1}x{ys.max() - ys.min() + 1} {changed.sum()} px" if len(xs) else "tela igual"
        print(f"  {how}: {where} (media {old.mean():.0f})", flush=True)
    popup_id = int(popup.internalWinId())
    app.removeEventFilter(shield)
    window.deleteLater()
    wait(500)


back = QWidget(None, Qt.WindowType.FramelessWindowHint)
back.setStyleSheet("background: white")
back.setGeometry(app.primaryScreen().geometry())
back.show()
wait(1200)
recipe("antigo", capture_antigo)
recipe("novo", ui.capture)
recipe("antigo de novo", capture_antigo)
recipe("novo de novo", ui.capture)
