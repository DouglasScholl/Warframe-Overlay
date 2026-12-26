"""Desenhos de buffs que ficaram na tela sem ninguém reconhecer, à espera do nome.

O jogo escreve o nome uma vez, e nem sempre dá para lê-lo. O leitor anota aqui o
desenho que sobrou (na pasta dos buffs, só na máquina do jogador), e a janela Meus
buffs pergunta qual é. O overlay não arrisca um palpite: há ícones quase iguais.
"""

from __future__ import annotations

import io
import logging
import threading
from dataclasses import dataclass, replace
from pathlib import Path

import numpy as np

from core.buff_memory import badge_kind, same_drawing
from core.files import write_atomic

log = logging.getLogger(__name__)

NAMELESS_FILE = "sem_nome.npz"
MAX_WAITING = 12  # à espera do jogador; passou disso, sai o mais antigo
MAX_IGNORED = 40

_lock = threading.Lock()  # o leitor de tela anota numa thread; a janela dá o nome em outra


@dataclass(frozen=True, eq=False)
class Nameless:
    """Um desenho, e o que estava escrito nele: ajuda o jogador a lembrar qual era."""

    id: int
    look: np.ndarray
    badge: str  # selo em cima ("x5", "120%")
    value: str  # número embaixo ("12,7")
    name: str = ""  # dado pelo jogador; o leitor ainda não pegou
    ignored: bool = False  # não é buff: segue anotado, para não voltar

    def is_like(self, look: np.ndarray, badge: str) -> bool:
        return same_drawing(self.look, badge_kind(self.badge), look, badge_kind(badge))


class NamelessBuffs:
    """O arquivo, do mais antigo ao mais novo. Falha de disco nunca interrompe a leitura.

    path None: só na memória.
    """

    def __init__(self, path: Path | None) -> None:
        self._path = path
        self._kept: list[Nameless] = []

    def _read(self) -> list[Nameless]:
        if self._path is None or not self._path.is_file():
            return list(self._kept)
        try:
            with np.load(self._path) as data:
                rows = zip(*(data[key] for key in ("ids", "looks", "badges", "values", "names", "ignored")), strict=True)
                return [
                    Nameless(int(id_), look.astype(np.float32), str(badge), str(value), str(name), bool(ignored))
                    for id_, look, badge, value, name, ignored in rows
                ]
        except Exception as exc:  # zip quebrado, chave que falta, disco: recomeça vazia
            log.warning("desenhos sem nome ilegíveis, começando de novo: %s", exc)
            return []

    def _write(self, items: list[Nameless]) -> None:
        if self._path is None:
            self._kept = items
            return
        try:
            if not items:
                self._path.unlink(missing_ok=True)
                return
            body = io.BytesIO()
            np.savez_compressed(
                body,
                ids=np.array([one.id for one in items]),
                looks=np.stack([one.look for one in items]).round().astype(np.uint8),
                badges=np.array([one.badge for one in items]),
                values=np.array([one.value for one in items]),
                names=np.array([one.name for one in items]),
                ignored=np.array([one.ignored for one in items]),
            )
            write_atomic(self._path, body.getvalue())
        except OSError as exc:
            log.warning("não foi possível guardar os desenhos sem nome: %s", exc)

    # --- o leitor de tela ---

    def is_ignored(self, look: np.ndarray, badge: str) -> bool:
        """O jogador já disse que isto não é buff?"""
        with _lock:
            return any(one.ignored and one.is_like(look, badge) for one in self._read())

    def saw(self, look: np.ndarray, badge: str, value: str) -> None:
        """Este desenho está na tela e ninguém o reconheceu."""
        with _lock:
            items = self._read()
            known = next((one for one in items if one.is_like(look, badge)), None)
            if known is not None and (known.ignored or known.name):
                return
            if known is not None:
                items.remove(known)
                items.append(replace(known, badge=badge or known.badge, value=value or known.value))
            else:
                items.append(Nameless(max((one.id for one in items), default=0) + 1, look, badge, value))
            waiting = [one for one in items if not one.name and not one.ignored]
            dropped = waiting[: max(0, len(waiting) - MAX_WAITING)]
            self._write([one for one in items if one not in dropped])

    def forget(self, look: np.ndarray, badge: str) -> None:
        """O nome foi lido na tela: não há mais o que perguntar."""
        with _lock:
            items = self._read()
            left = [one for one in items if one.ignored or not one.is_like(look, badge)]
            if len(left) < len(items):
                self._write(left)

    def collect(self) -> list[Nameless]:
        """Os que o jogador já disse quais são. Saem da lista: daqui em diante são da memória."""
        with _lock:
            items = self._read()
            named = [one for one in items if one.name]
            if named:
                self._write([one for one in items if not one.name])
        return named

    # --- a janela Meus buffs ---

    def waiting(self) -> list[Nameless]:
        """Os que ainda não têm nome, do mais novo ao mais antigo."""
        with _lock:
            return [one for one in reversed(self._read()) if not one.name and not one.ignored]

    def give(self, id_: int, name: str) -> None:
        with _lock:
            self._write([replace(one, name=name) if one.id == id_ else one for one in self._read()])

    def ignore(self, ids: list[int]) -> None:
        with _lock:
            items = [replace(one, ignored=True) if one.id in ids else one for one in self._read()]
            ignored = [one for one in items if one.ignored]
            dropped = ignored[: max(0, len(ignored) - MAX_IGNORED)]
            self._write([one for one in items if one not in dropped])
