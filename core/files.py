"""Gravar um arquivo por inteiro ou não gravar.

Duas threads podem gravar o mesmo cache ao mesmo tempo (o mapa atual e o Codex
leem os mesmos drops). Cada uma escreve no seu temporário e só então troca: quem
lê vê sempre um arquivo inteiro.
"""

from __future__ import annotations

import threading
from pathlib import Path


def write_atomic(path: Path, body: bytes) -> None:
    """Troca o conteúdo do arquivo de uma vez. Levanta OSError e deixa o antigo no lugar."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(f"{path.name}.{threading.get_ident()}.tmp")
    try:
        temp.write_bytes(body)
        temp.replace(path)
    except OSError:
        temp.unlink(missing_ok=True)
        raise
