"""Gera core/data/buff_catalog.json a partir do warframe-items (WFCD).

Uso (no repositório, com internet): python -m tools.build_buff_catalog [pasta_de_cache]
Rodar de novo quando sair conteúdo novo do jogo e commitar o JSON e o .npz.

Também gera core/data/buff_icons.npz: a impressão do ícone de cada arcano e
habilidade do catálogo, a partir das imagens do WFCD (só PNG com transparência:
é o desenho que o HUD mostra). A pasta de cache evita baixar as imagens de novo.

Os textos curtos de quem não tem atributo claro, e os buffs que o WFCD não lista
(status, passivas, evoluções Incarnon, decretos), vêm de tools/buff_notes.json. Os
motes da Wisp vêm de tools/buff_extras.json: o efeito e a impressão 24x24 do ícone
(int8 em base64), tirada de um print do HUD.
"""

from __future__ import annotations

import base64
import json
import sys
import urllib.request
from pathlib import Path

import cv2
import numpy as np

from core.buff_catalog import CATALOG_FILE, build_catalog, save_catalog, with_notes
from core.buff_icons import ICONS_FILE, reference_print, save_bank
from core.buffs import Effect

BASE = "https://raw.githubusercontent.com/WFCD/warframe-items/master/data/json/{}.json"
EXTRAS_FILE = Path(__file__).parent / "buff_extras.json"
NOTES_FILE = Path(__file__).parent / "buff_notes.json"
IMAGE = "https://raw.githubusercontent.com/WFCD/warframe-items/master/data/img/{}"


def image(name: str, cache: Path | None) -> bytes:
    cached = cache / name if cache else None
    if cached and cached.is_file() and cached.stat().st_size:
        return cached.read_bytes()
    request = urllib.request.Request(IMAGE.format(name), headers={"User-Agent": "wf-overlay"})
    with urllib.request.urlopen(request, timeout=60) as response:
        body = response.read()
    if cached:
        cached.parent.mkdir(parents=True, exist_ok=True)
        cached.write_bytes(body)
    return body


def icon_sources(arcanes: list[dict], warframes: list[dict]) -> dict[str, str]:
    """Nome do buff -> imagem do WFCD, para arcanos e habilidades."""
    sources: dict[str, str] = {}
    for item in arcanes:
        if isinstance(item.get("imageName"), str):
            sources.setdefault(item["name"], item["imageName"])
    for frame in warframes:
        for ability in frame.get("abilities") or []:
            if isinstance(ability.get("imageName"), str):
                sources.setdefault(ability["name"], ability["imageName"])
    return sources


def extras() -> dict[str, tuple[Effect, np.ndarray]]:
    """Buffs fora do WFCD: nome -> (efeito, impressão do ícone)."""
    found = {}
    for name, item in json.loads(EXTRAS_FILE.read_text(encoding="utf-8")).items():
        sample = np.frombuffer(base64.b64decode(item["print"]), np.int8).astype(np.float32)
        found[name] = (Effect(item["attribute"]), sample / float(np.linalg.norm(sample)))
    return found


def fetch(name: str) -> list[dict]:
    request = urllib.request.Request(BASE.format(name), headers={"User-Agent": "wf-overlay"})
    with urllib.request.urlopen(request, timeout=60) as response:
        return json.loads(response.read())


def main() -> None:
    cache = Path(sys.argv[1]) if len(sys.argv) > 1 else None
    mods, arcanes, warframes = fetch("Mods"), fetch("Arcanes"), fetch("Warframes")
    catalog = with_notes(build_catalog(mods, arcanes, warframes), json.loads(NOTES_FILE.read_text(encoding="utf-8")))
    more = extras()
    catalog.update({name: effect for name, (effect, _) in more.items()})
    save_catalog(CATALOG_FILE, catalog)
    print(f"{len(catalog)} buffs em {CATALOG_FILE}")
    for name in sorted(name for name, e in catalog.items() if not e.attribute):
        print(f"  sem texto (escreva em {NOTES_FILE.name}): {name}")

    names, prints = [], []
    for name, file in sorted(icon_sources(arcanes, warframes).items()):
        if name not in catalog or not file.lower().endswith(".png"):
            continue
        try:
            raw = cv2.imdecode(np.frombuffer(image(file, cache), np.uint8), cv2.IMREAD_UNCHANGED)
        except OSError as exc:
            print(f"  sem imagem para {name}: {exc}")
            continue
        if raw is None or raw.ndim != 3 or raw.shape[2] != 4:
            continue  # sem transparência não dá para separar o desenho
        sample = reference_print(raw)
        if sample is not None:
            names.append(name)
            prints.append(sample)
    names += more
    prints += [sample for _, sample in more.values()]
    save_bank(ICONS_FILE, names, prints)
    print(f"{len(names)} ícones em {ICONS_FILE}")


if __name__ == "__main__":
    main()
