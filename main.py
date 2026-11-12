"""Ponto de entrada do WF Overlay.

Quando implementado: carrega a config, inicia as fontes de leitura (tela,
EE.log, APIs públicas) e abre a janela do overlay. Só observa, nunca toca no jogo.
"""

from __future__ import annotations

import sys

from config import DEFAULT_CONFIG


def main() -> int:
    """Stub: ainda não inicia o overlay."""
    print(
        "WF Overlay (esqueleto): nada implementado ainda. "
        f"Leituras por segundo: {DEFAULT_CONFIG.reads_per_second}; "
        f"regiões: {', '.join(DEFAULT_CONFIG.regions)}."
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
