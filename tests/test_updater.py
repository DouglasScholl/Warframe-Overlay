"""Atualizador: leitura do Release, comparação de versões, ritmo e download conferido."""

import hashlib
import http.client
import io
import json
import sys
from pathlib import Path

import pytest

from core import updater
from core.http import HttpError
from core.updater import (
    InstallKind,
    Update,
    UpdateCancelled,
    UpdateChecker,
    UpdateDownloader,
    UpdateError,
    UpdateState,
    check,
    download,
    is_newer,
    parse_release,
)

# Formato real da API do GitHub (releases/latest), reduzido aos campos usados.
RELEASE = (Path(__file__).parent / "fixtures" / "github_release_latest.json").read_bytes()


def test_versions() -> None:
    assert is_newer("0.1.12", "0.1.9")  # numérico, não alfabético
    assert is_newer("v0.2.0", "0.1.12")
    assert not is_newer("0.1.12", "0.1.12")
    assert not is_newer("0.1.12", "0.0.0-dev")  # rodando do código: nunca se atualiza
    assert not is_newer("0.0.0-dev.5", "0.1.0")
    assert not is_newer("0.2.0", "0.2")  # a mesma versão


REPO = "example/Warframe-Overlay"


def release(**asset_changes) -> bytes:
    data = json.loads(RELEASE)
    data["assets"][1].update(asset_changes)
    return json.dumps(data).encode()


def make_update(payload: bytes, **changes) -> Update:
    values = {
        "version": "0.2.0",
        "page_url": "https://github.com/x/releases",
        "installer_url": "https://github.com/x",
        "size": len(payload),
        "sha256": hashlib.sha256(payload).hexdigest(),
    }
    return Update(**{**values, **changes})


def test_parse_release_picks_the_installer_and_its_sha256() -> None:
    assert parse_release(RELEASE, "0.1.11") == Update(
        "0.1.12",
        "https://github.com/example/Warframe-Overlay/releases/tag/v0.1.12",
        "https://github.com/example/Warframe-Overlay/releases/download/v0.1.12/WFOverlay-Setup-0.1.12.exe",
        103939952,
        "abd12b92aab227abbbef7113146b1e9dc40c7317e619f0b90a05267d71e7d7e0",
    )
    assert parse_release(RELEASE, "0.1.12") is None
    prerelease = {**json.loads(RELEASE), "prerelease": True}
    assert parse_release(json.dumps(prerelease).encode(), "0.1.11") is None


@pytest.mark.parametrize(
    ("body", "message"),
    [
        (release(digest=None), "sem SHA-256"),
        (release(digest="sha256:abc"), "sem SHA-256"),
        (release(digest="md5:" + "0" * 64), "sem SHA-256"),
        (release(browser_download_url="https://outro-site.com/x.exe"), "endereço"),
        (release(size=0), "tamanho"),
        (release(size=10**12), "tamanho"),
        (release(name="outra-coisa.exe"), "ainda não tem instalador"),
        (b"{quebrado", "inesperada"),
        (b"[]", "inesperada"),
    ],
)
def test_release_that_cannot_be_trusted_is_an_error(body: bytes, message: str) -> None:
    with pytest.raises(UpdateError, match=message):
        parse_release(body, "0.1.11")


def test_check_and_errors() -> None:
    def fetch(url: str, timeout: float) -> bytes:
        assert url == "https://api.github.com/repos/example/Warframe-Overlay/releases/latest"
        return RELEASE

    assert check(REPO, "0.1.11", fetch).version == "0.1.12"
    assert check(REPO, "0.1.12", fetch) is None

    def offline(url: str, timeout: float) -> bytes:
        raise HttpError("sem conexão")

    with pytest.raises(UpdateError, match="sem conexão"):
        check(REPO, "0.1.11", offline)


def test_state_is_due_once_a_day_and_remembers_the_new_version(tmp_path: Path) -> None:
    state = UpdateState(tmp_path / "wf" / "update.json")
    assert state.due(1000.0) and state.available("0.1.11") is None
    results = []
    UpdateChecker(REPO, "0.1.11", state, lambda *r: results.append(r), lambda u, t: RELEASE, lambda: 1000.0).run()
    assert results[0][0].version == "0.1.12" and results[0][1] == ""
    assert not state.due(1000.0 + 3600)
    assert state.due(1000.0 + 25 * 3600)
    assert state.due(500.0)  # relógio do PC voltou
    assert state.available("0.1.11") == "0.1.12"  # reabrir no mesmo dia ainda oferece
    assert state.available("0.1.12") is None  # já atualizou


def test_failed_check_does_not_spend_the_daily_one(tmp_path: Path) -> None:
    state = UpdateState(tmp_path / "update.json")
    results = []

    def offline(url: str, timeout: float) -> bytes:
        raise HttpError("sem conexão")

    UpdateChecker(REPO, "0.1.11", state, lambda *r: results.append(r), offline, lambda: 1000.0).run()
    assert results == [(None, "sem conexão")] and state.due(1000.0)


def test_state_reads_the_file_of_older_versions_and_survives_garbage(tmp_path: Path) -> None:
    path = tmp_path / "update.json"
    path.write_text('{"checked_at": 1000.0}')  # formato até a v0.1.13
    assert not UpdateState(path).due(1001.0)
    path.write_text("[quebrado")
    assert UpdateState(path).due(1001.0)


def test_install_result_is_told_once(tmp_path: Path) -> None:
    state = UpdateState(tmp_path / "update.json")
    assert state.take_result("0.1.0") is None
    state.mark_installing("0.2.0")
    assert "atualizado para a v0.2.0" in state.take_result("0.2.0")
    assert state.take_result("0.2.0") is None
    state.mark_installing("0.2.0")
    assert "não terminou" in state.take_result("0.1.0")


class Body(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *exc) -> None:
        self.close()


def test_download_checks_size_and_sha256(tmp_path: Path) -> None:
    payload = b"instalador" * 100_000
    percents = []
    path = download(make_update(payload), tmp_path, lambda url: Body(payload), percents.append)
    assert path.name == "WFOverlay-Setup-0.2.0.exe" and path.read_bytes() == payload
    assert percents == sorted(set(percents)) and percents[-1] == 100
    path.unlink()

    class Dropped(Body):
        def read(self, *args):
            raise http.client.IncompleteRead(b"")

    for update, body, message in (
        (make_update(payload, sha256="0" * 64), Body(payload), "SHA-256"),
        (make_update(payload, size=len(payload) + 5), Body(payload), "incompleto"),
        (make_update(payload, size=10), Body(payload), "maior"),
        (make_update(payload), Dropped(payload), "falha no download"),
    ):
        with pytest.raises(UpdateError, match=message):
            download(update, tmp_path, lambda url, body=body: body)
    with pytest.raises(UpdateCancelled):
        download(make_update(payload), tmp_path, lambda url: Body(payload), cancelled=lambda: True)
    assert list(tmp_path.iterdir()) == []  # nada pela metade


def test_downloader_removes_old_installers_and_always_answers(tmp_path: Path) -> None:
    (tmp_path / "WFOverlay-Setup-0.1.0.exe").write_bytes(b"velho")
    (tmp_path / "install.log").write_text("fica")
    results = []

    def broken(url: str):
        raise RuntimeError("bug")

    UpdateDownloader(make_update(b"x"), tmp_path, print, lambda *r: results.append(r), broken).run()
    assert results[0][0] is None and "inesperado" in results[0][1]
    assert [p.name for p in tmp_path.iterdir()] == ["install.log"]


def test_install_kind(tmp_path: Path, monkeypatch) -> None:
    assert updater.install_kind() is InstallKind.SOURCE  # rodando os testes
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr(sys, "executable", str(tmp_path / "WFOverlay.exe"))
    assert updater.install_kind() is InstallKind.PORTABLE
    (tmp_path / "unins000.exe").touch()
    assert updater.install_kind() is InstallKind.INSTALLED


def test_installer_keeps_the_contract_with_installed_versions() -> None:
    script = (Path(__file__).parent.parent / "packaging" / "installer.iss").read_text(encoding="utf-8")
    assert "AppId={{6F2B8C1E-5A0D-4F3B-9C2E-7D41A9E3B5F0}" in script
    assert "OutputBaseFilename=WFOverlay-Setup-{#AppVersion}" in script
    assert "Flags: nowait; Check: WizardSilent" in script
