"""Atualizador: avisa quando há versão nova no GitHub e, a pedido, instala.

Regra 5 (docs/REGRAS.md): o GitHub é consultado só para isto, com GET do último
Release público: sozinho no máximo uma vez por dia (desligável) e sempre que o
jogador pedir pelo menu. Nada do jogador é enviado.

Fluxo: consulta -> pergunta (ui/update.py) -> baixa o instalador -> confere
tamanho e SHA-256 -> roda o instalador em modo silencioso e fecha o overlay. O
instalador reabre o overlay, que confirma a versão nova. Sem SHA-256 publicado,
nada é instalado.

CONTRATO com as versões já instaladas, que não dá para corrigir depois: o nome
WFOverlay-Setup-<versão>.exe, a tag v<versão> numérica, o AppId do instalador e
a reabertura no modo silencioso não podem mudar.
"""

from __future__ import annotations

import hashlib
import http.client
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
from enum import Enum
from pathlib import Path

from core.http import USER_AGENT, HttpError, failure_text, http_get, tls_context

log = logging.getLogger(__name__)

RELEASES_URL = "https://api.github.com/repos/{repo}/releases/latest"
CHECK_INTERVAL = 24 * 3600  # s: uma consulta automática por dia
STATE_FILE = "update.json"
INSTALL_LOG = "install.log"
INSTALLER = re.compile(r"^WFOverlay-Setup-[\w.-]+\.exe$")
SHA256 = re.compile(r"^sha256:([0-9a-f]{64})$", re.IGNORECASE)
MAX_INSTALLER_BYTES = 400 * 1024 * 1024
# Inno Setup: mostra só o progresso, fecha o overlay se ainda estiver aberto; o
# próprio instalador reabre o programa no fim (seção [Run] com Check: WizardSilent).
INSTALL_ARGS = (
    "/SILENT",
    "/SUPPRESSMSGBOXES",
    "/NORESTART",
    "/CLOSEAPPLICATIONS",
    "/FORCECLOSEAPPLICATIONS",
    "/NORESTARTAPPLICATIONS",
)


class UpdateError(Exception):
    """Falha curta, para mostrar ao jogador."""


class UpdateCancelled(UpdateError):
    """O jogador cancelou o download."""


class InstallKind(Enum):
    """Como este programa está rodando; decide o que dá para atualizar."""

    INSTALLED = "instalado"  # troca sozinho
    PORTABLE = "portátil"  # avisa e abre a página do Release
    SOURCE = "código-fonte"  # atualiza pelo git


def install_kind() -> InstallKind:
    if not getattr(sys, "frozen", False) or sys.platform != "win32":
        return InstallKind.SOURCE
    # O Inno Setup deixa o desinstalador ao lado do .exe; o zip portátil não tem.
    installed = any(Path(sys.executable).parent.glob("unins*.exe"))
    return InstallKind.INSTALLED if installed else InstallKind.PORTABLE


def parse_version(text: str) -> tuple[int, ...] | None:
    """ "v0.1.12" ou "0.1.12" -> (0, 1, 12). Versões de desenvolvimento ("0.0.0-dev") -> None."""
    match = re.fullmatch(r"v?(\d+(?:\.\d+)*)", text.strip())
    return tuple(int(part) for part in match[1].split(".")) if match else None


def is_newer(remote: str, local: str) -> bool:
    new, old = parse_version(remote), parse_version(local)
    if new is None or old is None:
        return False
    size = max(len(new), len(old))  # 0.2 e 0.2.0 são a mesma versão
    return new + (0,) * (size - len(new)) > old + (0,) * (size - len(old))


@dataclass(frozen=True)
class Update:
    version: str  # sem o "v"
    page_url: str
    installer_url: str
    size: int
    sha256: str


def parse_release(body: bytes, current: str) -> Update | None:
    """Release (JSON da API do GitHub) -> Update se for mais novo que `current`.

    Levanta UpdateError se o Release é mais novo mas não dá para instalar com
    segurança: dizer "você está em dia" nesse caso seria mentira.
    """
    try:
        data = json.loads(body)
    except ValueError as exc:
        raise UpdateError("resposta inesperada do GitHub") from exc
    tag = data.get("tag_name") if isinstance(data, dict) else None
    if not isinstance(tag, str):
        raise UpdateError("resposta inesperada do GitHub")
    if data.get("draft") or data.get("prerelease") or not is_newer(tag, current):
        return None
    version = tag.strip().removeprefix("v")
    for asset in data.get("assets") or []:
        name = asset.get("name") if isinstance(asset, dict) else None
        if not isinstance(name, str) or not INSTALLER.match(name):
            continue
        url, size, digest = (asset.get(key) for key in ("browser_download_url", "size", "digest"))
        if not isinstance(url, str) or not url.startswith("https://github.com/"):
            raise UpdateError(f"a v{version} tem um endereço de download inesperado")
        if not isinstance(size, int) or not 0 < size <= MAX_INSTALLER_BYTES:
            raise UpdateError(f"a v{version} tem um instalador de tamanho inesperado")
        sha = SHA256.match(digest) if isinstance(digest, str) else None
        if sha is None:
            raise UpdateError(f"a v{version} foi publicada sem SHA-256; por segurança, não será instalada")
        page = data.get("html_url")
        page = page if isinstance(page, str) and page.startswith("https://github.com/") else ""
        return Update(version, page, url, size, sha[1].lower())
    raise UpdateError(f"a v{version} ainda não tem instalador; tente mais tarde")


class UpdateState:
    """O que precisa sobreviver entre uma abertura e outra (update.json)."""

    def __init__(self, path: Path) -> None:
        self._path = path

    def _read(self) -> dict:
        try:
            data = json.loads(self._path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        return data if isinstance(data, dict) else {}

    def _write(self, **changes: object) -> None:
        try:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            temp = self._path.with_suffix(".tmp")
            temp.write_text(json.dumps({**self._read(), **changes}), encoding="utf-8")
            temp.replace(self._path)
        except OSError:
            log.warning("não foi possível gravar %s", self._path)

    def due(self, now: float) -> bool:
        """Já passou um dia desde a última consulta?"""
        last = self._read().get("checked_at")
        # last > now: o relógio do PC foi corrigido para trás.
        return not isinstance(last, (int, float)) or last > now or now - last >= CHECK_INTERVAL

    def mark_checked(self, now: float, available: str | None) -> None:
        self._write(checked_at=now, available=available)

    def available(self, current: str) -> str | None:
        """Versão nova já vista: continua sendo oferecida sem consultar de novo."""
        version = self._read().get("available")
        return version if isinstance(version, str) and is_newer(version, current) else None

    def mark_installing(self, version: str) -> None:
        self._write(installing=version)

    def take_result(self, current: str) -> str | None:
        """Mensagem sobre a última instalação, uma vez só. None se não houve."""
        version = self._read().get("installing")
        if not isinstance(version, str):
            return None
        self._write(installing=None)
        if is_newer(version, current):
            return f"A atualização para a v{version} não terminou. Você continua na v{current}."
        return f"Pronto: o overlay foi atualizado para a v{current}."


def check(repo: str, current: str, fetch: Callable[[str, float], bytes] = http_get) -> Update | None:
    """Update se o último Release é mais novo que `current`. Levanta UpdateError."""
    try:
        body = fetch(RELEASES_URL.format(repo=repo), 15.0)
    except HttpError as exc:
        raise UpdateError(str(exc)) from exc
    return parse_release(body, current)


def _stream(url: str, timeout: float = 60.0):
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    return urllib.request.urlopen(request, timeout=timeout, context=tls_context())


def clean_downloads(folder: Path) -> None:
    """Apaga instaladores já usados ou pela metade (cada um tem ~100 MB)."""
    for pattern in ("WFOverlay-Setup-*.exe", "WFOverlay-Setup-*.part"):
        for path in folder.glob(pattern):
            try:
                path.unlink()
            except OSError:  # o instalador ainda pode estar fechando
                log.info("%s fica para a próxima limpeza", path.name)


def download(
    update: Update,
    folder: Path,
    opener: Callable[[str], object] = _stream,
    on_progress: Callable[[int], None] = lambda percent: None,
    cancelled: Callable[[], bool] = lambda: False,
) -> Path:
    """Baixa o instalador e confere tamanho e SHA-256. Levanta UpdateError."""
    target = folder / f"WFOverlay-Setup-{update.version}.exe"
    partial = target.with_suffix(".part")
    digest = hashlib.sha256()
    received, percent = 0, -1
    try:
        folder.mkdir(parents=True, exist_ok=True)
        with opener(update.installer_url) as response, open(partial, "wb") as out:
            while chunk := response.read(1024 * 256):
                if cancelled():
                    raise UpdateCancelled("download cancelado")
                received += len(chunk)
                if received > update.size:
                    raise UpdateError("download maior que o esperado")
                digest.update(chunk)
                out.write(chunk)
                if received * 100 // update.size != percent:
                    percent = received * 100 // update.size
                    on_progress(percent)
        if received != update.size:
            raise UpdateError("download incompleto")
        if digest.hexdigest() != update.sha256:
            raise UpdateError("arquivo baixado não confere (SHA-256)")
        partial.replace(target)
    except (OSError, http.client.HTTPException) as exc:
        partial.unlink(missing_ok=True)
        log.warning("falha no download: %r", exc)
        raise UpdateError(f"falha no download: {failure_text(exc)}") from exc
    except UpdateError:
        partial.unlink(missing_ok=True)
        raise
    return target


def run_installer(path: Path) -> None:
    """Abre o instalador em modo silencioso, desligado deste processo. Levanta OSError."""
    flags = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    args = [str(path), *INSTALL_ARGS, f"/LOG={path.parent / INSTALL_LOG}"]
    subprocess.Popen(args, close_fds=True, creationflags=flags)


class UpdateChecker(threading.Thread):
    """Uma consulta. on_done(update ou None, erro ou "") roda NESTA thread."""

    def __init__(
        self,
        repo: str,
        current: str,
        state: UpdateState,
        on_done: Callable[[Update | None, str], None],
        fetch: Callable[[str, float], bytes] = http_get,
        clock: Callable[[], float] = time.time,
    ) -> None:
        super().__init__(daemon=True, name="update-check")
        self._repo, self._current, self._state = repo, current, state
        self._on_done, self._fetch, self._clock = on_done, fetch, clock

    def run(self) -> None:
        try:
            update = check(self._repo, self._current, self._fetch)
        except UpdateError as exc:
            log.info("verificação de atualização falhou: %s", exc)
            self._on_done(None, str(exc))
            return
        except Exception:
            log.exception("verificação de atualização falhou")
            self._on_done(None, "erro inesperado (veja o overlay.log)")
            return
        self._state.mark_checked(self._clock(), update.version if update else None)
        self._on_done(update, "")


class UpdateDownloader(threading.Thread):
    """Baixa em segundo plano; os callbacks rodam NESTA thread.

    on_done(caminho ou None, erro). Cancelado pelo jogador = (None, "").
    """

    def __init__(
        self,
        update: Update,
        folder: Path,
        on_progress: Callable[[int], None],
        on_done: Callable[[Path | None, str], None],
        opener: Callable[[str], object] = _stream,
    ) -> None:
        super().__init__(daemon=True, name="update-download")
        self._update, self._folder = update, folder
        self._on_progress, self._on_done, self._opener = on_progress, on_done, opener
        self._cancel = threading.Event()

    def cancel(self) -> None:
        self._cancel.set()

    def run(self) -> None:
        try:
            clean_downloads(self._folder)
            path = download(self._update, self._folder, self._opener, self._on_progress, self._cancel.is_set)
        except UpdateCancelled:
            self._on_done(None, "")
        except UpdateError as exc:
            self._on_done(None, str(exc))
        except Exception:
            log.exception("download da atualização falhou")
            self._on_done(None, "erro inesperado (veja o overlay.log)")
        else:
            self._on_done(path, "")
