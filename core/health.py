"""Saúde do overlay: o que está funcionando, o que falta e o que fazer.

As threads já sabem como estão; aqui isso só é juntado (Monitor) e traduzido em
frases (diagnose). Nada novo é lido do jogo nem consultado na rede.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from enum import Enum

from core.eelog import LogStatus, MissionWatcher
from core.game_window import Rect
from core.screen_kind import Screen
from core.screens import ReaderState
from core.worldstate import SITE, WorldState, time_left

STUCK_AFTER = 10.0  # s sem ler com o jogo na tela: o leitor parou


class Level(Enum):
    OK = "ok"
    WAIT = "esperando"
    PROBLEM = "problema"


@dataclass(frozen=True)
class Item:
    """Uma linha da janela. action: o que o botão faz ("show", "mission", "calibrate"...), ou ""."""

    key: str
    title: str
    level: Level
    text: str
    fix: str = ""
    action: str = ""


@dataclass(frozen=True)
class Facts:
    """O que se sabe agora. *_ago em segundos; None = ainda não aconteceu."""

    visible: bool
    hotkey: str | None
    window: Rect | None
    game_open: bool
    log: LogStatus | None  # None = não há EE.log para ler
    mission: str | None  # "" = fora de missão
    reader: ReaderState
    read_buffs: bool
    panels_off: tuple[str, ...]
    world_error: str
    world_ago: float | None
    lists_ready: bool
    lists_note: str


class Monitor:
    """Junta os fatos. Cada parte do overlay preenche o que é dela, da thread que for."""

    def __init__(
        self,
        window: Callable[[], Rect | None],
        game_open: Callable[[], bool],
        visible: Callable[[], bool] = lambda: True,
        hotkey: str | None = None,
        read_buffs: bool = True,
        panels_off: Callable[[], tuple[str, ...]] = tuple,
        now: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self.window, self._game_open, self._visible = window, game_open, visible
        self._hotkey, self._read_buffs, self._panels_off, self._now = hotkey, read_buffs, panels_off, now
        self.log: MissionWatcher | None = None
        self.reader: Callable[[], ReaderState] = ReaderState
        self.world = WorldState()
        self.lists_ready = False
        self.lists_note = ""

    def facts(self) -> Facts:
        world, window = self.world, self.window()
        return Facts(
            visible=self._visible(),
            hotkey=self._hotkey,
            window=window,
            game_open=window is not None or self._game_open(),
            log=self.log.status if self.log else None,
            mission=self.log.mission if self.log else None,
            reader=self.reader(),
            read_buffs=self._read_buffs,
            panels_off=self._panels_off(),
            world_error=world.error or "",
            world_ago=(self._now() - world.updated_at).total_seconds() if world.updated_at else None,
            lists_ready=self.lists_ready,
            lists_note=self.lists_note,
        )


# --- dos fatos às frases ---


def _span(seconds: float) -> str:
    start = datetime(2026, 1, 1, tzinfo=UTC)
    return time_left(start + timedelta(seconds=max(1.0, seconds)), start)


def _sentence(text: str) -> str:
    return f"{text[:1].upper()}{text[1:].rstrip('.')}."


def _game(f: Facts) -> Item:
    if f.window is not None:
        return Item("game", "Jogo", Level.OK, f"Na tela, em {f.window.width} x {f.window.height}.")
    if f.game_open:
        return Item("game", "Jogo", Level.WAIT, "Aberto, mas minimizado.")
    return Item("game", "Jogo", Level.WAIT, "Não achado.", "Abra o Warframe em borderless ou windowed.")


def _overlay(f: Facts) -> Item:
    if not f.visible:
        fix = f"{f.hotkey} mostra de novo." if f.hotkey else ""
        return Item("overlay", "Overlay", Level.PROBLEM, "Oculto por você.", fix, "show")
    if f.window is None:
        return Item("overlay", "Overlay", Level.WAIT, "Aparece junto com o jogo.")
    off = f" Desligado por você: {', '.join(f.panels_off)}." if f.panels_off else ""
    return Item("overlay", "Overlay", Level.OK, f"Visível.{off}")


def _log(f: Facts) -> Item:
    if f.mission:
        return Item("log", "Missão", Level.OK, f"Em missão: {f.mission}.")
    if f.reader.in_mission:
        return Item("log", "Missão", Level.OK, "Em missão, escolhida por você.")
    if f.log is LogStatus.OK:
        fix = "Está em missão? Escolha na lista." if f.window else ""
        return Item("log", "Missão", Level.OK, "Fora de missão.", fix, "mission" if fix else "")
    if not f.game_open:
        return Item("log", "Missão", Level.WAIT, "Esperando o jogo.")
    text = f"{f.log.value}." if f.log else "Sem EE.log para ler."
    return Item("log", "Missão", Level.PROBLEM, text, "Escolha a missão na lista para ver recursos e buffs.", "mission")


def _reader(f: Facts) -> Item:
    def item(level: Level, text: str, fix: str = "") -> Item:
        return Item("reader", "Leitura da tela", level, text, fix)

    state = f.reader
    if state.stage == "loading":
        return item(Level.WAIT, "Preparando. Leva alguns segundos.")
    if state.stage == "failed":
        return item(Level.PROBLEM, _sentence(state.problem), "Instale o overlay de novo.")
    if f.window is None:
        return item(Level.WAIT, "Pronta, esperando o jogo.")
    if state.paused:
        return item(Level.WAIT, "Pausada enquanto você calibra.")
    if state.problem:
        return item(Level.PROBLEM, _sentence(state.problem), "Se continuar, abra o overlay de novo.")
    if state.read_ago is None:
        return item(Level.WAIT, "Começando.")
    if state.read_ago > STUCK_AFTER:
        return item(Level.PROBLEM, f"Parado há {_span(state.read_ago)}.", "Abra o overlay de novo.")
    return item(Level.OK, "Lendo o jogo." if state.screen is Screen.OTHER else f"Lendo a tela de {state.screen.value}.")


def _buffs(f: Facts) -> Item:
    def item(level: Level, text: str, fix: str = "", action: str = "") -> Item:
        return Item("buffs", "Buffs", level, text, fix, action)

    state = f.reader
    if not f.read_buffs:
        return item(Level.WAIT, "Leitura desligada por você.", action="settings")
    if f.window is None or state.stage != "ready":
        return item(Level.WAIT, "Esperando o jogo." if f.window is None else "Esperando a leitura da tela.")
    if state.in_mission is False:
        return item(Level.WAIT, "Só são lidos em missão.")
    if state.buffs_ago is None:
        return item(Level.WAIT, "Nenhum visto nesta missão.", "Há buffs na tela? Calibre a leitura.", "calibrate")
    if not state.icons:
        return item(Level.OK, f"Nenhum agora. O último foi visto há {_span(state.buffs_ago)}.")
    if not state.named:
        level = Level.PROBLEM if state.unnamed else Level.WAIT
        fix = "O jogo escreve o nome quando o buff começa. Se não bastar, diga qual é em Meus buffs."
        return item(level, f"{state.icons} na tela, ainda sem nome.", fix, "buffs")
    return item(Level.OK, f"{state.icons} na tela, {state.named} com nome.")


def _world(f: Facts) -> Item:
    title = "Ciclos, Baro e fendas"
    if f.world_error:
        old = f"O que aparece é de {_span(f.world_ago)} atrás." if f.world_ago is not None else ""
        if f.world_error.startswith(SITE):  # o problema é do site: não há o que o jogador fazer
            return Item("world", title, Level.PROBLEM, f"{f.world_error}.", old or "Quando ele voltar, aparece sozinho.")
        text = f"{SITE}: {f.world_error.rstrip('.')}."
        return Item("world", title, Level.PROBLEM, text, old or "Tenta de novo sozinho.")
    if f.world_ago is None:
        return Item("world", title, Level.WAIT, "Buscando.")
    return Item("world", title, Level.OK, f"Atualizado há {_span(f.world_ago)}.")


def _lists(f: Facts) -> Item:
    title = "Preços e rivens"
    if not f.lists_ready:
        return Item("lists", title, Level.WAIT, "Carregando as listas.")
    if f.lists_note:
        return Item("lists", title, Level.PROBLEM, _sentence(f.lists_note), "Abra o overlay de novo para tentar outra vez.")
    return Item("lists", title, Level.OK, "Listas carregadas.")


def diagnose(facts: Facts) -> list[Item]:
    return [part(facts) for part in (_game, _overlay, _log, _reader, _buffs, _world, _lists)]


def headline(items: list[Item]) -> str:
    problems = sum(item.level is Level.PROBLEM for item in items)
    if problems:
        return f"{problems} coisa{'s' if problems > 1 else ''} a resolver."
    if any(item.key == "game" and item.level is not Level.OK for item in items):
        return "Abra o jogo para conferir a leitura."
    return "Tudo funcionando."


def summary(items: list[Item], version: str) -> str:
    """Texto para colar num pedido de ajuda. Sem caminhos, nicks nem nada do jogador."""
    lines = [f"[{item.level.value}] {item.title}: {' '.join(t for t in (item.text, item.fix) if t)}" for item in items]
    return "\n".join([f"WF Overlay {version}: {headline(items)[:1].lower()}{headline(items)[1:]}", *lines])
