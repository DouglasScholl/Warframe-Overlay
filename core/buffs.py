"""Buffs ativos lidos da tela, identificados pelo nome que o jogo escreve.

Quando um buff entra, o jogo escreve o nome dele por alguns segundos logo abaixo
do ícone ("Wellspring"). Esse nome é comparado, com tolerância aos erros do OCR
("Welispfing", "Momentous Bu"), com os buffs que o jogador cadastrou na janela
"Meus buffs" (efeitos.json). Se bater, o buff passa a ser acompanhado pelo ícone
logo acima do nome enquanto estiver na fileira, com stacks e duração lidos do
HUD. Buffs não cadastrados, ou cujo nome não foi lido, não aparecem: nada de
palpites pelo ícone (versões anteriores erravam nomes assim).

Só leitura de tela. Nenhuma imagem sai da máquina nem vai para o repositório.
Achar os ícones e os números na tela é com core/buff_hud.py; aqui se decide de qual
buff é cada um e se estabiliza o que foi lido.
"""

from __future__ import annotations

import difflib
import json
import logging
import re
import time
from collections.abc import Callable
from dataclasses import dataclass, replace
from pathlib import Path

import numpy as np

from config import Region
from core.buff_hud import INFINITE, HudReading, HudSlot, icon_cell, is_buff_value, name_strip
from core.buff_search import Sight, look, search
from core.calibration import BuffLayout
from core.game_window import Rect
from core.hud_color import ColorLearner, drawing_color
from core.ocr import LineReader, RegionGrabber, TextLine
from core.buff_icons import IconBank, hud_print, load_bank
from core.screen import ChangeDetector, Image

log = logging.getLogger(__name__)

ROW_STEP = 10_000  # posição de um ícone na sequência = linha * ROW_STEP + x
SIGNATURE_PX = 12
POSITION_TOLERANCE = 10  # px: buff que estava aqui na leitura anterior é o mesmo
NAME_INTERVAL = 1.0  # s: o nome fica alguns segundos na tela
NAME_TOLERANCE = 30  # px: o nome fica centrado embaixo do ícone do buff que entrou
ALIGN_SIMILARITY = 0.3  # par fora do lugar antigo, com contagem diferente: ícone ao menos isso parecido
FOLLOW_SIMILARITY = 0.45  # acima disso a assinatura guardada é trocada pela nova
REVIVE_SIMILARITY = 0.6  # buff acabado volta a acender sem nome só com ícone bem parecido
ANCHOR_SCORE = 0.65  # buff conhecido: ícone da fileira ao menos isso parecido com a imagem dele
ANCHOR_MARGIN = 0.05  # e mais parecido que o 2º ícone da fileira por essa folga
AUTO_SCORE = 0.85  # buff entra sozinho, sem nome, só com essa semelhança...
AUTO_MARGIN = 0.12  # ...e essa folga para o 2º buff do banco (falsos nos prints: até 0,83 / 0,11)
TIME_SLACK = 1.5  # s: duas leituras fora do previsto que diferem até isso contam a mesma história
READ_INTERVAL = 0.5  # s entre leituras; o tempo mostrado é contado pelo relógio
SEARCH_INTERVAL = 3.0  # s entre procuras da fileira, enquanto o tamanho do HUD não estiver confirmado
UNNAMED_AFTER = 4.0  # s com ícones e nenhum nome até avisar (o jogo escreve o nome no começo)
JITTER = 0.3  # s: diferença de tempo que é só atraso da leitura
BLANKS_TO_CLEAR = 6  # leituras sem número até a linha perder stacks/duração
MISSES_TO_END = 6  # leituras seguidas sem o ícone até o buff contar como acabado
EFFECTS_FILE = "efeitos.json"
MAX_SAMPLES = 40
_NAME = re.compile(r"^[A-Za-z][A-Za-z'’ -]{2,40}$")


@dataclass(frozen=True)
class BuffView:
    """Um buff para o painel: NOME · STACKS · ATRIBUTO · DURAÇÃO.

    stacks: lido do HUD ("x3" no selo ou "x18" embaixo do ícone).
    attribute: do cadastro; total: bônus por stack x stacks ("+6%").
    duration: tempo restante lido embaixo do ícone ("23,9s"), ou "∞" se não tem prazo.
    amount: intensidade lida no HUD quando não é tempo nem stack ("209%", "82").
    """

    name: str
    stacks: int | None = None
    attribute: str = ""
    total: str = ""
    duration: str = ""
    amount: str = ""
    debuff: bool = False
    active: bool = True  # False: acabou; fica na lista, em cinza, até voltar


def _rescale(lines: list[TextLine], scale: float) -> list[TextLine]:
    if scale == 1:
        return lines
    return [
        TextLine(ln.text, ln.score, Rect(
            round(ln.box.left / scale), round(ln.box.top / scale),
            round(ln.box.width / scale), round(ln.box.height / scale),
        ))
        for ln in lines
    ]


# --- ícones ---


def signature(drawing: Image | None) -> np.ndarray:
    """Assinatura do ícone: intensidade do azul do HUD, recortada no desenho e reduzida a 12x12.

    Contínua e com média por área, para aguentar o cenário e o brilho que mudam
    atrás do ícone. Sem desenho, zeros: não se parece com nada.
    """
    import cv2

    empty = np.zeros(SIGNATURE_PX * SIGNATURE_PX, np.float32)
    if drawing is None or drawing.size == 0:
        return empty
    b, g, r = (drawing[:, :, n].astype(np.float32) for n in range(3))
    cyan = np.clip((b - r - 30) / 120, 0, 1) * np.clip((g - 60) / 120, 0, 1)
    ys, xs = np.nonzero(cyan > 0.3)
    if not ys.size:
        return empty
    cyan = cyan[ys.min() : ys.max() + 1, xs.min() : xs.max() + 1]
    small = cv2.resize(cyan, (SIGNATURE_PX, SIGNATURE_PX), interpolation=cv2.INTER_AREA).ravel()
    small -= small.mean()
    norm = float(np.linalg.norm(small))
    return small / norm if norm else empty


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

    Número inteiro sem "x" embaixo do ícone também é contagem (Molt Augmented mostra
    "223"); no selo é a intensidade (Vitality Mote mostra "82").
    """
    for text in (badge, value):
        match = _STACKS.match(text.strip())
        if match:
            return int(match[1])
    return int(value) if value.strip().isdigit() else None


def total_bonus(per_stack: str, stacks: int | None) -> str:
    """ "2%" x 3 stacks -> "+6%". Sem stacks lidos, vale 1. Texto inválido -> ""."""
    match = _AMOUNT.match(per_stack)
    if not match:
        return ""
    number = float(match[1].replace(",", ".")) * (stacks or 1)
    text = f"{number:+.2f}".rstrip("0").rstrip(".")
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
    """Tabela do jogador: nome do buff -> Effect (efeitos.json, editada na janela "Meus buffs").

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
        scored = []
        for k in self._keys:
            pair = difflib.SequenceMatcher(None, key, k)
            # Os dois tetos são baratos: descartam quase todo o cadastro sem a conta inteira.
            if pair.real_quick_ratio() >= 0.7 and pair.quick_ratio() >= 0.7:
                scored.append((pair.ratio(), k))
        scored.sort(reverse=True)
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
    jump: float | None = None  # novo fim lido fora do previsto, à espera de confirmação
    endless_reads: int = 0  # leituras seguidas de "∞"
    value_doubt: bool = False  # última leitura do número destoou da mostrada
    badge_doubt: bool = False

    @property
    def kind(self) -> str | None:
        if self.duration_votes or self.stack_votes:
            return "duration" if self.duration_votes >= self.stack_votes else "stacks"
        return None

    def observe(self, value: str, badge: str, now: float) -> None:
        """Número e selo lidos agora no ícone deste buff."""
        value, badge = value.strip(), badge.strip()
        badge, self.badge_doubt = _confirm(badge, self.badge, self.badge_doubt)
        self.badge, self.badge_blanks = _hold(badge, self.badge, self.badge_blanks)
        if value == INFINITE:
            self.endless_reads += 1
            if self.expires is None or self.endless_reads >= 2:  # num buff com tempo, uma só pode ser erro
                self.value, self.value_blanks = value, 0
                self.expires = self.jump = None
            return
        if value:
            self.endless_reads = 0
        if _DURATION.match(value):
            self.duration_votes += 1
        elif _STACKS.match(value) or (value.isdigit() and len(value) <= 1 and self.value != INFINITE):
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
        value, self.value_doubt = _confirm(value, self.value, self.value_doubt)
        self.value, self.value_blanks = _hold(value, self.value, self.value_blanks)

    def _read_time(self, seconds: float, now: float) -> None:
        """Se o tempo lido bate com o previsto, o relógio segue; se não, só muda quando a
        próxima leitura confirma.

        Fora do previsto pode ser o buff renovado ou um dígito errado ("18,3" lido
        "17,3" ou "1,3"): duas leituras que contam a mesma história não são erro.
        """
        ends = now + seconds
        if self.expires is None or (self.jump is not None and abs(ends - self.jump) <= TIME_SLACK
                                    and abs(ends - self.expires) > JITTER):
            self.expires, self.jump = ends, None
        else:
            self.jump = ends if abs(ends - self.expires) > JITTER else None

    def wake(self) -> None:
        """Voltou a aparecer: o que foi lido antes de acabar não vale mais."""
        if not self.active:
            self.active, self.misses = True, 0
            self.value = self.badge = ""
            self.expires = self.jump = None

    def remaining(self, now: float) -> float | None:
        if self.kind != "duration" or self.expires is None:
            return None
        return self.expires - now


def _confirm(new: str, old: str, doubted: bool) -> tuple[str, bool]:
    """Leitura que destoa muito da mostrada ("x18" -> "x78") só vale se a seguinte também destoar."""
    if not new or not old or new == old:
        return new, False
    a, b = (re.sub(r"\D", "", text) for text in (new, old))
    same_kind = re.sub(r"[\d.,]", "", new) == re.sub(r"[\d.,]", "", old)
    if same_kind and a and b and abs(int(a) - int(b)) <= max(5, int(b) // 4):
        return new, False
    return (new, False) if doubted else (old, True)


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
    amounts = [t for t in (value, badge) if t.endswith("%")] + ([badge] if badge.isdigit() else [])
    # Sem stacks lidos não dá para saber o total: melhor nada do que um número errado.
    total = total_bonus(effect.per_stack, stacks) if effect.per_stack and stacks is not None else ""
    return BuffView(
        name,
        stacks,
        effect.attribute,
        total,
        INFINITE if value == INFINITE else duration.replace(".", ",") + "s" if duration else "",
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


def _center_y(line: TextLine) -> float:
    return line.box.top + line.box.height / 2


@dataclass(frozen=True)
class Seen:
    """O que o leitor viu por último na fileira. at: última vez com algum ícone; None = nunca."""

    at: float | None = None
    icons: int = 0
    named: int = 0


class BuffReader:
    """Um passo por chamada de step(). Sem thread própria (testável).

    on_buffs recebe a lista quando ela muda; lista vazia = nenhum buff lido.
    save_sample(nome, imagem da fileira, imagem do nome) guarda amostras para calibrar.
    on_unnamed recebe quantos buffs estão na tela sem que nenhum tenha sido reconhecido;
    0 = nenhum, ou já há algum com nome.
    on_unknown recebe o nome lido que não está no cadastro, a cada leitura.
    """

    def __init__(
        self,
        grabber: RegionGrabber,
        engine: LineReader,
        registry: Registry,
        on_buffs: Callable[[list[BuffView]], None],
        interval: float = READ_INTERVAL,
        clock: Callable[[], float] = time.monotonic,
        save_sample: Callable[[str, Image, Image], None] | None = None,
        icons: IconBank | None = None,
        layout: Callable[[Rect], BuffLayout] = lambda game: BuffLayout(),
        on_unnamed: Callable[[int], None] = lambda count: None,
        on_unknown: Callable[[str], None] = lambda name: None,
    ) -> None:
        self._on_unknown = on_unknown
        self._layout_for = layout
        self._place: tuple[BuffLayout, int, int] | None = None  # caixa e tamanho da janela em uso
        self._found: BuffLayout | None = None  # onde a fileira foi achada, com o tamanho medido
        self._searched_at = float("-inf")
        self._on_unnamed = on_unnamed
        self._told_unnamed = 0  # o que on_unnamed recebeu por último
        self.seen = Seen()
        self._unnamed: tuple[float, float] | None = None  # desde quando, e até quando, só há buffs sem nome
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
        self._hud = ColorLearner()  # vale até o overlay fechar: a cor não muda com a missão
        self._at = float("-inf")
        self._tracked: list[_Tracked] = []
        self._slots: list[tuple[float, np.ndarray, str, str]] = []
        # Modelo da fileira na última leitura, com TODOS os ícones (cadastrados ou
        # não) e os buffs que sumiram há pouco: (x, assinatura, dono ou None, sumido).
        self._row: list[tuple[float, np.ndarray, str | None, bool]] = []
        self._owners: list[str | None] = []  # dono de cada ícone da leitura atual
        self._shown: list[BuffView] | None = None
        self._last_name: str | None = None
        self._name_at = float("-inf")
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
        self._name_at = float("-inf")
        self._unnamed = None
        self.seen = Seen()
        self._publish([])
        self._tell_unnamed(0)

    def reset(self) -> None:
        self.clear()

    def reload(self, registry: Registry) -> None:
        """Cadastro editado na janela "Meus buffs": nomes e atributos novos valem na hora."""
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
        place = (layout, game.width, game.height)
        if self._place is not None and place != self._place:
            self.clear()  # recalibrado, ou janela de outro tamanho: as posições guardadas não valem mais
            self._found, self._searched_at = None, float("-inf")
        self._place = place
        layout = self._found or layout
        image = self._grabber.capture_region(layout.region(game), game)
        sight = None
        if self._detector.changed("buffs", image):
            sight = self._look(game, layout, image, now)
            self._learn_color(sight.image, sight.scale, sight.reading)
            self._read_row(sight.reading.slots, now)
            self._read_name(sight.image, sight.scale, sight.reading, now)
            named = sum(owner is not None for owner in self._owners)
            self.seen = Seen(self.seen.at, sight.read, min(named, sight.read))
        if self.seen.icons:
            self.seen = replace(self.seen, at=now)
        self._publish(self._views(now))
        if sight is not None:
            self._watch_unnamed(sight.read, now)

    def _look(self, game: Rect, layout: BuffLayout, image: Image, now: float) -> Sight:
        """Lê a fileira; se o tamanho do HUD não estiver confirmado, procura de tempos em tempos."""

        def capture(region: Region) -> Image:
            return self._grabber.capture_region(region, game)

        sight = look(lambda region: image, self._engine, game, layout, self._hud.color)
        if sight.sure or now - self._searched_at < SEARCH_INTERVAL:
            return sight
        self._searched_at = now
        found = search(capture, self._engine, game, sight, self._hud.color)
        if found is not sight and found.layout != self._found:
            self._found = found.layout
            self._row = []  # as posições guardadas eram de outra escala
            log.info(
                "buffs: fileira achada com %d ícones, HUD em %.2f%s", found.read, found.scale,
                "" if found.layout.box == layout.box else ", fora da caixa calibrada",
            )
        return found

    def _watch_unnamed(self, read: int, now: float) -> None:
        """Conta quantos buffs são lidos sem nenhum nome: o painel vazio não pode parecer defeito."""
        if any(item.active for item in self._tracked):
            self._unnamed = None
        elif read:
            self._unnamed = (self._unnamed[0] if self._unnamed else now, now)
        elif self._unnamed and now - self._unnamed[1] > UNNAMED_AFTER:
            self._unnamed = None
        if self._unnamed is None:
            self._tell_unnamed(0)
        elif read and now - self._unnamed[0] >= UNNAMED_AFTER:
            self._tell_unnamed(read)

    @property
    def unnamed(self) -> bool:
        """Há ícones na tela há um tempo e nenhum tem nome."""
        return self._told_unnamed > 0

    def _tell_unnamed(self, count: int) -> None:
        if count != self._told_unnamed:
            self._told_unnamed = count
            self._on_unnamed(count)

    def _learn_color(self, image: Image, scale: float, reading: HudReading) -> None:
        """Números de buff sem nenhum ícone na cor conhecida: aprende a cor do que está acima deles.

        Só números de buff: os de dano, empilhados e brancos, ensinariam que o HUD é branco.
        """
        if reading.slots and all(slot.drawing is None for slot in reading.slots):
            colors = [
                drawing_color(icon_cell(image, scale, slot)) for slot in reading.slots if is_buff_value(slot.value)
            ]
            known = self._hud.color
            self._hud.observe([color for color in colors if color is not None])
            if self._hud.color != known:
                log.info("cor do HUD aprendida (azul, verde, vermelho): %s", self._hud.color)

    def _read_row(self, found: list[HudSlot], now: float = 0.0) -> None:
        """Atualiza os buffs acompanhados com os ícones da leitura atual; os que sumiram saem."""
        self._slots = [
            (slot.row * ROW_STEP + slot.x, signature(slot.drawing), slot.value, slot.badge) for slot in found
        ]
        self._prints = [
            hud_print(slot.drawing) if self._refs and slot.drawing is not None else None for slot in found
        ]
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
        # Buff que mudou de linha ou que voltou sem mostrar o nome: só com o ícone bem parecido.
        for item in self._tracked:
            if item.name in owners:
                continue
            options = [
                (similarity(item.sig, self._slots[j][1]), j)
                for j in range(len(self._slots)) if owners[j] is None
            ]
            score, j = max(options, default=(0.0, -1))
            if score >= REVIVE_SIMILARITY:
                owners[j] = item.name
                item.wake()
        row: list[tuple[float, np.ndarray, str | None, bool]] = []
        for j, (x, sig, value, badge) in enumerate(self._slots):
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
            by_name[name].wake()
        for j, sample in enumerate(self._prints):
            if owners[j] is not None or sample is None:
                continue
            name, score, margin = self._identify(sample)
            if name is None or name in by_name or score < AUTO_SCORE or margin < AUTO_MARGIN:
                continue
            found = self.registry.match(name)
            if found is None:
                continue
            x, sig, value, badge = self._slots[j]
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

        Os buffs entram ou saem e os outros andam para abrir ou fechar espaço (às
        vezes mais de 50 px), quase sempre na mesma ordem. Por isso o casamento é um alinhamento de sequências (como um diff): cada par
        vale 1 + semelhança do ícone (+ bônus se ficou no mesmo lugar), e o melhor
        alinhamento em ordem ganha. Com o mesmo número de ícones, todos casam em
        ordem mesmo com o desenho mudando (animação, número em cima), a não ser
        que o ícone esteja claramente em outro lugar: aí ele mudou de posição.
        """
        n, m = len(prev), len(new)
        same_count = n == m
        moved = [max((similarity(sig, other) for _, other in new), default=0.0) >= REVIVE_SIMILARITY for _, sig in prev]

        def score(i: int, j: int) -> float | None:
            sim = similarity(prev[i][1], new[j][1])
            if moved[i] and sim < ALIGN_SIMILARITY:
                return None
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

    def _read_name(self, image: Image, scale: float, reading: HudReading, now: float = 0.0) -> None:
        """Nome escrito embaixo dos buffs: se for um buff cadastrado, prende ao ícone de cima."""
        if all(self._owners) or now - self._name_at < NAME_INTERVAL:
            return  # todos os ícones já têm dono: não há nome a descobrir
        found_strip = name_strip(image, scale, reading)
        if found_strip is None:
            self._last_name = None
            return
        self._name_at = now
        strip, strip_x = found_strip
        read = read_name(self._engine, strip, scale)
        if read is None:
            self._last_name = None
            return
        text, left, right = read
        found = self.registry.match(text)
        if found is None:
            self._on_unknown(text)
            return
        name, effect = found
        # Lido só o começo do nome ("Galvanize" de "Galvanized Chamber"): estima a
        # largura do nome inteiro pela quantidade de letras, para achar o centro.
        if _key(name).startswith(_key(text)) and len(_key(text)) < len(_key(name)):
            right = left + (right - left) * len(name) / max(1, len(text))
        center = strip_x + (left + right) / 2
        known = next((item for item in self._tracked if item.name == name), None)
        if known is not None and known.active:
            return  # já acompanhado
        # O nome fica centrado embaixo do ícone do buff que entrou.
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
            slot = min(free, key=lambda s: abs(s[0] % ROW_STEP - center))
            if abs(slot[0] % ROW_STEP - center) > NAME_TOLERANCE:
                return
        x, sig, value, badge = slot
        if known is not None:  # voltou: acende no mesmo lugar da lista
            known.wake()
            known.sig, known.x, known.effect = sig, x, effect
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
            self._save_sample(name, image, strip)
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


def _icon_guesses(bank: IconBank, slot: HudSlot, top: int = 3) -> list[list]:
    """Para calibrar o reconhecimento: os 3 ícones do catálogo mais parecidos com este."""
    sample = hud_print(slot.drawing) if slot.drawing is not None else None
    if sample is None or not len(bank):
        return []
    scores = bank.prints @ sample
    return [[bank.names[i], round(float(scores[i]), 3)] for i in np.argsort(scores)[::-1][:top]]


def save_diagnostic(
    grabber: RegionGrabber, engine: LineReader, game: Rect, folder: Path, layout: BuffLayout = BuffLayout()
) -> Path:
    """Grava o que o leitor de buffs vê agora, para calibrar.

    Arquivos: hud.png (área lida, sem a lista de nicks do esquadrão), name.png
    (faixa do nome, se houver algo escrito) e info.json (ícones, números e dono de
    cada linha). Levanta OSError se não conseguir gravar.
    """
    import cv2

    out = folder / time.strftime("%Y%m%d-%H%M%S")
    out.mkdir(parents=True, exist_ok=True)

    def capture(region: Region) -> Image:
        return grabber.capture_region(region, game)

    sight = look(capture, engine, game, layout)
    if not sight.sure:
        sight = search(capture, engine, game, sight)
    region, scale, hud, reading = sight.layout.region(game), sight.scale, sight.image, sight.reading
    name = name_strip(hud, scale, reading)
    for file, image in (("hud.png", hud), ("name.png", name[0] if name else None)):
        if image is not None and not cv2.imwrite(str(out / file), image):
            raise OSError(f"não foi possível gravar {file}")
    bank = load_bank()
    info = {
        "game": [game.left, game.top, game.width, game.height],
        "region": [region.x, region.y, region.w, region.h],
        "scale": round(scale, 3),
        "calibrated_box": [layout.box.x, layout.box.y, layout.box.w, layout.box.h],
        "buffs": [
            {"row": s.row, "x": round(s.x), "y": round(s.y), "value": s.value, "badge": s.badge,
             "color": drawing_color(icon_cell(hud, scale, s)), "guesses": _icon_guesses(bank, s)}
            for s in reading.slots
        ],
        "rows": [{"icons": len(r.icons), "slope": round(r.slope, 3), "pitch": round(r.pitch, 1)} for r in reading.rows],
        "ignored_rows": [{"icons": len(r.icons), "pitch": round(r.pitch, 1)} for r in reading.team],
        "ocr_name": (read_name(engine, name[0], scale) or ("",))[0] if name else "",
    }
    (out / "info.json").write_text(json.dumps(info, indent=2, ensure_ascii=False), encoding="utf-8")
    return out
