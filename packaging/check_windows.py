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
from PySide6.QtWidgets import QApplication, QWidget  # noqa: E402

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


def dwm(widget) -> str:
    """Sombra e cantos são do Windows? Sem composição com GPU eles podem nem existir."""
    lib, hwnd = ctypes.windll.dwmapi, ctypes.c_void_p(int(widget.internalWinId()))
    out = []
    for name, key in (("nc", 1), ("cloaked", 14), ("corner", 33), ("border", 34), ("backdrop", 38)):
        value = ctypes.c_uint32(0xDEAD)
        code = lib.DwmGetWindowAttribute(hwnd, key, ctypes.byref(value), 4)
        out.append(f"{name}={value.value if code == 0 else hex(code & 0xFFFFFFFF)}")
    return " ".join(out)


def scenario(title: str, hide: bool, resave: int = 1) -> None:
    print(f"== {title}: esconder={hide}", flush=True)
    shield = CaptureShield(app, hide)
    window = SettingsWindow(UserSettings(), lambda *a: None)
    window.open()
    window.move(40, 0)
    wait(500)
    base = screen()
    window.resolution.showPopup()
    wait(900)
    popup = window.resolution.view().window()
    print("  aberta:", popup.geometry().getRect(), handle(popup), dwm(popup), flush=True)
    compare(f"{title} lista aberta", base)
    for n in range(resave):
        shield.set_hide(not hide)  # com a lista aberta, tira e põe
        wait(300)
        shield.set_hide(hide)
        wait(300)
        print("  trocou:", handle(popup), flush=True)
        compare(f"{title} trocou", base, show=False)
    window.resolution.hidePopup()
    wait(500)
    compare(f"{title} fechada", base, show=False)
    shield.set_hide(hide)
    wait(500)
    print("  salva:", handle(popup), flush=True)
    compare(f"{title} salva", base)
    window.hide()
    app.removeEventFilter(shield)
    window.deleteLater()
    wait(400)


# Fundo branco e parado atrás de tudo, para a sombra aparecer no print.
back = QWidget(None, Qt.WindowType.FramelessWindowHint)
back.setStyleSheet("background: white")
back.setGeometry(app.primaryScreen().geometry())
back.show()
wait(1500)
flag = ctypes.c_int()
ctypes.windll.user32.SystemParametersInfoW(0x1024, 0, ctypes.byref(flag), 0)  # SPI_GETDROPSHADOW
print("sombra de menu ligada:", flag.value, " sessão remota:", ctypes.windll.user32.GetSystemMetrics(0x1000), flush=True)
ctypes.windll.user32.SystemParametersInfoW(0x1025, 0, ctypes.c_void_p(1), 0)  # SPI_SETDROPSHADOW
ctypes.windll.user32.SystemParametersInfoW(0x1005, 0, ctypes.c_void_p(1), 0)  # SPI_SETCOMBOBOXANIMATION
for anim in (True, False):
    app.setEffectEnabled(Qt.UIEffect.UI_AnimateCombo, anim)
    scenario(f"mostra anim={anim}", hide=False)
    scenario(f"esconde anim={anim}", hide=True)
