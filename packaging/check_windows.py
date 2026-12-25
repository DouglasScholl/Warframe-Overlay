"""Que janelas o overlay deixa na tela? Roda o programa de verdade no Windows, sem o jogo.

Abre e fecha cada coisa e, depois de cada passo, lista as janelas visíveis do processo.
Só para o GitHub Actions: grava em pasta temporária e fecha sozinho.
"""

from __future__ import annotations

import ctypes
import os
import subprocess
import sys
import tempfile
from ctypes import wintypes
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
OUT = ROOT / "janelas"
OUT.mkdir(exist_ok=True)

GAME = """
import tkinter, sys
w = tkinter.Tk(); w.title("Warframe"); w.geometry("900x600+40+40")
w.after(6000, w.iconify); w.after(16000, w.destroy); w.mainloop()
"""


def windows() -> list[dict]:
    user32, dwm = ctypes.windll.user32, ctypes.windll.dwmapi
    user32.GetWindowLongPtrW.restype = ctypes.c_ssize_t
    user32.GetWindowLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int]
    found: list[dict] = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def each(hwnd, _):
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if pid.value == os.getpid():
            name, title, rect, frame = ctypes.create_unicode_buffer(200), ctypes.create_unicode_buffer(200), wintypes.RECT(), wintypes.RECT()
            cloaked, affinity, corner = wintypes.DWORD(), wintypes.DWORD(), wintypes.DWORD()
            user32.GetClassNameW(hwnd, name, 200)
            user32.GetWindowTextW(hwnd, title, 200)
            user32.GetWindowRect(hwnd, ctypes.byref(rect))
            dwm.DwmGetWindowAttribute(wintypes.HWND(hwnd), 9, ctypes.byref(frame), ctypes.sizeof(frame))
            dwm.DwmGetWindowAttribute(wintypes.HWND(hwnd), 14, ctypes.byref(cloaked), 4)
            user32.GetWindowDisplayAffinity(wintypes.HWND(hwnd), ctypes.byref(affinity))
            found.append(dict(
                hwnd=int(hwnd), cls=name.value, title=title.value, visible=bool(user32.IsWindowVisible(hwnd)),
                rect=(rect.left, rect.top, rect.right - rect.left, rect.bottom - rect.top),
                frame=(frame.left, frame.top, frame.right - frame.left, frame.bottom - frame.top),
                style=hex(user32.GetWindowLongPtrW(hwnd, -16) & 0xFFFFFFFF), ex=hex(user32.GetWindowLongPtrW(hwnd, -20) & 0xFFFFFFFF),
                cloaked=cloaked.value, affinity=affinity.value,
            ))
        return True

    user32.EnumWindows(each, 0)
    return found


def main() -> None:
    home = tempfile.mkdtemp()
    os.environ["LOCALAPPDATA"] = home
    hide = "--mostrar" not in sys.argv
    sys.argv = ["main.py"]
    from PySide6.QtCore import QEvent, QObject, QPoint, QTimer
    from PySide6.QtWidgets import QApplication, QComboBox, QMenu, QWidget

    import main as overlay_main
    from core.settings import UserSettings, default_settings_path, save_settings

    save_settings(UserSettings(hide_from_capture=hide), default_settings_path())

    class Spy(QObject):
        def eventFilter(self, o, e):  # noqa: N802
            if e.type() in (QEvent.Type.Show, QEvent.Type.Hide, QEvent.Type.WinIdChange) and isinstance(o, QWidget) and o.isWindow():
                print("   ", e.type().name, type(o).__name__, repr(o.windowTitle()), o.width(), o.height(), hex(int(o.windowFlags().value)), flush=True)
            return False

    spy, original, step = Spy(), QApplication.exec, [0]

    def snap(name: str) -> None:
        widgets = {int(w.internalWinId()): w for w in QApplication.topLevelWidgets() if w.internalWinId()}
        print(f"== {name}", flush=True)
        for w in windows():
            mine = widgets.get(w["hwnd"])
            if w["visible"] or mine is not None:
                print(("  VISIVEL " if w["visible"] else "  oculta  "), type(mine).__name__ if mine else "-", w, flush=True)
        try:
            import mss
            import mss.tools
            with mss.mss() as grabber:
                shot = grabber.grab(grabber.monitors[1])
                mss.tools.to_png(shot.rgb, shot.size, output=str(OUT / f"{'oculto' if hide else 'visivel'}_{step[0]:02d}_{name}.png"))
        except Exception as exc:
            print("   sem print:", exc)
        step[0] += 1

    def run(*_):
        app = QApplication.instance()
        app.installEventFilter(spy)
        print("qt", app.style().objectName(), app.primaryScreen().geometry(), app.primaryScreen().devicePixelRatio(), sys.getwindowsversion())
        at = [0]

        def later(ms, call, *args):
            at[0] += ms
            QTimer.singleShot(at[0], lambda: call(*args))

        def top(kind):
            return [w for w in QApplication.topLevelWidgets() if type(w).__name__ == kind]

        later(9000, snap, "parado")
        later(100, lambda: subprocess.Popen([sys.executable, "-c", GAME]))
        later(4000, snap, "jogo_aberto")
        later(5000, snap, "jogo_minimizado")
        menu = lambda: next(w for w in QApplication.topLevelWidgets() if isinstance(w, QMenu) and len(w.actions()) > 5)
        later(200, lambda: menu().popup(QPoint(600, 100)))
        later(1200, snap, "menu_aberto")
        later(100, lambda: menu().hide())
        later(1500, snap, "menu_fechado")
        for kind in ("SettingsWindow", "FissuresWindow", "TodayWindow", "HealthWindow", "BuffEditorWindow", "MissionWindow"):
            later(200, lambda k=kind: top(k)[0].show())
            later(1200, snap, f"{kind}_aberta")
            if kind == "SettingsWindow":
                later(100, lambda: top(kind := "SettingsWindow")[0].resolution.showPopup())
                later(1200, snap, "lista_aberta")
                later(100, lambda: top("SettingsWindow")[0].resolution.hidePopup())
                later(1500, snap, "lista_fechada")
                later(100, lambda: top("SettingsWindow")[0].saved.emit(UserSettings(hide_from_capture=hide)))
                later(1500, snap, "salvo")
            later(100, lambda k=kind: top(k)[0].hide())
            later(1500, snap, f"{kind}_fechada")
        later(500, app.quit)
        return original()

    QApplication.exec = run
    overlay_main.main()


main()
