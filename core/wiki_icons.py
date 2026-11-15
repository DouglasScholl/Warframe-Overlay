"""Índice ícone -> atributo, montado da página "Buff & Debuff/Icons" da wiki.

A página (wiki.warframe.com) tem uma tabela com os ícones genéricos de buff e
debuff: um por atributo ("Ability Strength", "Critical Hit Chance", "Toxin"...),
com o tipo (Buff, Debuff, Status Debuff / Buff...) e quem dá o efeito.

O jogador salva a página no navegador ("Página da Web, completa"): o .html e a
pasta "<nome>_files" com as imagens. O overlay lê os dois NO PC DELE e guarda só
as assinaturas dos ícones em atlas.json. Nada da wiki entra no repositório, e a
wiki nunca é consultada pela rede (regra 5).

Os ícones da wiki são brancos sobre fundo transparente; a assinatura usa a
forma (alfa x brilho), comparável à do HUD (intensidade do azul).
"""

from __future__ import annotations

import html
import json
import re
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from core.buffs import SIGNATURE_PX, similarity

ATLAS_FILE = "atlas.json"
ATLAS_THRESHOLD = 0.70  # NÃO VERIFICADO com o HUD real: ajustar com prints
_TABLE = re.compile(r'<table class="listtable[^"]*">(.*?)</table>', re.S)
_ROW = re.compile(r"<tr>(.*?)</tr>", re.S)
_CELL = re.compile(r"<td[^>]*>(.*?)</td>", re.S)
_HEAD = re.compile(r"<th[^>]*>(.*?)</th>", re.S)
_SRC = re.compile(r'src="([^"]+)"')


class WikiPageError(Exception):
    """Página inutilizável. Mensagem curta, própria para a janela."""


@dataclass(frozen=True)
class WikiIcon:
    name: str  # atributo ou efeito: "Critical Hit Chance", "Roar"
    kind: str  # "Buff", "Debuff", "Status Debuff / Buff", "Ability Buff"...
    sources: str  # quem dá: "Argon Scope • Cat's Eye • ..."
    icon: str  # caminho da imagem como está no .html ("./..._files/x.png")

    @property
    def debuff(self) -> bool:
        """Só debuff puro; "Status Debuff / Buff" pode ser os dois e fica como buff."""
        return "debuff" in self.kind.casefold() and "buff" not in self.kind.casefold().replace("debuff", "")


def _text(fragment: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", fragment))).strip()


def parse_wiki_page(page: str) -> list[WikiIcon]:
    """Linhas da tabela com Nome, Ícone, Tipo, Alvo e Fonte. Sem ícone = fora."""
    icons: list[WikiIcon] = []
    for table in _TABLE.findall(page):
        rows = _ROW.findall(table)
        if not rows:
            continue
        heads = [_text(h).casefold() for h in _HEAD.findall(rows[0])]
        if not heads or heads[0] != "name" or "icon" not in heads:
            continue  # a segunda tabela ("Unnamed Icons") não tem nome
        col_icon, col_type = heads.index("icon"), heads.index("type") if "type" in heads else -1
        col_src = next((i for i, h in enumerate(heads) if h.startswith("source")), -1)
        for row in rows[1:]:
            cells = _CELL.findall(row)
            if len(cells) <= col_icon:
                continue
            found = _SRC.findall(cells[col_icon])
            if not found:
                continue
            icons.append(
                WikiIcon(
                    _text(cells[0]),
                    _text(cells[col_type]) if 0 <= col_type < len(cells) else "",
                    _text(cells[col_src]) if 0 <= col_src < len(cells) else "",
                    html.unescape(found[0]),
                )
            )
    if not icons:
        raise WikiPageError("tabela de ícones não encontrada na página")
    return icons


def icon_signature(image: np.ndarray) -> np.ndarray | None:
    """Assinatura de um ícone da wiki (PNG com transparência). None se vazio."""
    import cv2

    if image.ndim == 2:
        shape = image.astype(np.float32) / 255
    else:
        rgb = image[:, :, :3].astype(np.float32).mean(axis=2) / 255
        alpha = image[:, :, 3].astype(np.float32) / 255 if image.shape[2] == 4 else np.ones_like(rgb)
        # Ícones "xWhite" = forma clara; "xBlack" = forma escura sobre transparente.
        opaque = rgb[alpha > 0.5]
        light = opaque.mean() > 0.5 if opaque.size else True
        shape = alpha * (rgb if light else 1 - rgb)
    ys, xs = np.nonzero(shape > 0.3)
    if not ys.size:
        return None
    shape = shape[ys.min() : ys.max() + 1, xs.min() : xs.max() + 1]
    small = cv2.resize(shape, (SIGNATURE_PX, SIGNATURE_PX), interpolation=cv2.INTER_AREA).ravel()
    small -= small.mean()
    norm = float(np.linalg.norm(small))
    return small / norm if norm else None


@dataclass(frozen=True)
class AtlasEntry:
    name: str
    debuff: bool
    sig: np.ndarray


class BuffAtlas:
    """Assinaturas dos ícones importados da wiki, guardadas em atlas.json."""

    def __init__(self, entries: list[AtlasEntry] | None = None) -> None:
        self.entries = list(entries or [])

    def __len__(self) -> int:
        return len(self.entries)

    def match(self, sig: np.ndarray, threshold: float = ATLAS_THRESHOLD) -> AtlasEntry | None:
        best, best_score = None, threshold
        for entry in self.entries:
            score = similarity(sig, entry.sig)
            if score >= best_score:
                best, best_score = entry, score
        return best

    def save(self, path: Path) -> None:
        data = [
            {"name": e.name, "debuff": e.debuff, "sig": [round(float(v), 4) for v in e.sig]}
            for e in self.entries
        ]
        path.parent.mkdir(parents=True, exist_ok=True)
        temp = path.with_suffix(".tmp")
        temp.write_text(json.dumps(data), encoding="utf-8")
        temp.replace(path)

    @classmethod
    def load(cls, path: Path) -> BuffAtlas:
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
            entries = [
                AtlasEntry(str(i["name"]), bool(i["debuff"]), np.asarray(i["sig"], np.float32))
                for i in raw
            ]
        except (OSError, ValueError, KeyError, TypeError):
            return cls()
        return cls([e for e in entries if e.sig.size == SIGNATURE_PX * SIGNATURE_PX])


def import_wiki_page(html_path: Path) -> tuple[BuffAtlas, list[str]]:
    """Lê a página salva e as imagens da pasta ao lado.

    Devolve o atlas e a lista de ícones que não foram achados (imagem ausente).
    Levanta WikiPageError se a página não servir.
    """
    import cv2

    try:
        page = html_path.read_text(encoding="utf-8", errors="replace")
    except OSError as exc:
        raise WikiPageError(f"não foi possível ler a página ({exc})") from exc
    entries, missing = [], []
    for icon in parse_wiki_page(page):
        image_path = (html_path.parent / icon.icon).resolve()
        image = cv2.imread(str(image_path), cv2.IMREAD_UNCHANGED) if image_path.exists() else None
        sig = icon_signature(image) if image is not None else None
        if sig is None:
            missing.append(icon.name)
            continue
        entries.append(AtlasEntry(icon.name, icon.debuff, sig))
    if not entries:
        raise WikiPageError(
            "nenhuma imagem encontrada: salve a página como 'Página da Web, completa', "
            "para o navegador criar a pasta _files ao lado do .html"
        )
    return BuffAtlas(entries), missing
