"""Painéis do overlay: um por módulo. Só mostram dados já prontos.

Cada painel tem um cabeçalho (ícone, título e uma informação curta à direita) e
um corpo em texto formatado (ui/style.py). text() devolve o corpo em texto puro.
"""

from __future__ import annotations

import re
from datetime import UTC, datetime

from PySide6.QtCore import Qt, Slot
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QVBoxLayout, QWidget

from core.buffs import BuffView
from core.market import ItemPrice
from core.riven import RivenGrade, StatGrade
from core.riven_value import compare, stat_value, usefulness
from core.worldstate import BaroStatus, WorldCycle, time_left
from ui.mission_loot import MissionLoot
from ui.style import GAP, Line, grade_role, icon, icon_pixmap, to_html, to_plain

PANEL_MAX_WIDTH = 280
_PARENTHETICAL = re.compile(r"\s*\(.*\)$")
SEP: tuple[str, str] = (" · ", "sep")


class Panel(QFrame):
    """Caixa com cabeçalho, corpo formatado e um aviso opcional. Oculta enquanto vazia."""

    title: str = ""
    icon_name: str = ""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("panel")
        self._icon = QLabel()
        if self.icon_name:
            self._icon.setPixmap(icon_pixmap(self.icon_name))
        self._title = QLabel(self.title.upper())
        self._title.setObjectName("panelTitle")
        self._aside = QLabel()
        self._aside.setObjectName("panelAside")
        self._body = QLabel()
        self._body.setTextFormat(Qt.TextFormat.RichText)
        self._body.setWordWrap(True)
        self.setMaximumWidth(PANEL_MAX_WIDTH)

        header = QHBoxLayout()
        header.setSpacing(5)
        header.addWidget(self._icon)
        header.addWidget(self._title)
        header.addStretch(1)
        header.addWidget(self._aside)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 6, 10, 8)
        layout.setSpacing(4)
        layout.addLayout(header)
        layout.addWidget(self._body)

        self._lines: list[Line] = []
        self._note = ""
        self._enabled = True  # desligado na tela de configurações = nunca aparece
        self.hide()

    def text(self) -> str:
        """Corpo em texto puro (conteúdo e, se houver, o aviso na última linha)."""
        return to_plain(self._all_lines())

    def aside(self) -> str:
        return self._aside.text()

    def set_wrap(self, wrap: bool) -> None:
        """Sem quebra, o painel cresce até caber a linha mais longa."""
        self._body.setWordWrap(wrap)
        self.setMaximumWidth(PANEL_MAX_WIDTH if wrap else 16777215)

    def set_lines(self, lines: list[Line], aside: str = "") -> None:
        self._lines = lines
        self._aside.setText(aside)
        self._render()

    def set_text(self, text: str) -> None:
        """Texto simples, uma linha por quebra."""
        self.set_lines([[(line, "")] for line in text.splitlines()] if text else [])

    @Slot(str)
    def set_note(self, note: str) -> None:
        """Aviso curto (ex.: erro de API) mostrado abaixo do conteúdo."""
        self._note = note
        self._render()

    def _all_lines(self) -> list[Line]:
        return self._lines + ([[(self._note, "warn")]] if self._note else [])

    def set_enabled_by_user(self, enabled: bool) -> None:
        self._enabled = enabled
        self._render()

    def _render(self) -> None:
        lines = self._all_lines()
        self._body.setText(to_html(lines))
        self.setVisible(bool(lines) and self._enabled)

    @Slot()
    def clear(self) -> None:
        self.set_lines([])


# --- riven ---


def _stat_line(stat: StatGrade, indent: str = "") -> Line:
    """[nota] · +71.1% Fire Rate: nota colorida primeiro. Stat inútil fica apagado;
    maldição em vermelho só quando atrapalha de verdade."""
    name = _PARENTHETICAL.sub("", stat.name)
    if not stat.unit and name.startswith("Damage to"):
        value = f"x{1 + stat.value:.2f}"  # como o jogo mostra stats de facção
    else:
        value = f"{stat.value:+g}{stat.unit}"
    weight = stat_value(stat)
    harmful = stat.is_curse and weight < 0
    useless = weight == 0
    line: Line = [
        (f"{indent}{stat.grade:.0f}", grade_role(stat.grade)),
        SEP,
        (f"{value} ", "muted" if useless else "name"),
        (name, "bad" if harmful else "muted" if useless else ""),
    ]
    if stat.is_curse:
        line.append((" ▾", "bad" if harmful else "muted"))
    return line


def _short_name(grade: RivenGrade) -> str:
    """Só o sufixo do riven ("Acri-cronicron"), quando o título foi lido."""
    if grade.title.casefold().startswith(grade.weapon.casefold() + " "):
        return grade.title[len(grade.weapon) + 1 :]
    return grade.name


def _card_header(
    name: str, grade: RivenGrade, mark: str = "", gap: bool = False, compared: bool = False
) -> Line:
    """Nome · nota do roll; na comparação, "útil N · roll N" (utilidade de core.riven_value)."""
    line: Line = [GAP] if gap else []
    line.append((f"{mark}{name}", "name"))
    if compared:
        line += [SEP, (f"útil {usefulness(grade)}", "gold"), SEP, (f"roll {grade.overall:.0f}", grade_role(grade.overall))]
    else:
        line += [SEP, (f"{grade.overall:.0f}", grade_role(grade.overall))]
    if grade.rank != 8:
        line += [SEP, (f"rank {grade.rank}", "muted")]
    return line


def format_riven(grade: RivenGrade) -> list[Line]:
    """Um card: nome e nota geral, depois a nota de cada stat."""
    return [_card_header(grade.name, grade), *(_stat_line(s) for s in grade.stats)]


def format_riven_comparison(first: RivenGrade, second: RivenGrade) -> list[Line]:
    """Dois cards na tela de reroll: aponta o melhor e resume os dois.

    O melhor é o de stats mais úteis para a arma; a sorte do roll só desempata.
    O primeiro é o card em destaque (o selecionado, marcado com ▸).
    """
    verdict = compare(first, second)
    if verdict.best is None:
        head: Line = [("Empate", "gold"), SEP, (verdict.reason, "muted")]
    else:
        head = [("Melhor: ", "gold"), (_short_name(verdict.best), "name")]
    lines = [head]
    if verdict.best is not None:
        lines.append([(verdict.reason, "muted")])
    for mark, grade in (("▸ ", first), ("", second)):
        lines.append(_card_header(_short_name(grade), grade, mark, gap=True, compared=True))
        lines.extend(_stat_line(stat, "   ") for stat in grade.stats)
    return lines


class RivenPanel(Panel):
    """Nota do roll de riven; com dois cards na tela, compara os dois."""

    title = "Riven"
    icon_name = "riven"

    @Slot(list)
    def update_grades(self, grades: list[RivenGrade]) -> None:
        if not grades:
            self.clear()
        elif len(grades) == 1:
            self.set_lines(format_riven(grades[0]))
        else:
            self.set_lines(format_riven_comparison(grades[0], grades[1]), "reroll")


# --- preço ---


def format_price(price: ItemPrice) -> list[Line]:
    line: Line = [(price.item_name, "name"), SEP]
    if price.error:
        line.append((f"⚠ {price.error}", "warn"))
    elif price.lowest_sell is None:
        line.append(("sem vendedores online", "muted"))
    else:
        line += [(str(price.lowest_sell), "plat"), icon("plat")]
    return [line]


class MarketPanel(Panel):
    """Menor preço de venda do item sob o cursor."""

    title = "Preço"
    icon_name = "plat"

    @Slot(object)
    def update_price(self, price: ItemPrice | None) -> None:
        self.set_lines(format_price(price) if price else [])


# --- recursos do mapa ---


def _joined(names: tuple[str, ...], role: str = "") -> Line:
    line: Line = []
    for i, name in enumerate(names):
        if i:
            line.append(SEP)
        line.append((name, role))
    return line


def format_loot(loot: MissionLoot) -> list[Line]:
    """Nó e planeta e, embaixo, os recursos; os exclusivos do nó com ★."""
    node = loot.label.split(" (")[0]
    lines: list[Line] = [[(node, "name"), SEP, (loot.planet, "muted")]]
    if loot.planet_resources:
        lines.append(_joined(loot.planet_resources))
    if loot.node_resources:
        lines.append([("★ ", "gold"), *_joined(loot.node_resources, "gold")])
    if len(lines) == 1:
        lines.append([("sem recursos conhecidos", "muted")])
    return lines


class DropsPanel(Panel):
    """Recursos do mapa atual."""

    title = "Recursos"
    icon_name = "resources"

    @Slot(object)
    def update_loot(self, loot: MissionLoot | None) -> None:
        self.set_lines(format_loot(loot) if loot else [])


def _now() -> datetime:
    return datetime.now(UTC)


# --- ciclos ---

SHORT_CYCLE_NAMES = {"Orb Vallis": "Vallis", "Cambion Drift": "Cambion"}
# Estados "claros" em dourado, "escuros" em azul; o resto sem cor própria.
WARM_STATES = frozenset({"day", "warm", "fass", "joy"})
COLD_STATES = frozenset({"night", "cold", "vome", "sorrow"})


def _state_role(state: str) -> str:
    return "gold" if state in WARM_STATES else "plat" if state in COLD_STATES else "name"


def format_cycles(cycles: list[WorldCycle], now: datetime) -> list[Line]:
    return [
        [
            (SHORT_CYCLE_NAMES.get(c.name, c.name), "muted"),
            (" ", ""),
            (c.state, _state_role(c.state)),
            SEP,
            (time_left(c.expires_at, now), ""),
        ]
        for c in cycles
    ]


class CyclesPanel(Panel):
    """Ciclos do mundo."""

    title = "Ciclos"
    icon_name = "cycles"

    @Slot(list)
    def update_cycles(self, cycles: list[WorldCycle]) -> None:
        self.set_lines(format_cycles(cycles, _now()))


# --- Baro ---


def format_baro(baro: BaroStatus, now: datetime) -> tuple[list[Line], str]:
    """(linhas, tempo para o cabeçalho). Itens só durante a visita."""
    lines: list[Line] = [[(baro.location, "name")]]
    if not baro.is_active(now):
        return lines, f"chega em {time_left(baro.arrives_at, now)}"
    if baro.weapons:
        lines.append([GAP, ("Armas: ", "label"), *_joined(baro.weapons)])
    if baro.primed:
        short = tuple(name.removeprefix("Primed ") for name in baro.primed)
        lines.append([("Primed: ", "label"), *_joined(short)])
    return lines, f"sai em {time_left(baro.leaves_at, now)}"


class BaroPanel(Panel):
    """Baro Ki'Teer."""

    title = "Baro Ki'Teer"
    icon_name = "baro"

    @Slot(object)
    def update_baro(self, baro: BaroStatus | None) -> None:
        if baro is None:
            self.clear()
        else:
            self.set_lines(*format_baro(baro, _now()))


# --- buffs ---


def format_buffs(buffs: list[BuffView]) -> list[Line]:
    """Uma linha por buff lido: NOME · STACKS · ATRIBUTO · DURAÇÃO.

    Nome em verde (buff) ou vermelho (debuff). O atributo vem do cadastro, com o
    total por stack na frente quando cadastrado ("+6% Critical Chance"); sem
    total, a intensidade lida no HUD ("+209%").
    """
    lines = []
    for buff in buffs:
        if not buff.active:  # acabou: fica no lugar, em cinza, até voltar
            line: Line = [(buff.name, "muted")]
            if buff.attribute:
                line += [SEP, (buff.attribute, "muted")]
            lines.append(line)
            continue
        line = [(buff.name, "bad" if buff.debuff else "good")]
        if buff.stacks is not None:
            line += [SEP, (f"x{buff.stacks}", "gold")]
        bonus = buff.total or (("+" + buff.amount) if buff.amount and buff.amount[0].isdigit() else buff.amount)
        if bonus or buff.attribute:
            line += [SEP] + ([(bonus, "gold")] if bonus else [])
            if buff.attribute:
                line += [(" " if bonus else "", ""), (buff.attribute, "")]
        if buff.duration:
            line += [SEP, (buff.duration, "plat")]
        lines.append(line)
    return lines


class BuffPanel(Panel):
    """Buffs ativos, lidos da fileira de ícones do HUD."""

    title = "Buffs"
    icon_name = "buff"

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.set_wrap(False)  # uma linha por buff: nome, stacks, atributo e tempo juntos

    @Slot(list)
    def update_buffs(self, buffs: list[BuffView]) -> None:
        active = sum(buff.active for buff in buffs)
        self.set_lines(format_buffs(buffs), f"{active} ativos" if buffs else "")
