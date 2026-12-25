"""Marcas com prazo, guardadas em disco: o que o jogador já fez e o que já foi avisado.

Cada marca vale até a hora em que o jogo troca aquilo; depois ela some sozinha, e
a missão ou a loja nova começa desmarcada.
"""

from __future__ import annotations

import json
import logging
import threading
from datetime import UTC, datetime
from pathlib import Path

from core.files import write_atomic

log = logging.getLogger(__name__)

MARKS_FILE = "marcas.json"


def _parse(raw: object) -> dict[str, datetime]:
    marks = {}
    for key, until in raw.items() if isinstance(raw, dict) else ():
        try:
            end = datetime.fromisoformat(until)
        except (TypeError, ValueError):
            continue
        if end.tzinfo is not None:
            marks[key] = end
    return marks


class Marks:
    """path None = só na memória. Pode ser usada por mais de uma thread."""

    def __init__(self, path: Path | None = None) -> None:
        self._path = path
        self._lock = threading.Lock()
        self._marks: dict[str, datetime] = {}
        if path is not None:
            try:
                self._marks = _parse(json.loads(path.read_text(encoding="utf-8")))
            except (OSError, ValueError):
                pass  # primeira vez, ou arquivo estragado: começa sem marcas

    def __contains__(self, key: str) -> bool:
        return key in self._marks

    def add(self, key: str, until: datetime, now: datetime | None = None) -> None:
        """Marca até `until`; aproveita para largar as que já venceram."""
        now = now or datetime.now(UTC)
        with self._lock:
            self._marks = {k: end for k, end in self._marks.items() if end > now} | {key: until}
            self._save()

    def remove(self, key: str) -> None:
        with self._lock:
            self._marks = {k: end for k, end in self._marks.items() if k != key}
            self._save()

    def _save(self) -> None:
        if self._path is None:
            return
        body = json.dumps({key: end.isoformat() for key, end in self._marks.items()}, indent=2)
        try:
            write_atomic(self._path, body.encode())
        except OSError:
            log.exception("não foi possível salvar %s", self._path)
