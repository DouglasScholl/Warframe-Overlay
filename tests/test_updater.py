"""Atualizador: leitura do Release, comparação de versões, ritmo e download conferido."""

import hashlib
import io
import json
from pathlib import Path

import pytest

from core import updater
from core.http import HttpError
from core.updater import Update, UpdateChecker, UpdateError, check, download, due, is_newer, parse_release

# Formato real da API do GitHub (releases/latest), reduzido aos campos usados.
RELEASE = (Path(__file__).parent / "fixtures" / "github_release_latest.json").read_bytes()


def test_versions() -> None:
    assert is_newer("0.1.12", "0.1.9")  # numérico, não alfabético
    assert is_newer("v0.2.0", "0.1.12")
    assert not is_newer("0.1.12", "0.1.12")
    assert not is_newer("0.1.12", "0.0.0-dev")  # rodando do código: nunca se atualiza
    assert not is_newer("0.0.0-dev.5", "0.1.0")


def test_parse_release_picks_the_installer_and_its_sha256() -> None:
    update = parse_release(RELEASE)
    assert update == Update(
        "0.1.12",
        "https://github.com/example/Warframe-Overlay/releases/tag/v0.1.12",
        "https://github.com/example/Warframe-Overlay/releases/download/v0.1.12/WFOverlay-Setup-0.1.12.exe",
        103939952,
        "abd12b92aab227abbbef7113146b1e9dc40c7317e619f0b90a05267d71e7d7e0",
    )
    data = json.loads(RELEASE)
    data["prerelease"] = True
    assert parse_release(json.dumps(data).encode()) is None
    data = json.loads(RELEASE)
    data["assets"][1]["browser_download_url"] = "https://outro-site.com/x.exe"  # só baixa do GitHub
    assert parse_release(json.dumps(data).encode()) is None
    assert parse_release(b"{quebrado") is None


def test_check_and_errors() -> None:
    def fetch(url: str, timeout: float) -> bytes:
        assert url == "https://api.github.com/repos/example/Warframe-Overlay/releases/latest"
        return RELEASE

    assert check("example/Warframe-Overlay", "0.1.11", fetch).version == "0.1.12"
    assert check("example/Warframe-Overlay", "0.1.12", fetch) is None

    def offline(url: str, timeout: float) -> bytes:
        raise HttpError("sem conexão")

    with pytest.raises(UpdateError, match="sem conexão"):
        check("example/Warframe-Overlay", "0.1.11", offline)


def test_checks_at_most_once_a_day(tmp_path: Path) -> None:
    state = tmp_path / "update.json"
    calls, found = [], []

    def fetch(url: str, timeout: float) -> bytes:
        calls.append(url)
        return RELEASE

    def run(now: float) -> None:
        checker = UpdateChecker("example/Warframe-Overlay", "0.1.11", state, found.append, fetch, clock=lambda: now)
        checker.run()

    assert due(state, 1000.0)
    run(1000.0)
    run(1000.0 + 3600)  # uma hora depois: não consulta
    run(1000.0 + 25 * 3600)  # no dia seguinte: consulta
    assert len(calls) == 2 and [u.version for u in found] == ["0.1.12", "0.1.12"]


class Body(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *exc) -> None:
        self.close()


def test_download_checks_size_and_sha256(tmp_path: Path) -> None:
    payload = b"instalador" * 1000
    good = Update("0.2.0", "", "https://github.com/x", len(payload), hashlib.sha256(payload).hexdigest())
    path = download(good, tmp_path, lambda url: Body(payload))
    assert path.name == "WFOverlay-Setup-0.2.0.exe" and path.read_bytes() == payload

    tampered = Update("0.2.1", "", "https://github.com/x", len(payload), "0" * 64)
    with pytest.raises(UpdateError, match="SHA-256"):
        download(tampered, tmp_path, lambda url: Body(payload))
    short = Update("0.2.2", "", "https://github.com/x", len(payload) + 5, None)
    with pytest.raises(UpdateError, match="incompleto"):
        download(short, tmp_path, lambda url: Body(payload))
    assert sorted(p.name for p in tmp_path.iterdir()) == ["WFOverlay-Setup-0.2.0.exe"]  # nada pela metade


def test_only_the_installed_exe_updates_itself() -> None:
    assert not updater.can_self_update()  # rodando do código-fonte (testes)


def test_tray_offers_the_update(qapp) -> None:
    from ui.overlay import OverlayWindow
    from ui.tray import TrayIcon

    tray = TrayIcon(OverlayWindow())
    assert not tray.update_action.isVisible()
    tray.offer_update("0.2.0")
    assert tray.update_action.isVisible() and tray.update_action.text() == "Atualizar para v0.2.0"
    tray.update_in_progress()
    assert not tray.update_action.isEnabled()
