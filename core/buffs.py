"""Buffs ativos, lidos da tela, com uma tabela de ícones que se monta sozinha.

O jogo mostra os buffs como uma fileira de ícones azuis no alto à direita, com
um número embaixo (duração, valor ou acúmulos). Quando um buff é ganho, o nome
aparece escrito por alguns segundos logo abaixo da fileira ("Molt Augmented").
Quando isso acontece e há exatamente um ícone novo na fileira, o par
ícone -> nome é guardado na biblioteca local (pasta de cache do overlay, no PC
do jogador). Depois disso, o ícone é reconhecido sozinho.

Só leitura de tela. Nenhuma imagem sai da máquina nem vai para o repositório.

REGIÕES NÃO VERIFICADAS: estimadas a olho a partir de um único print em
1440x900 (2026-11-15). As amostras salvas em buffs/samples servem para calibrar.
"""

from __future__ import annotations

import json
import re
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from config import Region
from core.game_window import Rect
from core.ocr import LineReader, RegionGrabber, TextLine
from core.screen import ChangeDetector, Image

# Fileira de ícones (com o número embaixo e o selo em cima) e a faixa do nome.
# Calibrado com um print real em 1440x900 (2026-11-15): 7 buffs de x 997 a 1275,
# ícones em y 40-60, números em y 60-77, nome ("Wellspring") em y 85-97. O placar
# do jogador começa em x ~1296 e fica de fora.
BUFF_ROW_REGION = Region(0.55, 0.025, 0.343, 0.07)
BUFF_NAME_REGION = Region(0.62, 0.093, 0.273, 0.03)
ICON_BAND = 0.48  # números: linhas com centro abaixo disto
SIG_BAND = 0.58  # desenho do ícone: vai até aqui (os ícones descem até ~60% da fileira)
BADGE_BAND = 0.42  # selos ("x3", "120%") ficam acima disto
SLOT_HALF = 14  # meia largura de um ícone, em pixels (1440x900)
_TOKEN = re.compile(r"[x×]?\d+(?:[.,]\d)?%?")  # o HUD mostra uma casa decimal só
MIN_ICON_PX, MAX_ICON_PX = 8, 48
SIGNATURE_PX = 12
# Medido em dois prints reais: mesmo ícone 0,62 a 0,95; ícones diferentes até 0,35.
MATCH_THRESHOLD = 0.55
SAME_ICON_THRESHOLD = 0.55
POSITION_TOLERANCE = 10  # px: buff que estava aqui na leitura anterior é o mesmo
MAX_ENTRIES = 14
EFFECTS_FILE = "efeitos.json"
MAX_SAMPLES = 40
RECENT_SECONDS = 3.0  # quanto tempo um ícone conta como "novo" à espera do nome
_NAME = re.compile(r"^[A-Za-z][A-Za-z'’ -]{2,40}$")


@dataclass(frozen=True)
class BuffView:
    """Um buff para o painel. name None = ícone ainda não aprendido.

    active False = o buff acabou (continua na lista da missão, pois costuma voltar).
    attribute: o que ele aumenta, da tabela efeitos.json do jogador ("" = desconhecido).
    """

    name: str | None
    value: str = ""  # número embaixo do ícone: "25,8", "14%", "x3"
    badge: str = ""  # selo em cima do ícone: "x2", "120%"
    active: bool = True
    debuff: bool = False
    attribute: str = ""
    total: str = ""  # bônus total = por stack (efeitos.json) x stacks lidos, ex.: "+6%"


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
        for match in _TOKEN.finditer(line.text):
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


class BuffLibrary:
    """Ícones aprendidos (nome -> assinaturas), num JSON na pasta de cache."""

    def __init__(self, folder: Path) -> None:
        self.folder = folder
        # v2: assinatura medida na extensão real do ícone (0.1.6). As amostras
        # antigas, feitas com a janela fixa, não combinam e ficam no arquivo velho.
        self._path = folder / "library-v2.json"
        self._entries: list[tuple[str, np.ndarray]] = []
        try:
            raw = json.loads(self._path.read_text(encoding="utf-8"))
            for item in raw:
                sig = np.asarray(item["sig"], np.float32)
                if sig.size == SIGNATURE_PX * SIGNATURE_PX:  # versões antigas usavam outra assinatura
                    self._entries.append((str(item["name"]), sig))
        except (OSError, ValueError, KeyError, TypeError):
            pass
        # Junta nomes iguais escritos diferente ("InnerMight", "Inner Might").
        self._entries = [(self.canonical(n), s) for n, s in self._entries]

    def canonical(self, name: str) -> str:
        """Nome já conhecido com a mesma chave (sem espaços nem maiúsculas), o mais legível."""
        key = _key(name)
        same = [n for n, _ in getattr(self, "_entries", []) if _key(n) == key] + [name]
        return max(same, key=lambda n: (n.count(" "), sum(c.isupper() for c in n)))

    def __len__(self) -> int:
        return len(self._entries)

    def names(self) -> list[str]:
        return sorted({name for name, _ in self._entries})

    def match(self, sig: np.ndarray) -> str | None:
        best, best_score = None, MATCH_THRESHOLD
        for name, known in self._entries:
            score = similarity(sig, known)
            if score >= best_score:
                best, best_score = name, score
        return best

    def learn(self, name: str, sig: np.ndarray) -> bool:
        """Guarda o par. Ignora se o ícone já é conhecido com esse mesmo nome.

        Um nome que já existe com outra grafia vira o mesmo buff (mais uma amostra).
        """
        name = self.canonical(name)
        if self.match(sig) == name:
            return False
        self._entries = [(name if _key(n) == _key(name) else n, s) for n, s in self._entries]
        self._entries.append((name, sig.astype(np.float32)))
        self.save()
        return True

    def rename(self, old: str, new: str) -> None:
        """Corrige um nome lido errado pelo OCR (editor de buffs)."""
        self._entries = [(new if n == old else n, s) for n, s in self._entries]

    def forget(self, name: str) -> None:
        """Apaga um buff aprendido (editor de buffs)."""
        self._entries = [(n, s) for n, s in self._entries if n != name]

    def save(self) -> None:
        try:
            self.folder.mkdir(parents=True, exist_ok=True)
            data = [{"name": n, "sig": [round(float(v), 4) for v in s]} for n, s in self._entries]
            temp = self._path.with_suffix(".tmp")
            temp.write_text(json.dumps(data), encoding="utf-8")
            temp.replace(self._path)
        except OSError:
            pass


# --- quadro da missão ---


@dataclass(frozen=True)
class Effect:
    """O que o jogador cadastrou para um buff: atributo e, se marcado, que é debuff."""

    attribute: str = ""
    debuff: bool | None = None  # None = deixar a cor do ícone decidir
    per_stack: str = ""  # bônus de cada stack, ex.: "2%"; o painel multiplica pelos stacks


_AMOUNT = re.compile(r"^\s*([+-]?\d+(?:[.,]\d+)?)\s*(\S*)\s*$")
_STACKS = re.compile(r"^[x×](\d+)$")


def stacks_of(value: str, badge: str) -> int | None:
    """Stacks lidos no HUD: "x3" no selo ou no número embaixo do ícone."""
    for text in (badge, value):
        match = _STACKS.match(text.strip())
        if match:
            return int(match[1])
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
        return Effect(
            attribute if isinstance(attribute, str) else "",
            debuff if isinstance(debuff, bool) else None,
            per_stack if isinstance(per_stack, str) else "",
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


@dataclass
class _Entry:
    sig: np.ndarray
    name: str | None
    value: str = ""
    badge: str = ""
    debuff: bool = False
    active: bool = True
    x: float = -1.0  # centro na fileira, na última leitura em que estava ativo


class BuffBoard:
    """Lista de buffs da missão: cada um fica no seu lugar e os novos entram embaixo.

    Um buff que some fica inativo (costuma voltar). O nome, uma vez conhecido,
    não se perde mais. reset() zera a lista (missão nova).
    """

    def __init__(self, library: BuffLibrary, effects: dict | None = None, atlas=None) -> None:
        """effects: nome normalizado -> Effect (ou texto, formato antigo).
        atlas: ícones importados da wiki (core.wiki_icons.BuffAtlas), para dizer o
        atributo de um buff pelo ícone, mesmo sem nome aprendido."""
        self.library = library
        self.effects = {k: e for k, v in (effects or {}).items() if (e := _effect(v)) is not None}
        self.atlas = atlas
        self._entries: list[_Entry] = []

    def __len__(self) -> int:
        return len(self._entries)

    def reset(self) -> None:
        self._entries = []

    def _adopt(self, old: BuffBoard, names: set[str]) -> BuffBoard:
        """Fica com a lista atual de outro quadro; nomes apagados no editor voltam a "?"."""
        self._entries = old._entries
        for entry in self._entries:
            if entry.name and entry.name not in names:
                entry.name = None
        return self

    def deactivate_all(self) -> list[BuffView]:
        for entry in self._entries:
            entry.active = False
        return self.views()

    def update(
        self, current: list[tuple[np.ndarray, str | None, str, str, bool]], xs: list[float] | None = None
    ) -> list[BuffView]:
        """current: (assinatura, nome reconhecido, valor, selo, é debuff) de cada buff na tela.

        xs: centro de cada um na fileira; um buff no mesmo lugar da leitura anterior
        é tratado como o mesmo, mesmo que a assinatura oscile.
        """
        xs = xs if xs is not None else [-1.0] * len(current)
        was_active = {id(e) for e in self._entries if e.active}
        for entry in self._entries:
            entry.active = False
        for (sig, name, value, badge, debuff), x in zip(current, xs):
            entry = self._find(sig, name, x, was_active)
            if entry is None:
                entry = _Entry(sig, name)
                self._entries.append(entry)
            entry.name = entry.name or name
            entry.value, entry.badge, entry.debuff, entry.active = value, badge, debuff, True
            entry.x = x
            if name and entry.name == name:
                entry.sig = sig  # acompanha o visual atual do ícone reconhecido
        for entry in self._entries:
            if entry.name is None:
                entry.name = self.library.match(entry.sig)  # aprendido depois
        # "?" que sumiu não volta a ser reconhecido: sai da lista. Só buffs com
        # nome ficam esperando, em cinza. E a lista tem teto.
        self._entries = [e for e in self._entries if e.active or e.name]
        if len(self._entries) > MAX_ENTRIES:
            inactive = [e for e in self._entries if not e.active]
            for entry in inactive[: len(self._entries) - MAX_ENTRIES]:
                self._entries.remove(entry)
        return self.views()

    def _find(self, sig: np.ndarray, name: str | None, x: float, was_active: set[int]) -> _Entry | None:
        free = [e for e in self._entries if not e.active]
        if name:
            for entry in free:
                if entry.name and _key(entry.name) == _key(name):
                    return entry
        if x >= 0:
            near = [
                e for e in free
                if id(e) in was_active and abs(e.x - x) <= POSITION_TOLERANCE
            ]
            if near:
                return min(near, key=lambda e: abs(e.x - x))
        best, best_score = None, SAME_ICON_THRESHOLD
        for entry in free:
            score = similarity(sig, entry.sig)
            if score >= best_score:
                best, best_score = entry, score
        return best

    def views(self) -> list[BuffView]:
        views = []
        for e in self._entries:
            effect = self.effects.get(_key(e.name)) if e.name else None
            icon = self.atlas.match(e.sig) if self.atlas is not None and len(self.atlas) else None
            attribute = (effect.attribute if effect else "") or (icon.name if icon else "")
            if effect is not None and effect.debuff is not None:
                debuff = effect.debuff  # o jogador marcou
            else:
                debuff = e.debuff or bool(icon and icon.debuff)
            total = ""
            if effect is not None and effect.per_stack:
                total = total_bonus(effect.per_stack, stacks_of(e.value, e.badge) if e.active else None)
            views.append(
                BuffView(
                    e.name,
                    e.value if e.active else "",
                    e.badge if e.active else "",
                    e.active,
                    debuff,
                    attribute if attribute != e.name else "",
                    total,
                )
            )
        return views


# --- leitura ---


def clean_name(text: str) -> str | None:
    """Nome válido, com espaço onde o OCR comeu ("MoltAugmented" -> "Molt Augmented")."""
    text = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", " ".join(text.split()))
    return text if _NAME.match(text) else None


def read_name(engine: LineReader, image: Image) -> str | None:
    """Nome do buff na faixa abaixo da fileira: a linha válida mais confiável.

    Ler por linhas evita lixo grudado: no print real, a leitura do texto inteiro
    deu "iyrwellspring" e a melhor linha deu "Wellspring" (99%).
    """
    names = [(line.score, clean_name(line.text)) for line in engine.read_preprocessed(image)]
    valid = [(score, name) for score, name in names if name]
    return max(valid)[1] if valid else None


def _center_x(line: TextLine) -> float:
    return line.box.left + line.box.width / 2


def _center_y(line: TextLine) -> float:
    return line.box.top + line.box.height / 2


class BuffReader:
    """Um passo por chamada de step(). Sem thread própria (testável).

    on_buffs recebe a lista quando ela muda; lista vazia = nenhum buff na tela.
    save_sample(nome, imagem da fileira, imagem do nome) guarda amostras para calibrar.
    """

    def __init__(
        self,
        grabber: RegionGrabber,
        engine: LineReader,
        library: BuffLibrary,
        on_buffs: Callable[[list[BuffView]], None],
        interval: float = 1.0,
        clock: Callable[[], float] = time.monotonic,
        save_sample: Callable[[str, Image, Image], None] | None = None,
        effects: dict | None = None,
        atlas=None,
    ) -> None:
        self._grabber = grabber
        self._engine = engine
        self.library = library
        self.board = BuffBoard(library, effects, atlas)
        self._on_buffs = on_buffs
        self._interval = interval
        self._clock = clock
        self._save_sample = save_sample
        self._detector = ChangeDetector()
        self._at = float("-inf")
        self._previous: list[np.ndarray] = []
        self._recent: list[tuple[float, np.ndarray]] = []  # ícones que acabaram de surgir
        self._shown: list[BuffView] | None = None
        self._last_name: str | None = None

    def clear(self) -> None:
        """Saiu da tela da missão (menu, jogo minimizado): os buffs ficam inativos."""
        self._publish(self.board.deactivate_all())
        self._previous = []
        self._recent = []
        self._detector.forget("buffs")

    def reload(self, library: BuffLibrary, effects: dict, atlas) -> None:
        """Nomes, efeitos e ícones da wiki editados na janela "Buffs…"."""
        self.library = library
        names = set(library.names())
        self.board = BuffBoard(library, effects, atlas)._adopt(self.board, names)
        self._publish(self.board.views())

    def reset(self) -> None:
        """Missão nova (ou volta para a nave): a lista começa do zero."""
        self.board.reset()
        self.clear()

    def step(self, game: Rect) -> None:
        now = self._clock()
        if now - self._at < self._interval:
            return
        self._at = now
        row = self._grabber.capture_region(BUFF_ROW_REGION, game)
        if not self._detector.changed("buffs", row):
            self._recent = [(t, sig) for t, sig in self._recent if now - t <= RECENT_SECONDS]
            if self._recent:
                self._learn(row, game)  # o nome pode aparecer depois do ícone
            return
        lines = self._engine.read_preprocessed(row)
        slots = find_slots(row, lines)
        if not slots:
            self._publish(self.board.update([]))
            self._previous = []
            return
        sigs = [signature(row, (x0, x1)) for x0, x1, _ in slots]
        self._recent = [(t, sig) for t, sig in self._recent if now - t <= RECENT_SECONDS]
        for sig in sigs:
            if all(similarity(sig, old) < SAME_ICON_THRESHOLD for old in self._previous):
                self._recent.append((now, sig))
        self._previous = sigs
        if self._recent:
            self._learn(row, game)
        badge_y = row.shape[0] * BADGE_BAND
        current = []
        xs = [(x0 + x1) / 2 for x0, x1, _ in slots]
        for (x0, x1, value), sig in zip(slots, sigs):
            # O selo fica no alto, à direita do ícone.
            badge = " ".join(
                ln.text for ln in lines
                if _center_y(ln) < badge_y and x0 - 4 <= _center_x(ln) <= x1 + 12
            )
            current.append((sig, self.library.match(sig), value, badge.strip(), is_debuff(row, (x0, x1))))
        self._publish(self.board.update(current, xs))

    def _learn(self, row: Image, game: Rect) -> None:
        """Nome escrito na tela + um único ícone no lote mais novo (últimos segundos) = par aprendido."""
        image = self._grabber.capture_region(BUFF_NAME_REGION, game)
        if not self._detector.changed("buff-name", image):
            return
        name = read_name(self._engine, image)
        if name is None or name == self._last_name:
            return
        self._last_name = name
        newest = max(t for t, _ in self._recent)
        batch = [sig for t, sig in self._recent if t == newest]  # ícones que surgiram juntos por último
        if len(batch) != 1:
            return  # dois buffs novos ao mesmo tempo: não dá para saber qual é qual
        if self.library.learn(name, batch[0]):
            self._recent = []
            if self._save_sample is not None:
                self._save_sample(name, row, image)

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


def save_diagnostic(grabber: RegionGrabber, engine: LineReader, game: Rect, folder: Path) -> Path:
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
    row = grabber.capture_region(BUFF_ROW_REGION, game)
    name = grabber.capture_region(BUFF_NAME_REGION, game)
    mask = icon_mask(row).astype(np.uint8) * 255
    for file, image in (("hud.png", hud), ("row.png", row), ("name.png", name), ("row_mask.png", mask)):
        if not cv2.imwrite(str(out / file), image):
            raise OSError(f"não foi possível gravar {file}")
    lines = engine.read_preprocessed(row)
    info = {
        "game": [game.left, game.top, game.width, game.height],
        "row_region": [BUFF_ROW_REGION.x, BUFF_ROW_REGION.y, BUFF_ROW_REGION.w, BUFF_ROW_REGION.h],
        "row_size": [int(row.shape[1]), int(row.shape[0])],
        "icons": [list(slot) for slot in find_icons(row)],
        "ocr_row": [
            {"text": ln.text, "box": [ln.box.left, ln.box.top, ln.box.width, ln.box.height]}
            for ln in lines
        ],
        "ocr_name": read_name(engine, name),
    }
    (out / "info.json").write_text(json.dumps(info, indent=2, ensure_ascii=False), encoding="utf-8")
    return out
