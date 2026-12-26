"""Onde estão os buffs no HUD: acha os ícones primeiro e só depois lê os textos.

O HUD do Warframe é inclinado e balança com o movimento, os buffs mudam de lugar
e podem ocupar mais de uma linha, e os do companheiro e do esquadrão aparecem
logo abaixo. Por isso nada aqui supõe uma faixa horizontal fixa:

1. ícones: manchas na cor do HUD, no tamanho de um ícone;
2. linhas: ícones alinhados numa reta (inclinada ou não) com passo regular;
3. dono: os do jogador ficam a ~43 px um do outro; os do companheiro, a ~35 px e
   com o número colado no ícone. Só os do jogador são lidos;
4. número e selo: cada um no seu lugar em relação ao ícone, lidos um a um.

Medidas em pixels de 1440x900, tiradas dos prints reais de 1440x900 (2026-11-15)
e 1920x1200 (2026-12-25). A segunda linha do jogador ainda não foi vista em print:
é reconhecida pelo mesmo passo da primeira.
"""

from __future__ import annotations

import itertools
import re
from dataclasses import dataclass, field, replace

import numpy as np

from core.buff_look import MIN_INK, is_debuff, portrait, red_ink
from core.hud_color import Color, recolor
from core.ocr import LineReader
from core.screen import Image

MIN_PITCH, MAX_PITCH = 29, 58  # distância entre ícones vizinhos: ~43 do jogador, ~35 do companheiro
PITCH = 43  # a do jogador, quando a linha tem um ícone só
TEAM_PITCH_MAX = 38.5
VALUE_DY = 22  # do centro do ícone ao centro do número
BADGE_DY = -11  # e ao do selo
BADGE_CLEAR = 6  # px entre os centros do selo e do número da linha de cima: menos que isso é ele que está ali
TEAM_VALUE_MAX = 18  # número mais perto que isso do ícone = linha do companheiro
ROW_GAP, ROW_SLACK = 43, 8  # px entre as linhas do jogador (42 a 43,3 no print), com folga para o selo
# Tamanho de um ícone. O do Molt Augmented tem 40 px de largura (visto em 2026-12-25), mais a
# folga da escala medida e do balanço do HUD.
MIN_W, MAX_W, MIN_H, MAX_H = 9, 46, 8, 42
STROKE = 15  # px: maior espessura de um traço de ícone
ICON_WIDTH = 24  # px: ícone típico
JOIN = 2  # px: partes do mesmo ícone separadas por até o dobro disso
WHOLE = 18  # px: menos que isso, ao lado de um ícone cortado pela borda, é só um pedaço dele
NAME_TOP, NAME_BOTTOM = 32, 70  # do centro dos ícones ao nome (visto a 35-62)
NAME_SIDE = 90  # px: o nome pode passar dos ícones das pontas
# A seta entre o número e o nome, em pixels de 1440x900. Nos 43 nomes com ela, da gravação de
# 2026-12-25 e dos prints: nota de 0,72 ou mais, contraste de 0,37 ou mais, e a até 1,5 px do
# ícone. Apagada a seta, o que sobra tem nota de até 0,55, ou contraste de até 0,10.
ARROW = np.float32([
    [0, 0, 0, 0, 0, 0, 0, 0, 0],
    [0, 0, 0, 0, 1, 0, 0, 0, 0],
    [0, 0, 0, 1, 1, 1, 0, 0, 0],
    [0, 0, 1, 1, 1, 1, 1, 0, 0],
    [0, 0, 1, 1, 1, 1, 1, 0, 0],
    [0, 0, 0, 0, 0, 0, 0, 0, 0],
    [0, 0, 0, 0, 0, 0, 0, 0, 0],
])
ARROW_SCORE = 0.65
ARROW_CONTRAST = 0.2  # quanto ela se parece com a cor do texto mais que o que está em volta
ARROW_ROWS = 2, 15  # linhas da faixa onde ela aparece; o texto vem logo abaixo
ARROW_SIDE = 8  # px que ela pode passar das pontas do texto
ARROW_COLOR = 110  # diferença até a cor do texto que ainda conta
SAME_LINE = 20  # px de altura entre dois pedaços da mesma fila; a linha de baixo fica a uns 48
NAME_INK = 40  # px de texto: menos que isso não é um nome
NAME_LIGHT, NAME_DETAIL = 95, 40  # brilho do traço do nome, em qualquer cor, e quanto ele se destaca
LINE_TOLERANCE = 5  # px: os desenhos têm alturas diferentes, o centro varia
MAX_SLOPE = 0.16
MAX_GAP = 3  # passos: até 2 ícones seguidos que a cor não achou (ex.: debuff)
NUMBER_TOP, NUMBER_BOTTOM = 55, 100  # altura dos números do jogador (1ª linha), com folga
MAX_NUMBERS = 12  # números lidos quando não há ícone ciano
MIN_SCORE = 0.6  # confiança mínima do OCR de um número
BADGE_COLOR = 60  # diferença entre os canais: mais que isso não é o texto nem o fundo do selo
SURE_SCORE = 0.8  # e daqui para cima não há dúvida
TEXT_LEVEL = 150  # texto do HUD: branco, bem mais claro que o cenário
INFINITE = "∞"  # buff sem prazo (ex.: perto dos motes da Wisp)
LOOKS_INFINITE = {"8", "0", "00", "oo", "co", "o0", "0o", "c0", "o", "∞"}
VALUE = re.compile(r"(?:x\d{1,4}|\d{1,4}%|\d{1,3},\d|\d{1,5})")


@dataclass(frozen=True)
class Icon:
    """Ícone na região capturada, em pixels de 1440x900."""

    x: float  # centro
    y: float
    w: float
    h: float


@dataclass(frozen=True)
class Row:
    icons: tuple[Icon, ...]
    slope: float
    pitch: float

    def y_at(self, x: float) -> float:
        cx = sum(i.x for i in self.icons) / len(self.icons)
        cy = sum(i.y for i in self.icons) / len(self.icons)
        return cy + self.slope * (x - cx)


@dataclass(frozen=True, eq=False)
class HudSlot:
    """Um buff do jogador: posição na fila, desenho e o que está escrito nele."""

    x: float
    y: float
    width: float
    drawing: Image | None  # None: só o número foi achado (ex.: ícone de outra cor)
    value: str = ""
    badge: str = ""
    row: int = 0
    look: Image | None = None  # o desenho em ciano, ou em vermelho, para reconhecer o ícone depois


@dataclass(frozen=True, eq=False)
class HudReading:
    slots: list[HudSlot] = field(default_factory=list)
    rows: list[Row] = field(default_factory=list)  # do jogador, de cima para baixo
    team: list[Row] = field(default_factory=list)
    # Ícones de linhas em que nenhum número foi lido: pode ser cenário azul, ou um buff com
    # cenário claro atrás do número. Só servem para quem reconhece o desenho.
    silent: list[HudSlot] = field(default_factory=list)


def icon_mask(image: Image) -> np.ndarray:
    """Pixels do ciano do HUD que se destacam do que há em volta (imagem em 1440x900).

    Só a cor não basta: céu e luzes azuis do cenário têm o mesmo tom. O traço do
    ícone é fino, e o cenário atrás dele varia devagar.
    """
    import cv2

    b, g, r = (image[:, :, n].astype(np.int16) for n in range(3))
    cyan = np.clip(np.minimum(b, g) - r, 0, 255).astype(np.uint8)
    detail = cv2.morphologyEx(cyan, cv2.MORPH_TOPHAT, np.ones((STROKE, STROKE), np.uint8))
    # Calibrado nos prints reais: ícones de traço fino chegam a B ~100, G ~90.
    return (b > 95) & (g > 80) & (r < 150) & (b - r > 40) & (detail > 28)


def to_reference(image: Image, scale: float) -> Image:
    import cv2

    if scale == 1:
        return image
    size = (max(1, round(image.shape[1] / scale)), max(1, round(image.shape[0] / scale)))
    return cv2.resize(image, size, interpolation=cv2.INTER_AREA if scale > 1 else cv2.INTER_LINEAR)


def find_icons(image: Image) -> list[Icon]:
    """Manchas do tamanho de um ícone, da esquerda para a direita (imagem em 1440x900)."""
    import cv2

    kernel = np.ones((2 * JOIN + 1, 2 * JOIN + 1), np.uint8)
    mask = icon_mask(image).astype(np.uint8)
    joined = cv2.dilate(mask, kernel)
    count, labels, stats, _ = cv2.connectedComponentsWithStats(joined)
    icons = []
    for label, (x, y, w, h, _) in enumerate(stats[1:count], 1):
        if x + w >= image.shape[1]:
            if mask[y : y + h, -1].any():  # cortado pela borda: é o número do escudo, não um buff
                if w <= 2 * MAX_W and h <= 2 * MAX_H:
                    icons += _beside_cut(mask * (labels == label))
                continue
            w = int(np.flatnonzero(mask[y : y + h, x:].any(axis=0))[-1]) + 1 + JOIN  # a folga é que foi cortada
        x, y, w, h = x + JOIN, y + JOIN, w - 2 * JOIN, h - 2 * JOIN
        if w > MAX_W and MIN_H <= h <= MAX_H:
            parts = _part(mask[y : y + h, x : x + w].sum(axis=0))
        else:
            parts = [(0, w)] if w >= MIN_W else []
        if MIN_H <= h <= MAX_H:
            icons += [Icon(x + (a + b) / 2, y + h / 2, float(b - a), float(h)) for a, b in parts]
    return sorted(icons, key=lambda icon: icon.x)


def _beside_cut(mask: np.ndarray) -> list[Icon]:
    """Ícones inteiros que só encostam no que a borda cortou (ex.: na segunda linha, a 3 px do
    ícone do companheiro). Com metade da junta eles se separam."""
    import cv2

    count, _, stats, _ = cv2.connectedComponentsWithStats(cv2.dilate(mask, np.ones((JOIN + 1, JOIN + 1), np.uint8)))
    found = []
    for x, y, w, h, _ in stats[1:count].tolist():
        w, h = w - JOIN, h - JOIN
        if x + w + JOIN < mask.shape[1] and WHOLE <= w <= MAX_W and WHOLE <= h <= MAX_H:
            found.append(Icon(x + JOIN / 2 + w / 2, y + JOIN / 2 + h / 2, float(w), float(h)))
    return found


def _part(ink: np.ndarray) -> list[tuple[int, int]]:
    """Dois ícones largos encostados (ex.: Molt Augmented e o vizinho): onde cada um começa e acaba.

    ink: traços em cada coluna da mancha. Sem uma coluna vazia no meio é um desenho só,
    largo demais para ser um ícone: nada.
    """
    width = len(ink)
    cuts = [n for n in range(max(MIN_W, width - MAX_W), min(MAX_W, width - MIN_W) + 1) if not ink[n]]
    if not cuts:
        return []
    cut = min(cuts, key=lambda n: abs(n - width / 2))
    left, right = np.flatnonzero(ink[:cut]), np.flatnonzero(ink[cut:])
    return [(0, int(left[-1]) + 1), (cut + int(right[0]), width)]


def _steps(distance: float, pitch: float) -> int:
    """Quantos passos cabem na distância; 0 = não é um múltiplo do passo."""
    steps = round(distance / pitch)
    # A perspectiva do HUD muda o passo em até 3% de ponta a ponta; o resto é o desenho.
    return steps if 1 <= steps <= MAX_GAP and abs(distance - steps * pitch) <= 1.5 + 2 * steps + 0.03 * distance else 0


def _line(icons: list[Icon], first: Icon, second: Icon, pitch: float) -> list[Icon]:
    """Ícones na reta dos dois dados, no passo dado, para os dois lados."""
    distance = second.x - first.x
    if abs(second.y - first.y) > MAX_SLOPE * distance + 2 * LINE_TOLERANCE:
        return []
    chain = [first, second]

    def fits(icon: Icon, nearest: Icon) -> bool:
        if not _steps(abs(icon.x - nearest.x), pitch):
            return False
        if len(chain) == 2:  # dois centros dão uma inclinação imprecisa: só não pode fugir
            return abs(icon.y - nearest.y) <= MAX_SLOPE * abs(icon.x - nearest.x) + LINE_TOLERANCE
        a, b = np.polyfit([i.x for i in chain], [i.y for i in chain], 1)
        return abs(icon.y - (a * icon.x + b)) <= LINE_TOLERANCE + 1

    for icon in icons:
        if icon.x > chain[-1].x and fits(icon, chain[-1]):
            chain.append(icon)
    for icon in reversed(icons):
        if icon.x < chain[0].x and fits(icon, chain[0]):
            chain.insert(0, icon)
    return chain


def find_rows(icons: list[Icon]) -> list[Row]:
    """Linhas de ícones, a mais longa primeiro. Ícone sozinho vira uma linha de um.

    O passo é medido na própria linha: muda com a proporção da tela e a escala do HUD.
    """
    left, rows = list(icons), []
    while True:
        best: tuple[int, float, list[Icon], float] | None = None
        for first, second in itertools.combinations(left, 2):
            distance = second.x - first.x
            if MIN_PITCH <= distance <= MAX_PITCH:
                pitch, skipped = distance, 0
            elif TEAM_PITCH_MAX <= distance / 2 <= MAX_PITCH:  # um ícone que a cor não achou no meio
                pitch, skipped = distance / 2, 4
            else:
                continue
            chain = _line(left, first, second, pitch)
            if len(chain) < 2:
                continue
            a, b = np.polyfit([i.x for i in chain], [i.y for i in chain], 1)
            error = max(abs(i.y - (a * i.x + b)) for i in chain) + abs(a) * 10 + skipped
            if best is None or (len(chain), -error) > (best[0], -best[1]):
                best = (len(chain), error, chain, pitch)
        if best is None:
            break
        chain = best[2]
        slope = float(np.polyfit([i.x for i in chain], [i.y for i in chain], 1)[0])
        # Passo pelo vizinho mais comum: um ícone que falta no meio dobra uma das distâncias.
        pitch = float(np.median([g for a, b in itertools.pairwise(chain) if (g := b.x - a.x) <= MAX_PITCH] or [best[3]]))
        rows.append(Row(tuple(chain), float(np.clip(slope, -MAX_SLOPE, MAX_SLOPE)), pitch))
        left = [i for i in left if i not in chain]
    slope = rows[0].slope if rows else 0.0
    return rows + [Row((icon,), slope, 0.0) for icon in left]


def white_mask(image: Image) -> np.ndarray:
    """Texto do HUD: claro e sem cor."""
    low, high = image.min(axis=2).astype(np.int16), image.max(axis=2).astype(np.int16)
    return (low > TEXT_LEVEL) & (high - low < 60)


def _ink(cell: Image, scale: float, level: float) -> np.ndarray | None:
    """Texto da célula, ampliado, pelo contraste com o fundo dela; None = nada escrito."""
    import cv2

    if min(cell.shape[:2]) < 6:
        return None
    gray = cell.min(axis=2)
    dark, light = float(np.median(gray)), float(np.percentile(gray, 98))
    if light < TEXT_LEVEL or light - dark < 40:
        return None
    zoom = 4 / scale
    gray = cv2.resize(gray, None, fx=zoom, fy=zoom, interpolation=cv2.INTER_CUBIC)
    return (gray > dark + level * (light - dark)).astype(np.uint8)


def is_infinite(cell: Image, scale: float) -> bool:
    """O sinal ∞, que o OCR lê como "8": uma peça só, deitada, com dois furos lado a lado
    e fina no meio."""
    import cv2

    for level in (0.5, 0.35, 0.65):
        ink = _ink(cell, scale, level)
        if ink is None:
            return False
        contours, tree = cv2.findContours(ink, cv2.RETR_CCOMP, cv2.CHAIN_APPROX_SIMPLE)
        if tree is None:
            continue
        areas = [cv2.contourArea(c) if t[3] < 0 else 0.0 for c, t in zip(contours, tree[0])]
        biggest = int(np.argmax(areas))
        x, y, w, h = cv2.boundingRect(contours[biggest])
        holes = sorted(
            cv2.boundingRect(c) for c, t in zip(contours, tree[0]) if t[3] == biggest and cv2.contourArea(c) > 8
        )
        if areas[biggest] < 0.8 * sum(areas) or len(holes) != 2 or not 1.35 <= w / h <= 2.4 or not 24 <= h <= 60:
            continue
        middle = np.flatnonzero(ink[y : y + h, x + w // 2 - 1 : x + w // 2 + 2].any(axis=1))
        if holes[1][0] >= holes[0][0] + holes[0][2] - 2 and middle.size and np.ptp(middle) < 0.65 * h:
            return True
    return False


def _is_wide(cell: Image, scale: float) -> bool:
    """O que está escrito é mais largo que um algarismo sozinho."""
    ink = _ink(cell, scale, 0.5)
    if ink is None:
        return False
    xs, ys = np.flatnonzero(ink.sum(axis=0) > 3), np.flatnonzero(ink.sum(axis=1) > 3)
    return bool(xs.size and ys.size) and np.ptp(xs) > 1.2 * np.ptp(ys)


def _crop(image: Image, scale: float, x0: float, y0: float, x1: float, y1: float) -> Image:
    top, bottom = max(0, round(y0 * scale)), max(0, round(y1 * scale))
    return image[top:bottom, max(0, round(x0 * scale)) : max(0, round(x1 * scale))]


def read_number(engine: LineReader, cell: Image, scale: float) -> str:
    """Número de uma célula, no formato do HUD ("19,3", "x22", "60%", "244", "∞"), ou ""."""
    return _scored_number(engine, cell, scale)[0]


def _scored_number(engine: LineReader, cell: Image, scale: float) -> tuple[str, float]:
    """O número e a confiança do OCR nele."""
    if min(cell.shape[:2]) < 6 or white_mask(cell).sum() < 6:
        return "", 0.0  # nada escrito: nem chama o OCR
    text, score = engine.read_line(cell)
    text = text.replace(" ", "").replace("X", "x").replace("×", "x").replace(".", ",").replace(",,", ",")
    if is_infinite(cell, scale) and not (score >= SURE_SCORE and len(text) > 2 and VALUE.fullmatch(text)):
        return INFINITE, 1.0  # a forma só perde para um número lido sem dúvida: uma lâmpada atrás a imita
    if text.lower() in LOOKS_INFINITE and _is_wide(cell, scale):
        return INFINITE, score  # com o traço falhado, a forma não fecha, mas um "8" nunca é deitado
    text = re.sub(r"^.(?=x\d)", "", text)  # "Cx1", "0x1": um traço do ícone antes do selo
    return (text, score) if score >= MIN_SCORE and VALUE.fullmatch(text) else ("", score)


def _read_value(engine: LineReader, image: Image, scale: float, x: float, y: float) -> str:
    """Número embaixo do ícone. 1 px para o lado errado já basta para o OCR não ver: tenta em volta."""
    for off in (0, -2, 2):
        cell = _crop(image, scale, x - 20, y + off + VALUE_DY - 9, x + 20, y + off + VALUE_DY + 9)
        if value := read_number(engine, cell, scale):
            if value.isdigit():  # a ponta do ícone do companheiro, ao lado do "1", vira um "0"
                clean = read_number(engine, _without_drawing(cell, scale), scale)
                return clean if clean and value.startswith(clean) else value
            return value
    return ""


def _without_drawing(cell: Image, scale: float) -> Image:
    """O selo é branco sobre cinza: o que há de colorido é a ponta do desenho do ícone, que o OCR
    lia junto ("15" no lugar de "5")."""
    import cv2

    colored = (np.ptp(cell, axis=2) > BADGE_COLOR).astype(np.uint8)
    grow = max(2, round(2 * scale))  # e a borda suavizada do traço
    colored = cv2.dilate(colored, np.ones((grow, grow), np.uint8)) > 0
    if not colored.any() or colored.all():
        return cell
    clean = cell.copy()
    clean[colored] = np.median(cell[~colored], axis=0)
    return clean


def _read_badge(engine: LineReader, image: Image, scale: float, x: float, y: float) -> str:
    """Selo em cima do ícone. O recorte é justo, para o desenho não atrapalhar; o "120%" não cabe nele."""

    def read(left: int, clean: bool = True) -> tuple[str, float]:
        cell = _crop(image, scale, x - left, y - 19, x + 22, y - 3)
        return _scored_number(engine, _without_drawing(cell, scale) if clean else cell, scale)

    badge, score = read(7)
    if badge.isdigit() or not badge and score:  # o desenho pode encostar no "x" e levá-lo junto
        whole = read(7, clean=False)[0]
        if re.fullmatch(r"x\d+", whole) and whole.endswith(badge):
            return whole
    if not badge and score:  # leu e não era um selo: "↑5", a ponta do desenho antes do "5"
        tight, tight_score = read(4)
        return tight if tight_score >= SURE_SCORE else ""
    if badge.endswith("%") and white_mask(_crop(image, scale, x - 13, y - 19, x - 7, y - 3)).sum() >= 3 * scale:
        longer = read(13)[0]  # sobrou texto para fora do recorte, que pode ter partido um algarismo
        return longer if longer.endswith(badge[1:]) and len(longer) >= len(badge) else badge
    if badge.isdigit() and score < SURE_SCORE:  # "72": um traço do ícone antes do "2"
        tight, tight_score = read(4)
        if tight and badge.endswith(tight) and tight_score >= SURE_SCORE:
            return tight
    return badge


def _value_offset(reference: Image, icon: Icon, start: float = 8) -> float | None:
    """Distância do ícone ao texto logo abaixo dele, procurado `start` px abaixo do centro."""
    top = round(icon.y + start)
    band = white_mask(reference[top : round(icon.y + 34), max(0, round(icon.x - 12)) : round(icon.x + 12)])
    ys = np.flatnonzero(band.sum(axis=1) >= 2)
    if not ys.size:
        return None
    end = ys[0]
    for y in ys:  # só o primeiro bloco de texto
        if y - end > 2:
            break
        end = y
    return top + (ys[0] + end) / 2 - icon.y


def row_offset(reference: Image, row: Row, white_icons: bool = False) -> float | None:
    """Distância típica dos ícones da linha ao texto deles; None = não é uma linha de buffs."""
    # Ícone branco também parece texto: procura só depois que ele acaba.
    offsets = [
        o for icon in row.icons
        if (o := _value_offset(reference, icon, min(icon.h / 2 + 1, 14) if white_icons else 8)) is not None
    ]
    return float(np.median(offsets)) if 2 * len(offsets) >= len(row.icons) and offsets else None


def _is_players_place(icon: Icon, offset: float, mine: list[Row]) -> bool:
    """Ícone sozinho onde ficam os buffs do jogador: na primeira linha dele, ou logo abaixo dela.

    O selo tapa o topo do desenho e o centro achado desce; o número fica tão perto quanto
    no companheiro. Sozinho na linha não há o passo para desempatar, só o lugar.
    """
    if not mine:
        return NUMBER_TOP <= icon.y + offset <= NUMBER_BOTTOM
    first = min(row.y_at(icon.x) for row in mine)
    return abs(icon.y - first - ROW_GAP) <= ROW_SLACK


def locate(reference: Image, painted: Image | None = None, white_icons: bool = False) -> HudReading:
    """Linhas do jogador e do companheiro numa imagem no tamanho de 1440x900.

    painted: a mesma imagem com a cor do HUD trocada pelo ciano padrão, para achar os ícones.
    """
    mine, team = [], []
    for row in find_rows(find_icons(reference if painted is None else painted)):
        offset = row_offset(reference, row, white_icons)
        if offset is None:
            continue  # cenário azul: buff sempre tem algo escrito embaixo
        if row.pitch:
            close = offset + row.pitch * 0.5 <= TEAM_VALUE_MAX + TEAM_PITCH_MAX * 0.5
        else:
            close = offset <= TEAM_VALUE_MAX and not _is_players_place(row.icons[0], offset, mine)
        (team if close else mine).append(row)
    mine.sort(key=lambda row: row.icons[0].y)
    return HudReading(rows=mine, team=team)


def _numbers_only(
    engine: LineReader, image: Image, scale: float, found: HudReading
) -> tuple[list[HudSlot], HudReading]:
    """Sem nenhum ícone ciano do jogador (ex.: só um debuff): cada número conta como um buff.

    Só aparece no painel se o nome de um buff cadastrado for lido embaixo.
    """
    import cv2

    reference = to_reference(image, scale)
    ink = white_mask(reference).astype(np.uint8)
    # Junta os algarismos de um número, mas não números vizinhos.
    count, _, stats, _ = cv2.connectedComponentsWithStats(cv2.dilate(ink, np.ones((1, 7), np.uint8)))
    slots: list[HudSlot] = []
    rows: list[Row] = []
    tries = 0  # limite: cenário claro teria manchas demais para ler
    team = [icon for row in found.team for icon in row.icons]
    for x, y, w, h, _ in sorted(stats[1:count].tolist()):
        cx, cy = x + w / 2, y + h / 2
        if not (5 <= h <= 13 and 9 <= w <= 46) or not NUMBER_TOP <= cy <= NUMBER_BOTTOM or tries >= MAX_NUMBERS:
            continue
        if any(abs(cx - icon.x) < 18 and 0 < cy - icon.y < 26 for icon in team):
            continue
        tries += 1
        value = read_number(engine, _crop(image, scale, cx - 20, cy - 9, cx + 20, cy + 9), scale)
        if not value:
            continue
        icon = Icon(cx, cy - VALUE_DY, ICON_WIDTH, ICON_WIDTH)
        look = portrait(reference, cx, icon.y)
        slots.append(HudSlot(cx, icon.y, ICON_WIDTH, None, value, "", len(rows), look if is_debuff(look) else None))
        rows.append(Row((icon,), 0.0, 0.0))
    if slots and max(s.y for s in slots) - min(s.y for s in slots) <= 2 * VALUE_DY:  # uma linha só
        rows = [Row(tuple(row.icons[0] for row in rows), 0.0, 0.0)]
        slots = [replace(slot, row=0) for slot in slots]
    return slots, HudReading(slots, rows, found.team)


def is_buff_value(value: str) -> bool:
    """Tempo, pilha, porcentagem ou infinito. Inteiro puro também pode ser número de dano."""
    return any(mark in value for mark in (",", "x", "%", INFINITE))


def _explained(slots: list[HudSlot]) -> tuple[int, int]:
    """Quantos ícones têm embaixo um número de buff e, no empate, um número qualquer."""
    values = [slot.value for slot in slots if slot.drawing is not None and slot.value]
    return sum(is_buff_value(value) for value in values), len(values)


def _beyond(small: Image, row: Row, end: float, side: int) -> list[float]:
    """Lugares da fila depois da ponta (side: -1 = esquerda, 1 = direita): o vizinho, que a cor pode
    não ter achado, e mais um enquanto houver um debuff. Com um ícone só, a distância não foi medida:
    vale apenas o que é um debuff."""
    found: list[float] = []
    for n in range(1, MAX_GAP):
        x = end + side * n * (row.pitch or PITCH)
        if x + 10 > small.shape[1]:
            break
        debuff = is_debuff(portrait(small, x, row.y_at(x)))
        if debuff or n == 1 and row.pitch:
            found.append(x)
        if not debuff:
            break
    return found


def _row_slots(
    engine: LineReader, image: Image, scale: float, found: HudReading, drawn: Image, white_icons: bool = False
) -> list[HudSlot]:
    """Número e selo de cada ícone das linhas. drawn: imagem de onde sai o desenho dos ícones."""
    slots = []
    small = to_reference(drawn, scale)
    for index, row in enumerate(found.rows):
        places: list[tuple[float, Icon | None]] = []
        for icon in row.icons:
            if places:  # passo pulado: pode haver um buff que a cor não acha
                previous = places[-1][0]
                steps = _steps(icon.x - previous, row.pitch)
                places += [(previous + (icon.x - previous) * n / steps, None) for n in range(1, steps)]
            places.append((icon.x, icon))
        first, last = places[0][0], places[-1][0]
        places[:0] = [(x, None) for x in reversed(_beyond(small, row, first, -1))]
        places += [(x, None) for x in _beyond(small, row, last, 1)]
        for x, icon in places:
            y = row.y_at(x) if len(row.icons) > 1 else row.icons[0].y
            if icon is None:
                cell = _crop(image, scale, x - 20, y + VALUE_DY - 9, x + 20, y + VALUE_DY + 9)
                if value := read_number(engine, cell, scale):
                    slots.append(HudSlot(x, y, ICON_WIDTH, None, value, "", index, portrait(small, x, y)))
                continue
            # Com ícones brancos o desenho se mistura ao selo: melhor sem selo do que errado.
            # Ao entrar, o ícone sobe até o lugar dele e passa por cima do número da linha de cima.
            covered = any(
                abs(x - up.x) < ICON_WIDTH and abs(y + BADGE_DY - (up.y + VALUE_DY)) < BADGE_CLEAR
                for above in found.rows[:index] for up in above.icons
            )
            badge = "" if white_icons or covered else _read_badge(engine, image, scale, x, y)
            value = _read_value(engine, image, scale, x, y)
            drawing = _crop(drawn, scale, icon.x - icon.w / 2 - 1, icon.y - icon.h / 2 - 1,
                            icon.x + icon.w / 2 + 1, icon.y + icon.h / 2 + 1)
            slots.append(HudSlot(x, icon.y, icon.w, drawing, value, badge, index, portrait(small, x, icon.y)))
    return slots


def read_hud(engine: LineReader, image: Image, scale: float, color: Color | None = None) -> HudReading:
    """Buffs do jogador na região capturada, com número e selo de cada um.

    color: cor do HUD aprendida; só vale quando explica mais números de buff que o ciano padrão.
    """
    reference = to_reference(image, scale)
    found = locate(reference)
    slots = _row_slots(engine, image, scale, found, image)
    if color is not None:
        painted = recolor(image, color, scale)
        whitish = min(color) > TEXT_LEVEL and max(color) - min(color) < 60
        other = locate(reference, to_reference(painted, scale), whitish)
        # Com menos ícones que os números de buff já explicados não há como ganhar: nem lê.
        if sum(len(row.icons) for row in other.rows) > _explained(slots)[0]:
            others = _row_slots(engine, image, scale, other, painted, whitish)
            if _explained(others) > _explained(slots):
                found, slots = other, others
    if not any(slot.value for slot in slots):
        slots, found = _numbers_only(engine, image, scale, found)
    real = [slot for slot in slots if slot.drawing is not None]
    slots = [
        slot for slot in slots  # número que já é de um ícone de outra linha não conta duas vezes
        if slot.drawing is not None or all(abs(slot.x - r.x) > 15 or abs(slot.y - r.y) > 15 for r in real)
    ]
    # Linha sem nada escrito não é de buffs: é cenário da cor do HUD.
    written = sorted({slot.row for slot in slots if slot.value})
    order = {index: n for n, index in enumerate(written)}
    return HudReading(
        [replace(slot, row=order[slot.row]) for slot in slots if slot.row in order],
        [found.rows[index] for index in written],
        found.team,
        [replace(slot, row=len(written) + slot.row) for slot in slots if slot.row not in order],
    )


def icon_cell(image: Image, scale: float, slot: HudSlot) -> Image:
    """O lugar do ícone acima de um número, para saber de que cor ele é."""
    return _crop(image, scale, slot.x - 17, slot.y - 16, slot.x + 17, slot.y + 13)


def name_lines(reading: HudReading) -> list[tuple[int, ...]]:
    """As linhas (de baixo para cima) em que pode haver nomes. A fila com um buraco no meio vira
    duas na mesma altura, e o nome embaixo dela é um só: elas vêm juntas, a mais comprida antes."""
    lines: list[list[int]] = []
    for index in sorted({slot.row for slot in reading.slots}, reverse=True):
        row = reading.rows[index]
        for line in lines:
            if abs(reading.rows[line[0]].y_at(row.icons[0].x) - row.icons[0].y) <= SAME_LINE:
                line.append(index)
                break
        else:
            lines.append([index])
    return [tuple(sorted(line, key=lambda index: -len(reading.rows[index].icons))) for line in lines]


def name_strip(
    image: Image, scale: float, reading: HudReading, row_index: int | None = None
) -> tuple[Image, float] | None:
    """Faixa do nome, desentortada, e o x dela em 1440x900. None = nada escrito ali.

    O nome do buff que entrou aparece por alguns segundos embaixo dos números da linha
    dele, mesmo que haja outra linha embaixo. row_index: qual linha; None = a última.
    """
    import cv2

    if not reading.slots:
        return None
    row = reading.rows[max(slot.row for slot in reading.slots) if row_index is None else row_index]
    x0 = max(0.0, min(r.icons[0].x for r in reading.rows) - NAME_SIDE)
    x1 = min(image.shape[1] / scale, max(r.icons[-1].x for r in reading.rows) + NAME_SIDE)
    # Origem de cada ponto da faixa: acompanha a inclinação da linha.
    origin = np.float32([[1, 0, x0 * scale], [row.slope, 1, (row.y_at(x0) + NAME_TOP) * scale]])
    size = (round((x1 - x0) * scale), round((NAME_BOTTOM - NAME_TOP) * scale))
    strip = cv2.warpAffine(image, origin, size, flags=cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP)
    return (strip, x0) if _written(to_reference(strip, scale)) else None


def debuff_strip(
    image: Image, scale: float, reading: HudReading, row_index: int
) -> tuple[Image, Image, float, float, float] | None:
    """O nome de um debuff: a faixa e o recorte do texto, em cinza, onde ele começa e termina na
    faixa e o x dela, em 1440x900. None = nada escrito em vermelho.

    Com outra linha embaixo, o jogo desenha os ícones dela por cima do nome. Só o vermelho da
    imagem deixa o nome sozinho.
    """
    found = name_strip(np.repeat(red_ink(image)[:, :, None].astype(np.uint8), 3, axis=2), scale, reading, row_index)
    if found is None:
        return None
    strip, strip_x = found
    top = round(ARROW_ROWS[1] * scale)
    ys, xs = np.nonzero(strip[top:, :, 0] > MIN_INK)
    if xs.size < NAME_INK * scale:
        return None
    margin = round(4 * scale)
    text = strip[max(0, top + ys.min() - margin) : top + ys.max() + margin + 1,
                 max(0, xs.min() - margin) : xs.max() + margin + 1]
    light = np.clip(text * (255 / float(np.percentile(text[text > MIN_INK], 80))), 0, 255)  # o nome some aos poucos
    return strip, light.astype(np.uint8), xs.min() / scale, (xs.max() + 1) / scale, strip_x


def pointer(strip: Image, scale: float, left: float, right: float) -> float | None:
    """Onde está, na faixa, a seta que aponta o ícone do nome escrito de left a right.

    É ela que diz de quem é o nome: o texto fica centrado embaixo do ícone, menos o do último
    da fila, que termina junto com ele e cai mais perto do vizinho (gravação de 2026-12-25).
    Tudo em pixels de 1440x900.
    """
    import cv2

    strip = to_reference(strip, scale)
    x0, x1 = max(0, round(left) - ARROW_SIDE), min(strip.shape[1], round(right) + ARROW_SIDE)
    if x1 - x0 < 2 * ARROW_SIDE:
        return None
    text = strip[ARROW_ROWS[1] : NAME_BOTTOM - NAME_TOP - 10, x0:x1].astype(np.float32)
    light = text.max(axis=2)
    detail = light - cv2.blur(light, (9, 9))  # traço fino: o cenário claro atrás dele não conta
    color = np.median(text[detail >= np.percentile(detail, 88)], axis=0)  # a seta é da cor do texto
    away = np.abs(strip[slice(*ARROW_ROWS), x0:x1].astype(np.float32) - color).max(axis=2)
    near = 1 - np.minimum(away / ARROW_COLOR, 1)
    match = cv2.matchTemplate(near, ARROW, cv2.TM_CCOEFF_NORMED)
    # A nota só mede a forma: um borrão quase da cor do cenário também a teria.
    inside, outside = ARROW / ARROW.sum(), (1 - ARROW) / (1 - ARROW).sum()
    match[cv2.matchTemplate(near, inside - outside, cv2.TM_CCORR) < ARROW_CONTRAST] = 0
    _, score, _, (x, _) = cv2.minMaxLoc(match)
    return float(x0 + x + ARROW.shape[1] // 2) if score >= ARROW_SCORE else None


def _written(strip: Image) -> bool:
    """Há texto na faixa? O nome vem na cor do ícone: ciano, vermelho, amarelo ou a que o
    jogador escolheu. Vale qualquer traço claro e fino; o OCR diz se é um nome."""
    import cv2

    light = strip.max(axis=2)
    detail = cv2.morphologyEx(light, cv2.MORPH_TOPHAT, np.ones((STROKE, STROKE), np.uint8))
    return int(((light > NAME_LIGHT) & (detail > NAME_DETAIL)).sum()) >= NAME_INK
