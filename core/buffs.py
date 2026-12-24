"""Buffs ativos lidos da tela, identificados pelo nome que o jogo escreve.

Quando um buff entra, o jogo escreve o nome dele por alguns segundos logo abaixo
do ícone ("Wellspring"). Esse nome é comparado, com tolerância aos erros do OCR
("Welispfing", "Momentous Bu"), com os buffs que o jogador cadastrou na janela
"Buffs…" (efeitos.json). Se bater, o buff passa a ser acompanhado pelo ícone
logo acima do nome enquanto estiver na fileira, com stacks e duração lidos do
HUD. Buffs não cadastrados, ou cujo nome não foi lido, não aparecem: nada de
palpites pelo ícone (versões anteriores erravam nomes assim).

Só leitura de tela. Nenhuma imagem sai da máquina nem vai para o repositório.
Medidas de prints reais em 1440x900 (2026-11-15); outras resoluções pela escala.
"""

from __future__ import annotations

import difflib
import json
import re
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from config import Region
from core.calibration import BUFF_NAME_REGION, BUFF_ROW_REGION, BuffLayout
from core.game_window import Rect
from core.ocr import LineReader, RegionGrabber, TextLine
from core.buff_icons import IconBank, hud_print, load_bank
from core.screen import ChangeDetector, Image

# Medidas em pixels de 1440x900: o recorte de outras resoluções é trazido para esse
# tamanho antes da análise (normalize_row). As regiões ficam em core/calibration.py.
ICON_BAND = 0.48  # números: linhas com centro abaixo disto
SIG_BAND = 0.58  # desenho do ícone: vai até aqui (os ícones descem até ~60% da fileira)
BADGE_BAND = 0.42  # selos ("x3", "120%") ficam acima disto
SLOT_HALF = 14  # meia largura de um ícone, em pixels (1440x900)
CELL_HALF = 21  # meia largura máxima do espaço de um número: os ícones ficam a ~43 px um do outro
CELL_TOP, CELL_BOTTOM = 36, 56  # altura dos números na fileira, quando nenhuma linha lida a mostra
LEFTOVER_GAP = 30  # px: número mais longe que isso de todo ícone azul é de outro ícone
CELL_SCORE = 0.6  # confiança mínima do número lido sozinho
_TOKEN = re.compile(r"[x×]?\d+(?:[.,]\d)?%?")  # o HUD mostra uma casa decimal só
MIN_ICON_PX, MAX_ICON_PX = 8, 48
SIGNATURE_PX = 12
# Medido em dois prints reais: mesmo ícone 0,62 a 0,95; ícones diferentes até 0,35.
SAME_ICON_THRESHOLD = 0.55
POSITION_TOLERANCE = 10  # px: buff que estava aqui na leitura anterior é o mesmo
NAME_TOLERANCE = 30  # px: o nome fica centrado embaixo do ícone do buff que entrou
ALIGN_SIMILARITY = 0.3  # par fora do lugar antigo, com contagem diferente: ícone ao menos isso parecido
FOLLOW_SIMILARITY = 0.45  # acima disso a assinatura guardada é trocada pela nova
REVIVE_SIMILARITY = 0.6  # buff acabado volta a acender sem nome só com ícone bem parecido
ANCHOR_SCORE = 0.65  # buff conhecido: ícone da fileira ao menos isso parecido com a imagem dele
ANCHOR_MARGIN = 0.05  # e mais parecido que o 2º ícone da fileira por essa folga
AUTO_SCORE = 0.85  # buff entra sozinho, sem nome, só com essa semelhança...
AUTO_MARGIN = 0.12  # ...e essa folga para o 2º buff do banco (falsos nos prints: até 0,83 / 0,11)
TIME_SLACK = 1.5  # s: diferença tolerada entre o tempo lido e o previsto pelo relógio
BLANKS_TO_CLEAR = 3  # leituras sem número até a linha perder stacks/duração
MISSES_TO_END = 4  # leituras seguidas sem o ícone até o buff contar como acabado
EFFECTS_FILE = "efeitos.json"
MAX_SAMPLES = 40
_NAME = re.compile(r"^[A-Za-z][A-Za-z'’ -]{2,40}$")


@dataclass(frozen=True)
class BuffView:
    """Um buff para o painel: NOME · STACKS · ATRIBUTO · DURAÇÃO.

    stacks: lido do HUD ("x3" no selo ou "x18" embaixo do ícone).
    attribute: do cadastro; total: bônus por stack x stacks ("+6%").
    duration: tempo restante lido embaixo do ícone ("23,9s").
    amount: intensidade lida no HUD quando não é tempo nem stack ("209%").
    """

    name: str
    stacks: int | None = None
    attribute: str = ""
    total: str = ""
    duration: str = ""
    amount: str = ""
    debuff: bool = False
    active: bool = True  # False: acabou; fica na lista, em cinza, até voltar


# --- tamanho de referência ---


def _rescale(lines: list[TextLine], scale: float, dy: int = 0) -> list[TextLine]:
    if scale == 1 and not dy:
        return lines
    return [
        TextLine(ln.text, ln.score, Rect(
            round(ln.box.left / scale), round(ln.box.top / scale) + dy,
            round(ln.box.width / scale), round(ln.box.height / scale),
        ))
        for ln in lines
    ]


def reference_scale(layout: BuffLayout, game: Rect) -> float:
    """Escala do recorte; diferenças de até 2% são só arredondamento e valem 1."""
    scale = layout.scale(game)
    return 1.0 if abs(scale - 1) <= 0.02 else scale


def normalize_row(
    image: Image, lines: list[TextLine], layout: BuffLayout, game: Rect
) -> tuple[Image, list[TextLine]]:
    """Fileira e linhas do OCR no tamanho de 1440x900.

    O OCR roda antes, na imagem original, onde o texto é mais nítido; aqui só as
    posições dele são convertidas.
    """
    import cv2

    scale = reference_scale(layout, game)
    if scale != 1:
        size = (max(1, round(image.shape[1] / scale)), max(1, round(image.shape[0] / scale)))
        image = cv2.resize(image, size, interpolation=cv2.INTER_AREA if scale > 1 else cv2.INTER_LINEAR)
    cut = round(layout.cut_top * game.height / scale)
    if cut:  # a fileira encosta no alto da tela: completa, para as faixas ficarem no lugar
        image = cv2.copyMakeBorder(image, cut, 0, 0, 0, cv2.BORDER_CONSTANT)
    return image, _rescale(lines, scale, cut)


def read_row(
    engine: LineReader, image: Image, layout: BuffLayout, game: Rect
) -> tuple[Image, list[TextLine]]:
    """Fileira no tamanho de referência e os textos dela, com um número por ícone.

    A leitura da fileira inteira junta números vizinhos ("x22" e "7,8" viram
    "x227,8") e pula outros. Ícone que ficou sem número próprio tem o espaço
    embaixo dele lido sozinho, na imagem original.
    """
    row, lines = normalize_row(image, engine.read_preprocessed(image), layout, game)
    scale = reference_scale(layout, game)
    cut = round(layout.cut_top * game.height / scale)
    band = row.shape[0] * ICON_BAND
    numbers = [ln for ln in lines if _center_y(ln) >= band]
    centers = [(a + b) / 2 for a, b in find_icons(row)]
    if not centers:
        return row, lines
    top, bottom = CELL_TOP, CELL_BOTTOM
    if numbers:
        top = round(float(np.median([ln.box.top for ln in numbers]))) - 1
        bottom = round(float(np.median([ln.box.top + ln.box.height for ln in numbers]))) + 1
    result = [ln for ln in lines if _center_y(ln) < band]
    used: set[int] = set()  # linhas da fileira já trocadas ou aproveitadas
    solved: set[float] = set()  # ícones que já têm o seu número
    for i, center in enumerate(centers):
        left = max(center - CELL_HALF, (centers[i - 1] + center) / 2 if i else 0)
        right = min(center + CELL_HALF, (center + centers[i + 1]) / 2 if i + 1 < len(centers) else row.shape[1])
        own = [
            (n, ln) for n, ln in enumerate(numbers)
            if left - 4 <= ln.box.left and ln.box.left + ln.box.width <= right + 4
        ]
        if len(own) == 1 and _TOKEN.fullmatch(own[0][1].text.replace("X", "x")):
            used.add(own[0][0])
            solved.add(center)
            result.append(own[0][1])
            continue
        cell = image[
            max(0, round((top - cut) * scale)) : max(0, round((bottom - cut) * scale)),
            max(0, round(left * scale)) : round(right * scale),
        ]
        if min(cell.shape[:2]) < 4:
            continue
        text, score = engine.read_line(cell)
        text = text.replace(" ", "").replace("X", "x")
        if score < CELL_SCORE or not _TOKEN.fullmatch(text):
            continue
        # Linha com o número deste ícone: a leitura sozinha vale no lugar dela.
        used.update(
            n for n, ln in enumerate(numbers)
            if ln.box.left < center < ln.box.left + ln.box.width
        )
        solved.add(center)
        result.append(TextLine(text, score, Rect(round(left), top, round(right - left), bottom - top)))
    for n, ln in enumerate(numbers):
        if n not in used:
            result.append(ln)
            continue
        tokens = value_tokens([ln], row.shape[0])
        under = [c for c in centers if ln.box.left < c < ln.box.left + ln.box.width]
        if len(tokens) == len(under) and all(abs(x - c) <= SLOT_HALF for c, (x, _) in zip(under, tokens)):
            # Um número por ícone: o que não foi lido sozinho fica com o da linha. Sem
            # essa correspondência há números grudados, e um pedaço deles seria um erro.
            tokens = [(c, text) for c, (_, text) in zip(under, tokens) if c not in solved]
        else:  # ícone que a cor não acha (debuff, cenário azul): fica com o que a linha dizia
            tokens = [(x, text) for x, text in tokens if all(abs(x - c) > LEFTOVER_GAP for c in centers)]
        result += [
            TextLine(text, ln.score, Rect(round(x) - 8, ln.box.top, 16, ln.box.height)) for x, text in tokens
        ]
    return row, sorted(result, key=lambda ln: (ln.box.top, ln.box.left))


# --- ícones ---


def icon_mask(image: Image) -> np.ndarray:
    """Pixels azuis do HUD (B e G altos, R baixo). Texto branco e cenário ficam de fora."""
    b = image[:, :, 0].astype(np.int16)
    g = image[:, :, 1].astype(np.int16)
    r = image[:, :, 2].astype(np.int16)
    # Calibrado no print real: ícones de traço fino chegam a B ~100, G ~90.
    return (b > 100) & (g > 80) & (r < 140) & (b - r > 45)


def find_icons(image: Image, gap: int = 6) -> list[tuple[int, int]]:
    """Colunas (x0, x1) de cada ícone pela cor, da esquerda para a direita.

    Reforço para ícones sem número; a posição principal vem dos números (find_slots).
    """
    band = icon_mask(image[: max(1, round(image.shape[0] * ICON_BAND))])
    columns = np.flatnonzero(band.sum(axis=0) >= 1)
    slots: list[tuple[int, int]] = []
    for x in columns:
        if slots and x - slots[-1][1] <= gap:
            slots[-1] = (slots[-1][0], int(x))
        else:
            slots.append((int(x), int(x)))
    return [(a, b + 1) for a, b in slots if MIN_ICON_PX <= b + 1 - a <= MAX_ICON_PX]


def signature(image: Image, slot: tuple[int, int]) -> np.ndarray:
    """Assinatura do ícone: intensidade do azul do HUD, recortada no desenho e reduzida a 12x12.

    Contínua e com média por área, para aguentar o cenário e o brilho que mudam
    atrás do ícone. No print real, o mesmo ícone com ruído ficou entre 0,85 e 0,99
    de semelhança, e ícones diferentes no máximo 0,24 (a versão binária anterior
    caía para 0,56 e fazia cada leitura virar um buff "novo").
    """
    import cv2

    band = image[: max(1, round(image.shape[0] * SIG_BAND)), slot[0] : slot[1]].astype(np.float32)
    b, g, r = band[:, :, 0], band[:, :, 1], band[:, :, 2]
    cyan = np.clip((b - r - 30) / 120, 0, 1) * np.clip((g - 60) / 120, 0, 1)
    ys, xs = np.nonzero(cyan > 0.3)
    if ys.size:
        cyan = cyan[ys.min() : ys.max() + 1, xs.min() : xs.max() + 1]
    if cyan.size == 0:
        return np.zeros(SIGNATURE_PX * SIGNATURE_PX, np.float32)
    small = cv2.resize(cyan, (SIGNATURE_PX, SIGNATURE_PX), interpolation=cv2.INTER_AREA).ravel()
    small -= small.mean()
    norm = float(np.linalg.norm(small))
    return small / norm if norm else small


def value_tokens(lines: list[TextLine], height: int) -> list[tuple[float, str]]:
    """Números embaixo dos ícones, com a posição x do centro de cada um.

    O OCR costuma juntar vários números numa linha só ("27,012,318,3 36%"): eles
    são separados pela regra de formato e a posição sai da fração do texto.
    """
    tokens = []
    for line in lines:
        if _center_y(line) < height * ICON_BAND or not line.text:
            continue
        size = len(line.text)
        # O OCR às vezes devolve o "x" das stacks maiúsculo.
        for match in _TOKEN.finditer(line.text.replace("X", "x")):
            middle = (match.start() + match.end()) / 2
            tokens.append((line.box.left + line.box.width * middle / size, match.group()))
    return sorted(tokens)


def icon_extent(image: Image, center: float, reach: int = 26, gap: int = 3) -> tuple[int, int] | None:
    """Colunas do desenho do ícone mais próximo do centro dado (o do número).

    Uma janela fixa ao redor do número cortava ícones largos (a "grade" tem ~34 px)
    e pegava pedaços do vizinho: o mesmo ícone em dois prints dava 0,12 de
    semelhança. Com a extensão real, os pares do print ficaram entre 0,62 e 0,95.
    """
    band = image[: max(1, round(image.shape[0] * SIG_BAND))].astype(np.int16)
    b, g, r = band[:, :, 0], band[:, :, 1], band[:, :, 2]
    columns = (((b - r) > 45) & (b > 100) & (g > 80)).sum(axis=0) >= 1
    runs: list[list[int]] = []
    for x in range(max(0, int(center - reach)), min(image.shape[1], int(center + reach))):
        if not columns[x]:
            continue
        if runs and x - runs[-1][1] <= gap:
            runs[-1][1] = x
        else:
            runs.append([x, x])
    runs = [run for run in runs if run[1] - run[0] >= 4]
    if not runs:
        return None
    best = min(runs, key=lambda run: 0 if run[0] <= center <= run[1] else min(abs(center - run[0]), abs(center - run[1])))
    return best[0], best[1] + 1


def find_slots(image: Image, lines: list[TextLine]) -> list[tuple[int, int, str]]:
    """(x0, x1, número) de cada buff: pelos números lidos e, sem número, pela cor do ícone.

    x0..x1 é a extensão real do desenho (icon_extent); sem desenho, a janela do número.
    """
    width = image.shape[1]
    slots = []
    for x, text in value_tokens(lines, image.shape[0]):
        extent = icon_extent(image, x)
        slots.append(extent + (text,) if extent else (max(0, round(x - SLOT_HALF)), min(width, round(x + SLOT_HALF)), text))
    for a, b in find_icons(image):
        center = (a + b) / 2
        if all(abs(center - (x0 + x1) / 2) > SLOT_HALF for x0, x1, _ in slots):
            slots.append((a, b, ""))
    return sorted(slots)


def is_debuff(image: Image, slot: tuple[int, int]) -> bool:
    """Ícone vermelho = debuff. NÃO VERIFICADO: nenhum print com debuff ainda."""
    band = image[: max(1, round(image.shape[0] * ICON_BAND)), slot[0] : slot[1]].astype(np.int16)
    b, g, r = band[:, :, 0], band[:, :, 1], band[:, :, 2]
    red = int(((r > 150) & (b < 110) & (g < 120) & (r - b > 70)).sum())
    return red >= 8 and red > int(icon_mask(image[: band.shape[0], slot[0] : slot[1]]).sum())


def similarity(a: np.ndarray, b: np.ndarray) -> float:
    return float(np.dot(a, b)) if a.shape == b.shape else 0.0


# --- biblioteca local ---


@dataclass(frozen=True)
class Effect:
    """O que o jogador cadastrou para um buff: atributo e, se marcado, que é debuff."""

    attribute: str = ""
    debuff: bool | None = None  # None = deixar a cor do ícone decidir
    per_stack: str = ""  # bônus de cada stack, ex.: "2%"; o painel multiplica pelos stacks
    max_stacks: int | None = None  # teto do jogo ("Stacks up to 5x"); acima disso a leitura é de outro ícone


_AMOUNT = re.compile(r"^\s*([+-]?\d+(?:[.,]\d+)?)\s*(\S*)\s*$")
_STACKS = re.compile(r"^[x×](\d+)$")
_DURATION = re.compile(r"^\d+[.,]\d$")  # no HUD, número com uma casa decimal é tempo


def stacks_of(value: str, badge: str) -> int | None:
    """Stacks lidos no HUD: "x3" no selo ou no número embaixo do ícone.

    Número inteiro sem "x" também é contagem (Molt Augmented mostra "223").
    """
    for text in (badge, value):
        match = _STACKS.match(text.strip())
        if match:
            return int(match[1])
    for text in (value, badge):
        if text.strip().isdigit():
            return int(text.strip())
    return None


def total_bonus(per_stack: str, stacks: int | None) -> str:
    """ "2%" x 3 stacks -> "+6%". Sem stacks lidos, vale 1. Texto inválido -> ""."""
    match = _AMOUNT.match(per_stack)
    if not match:
        return ""
    number = float(match[1].replace(",", ".")) * (stacks or 1)
    text = f"{number:+.1f}".rstrip("0").rstrip(".")
    return text + match[2]


def _effect(value: object) -> Effect | None:
    if isinstance(value, str):  # formato antigo: {"Wellspring": "energia"}
        return Effect(value)
    if isinstance(value, dict):
        attribute = value.get("attribute", "")
        debuff = value.get("debuff")
        per_stack = value.get("per_stack", "")
        max_stacks = value.get("max_stacks")
        return Effect(
            attribute if isinstance(attribute, str) else "",
            debuff if isinstance(debuff, bool) else None,
            per_stack if isinstance(per_stack, str) else "",
            max_stacks if isinstance(max_stacks, int) and not isinstance(max_stacks, bool) and max_stacks > 0 else None,
        )
    if isinstance(value, Effect):
        return value
    return None


def read_effects_table(path: Path) -> list[tuple[str, Effect]]:
    """efeitos.json como o jogador escreveu (nomes originais), para o editor."""
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    if not isinstance(raw, dict):
        return []
    rows = []
    for name, value in raw.items():
        effect = _effect(value)
        if isinstance(name, str) and name.strip() and effect is not None:
            rows.append((name.strip(), effect))
    return rows


def load_effects(path: Path) -> dict[str, Effect]:
    """Tabela do jogador: nome do buff -> Effect (efeitos.json, editada na janela "Buffs…").

    Não existe fonte pública com o efeito de cada buff do HUD. Aceita o formato
    antigo ({"Wellspring": "energia"}) e o novo ({"Wellspring": {"attribute":
    "energia", "debuff": false}}). Arquivo ausente ou quebrado = vazia.
    """
    return {_key(name): effect for name, effect in read_effects_table(path)}


def save_effects(path: Path, rows: list[tuple[str, Effect]]) -> None:
    data = {
        name: {
            "attribute": effect.attribute,
            **({"debuff": effect.debuff} if effect.debuff is not None else {}),
            **({"per_stack": effect.per_stack} if effect.per_stack else {}),
            **({"max_stacks": effect.max_stacks} if effect.max_stacks else {}),
        }
        for name, effect in rows
        if name.strip()
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    temp.replace(path)


def _key(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", name.casefold())


class Registry:
    """Buffs cadastrados pelo jogador, para casar com o nome lido pelo OCR."""

    def __init__(self, rows: list[tuple[str, Effect]]) -> None:
        self.rows = [(name, effect) for name, effect in rows if name.strip()]
        self._keys = {_key(name): (name, effect) for name, effect in self.rows}

    def __len__(self) -> int:
        return len(self.rows)

    def match(self, text: str) -> tuple[str, Effect] | None:
        """Cadastro mais parecido com o nome lido, tolerando erros do OCR.

        Aceita: igual sem espaços/maiúsculas; nome cortado no começo do cadastro
        ("Momentous Bu" -> "Momentous Bulwark"); ou semelhança >= 0,75
        ("Welispfing" -> "Wellspring"). Com dois candidatos parecidos demais, nada.
        """
        key = _key(text)
        if len(key) < 3:
            return None
        if key in self._keys:
            return self._keys[key]
        if len(key) >= 5:
            prefixed = [k for k in self._keys if k.startswith(key)]
            if len(prefixed) == 1:
                return self._keys[prefixed[0]]
        scored = sorted(
            ((difflib.SequenceMatcher(None, key, k).ratio(), k) for k in self._keys), reverse=True
        )
        if not scored or scored[0][0] < 0.75:
            return None
        if len(scored) > 1 and scored[1][0] > scored[0][0] - 0.05:
            return None  # ambíguo
        return self._keys[scored[0][1]]


@dataclass
class _Tracked:
    name: str
    effect: Effect
    sig: np.ndarray
    x: float
    value: str = ""
    badge: str = ""
    debuff: bool = False
    active: bool = True
    misses: int = 0  # leituras seguidas sem achar o ícone
    value_blanks: int = 0  # leituras seguidas com o ícone, mas sem o número de baixo
    badge_blanks: int = 0  # idem para o selo de cima
    # Tipo do número embaixo do ícone: "duration" (tempo) ou "stacks", pelas
    # leituras (o mais visto ganha; o selo de cima conta à parte). Fixado o tipo,
    # leitura do outro tipo é erro do OCR (ex.: "19,3" lido "193").
    duration_votes: int = 0
    stack_votes: int = 0
    expires: float | None = None  # relógio do overlay em que o tempo acaba
    short_reads: int = 0  # leituras seguidas de tempo bem menor que o previsto

    @property
    def kind(self) -> str | None:
        if self.duration_votes or self.stack_votes:
            return "duration" if self.duration_votes >= self.stack_votes else "stacks"
        return None

    def observe(self, value: str, badge: str, now: float) -> None:
        """Número e selo lidos agora no ícone deste buff."""
        value, badge = value.strip(), badge.strip()
        if _DURATION.match(value):
            self.duration_votes += 1
        elif _STACKS.match(value) or (value.isdigit() and len(value) <= 1):
            self.stack_votes += 1
        kind = self.kind
        if kind == "duration":
            if value.isdigit() and len(value) >= 2:
                value = value[:-1] + "," + value[-1]  # o OCR comeu a vírgula: "193" = 19,3 s
            if _DURATION.match(value):
                self._read_time(float(value.replace(",", ".")), now)
            value = ""  # o tempo mostrado sai do relógio (expires), não da leitura crua
        elif kind == "stacks" and _DURATION.match(value):
            value = ""  # tempo num buff de stacks: leitura errada
        self.value, self.value_blanks = _hold(value, self.value, self.value_blanks)
        self.badge, self.badge_blanks = _hold(badge, self.badge, self.badge_blanks)

    def _read_time(self, seconds: float, now: float) -> None:
        """Aceita o tempo lido se bate com o previsto, ou se é maior (buff renovado).

        Bem menor que o previsto costuma ser dígito perdido ("19,3" lido "1,3"):
        só vale se repetir.
        """
        predicted = None if self.expires is None else self.expires - now
        if predicted is None or seconds >= predicted - TIME_SLACK:
            self.expires, self.short_reads = now + seconds, 0
            return
        self.short_reads += 1
        if self.short_reads >= 2:
            self.expires, self.short_reads = now + seconds, 0

    def remaining(self, now: float) -> float | None:
        if self.kind != "duration" or self.expires is None:
            return None
        return self.expires - now


def _hold(new: str, old: str, blanks: int) -> tuple[str, int]:
    """Texto lido agora, ou o anterior se o OCR não leu nada (até BLANKS_TO_CLEAR vezes)."""
    if new:
        return new, 0
    if blanks + 1 >= BLANKS_TO_CLEAR:
        return "", blanks + 1
    return old, blanks + 1


def describe(
    name: str, effect: Effect, value: str, badge: str, debuff: bool, active: bool = True
) -> BuffView:
    """Monta a linha do painel a partir do cadastro e do que o HUD mostra.

    Inativo (o buff acabou): só nome e atributo, em cinza.
    """
    if not active:
        return BuffView(name, attribute=effect.attribute, active=False,
                        debuff=bool(effect.debuff))
    stacks = stacks_of(value, badge)
    if stacks is not None and effect.max_stacks and stacks > effect.max_stacks:
        stacks = None  # mais que o jogo permite: o número era de outro ícone
    duration = value if _DURATION.match(value) else ""
    amounts = [t for t in (value, badge) if t.endswith("%")]
    # Sem stacks lidos não dá para saber o total: melhor nada do que um número errado.
    total = total_bonus(effect.per_stack, stacks) if effect.per_stack and stacks is not None else ""
    return BuffView(
        name,
        stacks,
        effect.attribute,
        total,
        duration.replace(".", ",") + "s" if duration else "",
        amounts[0] if amounts and not total else "",
        bool(effect.debuff),  # só o cadastro decide; a cor do ícone engana
    )


def clean_name(text: str) -> str | None:
    """Nome válido, com espaço onde o OCR comeu ("MoltAugmented" -> "Molt Augmented")."""
    text = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", " ".join(text.split()))
    return text if _NAME.match(text) else None


def read_name(engine: LineReader, image: Image, scale: float = 1.0) -> tuple[str, float, float] | None:
    """Nome do buff na faixa abaixo da fileira e onde ele começa e termina (x, na faixa,
    em pixels de 1440x900).

    Ler por linhas evita lixo grudado: no print real, a leitura do texto inteiro
    deu "iyrwellspring" e a melhor linha deu "Wellspring" (99%). Palavras que o
    OCR separar na mesma altura são juntadas ("Galvanized" + "Chamber").
    """
    lines = sorted(_rescale(engine.read_preprocessed(image), scale), key=lambda ln: ln.box.left)
    groups: list[list[TextLine]] = []
    for line in lines:
        last = groups[-1][-1] if groups else None
        if (
            last is not None
            and abs(_center_y(line) - _center_y(last)) < 6
            and line.box.left - (last.box.left + last.box.width) < 20
        ):
            groups[-1].append(line)
        else:
            groups.append([line])
    best = None
    for group in groups:
        name = clean_name(" ".join(ln.text for ln in group))
        if not name:
            continue
        score = min(ln.score for ln in group)
        left = group[0].box.left
        right = group[-1].box.left + group[-1].box.width
        if best is None or score > best[0]:
            best = (score, name, left, right)
    return (best[1], best[2], best[3]) if best else None


def _center_x(line: TextLine) -> float:
    return line.box.left + line.box.width / 2


def _center_y(line: TextLine) -> float:
    return line.box.top + line.box.height / 2


class BuffReader:
    """Um passo por chamada de step(). Sem thread própria (testável).

    on_buffs recebe a lista quando ela muda; lista vazia = nenhum buff lido.
    save_sample(nome, imagem da fileira, imagem do nome) guarda amostras para calibrar.
    """

    def __init__(
        self,
        grabber: RegionGrabber,
        engine: LineReader,
        registry: Registry,
        on_buffs: Callable[[list[BuffView]], None],
        interval: float = 1.0,
        clock: Callable[[], float] = time.monotonic,
        save_sample: Callable[[str, Image, Image], None] | None = None,
        icons: IconBank | None = None,
        layout: Callable[[Rect], BuffLayout] = lambda game: BuffLayout(),
    ) -> None:
        self._layout_for = layout
        self._layout: BuffLayout | None = None
        self._grabber = grabber
        # Impressões dos ícones do WFCD (arcanos e habilidades); None = as do programa.
        self._bank = load_bank() if icons is None else icons
        self._refs: dict[str, np.ndarray] = {}
        self._prints: list[np.ndarray | None] = []  # impressão de cada ícone da leitura atual
        self._engine = engine
        self.registry = registry
        self._on_buffs = on_buffs
        self._interval = interval
        self._clock = clock
        self._save_sample = save_sample
        self._detector = ChangeDetector()
        self._at = float("-inf")
        self._tracked: list[_Tracked] = []
        self._slots: list[tuple[float, np.ndarray, str, str, bool]] = []
        # Modelo da fileira na última leitura, com TODOS os ícones (cadastrados ou
        # não) e os buffs que sumiram há pouco: (x, assinatura, dono ou None, sumido).
        self._row: list[tuple[float, np.ndarray, str | None, bool]] = []
        self._owners: list[str | None] = []  # dono de cada ícone da leitura atual
        self._shown: list[BuffView] | None = None
        self._last_name: str | None = None
        self._set_refs()

    def _set_refs(self) -> None:
        """Impressão do ícone de cada buff cadastrado que tem imagem no WFCD."""
        keys = {_key(name): name for name, _ in self.registry.rows}
        self._refs = {
            keys[_key(name)]: self._bank.prints[i]
            for i, name in enumerate(self._bank.names)
            if _key(name) in keys
        }

    def clear(self) -> None:
        """Missão nova, volta para a nave ou jogo fechado: lista vazia."""
        self._tracked = []
        self._slots = []
        self._row = []
        self._owners = []
        self._prints = []
        self._last_name = None
        self._detector.forget("buffs")
        self._detector.forget("buff-name")
        self._publish([])

    def reset(self) -> None:
        self.clear()

    def reload(self, registry: Registry) -> None:
        """Cadastro editado na janela "Buffs…": nomes e atributos novos valem na hora."""
        self.registry = registry
        kept, renamed = [], {}
        for item in self._tracked:
            found = registry.match(item.name)
            if found:
                renamed[item.name] = found[0]
                item.name, item.effect = found
                kept.append(item)
        self._tracked = kept
        self._row = [(x, sig, renamed.get(owner) if owner else None, ghost) for x, sig, owner, ghost in self._row]
        self._owners = [renamed.get(owner) if owner else None for owner in self._owners]
        self._set_refs()
        self._publish(self._views(self._clock()))

    def step(self, game: Rect) -> None:
        now = self._clock()
        if now - self._at < self._interval:
            return
        self._at = now
        layout = self._layout_for(game)
        if self._layout is not None and layout != self._layout:
            self.clear()  # recalibrado: as posições guardadas não valem mais
        self._layout = layout
        image = self._grabber.capture_region(layout.row, game)
        # A versão no tamanho de referência só é feita quando a imagem muda.
        row = None
        if self._detector.changed("buffs", image):
            row, lines = read_row(self._engine, image, layout, game)
            self._read_row(row, lines, now)
        self._read_name(image if row is None else row, game, now)
        self._publish(self._views(now))

    def _read_row(self, row: Image, lines: list[TextLine], now: float = 0.0) -> None:
        """Atualiza os buffs acompanhados com a fileira atual; os que sumiram saem."""
        badge_y = row.shape[0] * BADGE_BAND
        self._slots = []
        self._prints = []
        for x0, x1, value in find_slots(row, lines):
            self._prints.append(hud_print(row, (x0, x1)) if self._refs else None)
            badge = " ".join(
                ln.text for ln in lines
                if _center_y(ln) < badge_y and x0 - 4 <= _center_x(ln) <= x1 + 12
            ).strip()
            # Debuff só pelo cadastro: a cor do ícone se confunde com o cenário vermelho.
            self._slots.append(((x0 + x1) / 2, signature(row, (x0, x1)), value, badge, False))
        order = sorted(range(len(self._slots)), key=lambda j: self._slots[j][0])
        self._slots = [self._slots[j] for j in order]
        self._prints = [self._prints[j] for j in order]
        by_name = {item.name: item for item in self._tracked}
        prev = [(x, sig) for x, sig, _, _ in self._row]
        pairs = self._align(prev, [(x, sig) for x, sig, *_ in self._slots])
        owners: list[str | None] = [None] * len(self._slots)
        for p, j in pairs.items():
            owner = self._row[p][2]
            if owner in by_name and by_name[owner].active:
                owners[j] = owner
        self._anchor_by_icon(owners, by_name, now)
        # Buff que já tinha acabado e voltou sem mostrar o nome: só com o ícone bem parecido.
        for item in self._tracked:
            if item.active or item.name in owners:
                continue
            options = [
                (similarity(item.sig, self._slots[j][1]), j)
                for j in range(len(self._slots)) if owners[j] is None
            ]
            score, j = max(options, default=(0.0, -1))
            if score >= REVIVE_SIMILARITY:
                owners[j] = item.name
                item.active = True
        row: list[tuple[float, np.ndarray, str | None, bool]] = []
        for j, (x, sig, value, badge, debuff) in enumerate(self._slots):
            row.append((x, sig, owners[j], False))
            item = by_name.get(owners[j]) if owners[j] else None
            if item is None:
                continue
            if similarity(item.sig, sig) >= FOLLOW_SIMILARITY:
                item.sig = sig  # acompanha mudanças pequenas do desenho
            item.x, item.misses = x, 0
            # O OCR às vezes não lê o número numa leitura: observe segura o
            # último por algumas leituras, para a linha não ficar piscando.
            item.observe(value, badge, now)
        for item in self._tracked:
            if not item.active or item.name in owners:
                continue
            left = item.remaining(now)
            if left is not None and left > TIME_SLACK:
                # O relógio diz que o buff ainda não acabou: o ícone só não foi achado.
                row.append((item.x, item.sig, item.name, True))
                continue
            item.misses += 1
            if (left is not None and left <= 0) or item.misses >= MISSES_TO_END:
                item.active = False  # acabou: fica na lista, em cinza
            else:  # pode ter sido só uma leitura ruim: continua no modelo da fileira
                row.append((item.x, item.sig, item.name, True))
        self._row = sorted(row, key=lambda entry: entry[0])
        self._owners = owners

    def _anchor_by_icon(self, owners: list[str | None], by_name: dict[str, _Tracked], now: float) -> None:
        """Usa o desenho do ícone (WFCD) para dizer qual ícone é de qual buff.

        Para cada buff conhecido com imagem, o ícone da fileira mais parecido com
        ela é o dele, se for claramente o mais parecido: isso vale mais que o
        acompanhamento por posição e reacende o buff que estava cinza. Ícone sem
        dono que é um buff cadastrado com muita certeza entra na lista sozinho,
        sem esperar o nome (limites altos: mods e focus não estão no banco e às
        vezes lembram um arcano).
        """
        if not self._refs or not self._slots:
            return
        known = [
            (score, j, name)
            for name, ref in self._refs.items()
            if name in by_name
            for score, j, ok in [self._best_slot(ref)]
            if ok
        ]
        taken: set[int] = set()
        for score, j, name in sorted(known, reverse=True):
            if j in taken:
                continue
            taken.add(j)
            for k, owner in enumerate(owners):
                if owner == name:
                    owners[k] = None
            owners[j] = name
            by_name[name].active = True
        for j, sample in enumerate(self._prints):
            if owners[j] is not None or sample is None:
                continue
            name, score, margin = self._identify(sample)
            if name is None or name in by_name or score < AUTO_SCORE or margin < AUTO_MARGIN:
                continue
            found = self.registry.match(name)
            if found is None:
                continue
            x, sig, value, badge, _ = self._slots[j]
            item = _Tracked(found[0], found[1], sig, x)
            self._tracked.append(item)
            by_name[item.name] = item
            owners[j] = item.name

    def _best_slot(self, ref: np.ndarray) -> tuple[float, int, bool]:
        scores = [float(ref @ p) if p is not None else -1.0 for p in self._prints]
        order = sorted(range(len(scores)), key=lambda j: scores[j], reverse=True)
        best = order[0]
        second = scores[order[1]] if len(order) > 1 else -1.0
        ok = scores[best] >= ANCHOR_SCORE and scores[best] - second >= ANCHOR_MARGIN
        return scores[best], best, ok

    def _identify(self, sample: np.ndarray) -> tuple[str | None, float, float]:
        scores = sorted(((float(ref @ sample), name) for name, ref in self._refs.items()), reverse=True)
        if not scores:
            return None, 0.0, 0.0
        second = scores[1][0] if len(scores) > 1 else -1.0
        return scores[0][1], scores[0][0], scores[0][0] - second

    @staticmethod
    def _align(prev: list[tuple[float, np.ndarray]], new: list[tuple[float, np.ndarray]]) -> dict[int, int]:
        """Casa os ícones da leitura anterior com os da nova, mantendo a ordem.

        A fileira do jogo não troca a ordem dos ícones: buffs só entram ou saem, e
        os outros andam para abrir ou fechar espaço (às vezes mais de 50 px). Por
        isso o casamento é um alinhamento de sequências (como um diff): cada par
        vale 1 + semelhança do ícone (+ bônus se ficou no mesmo lugar), e o melhor
        alinhamento em ordem ganha. Com o mesmo número de ícones, todos casam em
        ordem mesmo com o desenho mudando (animação, número em cima).
        """
        n, m = len(prev), len(new)
        same_count = n == m

        def score(i: int, j: int) -> float | None:
            sim = similarity(prev[i][1], new[j][1])
            near = abs(new[j][0] - prev[i][0]) <= POSITION_TOLERANCE
            if not (same_count or near or sim >= ALIGN_SIMILARITY):
                return None
            return 1.0 + sim + (0.5 if near else 0.0)

        best = [[0.0] * (m + 1) for _ in range(n + 1)]
        for i in range(n - 1, -1, -1):
            for j in range(m - 1, -1, -1):
                options = [best[i + 1][j], best[i][j + 1]]
                pair = score(i, j)
                if pair is not None:
                    options.append(best[i + 1][j + 1] + pair)
                best[i][j] = max(options)
        pairs: dict[int, int] = {}
        i = j = 0
        while i < n and j < m:
            pair = score(i, j)
            if pair is not None and abs(best[i][j] - (best[i + 1][j + 1] + pair)) < 1e-9:
                pairs[i] = j
                i, j = i + 1, j + 1
            elif abs(best[i][j] - best[i + 1][j]) < 1e-9:
                i += 1
            else:
                j += 1
        return pairs

    def _read_name(self, row: Image, game: Rect, now: float = 0.0) -> None:
        """Nome escrito abaixo da fileira: se for um buff cadastrado, prende ao ícone de cima."""
        if not self._slots:
            return
        layout = self._layout_for(game)
        scale = reference_scale(layout, game)
        image = self._grabber.capture_region(layout.name, game)
        if not self._detector.changed("buff-name", image):
            return
        read = read_name(self._engine, image, scale)
        if read is None:
            self._last_name = None
            return
        text, left, right = read
        found = self.registry.match(text)
        if found is None:
            return
        name, effect = found
        # Lido só o começo do nome ("Galvanize" de "Galvanized Chamber"): estima a
        # largura do nome inteiro pela quantidade de letras, para achar o centro.
        if _key(name).startswith(_key(text)) and len(_key(text)) < len(_key(name)):
            right = left + (right - left) * len(name) / max(1, len(text))
        name_x = (left + right) / 2
        known = next((item for item in self._tracked if item.name == name), None)
        if known is not None and known.active:
            return  # já acompanhado
        # O nome fica centrado embaixo do ícone do buff que entrou. As duas regiões
        # são recortes da mesma tela: só muda a origem x.
        offset = round(layout.name.x * game.width) - round(layout.row.x * game.width)
        center = name_x + offset / scale
        slot = None
        if name in self._refs:  # com imagem no WFCD: o ícone diz qual é, a posição do nome não importa
            score, j, ok = self._best_slot(self._refs[name])
            if ok:
                slot = self._slots[j]
                for k, owner in enumerate(self._owners):
                    if owner == name:
                        self._owners[k] = None
        if slot is None:
            free = [
                s for j, (s, owner) in enumerate(zip(self._slots, self._owners))
                if owner is None and not self._looks_like_other(j, name)
            ]
            if not free:
                return
            slot = min(free, key=lambda s: abs(s[0] - center))
            if abs(slot[0] - center) > NAME_TOLERANCE:
                return
        x, sig, value, badge, debuff = slot
        if known is not None:  # voltou: acende no mesmo lugar da lista
            known.sig, known.x, known.active, known.misses, known.effect = sig, x, True, 0, effect
            known.expires = None  # recomeça a contagem pelo tempo lido agora
        else:
            known = _Tracked(name, effect, sig, x)
            self._tracked.append(known)
        known.observe(value, badge, now)
        index = next(i for i, s in enumerate(self._slots) if s is slot)
        self._owners[index] = name
        self._row = [
            (rx, rsig, name if abs(rx - x) < 1e-6 and not ghost else owner, ghost)
            for rx, rsig, owner, ghost in self._row
        ]
        if self._save_sample is not None and text != self._last_name:
            self._save_sample(name, row, image)
        self._last_name = text

    def _looks_like_other(self, j: int, name: str) -> bool:
        """O ícone j é, com certeza, de outro buff cadastrado (não pode receber este nome)."""
        sample = self._prints[j] if j < len(self._prints) else None
        if sample is None:
            return False
        other, score, margin = self._identify(sample)
        return other is not None and other != name and score >= AUTO_SCORE and margin >= AUTO_MARGIN

    def _views(self, now: float = 0.0) -> list[BuffView]:
        views = []
        for item in self._tracked:
            value = item.value
            left = item.remaining(now)
            if left is not None and left > 0:
                value = f"{left:.1f}".replace(".", ",")  # conta regressiva do relógio
            views.append(describe(item.name, item.effect, value, item.badge, False, item.active))
        return views

    def _publish(self, views: list[BuffView]) -> None:
        if views != (self._shown or []):
            self._shown = views
            self._on_buffs(views)


def sample_saver(folder: Path, limit: int = MAX_SAMPLES) -> Callable[[str, Image, Image], None]:
    """Guarda até `limit` pares de recortes (fileira e nome) em PNG, para calibrar as regiões."""

    def save(name: str, row: Image, label: Image) -> None:
        try:
            import cv2

            folder.mkdir(parents=True, exist_ok=True)
            if len(list(folder.glob("*_row.png"))) >= limit:
                return
            stem = f"{int(time.time())}_{re.sub(r'[^A-Za-z0-9]+', '_', name)}"
            cv2.imwrite(str(folder / f"{stem}_row.png"), row)
            cv2.imwrite(str(folder / f"{stem}_name.png"), label)
        except Exception:  # amostra é só ajuda para calibrar; nunca derruba a leitura
            pass

    return save


# --- diagnóstico (menu da bandeja) ---

# Faixa do alto da tela com a fileira de buffs, sem a lista de nicks do squad
# (que fica além de 90% da largura).
DIAGNOSTIC_REGION = Region(0.45, 0.0, 0.45, 0.2)


def _icon_guesses(row: Image, top: int = 3) -> list[dict]:
    """Para calibrar o reconhecimento: os 3 ícones do WFCD mais parecidos com cada ícone da fileira."""
    bank = load_bank()
    out = []
    for x0, x1 in find_icons(row):
        sample = hud_print(row, (x0, x1))
        if sample is None or not len(bank):
            continue
        scores = bank.prints @ sample
        best = np.argsort(scores)[::-1][:top]
        out.append({"x": [x0, x1], "best": [[bank.names[i], round(float(scores[i]), 3)] for i in best]})
    return out


def save_diagnostic(
    grabber: RegionGrabber, engine: LineReader, game: Rect, folder: Path, layout: BuffLayout = BuffLayout()
) -> Path:
    """Grava o que o leitor de buffs vê agora, para calibrar as regiões.

    Arquivos: hud.png (faixa do HUD), row.png e name.png (regiões lidas),
    row_mask.png (pixels considerados ícone) e info.json (ícones achados e OCR).
    Levanta OSError se não conseguir gravar.
    """
    import cv2

    stamp = time.strftime("%Y%m%d-%H%M%S")
    out = folder / stamp
    out.mkdir(parents=True, exist_ok=True)
    hud = grabber.capture_region(DIAGNOSTIC_REGION, game)
    row = grabber.capture_region(layout.row, game)
    row, lines = read_row(engine, row, layout, game)
    name = grabber.capture_region(layout.name, game)
    scale = reference_scale(layout, game)
    mask = icon_mask(row).astype(np.uint8) * 255
    for file, image in (("hud.png", hud), ("row.png", row), ("name.png", name), ("row_mask.png", mask)):
        if not cv2.imwrite(str(out / file), image):
            raise OSError(f"não foi possível gravar {file}")
    info = {
        "game": [game.left, game.top, game.width, game.height],
        "row_region": [layout.row.x, layout.row.y, layout.row.w, layout.row.h],
        "scale": round(scale, 3),
        "row_size": [int(row.shape[1]), int(row.shape[0])],
        "icons": [list(slot) for slot in find_icons(row)],
        "ocr_row": [
            {"text": ln.text, "box": [ln.box.left, ln.box.top, ln.box.width, ln.box.height]}
            for ln in lines
        ],
        "ocr_name": (read_name(engine, name, scale) or ("",))[0],
        "icon_guesses": _icon_guesses(row),
    }
    (out / "info.json").write_text(json.dumps(info, indent=2, ensure_ascii=False), encoding="utf-8")
    return out
