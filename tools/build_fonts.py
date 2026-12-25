"""Gera as fontes embutidas (ui/assets/fonts) a partir da Saira variável.

Uso: pip install fonttools
     python tools/build_fonts.py Saira[wdth,wght].ttf

Origem: https://github.com/google/fonts/tree/main/ofl/saira (licença OFL, que
permite alterar e redistribuir). Cada peso vira uma família própria, de peso
"Regular": assim o Windows e o Linux escolhem o arquivo certo pelo nome, sem
negrito falso nem peso trocado. Só ficam os caracteres latinos e a pontuação.
"""

from __future__ import annotations

import sys
from pathlib import Path

from fontTools import subset
from fontTools.ttLib import TTFont
from fontTools.varLib.instancer import instantiateVariableFont

OUT = Path(__file__).resolve().parents[1] / "ui" / "assets" / "fonts"
WEIGHTS = {"Light": 300, "Text": 400, "Medium": 500}
KEEP = [*range(0x20, 0x180), *range(0x2010, 0x2040), 0x20AC, 0x2122, 0x2192, 0x2212, 0x221E]


def build(source: str, name: str, weight: int) -> Path:
    font = instantiateVariableFont(TTFont(source), {"wght": weight, "wdth": 100})
    subsetter = subset.Subsetter(subset.Options(layout_features=["*"], name_IDs=["*"], hinting=False))
    subsetter.populate(unicodes=KEEP)
    subsetter.subset(font)
    family = f"WF Saira {name}"
    table = font["name"]
    for record in list(table.names):
        if record.nameID in (16, 17, 21, 22, 25):
            table.removeNames(nameID=record.nameID)
    for name_id, text in ((1, family), (2, "Regular"), (3, family), (4, family), (6, family.replace(" ", ""))):
        table.setName(text, name_id, 3, 1, 0x409)
    font["OS/2"].usWeightClass = 400
    font["OS/2"].fsSelection = (font["OS/2"].fsSelection & ~0x21) | 0x40
    path = OUT / f"WFSaira-{name}.ttf"
    font.save(path)
    return path


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    for label, value in WEIGHTS.items():
        print(build(sys.argv[1], label, value))
