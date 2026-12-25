"""Nomes de buff que o jogo escreveu na tela e que não estão em Meus buffs.

O leitor já lê o nome embaixo dos ícones; quando ele não está no cadastro, fica
anotado aqui (na pasta dos buffs, só na máquina do jogador) para a janela Meus
buffs oferecer. É o próprio jogo dizendo o que falta no catálogo.
"""

from __future__ import annotations

import json
import logging
import threading
from pathlib import Path

from core.buffs import Effect, Registry, _key

log = logging.getLogger(__name__)

UNKNOWN_FILE = "nao_cadastrados.json"
MIN_READS = 2  # lido uma vez só pode ser erro do OCR
FULL = 9  # daqui em diante não conta mais: nada de gravar a cada leitura
MAX_NAMES = 60  # à espera do jogador; e outro tanto de ignorados
IGNORED = 0  # o jogador disse que não é buff: segue anotado, para não voltar

_lock = threading.Lock()  # o leitor de tela anota numa thread; a janela lê e ignora em outra


class UnknownBuffs:
    """Arquivo {"Nome": vezes que foi lido}. Falha de disco nunca interrompe a leitura."""

    def __init__(self, path: Path) -> None:
        self._path = path

    def _read(self) -> dict[str, int]:
        try:
            raw = json.loads(self._path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        if not isinstance(raw, dict):
            return {}
        return {name: count for name, count in raw.items() if isinstance(count, int) and _key(name)}

    def _write(self, reads: dict[str, int]) -> None:
        try:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            temp = self._path.with_suffix(".tmp")
            temp.write_text(json.dumps(reads, indent=1, ensure_ascii=False), encoding="utf-8")
            temp.replace(self._path)
        except OSError as exc:
            log.warning("não foi possível anotar os buffs fora do cadastro: %s", exc)

    def saw(self, name: str) -> None:
        """O leitor leu este nome e ele não está no cadastro."""
        with _lock:
            reads = self._read()
            found = Registry([(known, Effect()) for known in reads]).match(name)
            known = found[0] if found else None
            if known is None:
                waiting = [n for n, count in reads.items() if count != IGNORED]
                if len(waiting) >= MAX_NAMES:
                    # Sai o lido uma vez só há mais tempo; se todos foram confirmados, o mais antigo.
                    del reads[next((n for n in waiting if reads[n] == 1), waiting[0])]
                reads[name] = 1
            elif reads[known] == IGNORED or reads[known] >= FULL:
                return
            else:
                count = reads.pop(known) + 1
                # "Void Lulla" era o nome cortado de "Void Lullaby": fica o inteiro.
                whole = name if _key(name).startswith(_key(known)) else known
                reads[whole] = count
            self._write(reads)

    def names(self, registry: Registry) -> list[str]:
        """Os que valem oferecer, do mais visto ao menos; fora os que o cadastro já tem."""
        with _lock:
            reads = self._read()
        seen = [name for name, count in reads.items() if count >= MIN_READS and registry.match(name) is None]
        return sorted(seen, key=lambda name: -reads[name])

    def ignore(self, names: list[str]) -> None:
        with _lock:
            reads = self._read()
            waiting = {name: count for name, count in reads.items() if count != IGNORED and name not in names}
            ignored = [name for name, count in reads.items() if count == IGNORED]
            ignored += [name for name in names if name in reads and name not in ignored]
            self._write(waiting | dict.fromkeys(ignored[-MAX_NAMES:], IGNORED))

    def forget(self, registry: Registry) -> None:
        """Tira os que já entraram no cadastro, para dar lugar a outros."""
        with _lock:
            reads = self._read()
            left = {name: count for name, count in reads.items() if registry.match(name) is None}
            if len(left) < len(reads):
                self._write(left)
