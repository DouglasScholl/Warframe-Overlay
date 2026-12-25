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
MAX_NAMES = 60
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
                if len(reads) >= MAX_NAMES:
                    oldest = next((n for n, count in reads.items() if count == 1), None)
                    if oldest is None:
                        return
                    del reads[oldest]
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
            self._write({name: IGNORED if name in names else count for name, count in reads.items()})
