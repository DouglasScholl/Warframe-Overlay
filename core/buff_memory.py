"""Os desenhos dos buffs cujo nome já foi lido, guardados de uma missão para outra.

O jogo só escreve o nome quando o buff entra, e nem sempre dá para lê-lo: no começo
da missão entram vários juntos. O desenho não muda; lido o nome uma vez, basta ele.

Medido em quatro prints reais, de missões e tamanhos de tela diferentes (2026-12-25):

- mesmo ícone, sem selo: 0,93 a 0,99;
- ícones diferentes, sem selo: 0,71 no máximo;
- com selo em cima, iguais e diferentes se misturam (0,82 e 0,80): não vale.

O arquivo fica na pasta dos buffs, só na máquina do jogador.
"""

from __future__ import annotations

import io
import logging
from pathlib import Path

import numpy as np

from core.buff_look import likeness
from core.files import write_atomic

log = logging.getLogger(__name__)

MEMORY_FILE = "desenhos.npz"
LEARNED = 0.85  # daqui para cima é o desenho guardado


class LookMemory:
    """Nome do buff -> desenho dele no HUD. path None: só na memória."""

    def __init__(self, path: Path | None = None) -> None:
        self._path = path
        self._looks: dict[str, np.ndarray] = {}
        if path is None or not path.is_file():
            return
        try:
            with np.load(path) as data:
                self._looks = {str(name): look.astype(np.float32) for name, look in zip(data["names"], data["looks"])}
        except Exception as exc:  # zip quebrado, chave que falta, disco: recomeça vazia
            log.warning("desenhos dos buffs ilegíveis, começando de novo: %s", exc)

    def learn(self, name: str, look: np.ndarray) -> None:
        """O nome foi lido na tela embaixo deste desenho."""
        if likeness(self._looks.get(name), look) >= LEARNED:
            return
        self._looks[name] = look
        if self._path is None:
            return
        body = io.BytesIO()
        looks = np.stack(list(self._looks.values())).round().astype(np.uint8)
        np.savez_compressed(body, names=np.array(list(self._looks)), looks=looks)
        try:
            write_atomic(self._path, body.getvalue())
        except OSError as exc:
            log.warning("não foi possível guardar o desenho de %s: %s", name, exc)

    def recall(self, look: np.ndarray, badge: bool) -> str | None:
        """De quem é este desenho; None = ninguém, ou mais de um (só o nome na tela resolve)."""
        if badge:
            return None
        names = [name for name, known in self._looks.items() if likeness(known, look) >= LEARNED]
        return names[0] if len(names) == 1 else None
