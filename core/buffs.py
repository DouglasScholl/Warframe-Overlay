"""Buffs ativos lidos da tela, identificados pelo nome que o jogo escreve.

Quando um buff entra, o jogo escreve o nome dele por alguns segundos logo abaixo
do ícone ("Wellspring"). Esse nome é comparado, com tolerância aos erros do OCR
("Welispfing", "Momentous Bu"), com os buffs que o jogador cadastrou na janela
"Meus buffs" (efeitos.json). Se bater, o buff passa a ser acompanhado pelo ícone
que a seta em cima do nome aponta, enquanto estiver na fileira, com stacks e duração
lidos do HUD. É a seta, e não o meio do texto: o nome do último ícone da fila termina
junto com ele, e o meio cai embaixo do vizinho. Daí em diante quem diz qual é qual é o
desenho (core/buff_look.py): os ícones mudam de lugar e de linha, e o nome de um buff
sem prazo não aparece de novo.
Lido uma vez, o desenho fica guardado (core/buff_memory.py) e basta nas missões
seguintes. O que ninguém reconheceu aparece sem nome (core/nameless.py): nada de
palpites pelo ícone (versões anteriores erravam nomes assim).

Só leitura de tela. Nenhuma imagem sai da máquina nem vai para o repositório.
Achar os ícones e os números na tela é com core/buff_hud.py; aqui se decide de qual
buff é cada um e se estabiliza o que foi lido.
"""

from __future__ import annotations

import difflib
import itertools
import json
import logging
import re
import time
from collections.abc import Callable
from dataclasses import asdict, dataclass, replace
from pathlib import Path

import numpy as np

from config import Region
from core.buff_hud import (
    INFINITE, HudReading, HudSlot, debuff_strip, icon_cell, is_buff_value, name_lines, name_strip, pointer,
)
from core.buff_look import SAME, SURE, is_debuff, is_red, likeness
from core.buff_memory import LookMemory, badge_kind, same_drawing
from core.buff_recorder import BuffRecorder
from core.buff_search import Sight, look, search
from core.calibration import BuffLayout
from core.game_window import Rect
from core.hud_color import ColorLearner, drawing_color
from core.nameless import Nameless, NamelessBuffs
from core.ocr import LineReader, RegionGrabber, TextLine
from core.buff_icons import IconBank, hud_print, load_bank
from core.screen import ChangeDetector, Image

log = logging.getLogger(__name__)

ROW_STEP = 10_000  # posição de um ícone na sequência = linha * ROW_STEP + x
POSITION_TOLERANCE = 10  # px: buff que estava aqui na leitura anterior é o mesmo
NAME_INTERVAL = 1.0  # s: o nome fica alguns segundos na tela
NAME_LIFE = 4.0  # s: com folga, o tempo que o nome fica escrito depois que o buff entra
ARROW_END = 5  # px da seta ao fim do nome, quando ele termina junto com o último ícone
ARROW_OFF = 6  # px que a seta pode estar fora do meio, ou desse fim, de um nome lido inteiro
ARROW_REACH = 10  # px entre a seta do nome e o meio do ícone dela (no jogo, até 1,5)
CLEAN_LOOK = 0.8  # desenho lido assim tão bem substitui o guardado
KIND_VOTES = 5  # votos que o tipo do número junta: com isto, muda em 3 leituras seguidas do outro
ODD_LOOKS = 3  # leituras seguidas, no lugar certo e com outro desenho: o guardado é que saiu ruim
# Buffs diferentes podem ter o mesmo desenho. Na dúvida, o ícone é de quem...
FOLLOW_BONUS = 0.3  # ...tinha um número que continua no que está escrito ali
ACTIVE_BONUS = 0.2  # ...ainda não tinha acabado
NEAR_BONUS = 0.1  # ...já estava ali
ANCHOR_SCORE = 0.65  # nome lido: ícone da fileira ao menos isso parecido com a imagem dele
ANCHOR_MARGIN = 0.05  # e mais parecido que o 2º ícone da fileira por essa folga
AUTO_SCORE = 0.85  # buff entra sozinho, sem nome, só com essa semelhança...
AUTO_MARGIN = 0.12  # ...e essa folga para o 2º buff do banco (falsos nos prints: até 0,83 / 0,11)
TWIN_SCORE = 0.92  # quase perfeito: a folga pode ser menor, porque há arcanos quase iguais...
TWIN_MARGIN = 0.05  # ...(Molt Augmented no print real: 0,95 / 0,07)
TIME_SLACK = 1.5  # s: duas leituras fora do previsto que diferem até isso contam a mesma história
JUMP_READS = 2  # leituras seguidas até o relógio aceitar um tempo fora do previsto (buff renovado)...
DROP_READS = 4  # ...e um menor que o previsto: tempo de buff não cai mais depressa que o relógio
READ_INTERVAL = 0.5  # s entre leituras; o tempo mostrado é contado pelo relógio
EARLY = 0.1  # s: quem chama vem de 0,5 em 0,5 s, e uns milésimos antes não é motivo para pular a vez
SEARCH_INTERVAL = 3.0  # s entre procuras da fileira, enquanto o tamanho do HUD não estiver confirmado
UNNAMED_AFTER = 4.0  # s com ícones e nenhum nome até avisar (o jogo escreve o nome no começo)
JITTER = 0.3  # s: diferença de tempo que é só atraso da leitura
BLANKS_TO_CLEAR = 6  # leituras sem o selo até a linha perder o que estava nele
MISSES_TO_END = 6  # leituras seguidas sem o ícone até o buff contar como acabado
DEBUFF_MISSES = 3  # e o debuff, mesmo com tempo sobrando: ele pode ser curado antes do fim
KEEP_ENDED = 10.0  # s: o que acabou e não foi renovado até aqui sai da lista
SAME_WORD = 0.6  # semelhança mínima de cada palavra do nome: "Shared" (0,46) não é "Tripled"
SHORT_NAME = 6  # letras: abaixo disso o nome lido tem de ser quase igual
NO_NAME = "Sem nome"  # no painel, o buff que ninguém reconheceu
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
    active: bool = True  # False: acabou; fica na lista, em cinza, por KEEP_ENDED segundos
    nameless: int = 0  # qual dos ícones sem nome lido é este (sem nome, ou repetido de outro); 0 = tem nome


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

    def get(self, name: str) -> tuple[str, Effect] | None:
        """O cadastro com exatamente este nome."""
        return self._keys.get(_key(name))

    def match(self, text: str) -> tuple[str, Effect] | None:
        """Cadastro mais parecido com o nome lido, tolerando erros do OCR.

        Aceita: igual sem espaços/maiúsculas; só o começo ou só o fim, se um único
        nome for assim ("Momentous Bu", "Gambit" de "Blood Gambit"); ou semelhança >= 0,75
        ("Welispfing" -> "Wellspring"), palavra por palavra. Nome curto só aceita uma
        letra trocada. Com dois candidatos parecidos demais, nada.
        """
        key = _key(text)
        if len(key) < 3:
            return None
        if key in self._keys:
            return self._keys[key]
        if len(key) < SHORT_NAME:
            # Em nome curto a semelhança engana: "Mote", de "Shock Mote", tem 0,75 de "Molt".
            near = [k for k in self._keys if len(k) == len(key) and sum(a != b for a, b in zip(k, key)) == 1]
            return self._keys[near[0]] if len(near) == 1 else None
        for part in (str.startswith, str.endswith):
            whole = [k for k in self._keys if part(k, key)]
            if len(whole) == 1:
                return self._keys[whole[0]]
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
        found = self._keys[scored[0][1]]
        return found if _same_words(text, found[0]) else None

    def may_be_half(self, name: str) -> bool:
        """O nome é o começo ou o fim de outro ("Molt" e "Molt Augmented"): pode ter sido lido pela metade."""
        words = name.casefold().split()
        return any(
            other != name and words in ((full := other.casefold().split())[: len(words)], full[-len(words) :])
            for other, _ in self.rows
        )


def _same_words(read: str, name: str) -> bool:
    """Nenhuma palavra lida é outra. Buffs diferentes dividem palavras: "Shared Affinity" e
    "Tripled Affinity" têm 0,76 de semelhança, mais que um nome certo mal lido."""
    pairs = [[key for word in text.split() if (key := _key(word))] for text in (read, name)]
    if len(pairs[0]) != len(pairs[1]):
        # O OCR comeu ou inventou um espaço; letras a mais são outra palavra ("Corrosive Grit").
        return abs(len(_key(read)) - len(_key(name))) <= 2
    return all(
        difflib.SequenceMatcher(None, a, b).ratio() >= SAME_WORD
        or (len(a) == len(b) and sum(x != y for x, y in zip(a, b)) <= 1)
        for a, b in zip(*pairs)
    )


@dataclass
class _Tracked:
    name: str
    effect: Effect
    look: np.ndarray | None  # desenho visto no HUD; None = nem em ciano, nem em vermelho (debuff)
    x: float  # linha * ROW_STEP + x
    value: str = ""
    badge: str = ""
    debuff: bool = False
    active: bool = True
    ended: float = 0.0  # quando acabou, no relógio do overlay
    guessed: float | None = None  # quando voltou só pelo desenho; o nome na tela ainda pode desmentir
    seen: float = 0.0  # última vez que o ícone foi achado
    recalled: bool = False  # veio só da memória de outra missão; vale até um nome na tela desmentir
    teach: bool = False  # o nome foi lido na tela: falta guardar o desenho para as próximas missões
    odd: int = 0  # leituras seguidas em que o desenho não era o guardado
    misses: int = 0  # leituras seguidas sem achar o ícone
    badge_blanks: int = 0  # leituras seguidas com o ícone, mas sem o selo de cima
    # Tipo do número embaixo do ícone: "duration" (tempo) ou "stacks", pelas
    # leituras (o mais visto ganha; o selo de cima conta à parte). Fixado o tipo,
    # leitura do outro tipo é erro do OCR (ex.: "19,3" lido "193"). Só as últimas contam: o
    # Wellspring mostra "5" perto do mote, e o tempo longe dele.
    duration_votes: int = 0
    stack_votes: int = 0
    expires: float | None = None  # relógio do overlay em que o tempo acaba
    jump: float | None = None  # novo fim lido fora do previsto, à espera de confirmação
    jump_reads: int = 0  # leituras seguidas que contam essa história
    steady: bool = False  # uma segunda leitura já confirmou o relógio
    endless_reads: int = 0  # leituras seguidas de "∞"
    value_doubt: bool = False  # última leitura do número destoou da mostrada
    badge_doubt: bool = False

    @property
    def kind(self) -> str | None:
        if self.duration_votes or self.stack_votes:
            return "duration" if self.duration_votes >= self.stack_votes else "stacks"
        return None

    def _vote(self, duration: bool) -> None:
        """Um número deste tipo foi lido: ganha um voto, e o outro tipo perde um."""
        self.duration_votes = min(max(self.duration_votes + (1 if duration else -1), 0), KIND_VOTES)
        self.stack_votes = min(max(self.stack_votes + (-1 if duration else 1), 0), KIND_VOTES)

    def observe(self, value: str, badge: str, now: float) -> None:
        """Número e selo lidos agora no ícone deste buff."""
        value, badge = value.strip(), badge.strip()
        badge, self.badge_doubt = _confirm(badge, self.badge, self.badge_doubt)
        self.badge, self.badge_blanks = _hold(badge, self.badge, self.badge_blanks)
        if value == INFINITE:
            self.endless_reads += 1
            if self.expires is None or self.endless_reads >= 2:  # num buff com tempo, uma só pode ser erro
                self.value = value
                self.expires = self.jump = None
            return
        if value:
            self.endless_reads = 0
        if _DURATION.match(value) or (badge and value.isdigit() and len(value) >= 2):
            self._vote(duration=True)  # embaixo de um selo é sempre tempo; sem vírgula, o OCR a comeu
        elif _STACKS.match(value) or (value.isdigit() and len(value) <= 1 and self.value != INFINITE):
            self._vote(duration=False)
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
        # No jogo todo ícone tem número: se não deu para ler, vale o último.
        self.value = value or self.value

    def _read_time(self, seconds: float, now: float) -> None:
        """Se o tempo lido bate com o previsto, o relógio segue; se não, só muda quando as
        próximas leituras confirmam.

        Fora do previsto pode ser o buff renovado ou um dígito errado ("18,3" lido
        "17,3" ou "1,3"): duas leituras que contam a mesma história não são erro. Menos
        tempo que o previsto é quase sempre erro, porque renovar só aumenta: pede mais.
        """
        ends = now + seconds
        if self.expires is None:
            self.expires, self.jump, self.steady = ends, None, False
            return
        if abs(ends - self.expires) <= JITTER or (self.steady and _lost_digit(seconds, self.expires - now)):
            self.jump, self.steady = None, True
            return
        again = self.jump is not None and abs(ends - self.jump) <= TIME_SLACK
        self.jump, self.jump_reads = ends, self.jump_reads + 1 if again else 1
        drop = self.steady and ends < self.expires - TIME_SLACK
        if self.jump_reads >= (DROP_READS if drop else JUMP_READS):
            self.expires, self.jump, self.steady = ends, None, True

    def wake(self, guessed: float | None = None) -> None:
        """Voltou a aparecer: o que foi lido antes de acabar não vale mais."""
        if not self.active:
            self.active, self.misses, self.guessed = True, 0, guessed
            self.value = self.badge = ""
            self.expires = self.jump = None

    def may_be(self, badge: str) -> bool:
        """O ícone com este selo pode ser deste buff? O jogo usa um desenho para vários buffs, e o
        tipo do selo ("30%", "x1") os separa. O que acabou só volta com um do mesmo tipo; no que está
        na tela, que não pode sumir por um selo mal lido, só "x" e "%" se excluem."""
        kinds = {badge_kind(self.badge), badge_kind(badge)}
        return not self.badge or len(kinds) == 1 or self.active and kinds != {"x", "%"}

    def continues(self, value: str, now: float) -> bool:
        """O número lido é a sequência do deste buff."""
        if _DURATION.match(value):
            return self.expires is not None and abs(now + float(value.replace(",", ".")) - self.expires) <= TIME_SLACK
        return bool(value) and _is_close(value, self.value)

    def remaining(self, now: float) -> float | None:
        if self.kind != "duration" or self.expires is None:
            return None
        return self.expires - now


def _lost_digit(seconds: float, expected: float) -> bool:
    """"22,5" lido "2,5": o OCR comeu o primeiro algarismo do tempo previsto."""
    return any(expected >= size and abs(expected % size - seconds) <= 2 * JITTER for size in (10, 100))


def _confirm(new: str, old: str, doubted: bool) -> tuple[str, bool]:
    """Leitura que destoa muito da mostrada ("x18" -> "x78") só vale se a seguinte também destoar."""
    if not new or not old or _is_close(new, old):
        return new, False
    return (new, False) if doubted else (old, True)


def _is_close(new: str, old: str) -> bool:
    """Mesmo tipo de número, e perto do anterior."""
    if new == old:
        return True
    a, b = (re.sub(r"\D", "", text) for text in (new, old))
    same_kind = re.sub(r"[\d.,]", "", new) == re.sub(r"[\d.,]", "", old)
    return bool(same_kind and a and b) and abs(int(a) - int(b)) <= max(5, int(b) // 4)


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

    Inativo (o buff acabou): só nome e atributo, em cinza. debuff: o desenho é vermelho; o
    cadastro, se diz o que é, vale mais.
    """
    debuff = debuff if effect.debuff is None else effect.debuff
    if not active:
        return BuffView(name, attribute=effect.attribute, active=False, debuff=debuff)
    stacks = stacks_of(value, badge)
    if stacks is not None and effect.max_stacks and stacks > effect.max_stacks:
        stacks = None  # mais que o jogo permite: o número era de outro ícone
    duration = value if _DURATION.match(value) else ""
    amounts = [t for t in (value, badge) if t.endswith("%")] + ([badge] if badge.isdigit() and badge != value else [])
    # Sem stacks lidos não dá para saber o total: melhor nada do que um número errado.
    total = total_bonus(effect.per_stack, stacks) if effect.per_stack and stacks is not None else ""
    return BuffView(
        name,
        stacks,
        effect.attribute,
        total,
        INFINITE if value == INFINITE else duration.replace(".", ",") + "s" if duration else "",
        amounts[0] if amounts and not total else "",
        debuff,
    )


def clean_name(text: str) -> str | None:
    """Nome válido, com espaço onde o OCR comeu ("MoltAugmented" -> "Molt Augmented")."""
    text = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", " ".join(text.split()))
    return text if _NAME.match(text) else None


def _split(group: list[TextLine], known: Callable[[str], bool]) -> list[list[TextLine]] | None:
    """Os nomes lado a lado que formam o grupo; None = sobra palavra que não é de nenhum."""
    if not group:
        return []
    for end in range(len(group), 0, -1):
        if known(" ".join(ln.text for ln in group[:end])) and (rest := _split(group[end:], known)) is not None:
            return [group[:end], *rest]
    return None


def read_names(
    engine: LineReader, image: Image, scale: float = 1.0, known: Callable[[str], bool] = lambda text: False
) -> list[tuple[str, float, float]]:
    """Nomes de buff na faixa abaixo da fileira, o mais nítido primeiro, e onde cada um
    começa e termina (x, na faixa, em pixels de 1440x900).

    Ler por linhas evita lixo grudado: no print real, a leitura do texto inteiro
    deu "iyrwellspring" e a melhor linha deu "Wellspring" (99%). Palavras que o
    OCR separar na mesma altura são juntadas ("Galvanized" + "Chamber"), a não ser
    que juntas não sejam nada e separadas sejam todas nomes conhecidos (known).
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
    names = [
        (min(ln.score for ln in group), name, group[0].box.left, group[-1].box.left + group[-1].box.width)
        for near in groups
        for group in (len(near) > 1 and _split(near, known)) or [near]
        if (name := clean_name(" ".join(ln.text for ln in group)))
    ]
    return [(name, left, right) for _, name, left, right in sorted(names, key=lambda n: n[0], reverse=True)]


def _center_y(line: TextLine) -> float:
    return line.box.top + line.box.height / 2


@dataclass(eq=False)
class _Icon:
    """Um ícone da leitura atual."""

    x: float  # linha * ROW_STEP + x
    look: np.ndarray | None
    value: str
    badge: str
    since: float  # desde quando está na tela sem dono
    print: np.ndarray | None = None  # impressão, para comparar com as imagens do WFCD
    owner: str | None = None
    silent: bool = False  # numa linha sem nenhum número lido: só vale se o desenho for conhecido


@dataclass(frozen=True, eq=False)
class _Strip:
    """A faixa dos nomes de uma linha. x: onde ela começa, em pixels de 1440x900."""

    image: Image
    scale: float
    x: float
    rows: tuple[int, ...]
    red: bool = False  # só o vermelho da imagem: o nome é de um debuff


@dataclass(frozen=True)
class Seen:
    """O que o leitor viu por último na fileira. at: última vez com algum ícone; None = nunca."""

    at: float | None = None
    icons: int = 0
    named: int = 0


def _is_certain(score: float, margin: float) -> bool:
    """A imagem do WFCD basta para dizer que buff é, sem o nome."""
    return (score >= AUTO_SCORE and margin >= AUTO_MARGIN) or (score >= TWIN_SCORE and margin >= TWIN_MARGIN)


class BuffReader:
    """Um passo por chamada de step(). Sem thread própria (testável).

    on_buffs recebe a lista quando ela muda; lista vazia = nenhum buff lido.
    save_sample(nome, imagem da fileira, imagem do nome) guarda amostras para calibrar;
    save_lost, as do nome que não virou buff ("" = ilegível).
    memory: desenhos já nomeados em outras missões.
    on_unnamed recebe quantos buffs estão na tela sem que nenhum tenha sido reconhecido;
    0 = nenhum, ou já há algum com nome.
    on_unknown recebe o nome lido que não está no cadastro, a cada leitura.
    nameless: onde anotar os desenhos que ninguém reconheceu, que também vão para o painel,
    sem nome; None = ficam de fora.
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
        memory: LookMemory | None = None,
        save_lost: Callable[[str, Image, Image], None] = lambda name, row, strip: None,
        nameless: NamelessBuffs | None = None,
    ) -> None:
        self._memory = LookMemory() if memory is None else memory
        self._nameless_store = nameless
        self._nameless: list[_Tracked] = []  # na tela há mais que o tempo de um nome, e sem dono
        self._nameless_count = 0
        self._learn_given()
        self._save_lost = save_lost
        self._lost: set[str] = set()  # nomes desta missão que já deixaram amostra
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
        self._engine = engine
        self.registry = registry
        self._on_buffs = on_buffs
        self._interval = interval
        self._clock = clock
        self._save_sample = save_sample
        self.recorder: BuffRecorder | None = None  # ligado, guarda cada leitura
        self._detector = ChangeDetector()
        self._hud = ColorLearner()  # vale até o overlay fechar: a cor não muda com a missão
        self._at = float("-inf")
        self._tracked: list[_Tracked] = []
        self._icons: list[_Icon] = []  # os da última leitura, cadastrados ou não
        self._shown: list[BuffView] | None = None
        self._name_at: dict[int, float] = {}  # linha -> última leitura dos nomes dela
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
        self._note(clear=True)
        self._tracked = []
        self._nameless = []
        self._icons = []
        self._lost = set()
        self._detector.forget("buffs")
        self._name_at = {}
        self._unnamed = None
        self.seen = Seen()
        self._publish([])
        self._tell_unnamed(0)

    def reset(self) -> None:
        self.clear()

    def _note(self, **data: object) -> None:
        if self.recorder is not None:
            self.recorder.note(self._clock(), **data)

    def reload(self, registry: Registry) -> None:
        """Cadastro editado na janela "Meus buffs": nomes e atributos novos valem na hora."""
        self.registry = registry
        given = self._learn_given()
        # Quem tinha o nome ou o desenho que o jogador acaba de juntar, e não era ele, sai.
        self._tracked = [
            item for item in self._tracked
            if item.look is None or all((item.name == one.name) == one.is_like(item.look, item.badge) for one in given)
        ]
        # Recomeça na próxima leitura, sem os que ele disse que não são buffs.
        self._nameless, self._unnamed = [], None
        kept, renamed = [], {}
        for item in self._tracked:
            found = registry.match(item.name)
            if found:
                renamed[item.name] = found[0]
                item.name, item.effect = found
                kept.append(item)
        self._tracked = kept
        for icon in self._icons:
            icon.owner = renamed.get(icon.owner) if icon.owner else None
        self._set_refs()
        self._publish(self._views(self._clock()))

    def step(self, game: Rect) -> None:
        now = self._clock()
        if now - self._at < self._interval - EARLY:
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
        if self.recorder is not None:
            self.recorder.frame(now, image, layout, place[0], game)
        sight = None
        if self._detector.changed("buffs", image):
            sight = self._look(game, layout, image, now)
            self._learn_color(sight.image, sight.scale, sight.reading)
            self._read_row(sight.reading, now)
            self._read_name(sight.image, sight.scale, sight.reading, now)
            self._follow_nameless(now)
            named = sum(icon.owner is not None for icon in self._icons)
            self.seen = Seen(self.seen.at, sight.read, min(named, sight.read))
        if self.seen.icons:
            self.seen = replace(self.seen, at=now)
        views = self._views(self._clock())  # ler a tela leva uns 0,3 s, e o jogo não esperou
        self._publish(views)
        self._note(
            buffs=[asdict(view) for view in views],
            icons=[[round(icon.x), icon.value, icon.badge, icon.owner] for icon in self._icons],
        )
        if sight is not None:
            ignored = sum(not item.active and not item.misses for item in self._nameless)
            self._watch_unnamed(max(0, sight.read - ignored), now)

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
            cyan = any(item.look is not None and not is_debuff(item.look) for item in self._tracked)
            self._hud.observe([  # com buffs em ciano já vistos, vermelho é só um debuff
                color for color in colors if color is not None and not (cyan and is_red(color))
            ])
            if self._hud.color != known:
                log.info("cor do HUD aprendida (azul, verde, vermelho): %s", self._hud.color)

    def _read_row(self, reading: HudReading, now: float) -> None:
        """De quem é cada ícone da leitura atual, e quem sumiu."""
        unnamed = [icon for icon in self._icons if icon.owner is None]
        icons = [
            _Icon(slot.row * ROW_STEP + slot.x, slot.look, slot.value, slot.badge, now,
                  hud_print(slot.drawing) if self._refs and slot.drawing is not None else None, silent=silent)
            for slots, silent in ((reading.slots, False), (reading.silent, True)) for slot in slots
        ]
        by_name = {item.name: item for item in self._tracked}
        self._own_by_look(icons, unnamed, now)
        self._own_by_memory(icons, by_name, now)
        self._own_by_bank(icons, by_name, now)
        self._own_by_place(icons, now)
        self._icons = [icon for icon in icons if icon.owner or not icon.silent]
        for icon in self._icons:
            if icon.owner is None:
                before = [old.since for old in unnamed if self._unnamed_likeness(old, icon) >= SAME]
                icon.since = min(before, default=now)
                continue
            item = by_name[icon.owner]
            if icon.look is not None:
                same = likeness(item.look, icon.look, bool(item.badge or icon.badge))
                item.odd = item.odd + 1 if same < SAME else 0
                if item.look is None or same >= CLEAN_LOOK or item.odd >= ODD_LOOKS:
                    item.look, item.odd = icon.look, 0  # acompanha mudanças pequenas do desenho
                if item.teach and same >= CLEAN_LOOK:
                    self._memory.learn(item.name, icon.look, icon.badge)  # visto igual duas vezes: não é cenário
                    if self._nameless_store is not None:
                        self._nameless_store.forget(icon.look, icon.badge)
                    item.teach = False
            if not icon.silent:
                item.x = icon.x
            item.misses, item.seen = 0, now
            item.observe(icon.value, icon.badge, now)
        owners = {icon.owner for icon in self._icons}
        for item in self._tracked:
            if not item.active or item.name in owners:
                continue
            left = item.remaining(now)
            debuff = bool(self._icons) and is_debuff(item.look)
            if left is not None and left > TIME_SLACK and not debuff:
                continue  # o relógio diz que o buff ainda não acabou: o ícone só não foi achado
            item.misses += 1
            over = left is not None and left <= 0 and item.jump is None  # com um tempo novo à espera, ainda não
            if over or item.misses >= (DEBUFF_MISSES if debuff else MISSES_TO_END):
                item.active, item.ended = False, now

    @staticmethod
    def _unnamed_likeness(old: _Icon | _Tracked, new: _Icon) -> float:
        """Sem desenho, só o lugar diz se é o mesmo."""
        if old.look is None and new.look is None:
            return 1.0 if abs(old.x - new.x) <= POSITION_TOLERANCE else 0.0
        return likeness(old.look, new.look, bool(old.badge or new.badge))

    def _own_by_look(self, icons: list[_Icon], unnamed: list[_Icon], now: float) -> None:
        """O ícone com o desenho de um buff conhecido é dele, em qualquer lugar da fila.

        Vale também para o que tinha acabado: renovado sem o nome na tela, ele volta.
        unnamed: ícones sem dono da leitura anterior. O que já esteve na tela junto com um
        buff não é ele, por mais que os desenhos se pareçam.
        """
        pairs = []
        fits: dict[tuple[int, int], bool] = {}  # (buff, ícone) de mesmo desenho: o número continua?
        for n, icon in enumerate(icons):
            before = [(old, score) for old in unnamed if (score := self._unnamed_likeness(old, icon)) >= SAME]
            for index, item in enumerate(self._tracked):
                score = likeness(item.look, icon.look, bool(item.badge or icon.badge))
                if score < (SAME if item.active and not icon.silent else SURE) or not item.may_be(icon.badge):
                    continue
                if any(old.since < item.seen and same > score for old, same in before):
                    continue
                near = abs(icon.x - item.x) <= POSITION_TOLERANCE
                fits[index, n] = follows = item.active and item.continues(icon.value, now)
                score += FOLLOW_BONUS * follows + ACTIVE_BONUS * item.active + NEAR_BONUS * near
                pairs.append((score, n, index))
        place: dict[int, int] = {}  # buff -> ícone
        for _, n, index in sorted(pairs, reverse=True):
            if index not in place and n not in place.values():
                place[index] = n
        # Dois de mesmo desenho e número parecido, trocados: a fila anda, mas mantém a ordem.
        for a, b in itertools.combinations(sorted(place, key=lambda index: self._tracked[index].x), 2):
            i, j = place[a], place[b]
            swapped = (a, j) in fits and (b, i) in fits
            if icons[i].x > icons[j].x and swapped and fits[a, j] + fits[b, i] >= fits[a, i] + fits[b, j]:
                place[a], place[b] = j, i
        for index, n in place.items():
            icons[n].owner = self._tracked[index].name
            self._tracked[index].wake(guessed=now)

    def _own_by_memory(self, icons: list[_Icon], by_name: dict[str, _Tracked], now: float) -> None:
        """O desenho já teve o nome lido noutra missão. Se o nome na tela disser outra coisa, vale o nome."""
        for icon in icons:
            if icon.owner is not None or icon.silent or icon.look is None:
                continue
            name = self._memory.recall(icon.look, icon.badge)
            found = self.registry.get(name) if name else None
            if found is None or any(other.owner == found[0] for other in icons):
                continue
            item = by_name.get(found[0])
            if item is not None and not item.may_be(icon.badge):
                continue
            if item is None:
                item = by_name[found[0]] = _Tracked(found[0], found[1], icon.look, icon.x, guessed=now, recalled=True)
                self._tracked.append(item)
            else:
                item.wake(guessed=now)
                item.look = icon.look
            icon.owner = item.name

    def _own_by_bank(self, icons: list[_Icon], by_name: dict[str, _Tracked], now: float) -> None:
        """Usa a imagem do WFCD para dizer qual ícone é de qual buff.

        Serve para o buff cadastrado entrar na lista sozinho, sem esperar o nome, e
        para corrigir um nome que ficou no ícone errado. Mods e focus não têm o
        desenho do HUD no WFCD e às vezes lembram um arcano, e cenário azul também:
        contra um desenho já visto na tela, a imagem só ganha com muita certeza.
        """
        icons = [icon for icon in icons if not icon.silent]
        if not self._refs or not icons:
            return
        known = [
            (score, n, name)
            for name, ref in self._refs.items()
            if name in by_name
            for score, n, ok in [self._best_icon(ref, icons)]
            if ok and score >= AUTO_SCORE
        ]
        taken: set[int] = set()
        for score, n, name in sorted(known, reverse=True):
            icon, item = icons[n], by_name[name]
            if n in taken:
                continue
            taken.add(n)
            if icon.owner == name or self._identify(icon.print)[0] != name:
                continue  # já é dele, ou é um parecido: a imagem de outro combina mais
            current = next((other for other in icons if other.owner == name), None)
            if current is not None:
                if current.print is not None and score - float(self._refs[name] @ current.print) < AUTO_MARGIN:
                    continue
                current.owner = None
            icon.owner, item.look = name, icon.look
            item.wake(guessed=now)
        for icon in icons:
            if icon.owner is not None or icon.print is None:
                continue
            name, score, margin = self._identify(icon.print)
            if name is None or name in by_name or not _is_certain(score, margin):
                continue
            found = self.registry.match(name)
            if found is None:
                continue
            item = _Tracked(found[0], found[1], icon.look, icon.x)
            self._tracked.append(item)
            by_name[item.name] = item
            icon.owner = item.name

    def _own_by_place(self, icons: list[_Icon], now: float) -> None:
        """Quem o desenho não achou (animação, número por cima): o ícone que está no
        lugar esperado, se continua a mesma contagem ou também não tem desenho."""
        owners = {icon.owner: icon for icon in icons if icon.owner is not None}
        moves: dict[int, list[float]] = {}  # quanto cada linha andou desde a última leitura
        for item in self._tracked:
            icon = owners.get(item.name)
            if icon is not None and icon.x // ROW_STEP == item.x // ROW_STEP:
                moves.setdefault(int(item.x // ROW_STEP), []).append(icon.x - item.x)
        for item in self._tracked:
            if not item.active or item.name in owners:
                continue
            moved = item.x + float(np.median(moves.get(int(item.x // ROW_STEP), [0.0])))
            options = [
                (distance, n)
                for n, icon in enumerate(icons)
                if icon.owner is None and not icon.silent
                and (distance := min(abs(icon.x - moved), abs(icon.x - item.x))) <= POSITION_TOLERANCE
                and (item.continues(icon.value, now) or (icon.look is None and item.look is None))
            ]
            if options:
                icons[min(options)[1]].owner = item.name

    @staticmethod
    def _best_icon(ref: np.ndarray, icons: list[_Icon]) -> tuple[float, int, bool]:
        scores = [float(ref @ icon.print) if icon.print is not None else -1.0 for icon in icons]
        order = sorted(range(len(scores)), key=lambda n: scores[n], reverse=True)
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

    def _free(self, now: float) -> list[_Icon]:
        """Ícones que ainda esperam um nome: sem dono, ou reconhecidos só pelo desenho (há pouco, ou
        de memória e sem o nome confirmado nesta missão)."""
        guessed = {
            item.name for item in self._tracked
            if item.active and (item.recalled or item.guessed is not None and now - item.guessed <= NAME_LIFE)
        }
        return [icon for icon in self._icons if icon.owner is None or icon.owner in guessed]

    def _read_name(self, image: Image, scale: float, reading: HudReading, now: float = 0.0) -> None:
        """Nomes escritos embaixo dos buffs. Cada linha tem os seus, embaixo dela."""
        for rows in name_lines(reading):
            self._read_debuff_name(image, scale, reading, rows, now)
            free = [icon for icon in self._free(now) if icon.x // ROW_STEP in rows]
            if not free:
                continue  # todos os ícones já têm dono: não há nome a descobrir
            new = any(now - icon.since <= NAME_LIFE for icon in free)
            line = min(rows)
            if now - self._name_at.get(line, float("-inf")) < NAME_INTERVAL and not new:
                continue  # nenhum ícone novo, que é quando o nome aparece: não precisa insistir
            found_strip = name_strip(image, scale, reading, rows[0])
            if found_strip is None:
                continue
            self._name_at[line] = now
            strip, strip_x = found_strip
            names = read_names(self._engine, strip, scale, lambda text: self.registry.match(text) is not None)
            self._note(names=[text for text, _, _ in names])
            if not names and new:
                names = [("", 0.0, 0.0)]  # há algo escrito, e nada legível: também vale uma amostra
            for text, left, right in names:
                taken = self._take_name(text, left, right, _Strip(strip, scale, strip_x, rows), now) if text else None
                if taken is None and text not in self._lost:
                    self._lost.add(text)
                    self._save_lost(text, image, strip)
                elif taken and self._save_sample is not None:
                    self._save_sample(taken, image, strip)

    def _read_debuff_name(
        self, image: Image, scale: float, reading: HudReading, rows: tuple[int, ...], now: float
    ) -> None:
        """O nome de um debuff vem em vermelho, e atrás da linha de baixo, se há uma."""
        if not any(is_debuff(icon.look) and icon.x // ROW_STEP in rows for icon in self._free(now)):
            return
        found = debuff_strip(image, scale, reading, rows[0])
        if found is None:
            return
        strip, written, left, right, strip_x = found
        text = clean_name(self._engine.read_line(written)[0].strip(" .,"))
        if not text:
            return
        self._note(names=[text])
        taken = self._take_name(text, left, right, _Strip(strip, scale, strip_x, rows, red=True), now)
        if taken and self._save_sample is not None:
            self._save_sample(taken, image, written)

    def _take_name(self, text: str, left: float, right: float, strip: _Strip, now: float) -> str | None:
        """Prende o nome lido ao ícone que a seta aponta. Devolve o nome do buff, "" se ele já era
        dele, ou None se não deu: fora do cadastro, ou sem seta embaixo de nenhum ícone."""
        found = self.registry.match(text)
        if found is None:
            self._on_unknown(text)
            return None
        name, effect = found
        chosen = self._pointed(text, name, left, right, strip)
        if name in self._refs:  # com imagem no WFCD, o desenho também diz qual é
            _, n, ok = self._best_icon(self._refs[name], self._icons)
            drawn = self._icons[n] if ok and not self._icons[n].silent else None
            if self.registry.may_be_half(name):
                chosen = chosen if chosen is drawn else None
            elif chosen is None:
                chosen = drawn
        if chosen is None or self._looks_like_other(chosen, name):
            return None
        known = next((item for item in self._tracked if item.name == name), None)
        mine = next((icon for icon in self._icons if icon.owner == name), None)
        if known is not None and mine is not None:
            # Dois ícones iguais com o mesmo nome (Momentous Bond, um por elemento): fica como está.
            if mine is chosen or chosen.owner is None and self._unnamed_likeness(mine, chosen) >= SAME:
                known.guessed, known.recalled, known.teach = None, False, True
                return ""
            mine.owner = None  # o desenho tinha apontado outro ícone
        self._dispossess(chosen, now)
        if known is not None and mine is not None:  # o número e o tempo eram do outro ícone
            self._memory.forget(name, mine.look, mine.badge)
            moved = _Tracked(name, effect, chosen.look, chosen.x)
            self._tracked[self._tracked.index(known)], known = moved, moved
        elif known is not None:  # voltou: acende no mesmo lugar da lista
            known.wake()
            known.guessed, known.recalled = None, False
            known.look, known.x, known.effect = chosen.look, chosen.x, effect
        else:
            known = _Tracked(name, effect, chosen.look, chosen.x)
            self._tracked.append(known)
        known.seen, known.teach = now, True
        known.observe(chosen.value, chosen.badge, now)
        chosen.owner = name
        return name

    def _pointed(self, text: str, name: str, left: float, right: float, strip: _Strip) -> _Icon | None:
        """O ícone que a seta do nome aponta."""
        whole = len(_key(text)) >= len(_key(name))
        if not whole:  # lido pela metade ("Galvanize"): a seta pode estar embaixo do resto
            width = (right - left) * len(name) / max(1, len(text))
            left, right = min(left, right - width), max(right, left + width)
        near = [icon for icon in self._icons if icon.x // ROW_STEP in strip.rows and not icon.silent]
        x = pointer(strip.image, strip.scale, left, right)
        if strip.red:
            near = [icon for icon in near if is_debuff(icon.look)]
            if x is None:  # a seta pode estar atrás de um ícone; o nome fica embaixo do dono
                over = [
                    icon for icon in near
                    if left - ARROW_OFF <= icon.x % ROW_STEP - strip.x <= right + ARROW_OFF
                ]
                return over[0] if len(over) == 1 else None
        if x is None:
            return None
        off = min(abs(x - (left + right) / 2), abs(right - ARROW_END - x))
        if whole and off > ARROW_OFF and self.registry.may_be_half(name):
            return None  # "Molt" com a seta fora do lugar é o começo de "Molt Augmented"
        icon = min(near, key=lambda icon: abs(icon.x % ROW_STEP - strip.x - x), default=None)
        return icon if icon is not None and abs(icon.x % ROW_STEP - strip.x - x) <= ARROW_REACH else None

    def _dispossess(self, icon: _Icon, now: float) -> None:
        """A seta diz que o ícone é de outro buff: o dono passa para um ícone igual que esteja
        sem ninguém ou, se não há, sai da lista."""
        owner = next((item for item in self._tracked if item.name == icon.owner), None)
        icon.owner = None
        if owner is None:
            return
        twin = next((
            other for other in self._icons
            if other is not icon and other.owner is None and self._unnamed_likeness(icon, other) >= SAME
        ), None)
        if twin is None:
            self._tracked.remove(owner)  # a memória fica: dois mods podem usar o mesmo desenho
            return
        twin.owner, owner.x = owner.name, twin.x
        owner.observe(twin.value, twin.badge, now)

    def _looks_like_other(self, icon: _Icon, name: str) -> bool:
        """O ícone é, com certeza, de outro buff cadastrado (não pode receber este nome)."""
        if icon.print is None:
            return False
        other, score, margin = self._identify(icon.print)
        return other is not None and other != name and _is_certain(score, margin)

    def _learn_given(self) -> list[Nameless]:
        """Nomes que o jogador deu a desenhos na janela Meus buffs."""
        given = self._nameless_store.collect() if self._nameless_store is not None else []
        for one in given:
            self._memory.give(one.name, one.look, one.badge)
        return given

    def _follow_nameless(self, now: float) -> None:
        """Acompanha os ícones que ficaram na tela mais que o tempo de um nome sem ninguém os
        reconhecer. Continuam sem dono: o nome, a imagem do WFCD e a memória ainda podem levá-los."""
        if self._nameless_store is None:
            return
        free = [icon for icon in self._icons if icon.owner is None]
        pairs = [
            (score + NEAR_BONUS * (abs(icon.x - item.x) <= POSITION_TOLERANCE), n, index)
            for n, icon in enumerate(free)
            for index, item in enumerate(self._nameless)
            if (score := self._unnamed_likeness(item, icon)) >= SAME
        ]
        place: dict[int, int] = {}  # sem nome -> ícone
        for _, n, index in sorted(pairs, reverse=True):
            if index not in place and n not in place.values():
                place[index] = n
        for index, item in enumerate(self._nameless):
            if index not in place:
                item.misses += 1
                continue
            icon = free[place[index]]
            if item.teach and self._unnamed_likeness(item, icon) >= CLEAN_LOOK:
                # Visto igual duas vezes: não é cenário. Pode ir para a janela.
                if self._same_as(item, now) is None:
                    self._nameless_store.saw(icon.look, icon.badge, icon.value or item.value)
                item.teach = False
            item.look, item.x, item.misses = icon.look, icon.x, 0
            item.observe(icon.value, icon.badge, now)
        named = [icon for icon in self._icons if icon.owner is not None]
        self._nameless = [
            item for item in self._nameless
            if not item.misses or item.misses < MISSES_TO_END and (item.remaining(now) or 1) > 0
            and all(self._unnamed_likeness(item, icon) < SAME for icon in named)  # ganhou nome
        ]
        for n, icon in enumerate(free):
            if n in place.values() or not icon.value or now - icon.since < NAME_LIFE:
                continue
            self._nameless_count += 1
            item = _Tracked(str(self._nameless_count), Effect(), icon.look, icon.x)
            # Sem desenho não há o que guardar, mas ele está na tela do mesmo jeito.
            item.active = icon.look is None or not self._nameless_store.is_ignored(icon.look, icon.badge)
            item.teach = item.active and icon.look is not None
            item.observe(icon.value, icon.badge, now)
            self._nameless.append(item)

    def _same_as(self, nameless: _Tracked, now: float) -> _Tracked | None:
        """O buff com nome que este ícone repete: há os que acendem mais de um (Momentous Bond, um
        por elemento), com o mesmo desenho, o mesmo selo e o mesmo número embaixo."""
        left = nameless.remaining(now)
        for item in self._tracked:
            if not item.active or item.look is None or nameless.look is None or item.badge != nameless.badge:
                continue
            other, kind = item.remaining(now), badge_kind(item.badge)
            alike = item.value == nameless.value if left is None or other is None else abs(left - other) <= TIME_SLACK
            if alike and same_drawing(item.look, kind, nameless.look, kind):
                return item
        return None

    @staticmethod
    def _value(item: _Tracked, now: float) -> str:
        left = item.remaining(now)  # conta regressiva do relógio
        return f"{left:.1f}".replace(".", ",") if left is not None and left > 0 else item.value

    def _views(self, now: float = 0.0) -> list[BuffView]:
        views = []
        extra = [(item, self._same_as(item, now)) for item in self._nameless if item.active]

        def nameless(name: str, effect: Effect, item: _Tracked) -> BuffView:
            view = describe(name, effect, self._value(item, now), item.badge, is_debuff(item.look))
            return replace(view, nameless=int(item.name))

        for item in self._tracked:
            if not item.active and now - item.ended >= KEEP_ENDED:
                continue  # acabou faz tempo; o desenho fica guardado, para ele poder voltar
            views.append(describe(
                item.name, item.effect, self._value(item, now), item.badge, is_debuff(item.look), item.active,
            ))
            views += [nameless(item.name, item.effect, other) for other, same in extra if same is item]
        return views + [nameless(NO_NAME, item.effect, item) for item, same in extra if same is None]

    def _publish(self, views: list[BuffView]) -> None:
        if views != (self._shown or []):
            self._shown = views
            self._on_buffs(views)


def sample_saver(folder: Path, limit: int = MAX_SAMPLES) -> Callable[[str, Image, Image], None]:
    """Guarda os últimos `limit` pares de recortes (fileira e nome) em PNG, para calibrar as regiões."""

    def save(name: str, row: Image, label: Image) -> None:
        try:
            import cv2

            folder.mkdir(parents=True, exist_ok=True)
            for old in sorted(folder.glob("*_row.png"))[: -limit + 1 or None]:  # o nome começa pela hora
                old.unlink()
                old.with_name(old.name.removesuffix("row.png") + "name.png").unlink(missing_ok=True)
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
        "ocr_names": [text for text, _, _ in read_names(engine, name[0], scale)] if name else [],
    }
    (out / "info.json").write_text(json.dumps(info, indent=2, ensure_ascii=False), encoding="utf-8")
    return out
