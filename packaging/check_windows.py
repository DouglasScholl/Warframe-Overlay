"""O overlay deixa alguma moldura vazia na tela? Compara prints da tela antes e depois de cada passo."""

from __future__ import annotations

import base64
import ctypes
import os
import sys
import tempfile
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ["LOCALAPPDATA"] = tempfile.mkdtemp()

import mss  # noqa: E402
from PySide6.QtCore import QEventLoop, Qt, QTimer  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from core.settings import UserSettings  # noqa: E402
from ui.capture import CaptureShield  # noqa: E402
from ui.settings import SettingsWindow  # noqa: E402

app = QApplication([])
affinity = ctypes.windll.user32.GetWindowDisplayAffinity


def wait(ms: int) -> None:
    loop = QEventLoop()
    QTimer.singleShot(ms, loop.quit)
    loop.exec()


def screen() -> np.ndarray:
    with mss.mss() as grabber:
        return np.array(grabber.grab(grabber.monitors[1]))[:700, :, :3]


def compare(name: str, base: np.ndarray, show: bool = True) -> bool:
    now = screen()
    changed = np.abs(now.astype(int) - base).max(axis=2) > 6
    if not changed.any():
        print(f"  {name}: tela igual", flush=True)
        return False
    ys, xs = np.nonzero(changed)
    x0, y0, x1, y1 = xs.min(), ys.min(), xs.max() + 1, ys.max() + 1
    print(f"  {name}: MUDOU em x={x0} y={y0} {x1 - x0}x{y1 - y0}, {int(changed.sum())} px", flush=True)
    if show:
        ok, png = cv2.imencode(".png", now[max(0, y0 - 12):y1 + 12, max(0, x0 - 12):x1 + 12])
        print("PNG", name.replace(" ", "_"), base64.b64encode(png.tobytes()).decode(), flush=True)
    return True


def handle(widget) -> str:
    wid, value = widget.internalWinId(), ctypes.c_uint32()
    if not wid:
        return "sem janela"
    affinity(ctypes.c_void_p(int(wid)), ctypes.byref(value))
    return f"visivel={bool(ctypes.windll.user32.IsWindowVisible(ctypes.c_void_p(int(wid))))} afinidade={value.value}"


def scenario(title: str, hide: bool, animate: bool, save: bool) -> None:
    print(f"== {title}: esconder={hide} animar={animate} salvar={save}", flush=True)
    app.setEffectEnabled(Qt.UIEffect.UI_AnimateCombo, animate)
    shield = CaptureShield(app, hide)
    window = SettingsWindow(UserSettings(), lambda *a: None)
    base = screen()
    window.open()
    window.move(40, 0)
    wait(700)
    window.resolution.showPopup()
    wait(900)
    popup = window.resolution.view().window()
    print("  lista aberta:", popup.size().toTuple(), handle(popup), flush=True)
    window.resolution.hidePopup()
    wait(700)
    print("  lista fechada:", handle(popup), flush=True)
    window.hide()
    wait(700)
    compare(f"{title} fechada", base)
    if save:
        shield.set_hide(hide)
        wait(700)
        print("  salvo:", handle(popup), flush=True)
        compare(f"{title} salva", base)
        wait(3000)
        compare(f"{title} salva 3s", base, show=False)
    app.removeEventFilter(shield)
    popup.close()
    window.deleteLater()
    wait(600)
    compare(f"{title} destruida", base, show=False)


wait(1500)
print("qt", app.style().objectName(), app.primaryScreen().geometry(), app.isEffectEnabled(Qt.UIEffect.UI_AnimateCombo))
scenario("A", hide=True, animate=True, save=True)
scenario("B", hide=True, animate=False, save=True)
scenario("C", hide=False, animate=True, save=True)
scenario("D", hide=False, animate=False, save=False)
