"""Lê cards de riven a partir das linhas do OCR.

Calibrado com prints reais (jogo em inglês, 1440x900) das telas de mods e de
reroll. O card tem, de cima para baixo: o custo do mod no canto (10 a 18, que
revela o rank), o título "<Arma> <sufixo>" em uma ou duas linhas, de 2 a 4
linhas de stat e a linha "MR <n>".

Particularidades vistas no OCR real e tratadas aqui:
- espaços e hífens comidos ("+6,3%AmmoMaximum", "Burston lgni" + "ampiada");
- vírgula ou ponto como separador decimal ("+11,8%", "+102.9%");
- ícone de elemento lido como letra ("+11,8%AHeat");
- sinal de menos perdido ("41,5%AmmoMaximum");
- linha cortada pelo cursor do mouse ("+169.3%" e "tical Chance" separados);
- stat quebrado em duas linhas ("Fire Rate (x2 for" + "Bows)").
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from core.game_window import Rect
from core.ocr import TextLine
from core.riven import RivenCard, RivenStat
from core.riven_data import RivenData

# Antes do sinal pode haver até 2 caracteres de lixo: o cadeado de um stat
# travado (LOCK TRAIT) é lido como "0" ou "O" ("0+169,3%Critical").
_STAT = re.compile(
    r"^\s*(?:\S{0,2}?(?=[+\-−–—]))?(?P<sign>[+\-−–—xX×]?)\s*(?P<number>\d{1,4}(?:[.,]\d{1,2})?)\s*(?P<unit>[%s]?)\s*"
    r"(?P<name>[A-Za-z].*)$"
)
_LOOKS_LIKE_STAT = re.compile(r"^\s*[+\-−–—xX×]?\s*\d")
_DRAIN = re.compile(r"^(1[0-8])\D{0,2}$")
MIN_DRAIN = 10  # custo de um riven no rank 0; cada rank soma 1


@dataclass(frozen=True)
class _Row:
    text: str
    box: Rect

    @property
    def bottom(self) -> int:
        return self.box.top + self.box.height

    @property
    def right(self) -> int:
        return self.box.left + self.box.width

    @property
    def center_x(self) -> float:
        return self.box.left + self.box.width / 2


def merge_rows(lines: list[TextLine]) -> list[_Row]:
    """Junta pedaços da mesma linha visual (o cursor pode parti-la em dois)."""
    rows: list[_Row] = []
    for line in sorted(lines, key=lambda l: (l.box.left, l.box.top)):
        box = line.box
        for index, row in enumerate(rows):
            smaller = min(row.box.height, box.height)
            same_height = (
                abs((row.box.top + row.box.height / 2) - (box.top + box.height / 2)) < 0.5 * smaller
            )
            gap = box.left - row.right
            # Só pedaços próximos (o cursor esconde até uma altura de linha) e com
            # letra do mesmo tamanho: o texto de um card vizinho tem outra altura.
            similar = max(row.box.height, box.height) < 1.35 * smaller
            if same_height and similar and -row.box.width < gap < 1.2 * smaller:
                left = min(row.box.left, box.left)
                top = min(row.box.top, box.top)
                merged = Rect(
                    left,
                    top,
                    max(row.right, box.left + box.width) - left,
                    max(row.bottom, box.top + box.height) - top,
                )
                rows[index] = _Row(f"{row.text} {line.text}", merged)
                break
        else:
            rows.append(_Row(line.text, box))
    return sorted(rows, key=lambda r: (r.box.top, r.box.left))


def _continuation(row: _Row, rows: list[_Row]) -> str:
    """Texto da linha logo abaixo, se for a continuação de um nome quebrado
    ("+169,3% Critical" em uma linha e "Chance" na outra)."""
    for other in rows:
        step = other.box.top - row.box.top
        if (
            0 < step < 1.8 * row.box.height
            and _same_column(row, other)
            and not any(char.isdigit() for char in other.text)
        ):
            return other.text
    return ""


def _parse_stat(row: _Row, data: RivenData, rows: list[_Row] = ()) -> RivenStat | None:
    match = _STAT.match(row.text)
    if not match:
        return None
    name = match["name"]
    if not data.is_stat_name(name):
        # O nome pode ter quebrado de linha: tenta com a linha de baixo.
        joined = f"{name} {_continuation(row, list(rows))}".strip()
        if joined == name or not data.is_stat_name(joined):
            return None
        name = joined
    number = float(match["number"].replace(",", "."))
    sign = match["sign"]
    if sign in "xX×" and sign:
        # Stat de facção: o jogo mostra o multiplicador ("x1,05" = +0,05).
        value = number - 1
        return RivenStat(name, value, signed=True) if value else None
    if sign in "-−–—" and sign:
        return RivenStat(name, -number)
    return RivenStat(name, number, signed=bool(sign))


def _same_column(a: _Row, b: _Row) -> bool:
    return abs(a.center_x - b.center_x) < 0.6 * max(a.box.width, b.box.width)


def _find_title(
    rows: list[_Row], first_stat: _Row, data: RivenData
) -> tuple[str, str, _Row] | None:
    """Título acima dos stats, em uma ou duas linhas.

    Devolve (arma, texto do título, linha de cima). Olha até quatro linhas
    acima, porque um stat não reconhecido (ou a segunda metade de um stat
    quebrado) pode ficar entre o título e o primeiro stat lido.
    """
    height = first_stat.box.height
    above = [
        row
        for row in rows
        if row.bottom <= first_stat.box.top + 0.4 * height
        and first_stat.box.top - row.bottom < 5.5 * height
        and _same_column(row, first_stat)
        and row is not first_stat
    ]
    above.sort(key=lambda r: -r.box.top)  # de baixo para cima
    above = above[:4]
    # Uma linha, ou duas vizinhas (título quebrado), começando pelas mais próximas.
    candidates: list[tuple[str, _Row]] = []
    for index, row in enumerate(above):
        # A segunda metade de um título não tem dígitos; uma linha com dígitos
        # é resto de stat e não deve ser colada ao título.
        if index + 1 < len(above) and not any(char.isdigit() for char in row.text):
            upper = above[index + 1]
            candidates.append((f"{upper.text} {row.text}", upper))
        candidates.append((row.text, row))
    for text, top_row in candidates:
        if _LOOKS_LIKE_STAT.match(text):
            continue
        weapon = data.find_weapon_prefix(text)
        if weapon is not None:
            return weapon.name, text, top_row
    return None


def _find_rank(lines: list[TextLine], title: _Row, last_stat: _Row) -> int | None:
    """Rank pelo custo do mod, mostrado no canto superior direito do card."""
    card_height = last_stat.bottom - title.box.top
    for line in lines:
        match = _DRAIN.match(line.text.strip())
        if not match:
            continue
        above_title = 0 < title.box.top - line.box.top < 2.0 * card_height + 6 * title.box.height
        to_the_right = line.box.left > title.center_x
        # Dentro do próprio card: o custo de um card vizinho fica mais longe.
        inside = line.box.left - title.right < 0.35 * title.box.width
        if above_title and to_the_right and inside:
            return int(match[1]) - MIN_DRAIN
    return None


def _clean_title(text: str) -> str:
    """Título para exibir: une o hífen de um título quebrado em duas linhas."""
    return re.sub(r"-\s+", "-", " ".join(text.split()))


@dataclass(frozen=True)
class ParsedCard:
    card: RivenCard
    title_height: int


def parse_cards(lines: list[TextLine], data: RivenData) -> list[ParsedCard]:
    """Todos os cards de riven legíveis nas linhas, do maior para o menor."""
    rows = merge_rows(lines)
    stat_rows = [(row, stat) for row in rows if (stat := _parse_stat(row, data, rows))]

    blocks: list[list[tuple[_Row, RivenStat]]] = []
    for row, stat in stat_rows:
        for block in blocks:
            last = block[-1][0]
            # As linhas de um card são coladas (as caixas até se sobrepõem), e um
            # stat quebrado em duas linhas deixa um vão de quase duas alturas.
            step = row.box.top - last.box.top
            if 0 < step < 2.6 * last.box.height and _same_column(row, last):
                block.append((row, stat))
                break
        else:
            blocks.append([(row, stat)])

    found = []
    for block in blocks:
        if not 2 <= len(block) <= 4:
            continue
        title = _find_title(rows, block[0][0], data)
        if title is None:
            continue
        weapon, title_text, title_row = title
        rank = _find_rank(lines, title_row, block[-1][0])
        card = RivenCard(weapon, tuple(stat for _, stat in block), rank, _clean_title(title_text))
        found.append(ParsedCard(card, title_row.box.height))
    return sorted(found, key=lambda parsed: -parsed.title_height)


def parse_main_card(lines: list[TextLine], data: RivenData) -> RivenCard | None:
    """O card em destaque (o de texto maior), ou None se não há riven legível."""
    cards = parse_cards(lines, data)
    return cards[0].card if cards else None
