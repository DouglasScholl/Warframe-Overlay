"""Mede no Windows toda janela que o overlay abre: tamanho, estilo e a moldura que o DWM dá a ela."""

from __future__ import annotations

import ctypes
import os
import sys
import tempfile
from ctypes import wintypes
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ["LOCALAPPDATA"] = tempfile.mkdtemp()
K = float(sys.argv[1])

from PySide6.QtCore import QEvent, QEventLoop, QObject, QPoint, Qt, QTimer  # noqa: E402
from PySide6.QtWidgets import QApplication, QComboBox, QLineEdit, QToolTip, QWidget  # noqa: E402

import ui.theme  # noqa: E402

ui.theme.window_scale = lambda: K

import main as overlay_main  # noqa: E402
from core.settings import UserSettings, default_settings_path, save_settings  # noqa: E402

for name, module in list(sys.modules.items()):
    if name.startswith("ui.") and hasattr(module, "window_scale"):
        module.window_scale = lambda: K
save_settings(UserSettings(), default_settings_path())
user32, dwm = ctypes.windll.user32, ctypes.windll.dwmapi


def wait(ms: int) -> None:
    loop = QEventLoop()
    QTimer.singleShot(ms, loop.quit)
    loop.exec()


def info(hwnd: int) -> str:
    handle, out = ctypes.c_void_p(hwnd), []
    for name, key in (("corner", 33), ("espessura", 37), ("cloaked", 14)):
        value = ctypes.c_uint32()
        code = dwm.DwmGetWindowAttribute(handle, key, ctypes.byref(value), 4)
        out.append(f"{name}={value.value if code == 0 else 'erro'}")
    cls = ctypes.create_unicode_buffer(100)
    user32.GetClassNameW(handle, cls, 100)
    return f"{cls.value} {' '.join(out)}"


def visible() -> dict[int, str]:
    found: dict[int, str] = {}

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def each(hwnd, _):
        pid, rect = wintypes.DWORD(), wintypes.RECT()
        user32.GetWindowThreadProcessId(wintypes.HWND(hwnd), ctypes.byref(pid))
        if pid.value == os.getpid() and user32.IsWindowVisible(wintypes.HWND(hwnd)):
            user32.GetWindowRect(wintypes.HWND(hwnd), ctypes.byref(rect))
            found[hwnd] = f"{rect.right - rect.left}x{rect.bottom - rect.top}"
        return True

    user32.EnumWindows(each, 0)
    return found


def show(name: str, before: dict[int, str]) -> None:
    for hwnd, size in visible().items():
        if hwnd not in before:
            print(f"  {name}: {size} {info(hwnd)}", flush=True)


def run(*_) -> int:
    app = QApplication.instance()
    for effect in ("UI_AnimateMenu", "UI_FadeMenu", "UI_AnimateCombo", "UI_AnimateTooltip", "UI_FadeTooltip"):
        app.setEffectEnabled(getattr(Qt.UIEffect, effect), True)
    print(f"== k={K} estilo={app.style().objectName()} tela={app.primaryScreen().geometry().size().toTuple()}", flush=True)
    wait(2000)
    start = visible()
    print("  paradas:", start, flush=True)
    tray = next(w for w in app.topLevelWidgets() if type(w).__name__ == "QMenu" and len(w.actions()) > 5)
    tray.popup(QPoint(300, 60))
    wait(500)
    show("menu da bandeja", start)
    tray.hide()
    wait(500)
    show("SOBROU do menu", start)
    windows = [w for w in app.topLevelWidgets() if type(w).__name__.endswith("Window") and type(w).__name__ != "OverlayWindow"]
    for window in windows:
        kind = type(window).__name__
        window.show()
        wait(250)
        show(kind, start)
        mine = visible()
        seen = set()
        for box in window.findChildren(QComboBox):
            if box.isVisible() and box.count() not in seen:
                seen.add(box.count())
                box.showPopup()
                wait(400)
                show(f"{kind} lista de {box.count()}", mine)
                box.hidePopup()
                wait(300)
                show(f"SOBROU da lista de {box.count()}", mine)
        for edit in window.findChildren(QLineEdit)[:1]:
            menu = edit.createStandardContextMenu()
            menu.popup(QPoint(200, 60))
            wait(400)
            show(f"{kind} botão direito no texto", mine)
            menu.hide()
            wait(200)
        QToolTip.showText(QPoint(100, 100), "Para nomes lidos errado ou que não são buffs: não aparecem mais aqui", window)
        wait(300)
        show(f"{kind} dica", mine)
        QToolTip.hideText()
        wait(400)
        window.hide()
        wait(200)
        show(f"SOBROU de {kind}", start)
    app.quit()
    return 0


QApplication.exec = run
overlay_main.main()
