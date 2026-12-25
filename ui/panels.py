"""Painéis do overlay: um por módulo. Só mostram dados já prontos.

Cada painel transforma os dados em blocos (ui/hud.py) e os desenha direto sobre o
jogo, sem moldura. text() devolve o conteúdo em texto puro.
"""

from __future__ import annotations

import re
from datetime import UTC, datetime, timedelta

from PySide6.QtCore import QRectF, QSize, QTimer, Signal, Slot
from PySide6.QtGui import QHideEvent, QPainter, QPaintEvent, QShowEvent
from PySide6.QtWidgets import QWidget

from core.buffs import BuffView
from core.fissures import Fissure, FissureFilter, open_fissures
from core.market import ItemPrice
from core.notices import Notice
from core.riven import RivenGrade, StatGrade
from core.riven_value import compare, stat_value, usefulness
from core.wishes import granted
from core.worldstate import BaroStatus, WorldCycle, fraction_left, time_left
from ui.hud import Block, Heading, Items, Listing, Note, PriceRow, RingRow, Score, StatRow
from ui.images import ImageStore
from ui.mission_loot import MissionLoot
from ui.theme import EMBER, LIGHT

_PARENTHETICAL = re.compile(r"\s*\(.*\)$")


class Panel(QWidget):
    """Coluna de blocos e um aviso opcional no fim. Oculta enquanto vazia."""

    title: str = ""
    width_1080 = 340  # largura em 1080p
    right = False  # encosta na borda direita da tela

    resized = Signal()  # mudou de tamanho ou de visibilidade: a coluna se reorganiza

    def __init__(self, parent: QWidget | None = None, images: ImageStore | None = None) -> None:
        super().__init__(parent)
        self._images = images
        if images is not None:
            images.changed.connect(self._image_arrived)
        self._k = 1.0
        self._blocks: list[Block] = []
        self._note = ""
        self._enabled = True  # desligado na tela de configurações = nunca aparece
        self.hide()

    def text(self) -> str:
        """Conteúdo em texto puro (e, se houver, o aviso na última linha)."""
        return "\n".join(block.plain() for block in self._all())

    def set_scale(self, k: float) -> None:
        if k != self._k:
            self._k = k
            self._refresh()

    def set_blocks(self, blocks: list[Block]) -> None:
        if blocks == self._blocks:
            return  # nada mudou: não redesenha
        self._blocks = blocks
        self._refresh()

    @Slot(str)
    def set_note(self, note: str) -> None:
        """Aviso curto (ex.: erro de API) mostrado abaixo do conteúdo."""
        self._note = note
        self._refresh()

    def set_enabled_by_user(self, enabled: bool) -> None:
        self._enabled = enabled
        self._refresh()

    @Slot()
    def clear(self) -> None:
        self.set_blocks([])

    def sizeHint(self) -> QSize:  # noqa: N802 (nome do Qt)
        width = self.width_1080 * self._k
        height = sum(b.height(width, self._k) + (b.gap * self._k if i else 0) for i, b in enumerate(self._all()))
        return QSize(round(width), round(height))

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802 (nome do Qt)
        painter = QPainter(self)
        painter.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.TextAntialiasing)
        y = 0.0
        for i, block in enumerate(self._all()):
            y += block.gap * self._k if i else 0
            height = block.height(self.width(), self._k)
            block.paint(painter, QRectF(0, y, self.width(), height), self._k, self.right)
            y += height

    def _all(self) -> list[Block]:
        return self._blocks + ([Note(self._note)] if self._note else [])

    def _refresh(self) -> None:
        shown = bool(self._all()) and self._enabled
        size, was_shown = self.size(), not self.isHidden()
        if shown:
            self.setFixedSize(self.sizeHint())
        self.setVisible(shown)
        self.update()
        if was_shown != shown or (shown and self.size() != size):
            self.resized.emit()

    @Slot(str)
    def _image_arrived(self, _key: str) -> None:
        if not self.isHidden():
            self.update()


# --- riven ---

BEST_USEFULNESS = 9  # três bônus muito úteis (core/riven_value.py)


def _stat_row(stat: StatGrade) -> StatRow:
    """Stat inútil fica apagado; maldição em brasa só quando atrapalha de verdade."""
    name = _PARENTHETICAL.sub("", stat.name)
    if not stat.unit and name.startswith("Damage to"):
        value = f"x{1 + stat.value:.2f}"  # como o jogo mostra stats de facção
    else:
        value = f"{stat.value:+g}{stat.unit}"
    weight = stat_value(stat)
    harmful = stat.is_curse and weight < 0
    return StatRow(stat.grade, value, name, EMBER if harmful else LIGHT, faded=weight == 0)


def _short_name(grade: RivenGrade) -> str:
    """Só o sufixo do riven ("Acri-cronicron"), quando o título foi lido."""
    if grade.title.casefold().startswith(grade.weapon.casefold() + " "):
        return grade.title[len(grade.weapon) + 1 :]
    return grade.name


def _rank(grade: RivenGrade) -> tuple[str, ...]:
    return (f"rank {grade.rank}",) if grade.rank != 8 else ()


def riven_blocks(grade: RivenGrade) -> list[Block]:
    """Um card: a nota do roll e, embaixo, a de cada stat."""
    head = Score(f"{grade.overall:.0f}", "roll", grade.overall / 100, grade.name, ("sorte do roll, de 0 a 100", *_rank(grade)))
    return [head, *(_stat_row(stat) for stat in grade.stats)]


def riven_comparison_blocks(first: RivenGrade, second: RivenGrade) -> list[Block]:
    """Dois cards na tela de reroll: o melhor primeiro nos olhos, com o motivo.

    O melhor é o de stats mais úteis para a arma; a sorte do roll só desempata.
    O primeiro é o card em destaque no jogo (o selecionado).
    """
    verdict = compare(first, second)
    blocks: list[Block] = []
    for grade, place in ((first, "card selecionado"), (second, "outro card")):
        useful = usefulness(grade)
        if verdict.best is None:
            why = f"Empate: {verdict.reason}"
        else:
            why = f"Melhor: {verdict.reason}" if verdict.best is grade else place
        blocks.append(Score(
            str(useful), "útil", max(useful, 0) / BEST_USEFULNESS, _short_name(grade),
            (why, ", ".join((f"sorte do roll {grade.overall:.0f}", *_rank(grade)))),
            chosen=verdict.best is not (second if grade is first else first), gap=22,
        ))
        blocks.extend(_stat_row(stat) for stat in grade.stats)
    return blocks


class RivenPanel(Panel):
    """Nota do roll de riven; com dois cards na tela, compara os dois."""

    title = "Riven"
    width_1080 = 420

    @Slot(list)
    def update_grades(self, grades: list[RivenGrade]) -> None:
        if not grades:
            self.clear()
        elif len(grades) == 1:
            self.set_blocks(riven_blocks(grades[0]))
        else:
            self.set_blocks(riven_comparison_blocks(grades[0], grades[1]))


# --- preço ---


class MarketPanel(Panel):
    """Menor preço de venda do item sob o cursor."""

    title = "Preço"
    width_1080 = 420

    @Slot(object)
    def update_price(self, price: ItemPrice | None) -> None:
        if price is None:
            self.clear()
            return
        usual = price.sales.text if price.sales else ""
        if price.lowest_sell is not None and not price.error:
            self.set_blocks([PriceRow(str(price.lowest_sell), price.item_name, "menor preço online, em platina", usual)])
        elif price.error:
            self.set_blocks([Heading(price.item_name), Note(price.error)])
        else:
            notes = [Note(text, warns=False) for text in ("sem vendedor online", usual) if text]
            self.set_blocks([Heading(price.item_name), *notes])


# --- recursos do mapa ---


class DropsPanel(Panel):
    """Recursos do mapa atual."""

    title = "Recursos"
    width_1080 = 420
    right = True

    @Slot(object)
    def update_loot(self, loot: MissionLoot | None) -> None:
        self.set_blocks(loot_blocks(loot, self._images) if loot else [])


def loot_blocks(loot: MissionLoot, images: ImageStore | None = None) -> list[Block]:
    """Nó e planeta e, embaixo, os recursos; os exclusivos do nó vêm com estrela."""
    names = [(n, True) for n in loot.node_resources] + [(n, False) for n in loot.planet_resources]
    head = Heading(loot.label.split(" (")[0], loot.planet)
    return [head, Items(names, images) if names else Note("sem recursos conhecidos", warns=False)]


def _now() -> datetime:
    return datetime.now(UTC)


# --- ciclos ---

SHORT_CYCLE_NAMES = {"Orb Vallis": "Vallis", "Cambion Drift": "Cambion"}
WARM_STATES = frozenset({"day", "warm", "fass", "joy"})
COLD_STATES = frozenset({"night", "cold", "vome", "sorrow"})


def cycle_blocks(cycles: list[WorldCycle], now: datetime) -> list[Block]:
    """Tempo até mudar, e o anel com quanto falta do período."""
    return [
        RingRow(
            icon="sun" if c.state in WARM_STATES else "moon" if c.state in COLD_STATES else "dot",
            fraction=fraction_left(c.started_at, c.expires_at, now) or 0,
            title=time_left(c.expires_at, now),
            detail=f"{SHORT_CYCLE_NAMES.get(c.name, c.name)}, {c.state}",
            big_title=True,
            pitch=54,
        )
        for c in cycles
    ]


class CyclesPanel(Panel):
    """Ciclos do mundo."""

    title = "Ciclos"
    width_1080 = 260
    right = True

    @Slot(list)
    def update_cycles(self, cycles: list[WorldCycle]) -> None:
        self.set_blocks(cycle_blocks(cycles, _now()))


# --- Baro ---

BARO_AWAY = timedelta(days=12)  # ele vem a cada duas semanas e fica dois dias


def baro_blocks(baro: BaroStatus, now: datetime, wishes: tuple[str, ...] = ()) -> list[Block]:
    """Tempo até ele sair (ou chegar) e onde. Itens só durante a visita, os desejados primeiro."""
    if not baro.is_active(now):
        away = fraction_left(baro.arrives_at - BARO_AWAY, baro.arrives_at, now) or 0
        return [RingRow("baro", away, time_left(baro.arrives_at, now), f"Baro chega em {baro.location}", big_title=True)]
    left = fraction_left(baro.arrives_at, baro.leaves_at, now) or 0
    blocks: list[Block] = [
        RingRow("baro", left, time_left(baro.leaves_at, now), f"Baro sai de {baro.location}", big_title=True)
    ]
    wished = granted(baro.items, wishes)
    if wished:
        blocks.append(Listing("Da sua lista", wished, gap=4))
    if baro.weapons:
        blocks.append(Listing("Armas", baro.weapons, gap=4))
    if baro.primed:
        blocks.append(Listing("Primed", tuple(name.removeprefix("Primed ") for name in baro.primed), gap=4))
    return blocks


class BaroPanel(Panel):
    """Baro Ki'Teer."""

    title = "Baro Ki'Teer"
    width_1080 = 360
    right = True

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._baro: BaroStatus | None = None
        self._wishes: tuple[str, ...] = ()

    @Slot(object)
    def update_baro(self, baro: BaroStatus | None) -> None:
        self._baro = baro
        self.set_blocks(baro_blocks(baro, _now(), self._wishes) if baro else [])

    def set_wishes(self, wishes: tuple[str, ...]) -> None:
        self._wishes = wishes
        self.update_baro(self._baro)


# --- fendas ---

MAX_FISSURES = 4


def fissure_blocks(fissures: list[Fissure], wanted: FissureFilter, now: datetime) -> list[Block]:
    """As que duram mais, já filtradas, e quantas ficaram de fora."""
    if not fissures:
        return []  # a API ainda não respondeu
    found = open_fissures(fissures, wanted, now)
    if not found:
        return [Note("Nenhuma fenda com o seu filtro", warns=False)]
    rows: list[Block] = [
        RingRow(
            "storm" if f.storm else "fissure", fraction_left(f.starts_at, f.expires_at, now) or 0, f.name,
            f.where, time_left(f.expires_at, now), pitch=50,
        )
        for f in found[:MAX_FISSURES]
    ]
    rest = len(found) - len(rows)
    return rows + ([Note(f"e mais {rest}", warns=False)] if rest else [])


class FissuresPanel(Panel):
    """Fendas do Void abertas. Em missão dá lugar aos recursos do mapa."""

    title = "Fendas"
    width_1080 = 360
    right = True

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._fissures: list[Fissure] = []
        self._wanted = FissureFilter()
        self._in_mission = False

    @Slot(list)
    def update_fissures(self, fissures: list[Fissure]) -> None:
        self._fissures = fissures
        self._show()

    def set_filter(self, wanted: FissureFilter) -> None:
        self._wanted = wanted
        self._show()

    @Slot(object)
    def set_mission(self, loot: MissionLoot | None) -> None:
        self._in_mission = loot is not None
        self._show()

    def _show(self) -> None:
        self.set_blocks([] if self._in_mission else fissure_blocks(self._fissures, self._wanted, _now()))


# --- avisos ---

NOTICE_SECONDS = 8
NOTICE_ICONS = {"baro": "baro", "cetus": "moon", "wish": "star", "fissure": "fissure"}


class NoticePanel(Panel):
    """Um aviso por vez, por alguns segundos.

    O tempo só conta com o aviso na tela: em combate, ou com o jogo minimizado, ele
    espera. Do mesmo tipo só fica o mais novo, e o que venceu na espera é descartado.
    """

    title = "Aviso"
    width_1080 = 420
    right = True

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._waiting: dict[str, Notice] = {}
        self._shown: Notice | None = None
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.setInterval(NOTICE_SECONDS * 1000)
        self.timer.timeout.connect(self._next)

    @Slot(object)
    def add(self, notice: Notice) -> None:
        self._waiting[notice.kind] = notice
        if self._shown is None:
            self._next()

    def _next(self) -> None:
        now = _now()
        self._waiting = {kind: n for kind, n in self._waiting.items() if n.expires_at > now}
        self._shown = self._waiting.pop(next(iter(self._waiting))) if self._waiting else None
        self._draw(now)
        if self.isVisible():
            self.timer.start()

    def _draw(self, now: datetime) -> None:
        n = self._shown
        self.set_blocks([RingRow(
            NOTICE_ICONS[n.kind], fraction_left(n.starts_at, n.expires_at, now) or 0, n.title, n.detail,
            time_left(n.expires_at, now) if n.timed else "",
        )] if n else [])

    def showEvent(self, event: QShowEvent) -> None:  # noqa: N802 (nome do Qt)
        super().showEvent(event)
        now = _now()
        if self._shown and self._shown.expires_at <= now:
            self._next()
            return
        self._draw(now)
        self.timer.start()

    def hideEvent(self, event: QHideEvent) -> None:  # noqa: N802 (nome do Qt)
        super().hideEvent(event)
        self.timer.stop()


# --- buffs ---

ENDING_SECONDS = 3.0
BUFF_ROOM = 620  # altura máxima da lista em 1080p; passando disso, as linhas se apertam
# Primeira palavra encontrada no atributo decide o ícone; na mesma posição, a mais longa ("damage reduction").
BUFF_ICONS = (
    ("aim", ("critical", "accuracy", "crítico")),
    ("haste", ("rate", "speed", "velocity", "mobility", "reload", "velocidade", "veloz", "cadência")),
    ("shield", (
        "shield", "armor", "resist", "reduction", "damage reduction", "invulner", "immunity", "armadura", "escudo",
        "imune", "reduz", "bloqueia", "recebe menos dano",
    )),
    ("heart", ("health", "heal", "life", "revive", "vida", "cura")),
    ("energy", ("energy", "energia")),
    ("bolt", ("damage", "multishot", "status", "viral", "toxin", "heat", "dano")),
)


def buff_icon(buff: BuffView) -> str:
    if not buff.active:
        return "dot"
    if buff.debuff:
        return "slow"
    attribute = buff.attribute.casefold()
    found = [(attribute.find(word), -len(word), name) for name, words in BUFF_ICONS for word in words if word in attribute]
    return min(found)[2] if found else "buff"


def seconds_of(duration: str) -> float | None:
    """ "23,9s" -> 23.9; "∞" ou vazio -> None."""
    try:
        return float(duration.removesuffix("s").replace(",", ".")) if duration.endswith("s") else None
    except ValueError:
        return None


def buff_row(buff: BuffView, fraction: float) -> RingRow:
    """Nome, o que aumenta e o tempo; o bônus grande na ponta.

    Bônus: o total por stack, quando cadastrado ("+6%"); sem ele, a intensidade
    lida no HUD ("+209%"). Em brasa: debuff e o que está para acabar.
    """
    if not buff.active:  # acabou: fica no lugar, apagado, até voltar ou sair da lista
        return RingRow("dot", 0, buff.name, buff.attribute, "acabou", faded=True)
    bonus = buff.total or (("+" + buff.amount) if buff.amount and buff.amount[0].isdigit() else buff.amount)
    stacks = f"x{buff.stacks}" if buff.stacks is not None else ""
    seconds = seconds_of(buff.duration)
    ending = seconds is not None and seconds <= ENDING_SECONDS
    return RingRow(
        buff_icon(buff), fraction, buff.name, ", ".join(t for t in (buff.attribute, stacks) if t), buff.duration, bonus,
        color=EMBER if buff.debuff or ending else LIGHT, title_warns=buff.debuff,
    )


class BuffPanel(Panel):
    """Buffs ativos, lidos da fileira de ícones do HUD."""

    title = "Buffs"
    width_1080 = 400

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._longest: dict[tuple[str, int], float] = {}  # maior tempo visto de cada buff: o anel cheio
        self._rows: list[Block] = []
        self._unnamed = 0

    def _fraction(self, buff: BuffView) -> float:
        """O jogo só mostra o tempo que falta; a volta inteira é o maior já visto."""
        seconds = seconds_of(buff.duration)
        if seconds is None:
            return 1.0  # sem prazo
        key = buff.name, buff.nameless
        longest = self._longest[key] = max(seconds, self._longest.get(key, 0.1))
        return seconds / longest

    @Slot(list)
    def update_buffs(self, buffs: list[BuffView]) -> None:
        active = {(buff.name, buff.nameless) for buff in buffs if buff.active}
        self._longest = {key: seconds for key, seconds in self._longest.items() if key in active}
        rows = [buff_row(buff, self._fraction(buff) if buff.active else 0) for buff in buffs]
        for row in rows:
            row.pitch = max(38, min(row.pitch, BUFF_ROOM / len(rows)))
        self._rows = rows
        self._show()

    @Slot(int)
    def set_unnamed(self, count: int) -> None:
        """Buffs lidos sem nenhum reconhecido: painel vazio pareceria defeito."""
        self._unnamed = count
        self._show()

    def _show(self) -> None:
        note = f"{self._unnamed} buff{'s' if self._unnamed > 1 else ''} na tela, ainda sem nome"
        self.set_blocks(self._rows or ([Note(note, warns=False)] if self._unnamed else []))
