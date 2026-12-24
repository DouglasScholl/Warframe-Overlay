"""Atualização: a janela que pergunta e o controlador que liga tudo.

Um caminho só para o jogador: menu da bandeja (ou clique no aviso) -> consulta
na hora -> "Atualizar agora?" -> download com progresso -> instala e reabre. A
rede e o instalador ficam em core/updater.py, em threads próprias.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import QObject, Qt, QUrl, Signal
from PySide6.QtGui import QCloseEvent, QDesktopServices, QGuiApplication, QKeyEvent
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from core import updater
from core.updater import InstallKind, Update, UpdateState
from ui.settings import SETTINGS_STYLE
from ui.style import GOLD, icon_pixmap
from ui.tray import TrayIcon

log = logging.getLogger(__name__)

WIDTH = 400
UPDATE_STYLE = SETTINGS_STYLE + f"""
QPushButton#plain {{
    color: #c8d4e6; background: transparent; border: 1px solid #3a4a66;
    border-radius: 4px; padding: 5px 14px;
}}
QPushButton#plain:hover {{ border-color: {GOLD}; }}
QProgressBar {{
    background: #0b1424; border: 1px solid #3a4a66; border-radius: 4px;
    color: #ffffff; text-align: center; font-size: 11px; min-height: 16px;
}}
QProgressBar::chunk {{ background: #7a6535; border-radius: 3px; }}
"""


class UpdateWindow(QWidget):
    """Só exibe. `accepted` = botão principal; `dismissed` = fechou ou desistiu."""

    accepted = Signal()
    dismissed = Signal()
    notes_requested = Signal()

    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("WF Overlay - atualização")
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setStyleSheet(UPDATE_STYLE)
        self.setFixedWidth(WIDTH)

        card = QFrame()
        card.setObjectName("tradeCard")
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(card)
        layout = QVBoxLayout(card)
        layout.setContentsMargins(16, 10, 16, 14)
        layout.setSpacing(10)

        badge = QLabel()
        badge.setPixmap(icon_pixmap("gear"))
        title = QLabel("ATUALIZAÇÃO")
        title.setObjectName("panelTitle")
        close = QPushButton("✕")
        close.setObjectName("close")
        close.setCursor(Qt.CursorShape.PointingHandCursor)
        close.clicked.connect(self._dismiss)
        header = QHBoxLayout()
        header.addWidget(badge)
        header.addWidget(title)
        header.addStretch(1)
        header.addWidget(close)
        layout.addLayout(header)

        self.text = QLabel()
        self.text.setTextFormat(Qt.TextFormat.PlainText)
        self.text.setWordWrap(True)
        layout.addWidget(self.text)
        self.progress = QProgressBar()
        layout.addWidget(self.progress)

        self.notes_button = self._button("O que mudou", "plain", self.notes_requested.emit)
        self.dismiss_button = self._button("Fechar", "plain", self._dismiss)
        self.accept_button = self._button("Atualizar agora", "save", self.accepted.emit)
        footer = QHBoxLayout()
        footer.addWidget(self.notes_button)
        footer.addStretch(1)
        footer.addWidget(self.dismiss_button)
        footer.addWidget(self.accept_button)
        layout.addLayout(footer)

    def _button(self, text: str, style: str, on_click: Callable[[], None]) -> QPushButton:
        button = QPushButton(text)
        button.setObjectName(style)
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        button.clicked.connect(lambda: on_click())
        return button

    def show_state(
        self,
        text: str,
        accept: str = "",
        dismiss: str = "Fechar",
        notes: bool = False,
        progress: int | None = None,
    ) -> None:
        """accept vazio esconde o botão principal; progress None esconde a barra."""
        self.text.setText(text)
        self.accept_button.setText(accept)
        self.accept_button.setVisible(bool(accept))
        self.dismiss_button.setText(dismiss)
        self.notes_button.setVisible(notes)
        self.progress.setVisible(progress is not None)
        self.progress.setValue(progress or 0)
        self.adjustSize()

    def open(self) -> None:
        if not self.isVisible():
            screen = QGuiApplication.primaryScreen().availableGeometry()
            self.move(screen.x() + (screen.width() - WIDTH) // 2, screen.y() + screen.height() // 3)
        self.show()
        self.raise_()
        self.activateWindow()

    def _dismiss(self) -> None:
        self.hide()
        self.dismissed.emit()

    def closeEvent(self, event: QCloseEvent) -> None:  # noqa: N802 (nome do Qt)
        self.dismissed.emit()
        super().closeEvent(event)

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802 (nome do Qt)
        if event.key() == Qt.Key.Key_Escape:
            self._dismiss()
        else:
            super().keyPressEvent(event)


class UpdateController(QObject):
    """Junta consulta, pergunta, download e instalação. Vive na thread da interface."""

    # As threads do core emitem; o Qt entrega na thread da interface.
    _checked = Signal(object, str)  # Update | None, erro
    _progress = Signal(int)
    _downloaded = Signal(object, str)  # Path | None, erro ("" = cancelado)

    def __init__(
        self,
        repo: str,
        version: str,
        kind: InstallKind,
        folder: Path,
        tray: TrayIcon,
        quit_app: Callable[[], None],
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self._repo, self._version, self._kind = repo, version, kind
        self._downloads = folder / "updates"
        self._state = UpdateState(folder / updater.STATE_FILE)
        self._tray, self._quit = tray, quit_app
        self._checking = False
        self._asked = False  # o jogador pediu: o resultado vai para a janela
        self._update: Update | None = None
        self._downloader: updater.UpdateDownloader | None = None
        self._cancelled = False
        self._installing = False

        self.window = UpdateWindow()
        self.window.accepted.connect(self._accept)
        self.window.dismissed.connect(self._dismiss)
        self.window.notes_requested.connect(self._open_page)
        self._checked.connect(self._on_checked)
        self._progress.connect(self._on_progress)
        self._downloaded.connect(self._on_downloaded)

    def start(self, automatic: bool) -> None:
        """Ao abrir: conta como foi a última instalação e, se ligado, procura versão nova."""
        if self._kind is InstallKind.SOURCE:
            return
        updater.clean_downloads(self._downloads)
        result = self._state.take_result(self._version)
        if result:
            self._tray.notify(result)
        if not automatic:
            return
        if self._state.due(time.time()):
            self._check()
            return
        known = self._state.available(self._version)
        if known:
            self._offer(known, notify=not result)

    def check_now(self) -> None:
        """Menu da bandeja ou clique no aviso: consulta na hora e responde na janela."""
        if self._downloader is None and not self._installing:
            if self._kind is InstallKind.SOURCE:
                self.window.show_state("Rodando do código-fonte: atualize pelo git.")
            else:
                self._asked = True
                self.window.show_state("Procurando versão nova…")
                self._check()
        self.window.open()

    def _check(self) -> None:
        if self._checking:
            return
        self._checking = True
        updater.UpdateChecker(self._repo, self._version, self._state, self._checked.emit).start()

    def _on_checked(self, update: Update | None, error: str) -> None:
        self._checking = False
        asked, self._asked = self._asked, False
        if not error:
            self._update = update
            if update:
                self._offer(update.version, notify=not asked)
            else:
                self._tray.offer_update("")
        if not asked:
            return
        if error:
            self.window.show_state(f"Não foi possível verificar: {error}.", accept="Tentar de novo")
            self._update = None
        elif update is None:
            self.window.show_state(f"Você já está na versão mais nova (v{self._version}).")
        else:
            self._ask(update)

    def _offer(self, version: str, notify: bool) -> None:
        self._tray.offer_update(version)
        if notify:
            self._tray.notify(
                f"A v{version} está disponível (você usa a v{self._version}). Clique aqui para atualizar.",
                "WF Overlay: versão nova",
                self.check_now,
            )

    def _ask(self, update: Update) -> None:
        intro = f"A v{update.version} está disponível (você usa a v{self._version})."
        notes = bool(update.page_url)
        if self._kind is InstallKind.PORTABLE:
            self.window.show_state(
                f"{intro}\nA versão portátil não se atualiza sozinha: baixe o novo .zip e"
                " extraia no lugar deste. Suas preferências ficam guardadas.",
                accept="Abrir a página" if notes else "",
            )
            return
        size = round(update.size / 1_000_000)
        self.window.show_state(
            f"{intro}\nQuer atualizar agora? São {size} MB. O overlay fecha, instala e abre de novo"
            " sozinho; o jogo pode continuar aberto.",
            accept="Atualizar agora",
            dismiss="Depois",
            notes=notes,
        )

    def _accept(self) -> None:
        """Botão principal, conforme o que a janela está mostrando."""
        if self._downloader is not None or self._installing or self._checking:
            return
        if self._update is None:  # "Tentar de novo" depois de uma consulta que falhou
            self.check_now()
        elif self._kind is InstallKind.PORTABLE:
            self._open_page()
            self.window.hide()
        else:
            self._cancelled = False
            self._downloader = updater.UpdateDownloader(
                self._update, self._downloads, self._progress.emit, self._downloaded.emit
            )
            self._on_progress(0)
            self._downloader.start()

    def _dismiss(self) -> None:
        self._asked = False
        if self._downloader is not None:
            self._cancelled = True
            self._downloader.cancel()

    def _open_page(self) -> None:
        if self._update is not None and self._update.page_url:
            QDesktopServices.openUrl(QUrl(self._update.page_url))

    def _on_progress(self, percent: int) -> None:
        if self._downloader is not None and self._update is not None:
            self.window.show_state(
                f"Baixando a v{self._update.version}…", dismiss="Cancelar", progress=percent
            )

    def _on_downloaded(self, path: Path | None, error: str) -> None:
        self._downloader = None
        if self._cancelled:  # vale mesmo se o download acabou no instante do clique
            self._ask(self._update)  # a janela está fechada; se reabrir, pergunta de novo
            return
        if path is None:
            self._failed(error)
            return
        self._installing = True
        self._state.mark_installing(self._update.version)
        try:
            updater.run_installer(path)
        except OSError as exc:
            log.exception("não abriu o instalador")
            self._installing = False
            self._state.take_result(self._version)  # não chegou a instalar
            self._failed(f"o instalador não abriu ({exc.strerror or exc})")
            return
        self._quit()

    def _failed(self, error: str) -> None:
        self.window.show_state(f"A atualização falhou: {error}.", accept="Tentar de novo")
        self.window.open()
