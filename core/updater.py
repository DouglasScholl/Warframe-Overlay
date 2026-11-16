"""Atualizador: avisa quando há versão nova no GitHub e, a pedido, instala.

Regra 5 (docs/REGRAS.md): o GitHub é consultado só para isto, no máximo uma
vez por dia, e só com GET do último Release público. Nada do jogador é enviado.
Desligável na tela de configurações. Só roda no executável instalado (no código
fonte não há instalador para trocar).

Fluxo: verifica ao abrir -> aviso na bandeja e item "Atualizar para vX" no menu
-> o jogador clica -> baixa o instalador do Release, confere o SHA-256 publicado
pelo GitHub -> roda o instalador em modo silencioso e fecha o overlay. O
instalador reabre o overlay no fim.
"""

from __future__ import annotations

import hashlib
import json
import logging
import re
import subprocess
import sys
import threading
import time
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from core.http import USER_AGENT, HttpError, http_get

log = logging.getLogger(__name__)

RELEASES_URL = "https://api.github.com/repos/{repo}/releases/latest"
CHECK_INTERVAL = 24 * 3600  # s: uma consulta por dia
STATE_FILE = "update.json"
INSTALLER = re.compile(r"^WFOverlay-Setup-[\w.-]+\.exe$")
MAX_INSTALLER_BYTES = 400 * 1024 * 1024
# Inno Setup: sem janelas, fecha o overlay se ainda estiver aberto; o próprio
# instalador reabre o programa no fim (seção [Run] com Check: WizardSilent).
INSTALL_ARGS = ("/SILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/CLOSEAPPLICATIONS")


class UpdateError(Exception):
    """Falha curta, para mostrar na bandeja."""


def parse_version(text: str) -> tuple[int, ...] | None:
    """ "v0.1.12" ou "0.1.12" -> (0, 1, 12). Versões de desenvolvimento ("0.0.0-dev") -> None."""
    match = re.fullmatch(r"v?(\d+(?:\.\d+)*)", text.strip())
    return tuple(int(part) for part in match[1].split(".")) if match else None


def is_newer(remote: str, local: str) -> bool:
    new, old = parse_version(remote), parse_version(local)
    return new is not None and old is not None and new > old


@dataclass(frozen=True)
class Update:
    version: str  # sem o "v"
    page_url: str
    installer_url: str
    size: int
    sha256: str | None  # "digest" do asset no GitHub; None se o Release não trouxer


def parse_release(body: bytes) -> Update | None:
    """Release mais recente (JSON da API do GitHub) -> instalador. None se faltar algo."""
    try:
        data = json.loads(body)
    except ValueError:
        return None
    if not isinstance(data, dict) or data.get("draft") or data.get("prerelease"):
        return None
    tag = data.get("tag_name")
    if not isinstance(tag, str) or parse_version(tag) is None:
        return None
    for asset in data.get("assets") or []:
        name = asset.get("name") if isinstance(asset, dict) else None
        if not isinstance(name, str) or not INSTALLER.match(name):
            continue
        url, size = asset.get("browser_download_url"), asset.get("size")
        if not isinstance(url, str) or not url.startswith("https://github.com/") or not isinstance(size, int):
            return None
        digest = asset.get("digest")
        sha = digest[7:].lower() if isinstance(digest, str) and digest.startswith("sha256:") else None
        return Update(tag.lstrip("v"), str(data.get("html_url") or ""), url, size, sha)
    return None


def due(state_path: Path, now: float) -> bool:
    """Já passou um dia desde a última consulta?"""
    try:
        last = json.loads(state_path.read_text(encoding="utf-8")).get("checked_at", 0)
    except (OSError, ValueError, AttributeError):
        return True
    return not isinstance(last, (int, float)) or now - last >= CHECK_INTERVAL


def mark_checked(state_path: Path, now: float) -> None:
    try:
        state_path.parent.mkdir(parents=True, exist_ok=True)
        state_path.write_text(json.dumps({"checked_at": now}), encoding="utf-8")
    except OSError:
        pass


def check(repo: str, current: str, fetch: Callable[[str, float], bytes] = http_get) -> Update | None:
    """Update se o último Release é mais novo que `current`. Levanta UpdateError."""
    try:
        body = fetch(RELEASES_URL.format(repo=repo), 15.0)
    except HttpError as exc:
        raise UpdateError(str(exc)) from exc
    update = parse_release(body)
    return update if update and is_newer(update.version, current) else None


def _stream(url: str, timeout: float = 60.0):
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    return urllib.request.urlopen(request, timeout=timeout)


def download(update: Update, folder: Path, opener: Callable[[str], object] = _stream) -> Path:
    """Baixa o instalador e confere tamanho e SHA-256. Levanta UpdateError."""
    if update.size <= 0 or update.size > MAX_INSTALLER_BYTES:
        raise UpdateError("instalador com tamanho inesperado")
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / f"WFOverlay-Setup-{update.version}.exe"
    partial = target.with_suffix(".part")
    digest = hashlib.sha256()
    received = 0
    try:
        with opener(update.installer_url) as response, open(partial, "wb") as out:
            while chunk := response.read(1024 * 256):
                received += len(chunk)
                if received > update.size:
                    raise UpdateError("download maior que o esperado")
                digest.update(chunk)
                out.write(chunk)
    except UpdateError:
        partial.unlink(missing_ok=True)
        raise
    except OSError as exc:
        partial.unlink(missing_ok=True)
        raise UpdateError("falha no download") from exc
    if received != update.size:
        partial.unlink(missing_ok=True)
        raise UpdateError("download incompleto")
    if update.sha256 and digest.hexdigest() != update.sha256:
        partial.unlink(missing_ok=True)
        raise UpdateError("arquivo baixado não confere (SHA-256)")
    partial.replace(target)
    return target


def run_installer(path: Path) -> None:
    """Abre o instalador em modo silencioso, desligado deste processo."""
    flags = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    subprocess.Popen([str(path), *INSTALL_ARGS], close_fds=True, creationflags=flags)


def can_self_update() -> bool:
    """Só o executável instalado no Windows se atualiza."""
    return bool(getattr(sys, "frozen", False)) and sys.platform == "win32"


class UpdateChecker(threading.Thread):
    """Consulta uma vez (se já passou um dia) e chama on_found(update) se houver versão nova."""

    def __init__(
        self,
        repo: str,
        current: str,
        state_path: Path,
        on_found: Callable[[Update], None],
        fetch: Callable[[str, float], bytes] = http_get,
        clock: Callable[[], float] = time.time,
        force: bool = False,
    ) -> None:
        super().__init__(daemon=True, name="update-check")
        self._repo, self._current, self._state = repo, current, state_path
        self._on_found, self._fetch, self._clock, self._force = on_found, fetch, clock, force

    def run(self) -> None:
        now = self._clock()
        if not self._force and not due(self._state, now):
            return
        try:
            update = check(self._repo, self._current, self._fetch)
        except UpdateError as exc:
            log.info("verificação de atualização falhou: %s", exc)
            return
        mark_checked(self._state, now)
        if update is not None:
            self._on_found(update)


class UpdateDownloader(threading.Thread):
    """Baixa em segundo plano; on_ready(caminho) ou on_error(mensagem curta)."""

    def __init__(
        self,
        update: Update,
        folder: Path,
        on_ready: Callable[[Path], None],
        on_error: Callable[[str], None],
        opener: Callable[[str], object] = _stream,
    ) -> None:
        super().__init__(daemon=True, name="update-download")
        self._update, self._folder = update, folder
        self._on_ready, self._on_error, self._opener = on_ready, on_error, opener

    def run(self) -> None:
        try:
            path = download(self._update, self._folder, self._opener)
        except UpdateError as exc:
            self._on_error(str(exc))
            return
        self._on_ready(path)
