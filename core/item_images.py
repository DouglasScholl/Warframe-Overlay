"""Imagens dos itens (dados públicos do WFCD), baixadas uma vez e guardadas em disco.

A lista de itens do codex diz o arquivo de cada um; a imagem vem de
cdn.warframestat.us. Só sai o nome do arquivo pedido, nada do jogador. Sem rede
ou sem imagem, o overlay segue igual, com um ícone no lugar.

As chamadas bloqueiam: rodam na thread própria, nunca na da interface.
"""

from __future__ import annotations

import logging
import queue
import threading
import time
import urllib.parse
from collections.abc import Callable
from pathlib import Path

from core.codex import CodexIndex
from core.http import HttpError, http_get

log = logging.getLogger(__name__)

IMAGE_URL = "https://cdn.warframestat.us/img/{name}"
FOLDER = "img"
FILE_KEY = "file:"  # chave que já é o nome do arquivo ("file:BurstonPrime.png")
PAUSE_SECONDS = 0.2  # entre downloads
MAX_FAILURES = 3  # seguidas: para de tentar até abrir o overlay de novo
MAX_BYTES = 5_000_000
SIGNATURES = (b"\x89PNG\r\n\x1a\n", b"\xff\xd8\xff")


def file_key(image: str) -> str:
    return FILE_KEY + image if image else ""


def safe_name(name: str) -> bool:
    """Só um nome de imagem, sem caminho: ele vira arquivo no disco."""
    return (
        name.lower().endswith((".png", ".jpg", ".jpeg"))
        and not name.startswith(".")
        and not any(c in name for c in '/\\:*?"<>|')
        and name.isprintable()
    )


def image_name(key: str, index: CodexIndex | None) -> str:
    """Arquivo de uma chave: "file:X.png" -> X.png; "Ash Prime Set" -> o do Ash Prime."""
    if key.startswith(FILE_KEY):
        return key.removeprefix(FILE_KEY)
    entry = index.resolve(key) if index else None
    return entry.image if entry else ""


class ItemImages(threading.Thread):
    """Atende pedidos de imagem, um por vez. on_ready(chave, caminho) roda NESTA thread."""

    def __init__(
        self,
        cache_dir: Path,
        load_index: Callable[[], CodexIndex | None],
        on_ready: Callable[[str, str], None],
        fetch: Callable[[str, float], bytes] = http_get,
        timeout_seconds: float = 15.0,
        pause: Callable[[float], None] = time.sleep,
    ) -> None:
        super().__init__(name="wf-overlay-images", daemon=True)
        self._folder = cache_dir / FOLDER
        self._load_index = load_index
        self._on_ready = on_ready
        self._fetch = fetch
        self._timeout = timeout_seconds
        self._pause = pause
        self._index: CodexIndex | None = None
        self._missing: set[str] = set()
        self._failures = 0
        self._requests: queue.Queue[str | None] = queue.Queue()

    def request(self, key: str) -> None:
        self._requests.put(key)

    def stop(self) -> None:
        self._requests.put(None)

    def run(self) -> None:
        while (key := self._requests.get()) is not None:
            path = self.find(key)
            if path is not None:
                self._on_ready(key, str(path))

    def find(self, key: str) -> Path | None:
        """Imagem no disco, baixando se preciso. None = não há ou não deu."""
        if not key.startswith(FILE_KEY) and self._index is None:
            self._index = self._load_index()
        name = image_name(key, self._index)
        if not safe_name(name) or name in self._missing:
            return None
        path = self._folder / name
        if path.is_file():
            return path
        if self._failures >= MAX_FAILURES:
            return None
        try:
            body = self._fetch(IMAGE_URL.format(name=urllib.parse.quote(name)), self._timeout)
            if len(body) > MAX_BYTES or not body.startswith(SIGNATURES):
                raise HttpError("resposta não é uma imagem")
            self._folder.mkdir(parents=True, exist_ok=True)
            temp = path.with_name(path.name + ".tmp")
            temp.write_bytes(body)
            temp.replace(path)
        except (HttpError, OSError) as exc:
            log.info("sem a imagem de %s: %s", key, exc)
            self._missing.add(name)
            self._failures += 1
            return None
        self._failures = 0
        self._pause(PAUSE_SECONDS)
        return path
