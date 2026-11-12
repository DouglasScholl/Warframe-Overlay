"""Leitura do EE.log: somente leitura, sem escrita e sem manter lock.

O formato das linhas NÃO está definido aqui. As regex serão configuráveis e
escritas a partir de amostras reais do log.
"""

from __future__ import annotations

from pathlib import Path


class EELogReader:
    """Lê linhas novas do EE.log abrindo e fechando o arquivo a cada leitura."""

    def __init__(self, path: Path) -> None:
        self.path = path

    def read_new_lines(self) -> list[str]:
        """Devolve as linhas adicionadas desde a última chamada."""
        raise NotImplementedError

    def current_mission(self) -> str | None:
        """Nome da missão/mapa atual, ou None se desconhecido."""
        raise NotImplementedError
