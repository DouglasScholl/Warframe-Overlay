"""Fluxo da atualização visto pelo jogador: menu, pergunta, download e instalação."""

from pathlib import Path

import pytest

from core import updater
from core.updater import InstallKind, Update, UpdateState
from ui.overlay import OverlayWindow
from ui.tray import TrayIcon
from ui.update import UpdateController

NEW = Update("0.2.0", "https://github.com/x/releases/tag/v0.2.0", "https://github.com/x.exe", 104_000_000, "0" * 64)


class Flow:
    """Controlador com rede e instalador falsos; cada etapa anda quando o teste manda."""

    def __init__(self, monkeypatch, folder: Path, kind: InstallKind = InstallKind.INSTALLED) -> None:
        self.checks, self.downloads, self.installed, self.quits, self.toasts = [], [], [], [], []
        flow = self

        class Checker:
            def __init__(self, repo, version, state, on_done) -> None:
                self.answer = on_done

            def start(self) -> None:
                flow.checks.append(self)

        class Downloader:
            def __init__(self, update, folder, on_progress, on_done) -> None:
                self.progress, self.answer, self.cancelled = on_progress, on_done, False

            def start(self) -> None:
                flow.downloads.append(self)

            def cancel(self) -> None:
                self.cancelled = True

        monkeypatch.setattr(updater, "UpdateChecker", Checker)
        monkeypatch.setattr(updater, "UpdateDownloader", Downloader)
        monkeypatch.setattr(updater, "run_installer", self.installed.append)
        self.state = UpdateState(folder / updater.STATE_FILE)
        self.tray = TrayIcon(OverlayWindow())
        monkeypatch.setattr(self.tray, "showMessage", lambda title, text, *rest: self.toasts.append(text))
        self.controller = UpdateController(
            "x/y", "0.1.0", kind, folder, self.tray, lambda: self.quits.append(True), parent=self.tray
        )
        self.tray.update_requested.connect(self.controller.check_now)
        self.window = self.controller.window

    @property
    def text(self) -> str:
        return f"{self.window.text.text()}\n{self.window.note.text()}"


@pytest.fixture
def flow(qapp, monkeypatch, tmp_path) -> Flow:
    return Flow(monkeypatch, tmp_path)


def test_menu_checks_asks_downloads_and_installs(flow: Flow) -> None:
    assert flow.tray.update_action.text() == "Procurar atualizações"
    flow.tray.update_action.trigger()
    assert flow.window.isVisible() and "Procurando" in flow.text
    flow.checks[0].answer(NEW, "")
    assert "Quer atualizar agora?" in flow.text and "104 MB" in flow.text
    assert flow.downloads == []  # nada baixa sem o sim do jogador
    assert flow.tray.update_action.text() == "Atualizar para v0.2.0"
    flow.window.accept_button.click()
    flow.downloads[0].progress(42)
    assert flow.window.progress.value() == 42 and flow.window.accept_button.isHidden()
    flow.downloads[0].answer(Path("setup.exe"), "")
    assert flow.installed == [Path("setup.exe")] and flow.quits == [True]
    assert "atualizado" in flow.state.take_result("0.2.0")


def test_up_to_date_and_offline(flow: Flow) -> None:
    flow.controller.check_now()
    flow.checks[0].answer(None, "sem conexão")
    assert "sem conexão" in flow.text
    flow.window.accept_button.click()  # tentar de novo
    assert len(flow.checks) == 2
    flow.checks[1].answer(None, "")
    assert "versão mais nova (v0.1.0)" in flow.text and flow.window.accept_button.isHidden()


def test_automatic_check_only_notifies_and_the_notice_opens_the_question(flow: Flow) -> None:
    flow.controller.start(automatic=True)
    flow.checks[0].answer(NEW, "")
    assert not flow.window.isVisible()  # nunca rouba o foco do jogo
    assert "Clique aqui" in flow.toasts[0]
    flow.tray.messageClicked.emit()
    assert flow.window.isVisible() and len(flow.checks) == 2


def test_automatic_failure_is_silent_and_can_be_turned_off(flow: Flow) -> None:
    flow.controller.start(automatic=False)
    assert flow.checks == []
    flow.controller.start(automatic=True)
    flow.checks[0].answer(None, "sem conexão")
    assert flow.toasts == [] and not flow.window.isVisible()


def test_same_day_reopen_still_offers_without_network(flow: Flow, monkeypatch) -> None:
    monkeypatch.setattr("ui.update.time.time", lambda: 2000.0)
    flow.state.mark_checked(1000.0, "0.2.0")
    flow.controller.start(automatic=True)
    assert flow.checks == [] and "v0.2.0" in flow.tray.update_action.text()


def test_other_notices_do_not_open_the_update(flow: Flow) -> None:
    flow.controller.start(automatic=True)
    flow.checks[0].answer(NEW, "")
    flow.tray.notify("Diagnóstico salvo")
    flow.tray.messageClicked.emit()
    assert not flow.window.isVisible()


def test_menu_during_the_automatic_check_waits_for_it(flow: Flow) -> None:
    flow.controller.start(automatic=True)
    flow.controller.check_now()
    assert len(flow.checks) == 1
    flow.checks[0].answer(NEW, "")
    assert "Quer atualizar agora?" in flow.text and flow.toasts == []


def test_cancel_never_installs_even_if_the_download_just_finished(flow: Flow) -> None:
    flow.controller.check_now()
    flow.checks[0].answer(NEW, "")
    flow.window.accept_button.click()
    flow.window.dismiss_button.click()
    assert flow.downloads[0].cancelled
    flow.downloads[0].answer(Path("setup.exe"), "")
    assert flow.installed == [] and flow.quits == []
    flow.controller.check_now()
    assert len(flow.checks) == 2  # dá para recomeçar


def test_failures_keep_the_overlay_open_and_offer_retry(flow: Flow, monkeypatch) -> None:
    flow.controller.check_now()
    flow.checks[0].answer(NEW, "")
    flow.window.accept_button.click()
    flow.downloads[0].answer(None, "arquivo baixado não confere (SHA-256)")
    assert "SHA-256" in flow.text and flow.quits == []

    def blocked(path: Path) -> None:
        raise OSError(5, "acesso negado")

    monkeypatch.setattr(updater, "run_installer", blocked)
    flow.window.accept_button.click()  # tentar de novo
    flow.downloads[1].answer(Path("setup.exe"), "")
    assert "acesso negado" in flow.text and flow.quits == []
    assert flow.state.take_result("0.1.0") is None


def test_portable_opens_the_page_instead_of_installing(qapp, monkeypatch, tmp_path) -> None:
    flow = Flow(monkeypatch, tmp_path, InstallKind.PORTABLE)
    opened = []
    monkeypatch.setattr("ui.update.QDesktopServices.openUrl", lambda url: opened.append(url.toString()))
    flow.controller.check_now()
    flow.checks[0].answer(NEW, "")
    flow.window.accept_button.click()
    assert opened == [NEW.page_url] and flow.downloads == []


def test_source_code_never_checks(qapp, monkeypatch, tmp_path) -> None:
    flow = Flow(monkeypatch, tmp_path, InstallKind.SOURCE)
    flow.controller.start(automatic=True)
    flow.controller.check_now()
    assert flow.checks == [] and "código-fonte" in flow.text
