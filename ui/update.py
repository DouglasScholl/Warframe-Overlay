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

from PySide6.QtCore import QObject, QUrl, Signal
from PySide6.QtGui import QCloseEvent, QDesktopServices
from PySide6.QtWidgets import QHBoxLayout, QProgressBar

from core import updater
from core.updater import InstallKind, Update, UpdateState
from ui.tray import TrayIcon
from ui.window import CardWindow

log = logging.getLogger(__name__)

WIDTH = 500


class UpdateWindow(CardWindow):
    """Só exibe. `accepted` = botão principal; `dismissed` = fechou ou desistiu."""

    accepted = Signal()
    dismissed = Signal()
    notes_requested = Signal()

    def __init__(self) -> None:
        super().__init__("Atualização", "atualização", WIDTH)
        self.text = self.label(wrap=True)
        self.note = self.label(name="hint", wrap=True)
        self.progress = QProgressBar()
        self.progress.setTextVisible(False)
        for part in (self.text, self.note, self.progress):
            self.body.addWidget(part)

        self.notes_button = self.button("O que mudou", self.notes_requested.emit)
        self.dismiss_button = self.button("Fechar", self.dismiss)
        self.accept_button = self.button("Atualizar agora", self.accepted.emit, main=True)
        footer = QHBoxLayout()
        footer.setSpacing(self.px(10))
        footer.addWidget(self.notes_button)
        footer.addStretch(1)
        footer.addWidget(self.dismiss_button)
        footer.addWidget(self.accept_button)
        self.body.addSpacing(self.px(4))
        self.body.addLayout(footer)

    def show_state(
        self,
        text: str,
        accept: str = "",
        dismiss: str = "Fechar",
        notes: bool = False,
        progress: int | None = None,
    ) -> None:
        """A primeira linha do texto é o recado; as outras, a explicação, em letra menor.

        accept vazio esconde o botão principal; progress None esconde a barra.
        """
        message, _, explanation = text.partition("\n")
        self.text.setText(message)
        self.note.setText(explanation)
        self.note.setVisible(bool(explanation))
        self.accept_button.setText(accept)
        self.accept_button.setVisible(bool(accept))
        self.dismiss_button.setText(dismiss)
        self.notes_button.setVisible(notes)
        self.progress.setVisible(progress is not None)
        self.progress.setValue(progress or 0)
        self.refit()

    def open(self) -> None:
        if self.isVisible():
            self.raise_()
            self.activateWindow()
        else:
            self.show_at(0.3)

    def dismiss(self) -> None:
        self.hide()
        self.dismissed.emit()

    def closeEvent(self, event: QCloseEvent) -> None:  # noqa: N802 (nome do Qt)
        self.dismissed.emit()
        super().closeEvent(event)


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
