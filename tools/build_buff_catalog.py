"""Gera core/data/buff_catalog.json a partir do warframe-items (WFCD).

Uso (no repositório, com internet): python -m tools.build_buff_catalog
Rodar de novo quando sair conteúdo novo do jogo e commitar o JSON.
"""

from __future__ import annotations

import json
import urllib.request

from core.buff_catalog import CATALOG_FILE, build_catalog, save_catalog

BASE = "https://raw.githubusercontent.com/WFCD/warframe-items/master/data/json/{}.json"


def fetch(name: str) -> list[dict]:
    request = urllib.request.Request(BASE.format(name), headers={"User-Agent": "wf-overlay"})
    with urllib.request.urlopen(request, timeout=60) as response:
        return json.loads(response.read())


def main() -> None:
    catalog = build_catalog(fetch("Mods"), fetch("Arcanes"), fetch("Warframes"))
    save_catalog(CATALOG_FILE, catalog)
    with_attr = sum(1 for e in catalog.values() if e.attribute)
    print(f"{len(catalog)} buffs ({with_attr} com atributo) em {CATALOG_FILE}")


if __name__ == "__main__":
    main()
