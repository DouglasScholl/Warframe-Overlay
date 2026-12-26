"""Os desenhos dos buffs cujo nome já foi lido, guardados de uma missão para outra.

O jogo só escreve o nome quando o buff entra, e nem sempre dá para lê-lo: no começo
da missão entram vários juntos. O desenho não muda; lido o nome uma vez, basta ele.

Medido em quatro prints reais, de missões e tamanhos de tela diferentes (2026-12-25):

- mesmo ícone, sem selo: 0,93 a 0,99; diferentes, 0,71 no máximo;
- com selo, comparando só o que ele não tapa: 0,90 a 1,00 e 0,80 no máximo.

Dois trevos do jogo chegam a 0,88 com selo, mas o selo de um é "x1" e o do outro é "120%":
o tipo do selo também é guardado, e tipos diferentes são buffs diferentes.

O arquivo fica na pasta dos buffs, só na máquina do jogador.
"""

from __future__ import annotations

import io
import logging
import re
from pathlib import Path

import numpy as np

from core.buff_look import covered_likeness, likeness
from core.files import write_atomic

log = logging.getLogger(__name__)

MEMORY_FILE = "desenhos.npz"
VERSION = 2  # muda quando os arquivos antigos podem ter um nome no desenho errado
LEARNED = 0.85  # daqui para cima é o desenho guardado
LEARNED_COVERED = 0.89  # e com um selo tapando parte dele


def badge_kind(badge: str) -> str:
    """"x5" -> "x", "120%" -> "%", "5" -> "n"; "" = sem selo."""
    return re.sub(r"[\d.,]", "", badge) or "n" if badge else ""


def _soft(look: np.ndarray) -> np.ndarray:
    """O traço tem 1 ou 2 px, e a fila é inclinada: em cada lugar dela ele cai de outro jeito entre
    dois pixels. Borrado de leve, o mesmo desenho volta a ser igual.

    Gravação de 2026-12-25, com selo: iguais, de 0,71 para 0,85 ou mais em 98% das vezes, e 0,89 ou
    mais em 80%; diferentes, de 0,78 para 0,85 no máximo.
    """
    import cv2

    return cv2.GaussianBlur(look, (0, 0), 0.8)


def same_drawing(known: np.ndarray, known_kind: str, look: np.ndarray, kind: str) -> bool:
    """O desenho visto é o guardado? kind: tipo do selo que tapa parte de cada um."""
    known, look = _soft(known), _soft(look)
    if not known_kind and not kind:
        return likeness(known, look) >= LEARNED
    if known_kind and kind and known_kind != kind:
        return False
    return covered_likeness(known, look) >= LEARNED_COVERED


class LookMemory:
    """Nome do buff -> desenho dele no HUD. path None: só na memória."""

    def __init__(self, path: Path | None = None) -> None:
        self._path = path
        self._looks: dict[str, tuple[np.ndarray, str]] = {}  # desenho e tipo do selo que o tapava
        if path is None or not path.is_file():
            return
        try:
            with np.load(path) as data:
                if "version" not in data or int(data["version"]) != VERSION:
                    return  # de quando o nome podia ir para o ícone do lado: começa de novo
                self._looks = {
                    str(name): (look.astype(np.float32), str(kind))
                    for name, look, kind in zip(data["names"], data["looks"], data["badges"])
                }
        except Exception as exc:  # zip quebrado, chave que falta, disco: recomeça vazia
            log.warning("desenhos dos buffs ilegíveis, começando de novo: %s", exc)

    def learn(self, name: str, look: np.ndarray, badge: str = "") -> None:
        """O nome foi lido na tela embaixo deste desenho. badge: o selo em cima dele."""
        kind = badge_kind(badge)
        if name in self._looks:
            known, known_kind = self._looks[name]
            whole = known_kind and not kind  # agora dá para ver o desenho inteiro
            if not whole and same_drawing(known, known_kind, look, kind):
                return
        self._looks[name] = look, kind
        self._save(name)

    def give(self, name: str, look: np.ndarray, badge: str = "") -> None:
        """O jogador disse de quem é este desenho: vale mais que o que se achava dele."""
        kind = badge_kind(badge)
        self._looks = {
            other: known for other, known in self._looks.items() if not same_drawing(*known, look, kind)
        } | {name: (look, kind)}
        self._save(name)

    def forget(self, name: str, look: np.ndarray | None, badge: str = "") -> None:
        """Este desenho tinha ido para o nome errado."""
        if look is not None and name in self._looks and same_drawing(*self._looks[name], look, badge_kind(badge)):
            del self._looks[name]
            self._save(name)

    def _save(self, name: str) -> None:
        if self._path is None:
            return
        if not self._looks:
            self._path.unlink(missing_ok=True)
            return
        body = io.BytesIO()
        looks = np.stack([known for known, _ in self._looks.values()]).round().astype(np.uint8)
        kinds = np.array([kind for _, kind in self._looks.values()])
        np.savez_compressed(body, names=np.array(list(self._looks)), looks=looks, badges=kinds, version=VERSION)
        try:
            write_atomic(self._path, body.getvalue())
        except OSError as exc:
            log.warning("não foi possível guardar o desenho de %s: %s", name, exc)

    def recall(self, look: np.ndarray, badge: str) -> str | None:
        """De quem é este desenho; None = ninguém, ou mais de um (só o nome na tela resolve)."""
        kind = badge_kind(badge)
        names = [name for name, (known, known_kind) in self._looks.items() if same_drawing(known, known_kind, look, kind)]
        return names[0] if len(names) == 1 else None
