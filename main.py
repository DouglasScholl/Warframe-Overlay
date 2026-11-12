"""Ponto de entrada do WF Overlay.

Abre a janela do overlay sobre o jogo e o ícone na bandeja. As fontes de dados
(tela, EE.log, APIs) ainda não estão ligadas: os painéis ficam vazios.

Uso:
    python main.py          acompanha a janela do jogo
    python main.py --demo   sem o jogo: cobre o monitor principal com dados de exemplo
"""

from __future__ import annotations

import signal
import sys

from PySide6.QtWidgets import QApplication, QSystemTrayIcon

from config import DEFAULT_CONFIG, Config
from core.drops import Drop
from core.game_window import Rect, find_game_rect, to_logical
from core.market import ItemPrice
from core.riven import RivenGrade
from core.worldstate import BaroStatus, WorldCycle
from ui.overlay import OverlayWindow
from ui.signals import OverlaySignals
from ui.tracker import GameWindowTracker, qt_screens
from ui.tray import TrayIcon


def locate_game(config: Config) -> Rect | None:
    """Geometria da janela do jogo em coordenadas do Qt, ou None."""
    rect = find_game_rect(config.game_window_title)
    return to_logical(rect, qt_screens()) if rect else None


def locate_primary_screen() -> Rect:
    geo = QApplication.primaryScreen().geometry()
    return Rect(geo.x(), geo.y(), geo.width(), geo.height())


def emit_demo_data(signals: OverlaySignals) -> None:
    """Dados inventados, só para ver os painéis sem o jogo."""
    signals.riven_changed.emit(RivenGrade("(demo) nota do roll aparece aqui"))
    signals.price_changed.emit(ItemPrice("(demo) Item", 15))
    signals.drops_changed.emit("(demo) Missão", [Drop("(demo) Item A", 0.25), Drop("(demo) Item B", 0.05)])
    signals.cycles_changed.emit([WorldCycle("(demo) Ciclo", "estado", "00:00")])
    signals.baro_changed.emit(BaroStatus(False, "(demo) Relay", "00:00"))


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    demo = "--demo" in args
    config = DEFAULT_CONFIG

    app = QApplication(sys.argv[:1])
    app.setQuitOnLastWindowClosed(False)
    signal.signal(signal.SIGINT, signal.SIG_DFL)  # Ctrl+C no terminal encerra

    signals = OverlaySignals()
    overlay = OverlayWindow()
    overlay.connect_signals(signals)

    locate = locate_primary_screen if demo else (lambda: locate_game(config))
    tracker = GameWindowTracker(locate, config.window_poll_ms)
    tracker.rect_changed.connect(overlay.set_game_rect)

    tray = TrayIcon(overlay)
    if QSystemTrayIcon.isSystemTrayAvailable():
        tray.show()
    else:
        print("Bandeja do sistema indisponível: feche com Ctrl+C no terminal.")

    if demo:
        emit_demo_data(signals)
    tracker.start()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
