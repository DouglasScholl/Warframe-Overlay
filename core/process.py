"""Ajustes do próprio processo do overlay. Nada aqui toca no jogo."""

from __future__ import annotations

import sys

BELOW_NORMAL_PRIORITY_CLASS = 0x00004000


def lower_priority() -> bool:
    """Baixa a prioridade do processo do overlay, para o jogo ter a CPU primeiro.

    Só afeta este processo. Devolve True se conseguiu (apenas no Windows).
    """
    if sys.platform != "win32":
        return False
    import ctypes

    kernel32 = ctypes.windll.kernel32
    return bool(kernel32.SetPriorityClass(kernel32.GetCurrentProcess(), BELOW_NORMAL_PRIORITY_CLASS))
