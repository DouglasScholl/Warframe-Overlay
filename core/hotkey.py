"""Atalho global de teclado: texto da config -> códigos do Windows.

O atalho é registrado com RegisterHotKey (ver ui/hotkey.py): o Windows avisa o
overlay quando a combinação é pressionada. Não é hook de teclado, não lê outras
teclas e não envia nada ao jogo. Efeito colateral: enquanto o overlay roda, o
jogo deixa de receber ESTA combinação, por isso o padrão evita teclas do jogo.
"""

from __future__ import annotations

MOD_ALT = 0x0001
MOD_CONTROL = 0x0002
MOD_SHIFT = 0x0004
MOD_WIN = 0x0008
MOD_NOREPEAT = 0x4000

_MODIFIERS = {
    "ctrl": MOD_CONTROL,
    "control": MOD_CONTROL,
    "alt": MOD_ALT,
    "shift": MOD_SHIFT,
    "win": MOD_WIN,
}


def _virtual_key(key: str) -> int:
    upper = key.upper()
    if len(upper) == 1 and (upper.isascii() and upper.isalnum()):
        return ord(upper)  # VK de A-Z e 0-9 é o próprio código ASCII
    if upper.startswith("F") and upper[1:].isdigit() and 1 <= int(upper[1:]) <= 24:
        return 0x70 + int(upper[1:]) - 1  # VK_F1 = 0x70
    raise ValueError(f"tecla não suportada: {key!r} (use A-Z, 0-9 ou F1-F24)")


def parse_hotkey(text: str) -> tuple[int, int]:
    """ "Ctrl+Shift+O" -> (modificadores, tecla virtual).

    Exige ao menos um modificador, para não roubar uma tecla solta do jogo.
    """
    parts = [part.strip() for part in text.split("+")]
    if len(parts) < 2 or not all(parts):
        raise ValueError(f"atalho inválido: {text!r} (ex.: Ctrl+Shift+O)")
    modifiers = 0
    for name in parts[:-1]:
        flag = _MODIFIERS.get(name.casefold())
        if flag is None:
            raise ValueError(f"modificador desconhecido: {name!r} (Ctrl, Alt, Shift, Win)")
        modifiers |= flag
    return modifiers, _virtual_key(parts[-1])
