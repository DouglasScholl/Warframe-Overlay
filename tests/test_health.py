"""Saúde do overlay: troca o "não apareceu nada" por "falta isto"."""

from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from core.eelog import EELogTail, LogStatus, MissionMatcher, MissionWatcher
from core.game_window import Rect
from core.health import Facts, Item, Level, diagnose, headline, summary
from core.screen_kind import Screen
from core.screens import ReaderState

READING = ReaderState("ready", read_ago=0.4, in_mission=True, buffs_ago=0.5, icons=5, named=3)
GOOD = Facts(
    visible=True, hotkey="Ctrl+Shift+O", window=Rect(0, 0, 1920, 1200), game_open=True,
    log=LogStatus.OK, mission="Hydron (Sedna)", reader=READING, read_buffs=True, panels_off=(),
    world_error="", world_ago=40.0, lists_ready=True, lists_note="",
)


def item(facts: Facts, key: str) -> Item:
    return next(i for i in diagnose(facts) if i.key == key)


def test_everything_fine_in_a_mission() -> None:
    items = diagnose(GOOD)
    assert [(i.key, i.level) for i in items] == [
        (key, Level.OK) for key in ("game", "overlay", "log", "reader", "buffs", "world", "lists")]
    assert item(GOOD, "game").text == "Na tela, em 1920 x 1200."
    assert item(GOOD, "log").text == "Em missão: Hydron (Sedna)."
    assert item(GOOD, "buffs").text == "5 na tela, 3 com nome."
    assert item(GOOD, "world").text == "Atualizado há 40s."
    assert headline(items) == "Tudo funcionando."


def test_game_closed_is_waiting_and_not_a_problem() -> None:
    facts = replace(GOOD, window=None, game_open=False, log=LogStatus.MISSING, mission=None,
                    reader=ReaderState("ready"))
    items = diagnose(facts)
    assert {i.key: i.level for i in items if i.level is not Level.OK} == {
        "game": Level.WAIT, "overlay": Level.WAIT, "log": Level.WAIT, "reader": Level.WAIT, "buffs": Level.WAIT}
    assert "borderless" in item(facts, "game").fix
    assert headline(items) == "Abra o jogo para conferir a leitura."
    assert item(replace(facts, game_open=True), "game").text == "Aberto, mas minimizado."


def test_hidden_by_the_player_says_how_to_show() -> None:
    hidden = item(replace(GOOD, visible=False), "overlay")
    assert (hidden.level, hidden.fix, hidden.action) == (Level.PROBLEM, "Ctrl+Shift+O mostra de novo.", "show")
    assert item(replace(GOOD, visible=False, hotkey=None), "overlay").fix == ""


def test_panels_turned_off_are_named() -> None:
    overlay = item(replace(GOOD, panels_off=("Recursos do mapa",)), "overlay")
    assert overlay.level is Level.OK and overlay.text == "Visível. Desligado por você: Recursos do mapa."


@pytest.mark.parametrize("status", [LogStatus.MISSING, LogStatus.EMPTY, None])
def test_without_the_log_the_mission_is_chosen_by_hand(status: LogStatus | None) -> None:
    facts = replace(GOOD, log=status, mission=None, reader=replace(READING, in_mission=False))
    log = item(facts, "log")
    assert (log.level, log.action) == (Level.PROBLEM, "mission")
    chosen = item(replace(facts, reader=replace(READING, in_mission=True)), "log")  # escolheu na janela
    assert chosen.level is Level.OK and "escolhida por você" in chosen.text


def test_log_that_missed_the_mission_can_be_corrected() -> None:
    log = item(replace(GOOD, mission="", reader=replace(READING, in_mission=False)), "log")
    assert (log.level, log.text, log.action) == (Level.OK, "Fora de missão.", "mission")
    assert "Está em missão?" in log.fix


def test_reader_that_failed_stopped_or_is_paused() -> None:
    def reader(state: ReaderState) -> Item:
        return item(replace(GOOD, reader=state), "reader")

    assert reader(ReaderState("loading")).level is Level.WAIT
    failed = reader(ReaderState("failed", problem="captura de tela ou OCR indisponível"))
    assert (failed.level, failed.text) == (Level.PROBLEM, "Captura de tela ou OCR indisponível.")
    assert reader(replace(READING, problem="sem acesso à tela")).level is Level.PROBLEM
    assert reader(replace(READING, read_ago=30.0)).text == "Parado há 30s."
    assert reader(replace(READING, paused=True)).level is Level.WAIT
    assert reader(replace(READING, screen=Screen.MODS)).text == "Lendo a tela de mods."


def test_buffs_say_why_the_panel_is_empty() -> None:
    def buffs(**changes) -> Item:
        return item(replace(GOOD, reader=replace(READING, **changes)), "buffs")

    off = item(replace(GOOD, read_buffs=False), "buffs")
    assert (off.level, off.action) == (Level.WAIT, "settings")
    assert buffs(in_mission=False).text == "Só são lidos em missão."
    assert buffs(in_mission=None).level is Level.OK  # sem EE.log, lê sempre
    none = buffs(buffs_ago=None, icons=0, named=0)
    assert (none.level, none.action) == (Level.WAIT, "calibrate") and "nenhum" in none.text.lower()
    unnamed = buffs(named=0, unnamed=True)
    assert (unnamed.level, unnamed.action) == (Level.PROBLEM, "buffs")
    assert buffs(named=0).level is Level.WAIT  # o nome pode estar saindo agora
    gone = buffs(icons=0, named=0, buffs_ago=95.0)
    assert gone.level is Level.OK and gone.text == "Nenhum agora. O último foi visto há 1m."


def test_apis_with_error_keep_showing_the_old_data() -> None:
    world = item(replace(GOOD, world_error="sem conexão", world_ago=720.0), "world")
    assert (world.level, world.text, world.fix) == (
        Level.PROBLEM, "warframestat.us: sem conexão.", "O que aparece é de 12m atrás.")
    down = item(replace(GOOD, world_error="warframestat.us fora do ar, tentando de novo", world_ago=7200.0), "world")
    assert (down.text, down.fix) == ("warframestat.us fora do ar, tentando de novo.", "O que aparece é de 2h 00m atrás.")
    empty = item(replace(GOOD, world_error="warframestat.us fora do ar, tentando de novo", world_ago=None), "world")
    assert empty.fix == "Quando ele voltar, aparece sozinho."
    assert item(replace(GOOD, world_ago=None), "world").level is Level.WAIT
    assert item(replace(GOOD, lists_ready=False), "lists").level is Level.WAIT
    note = item(replace(GOOD, lists_note="sem lista de itens (sem conexão)"), "lists")
    assert (note.level, note.text) == (Level.PROBLEM, "Sem lista de itens (sem conexão).")


def test_headline_counts_and_summary_has_nothing_personal() -> None:
    facts = replace(GOOD, visible=False, world_error="sem conexão")
    items = diagnose(facts)
    assert headline(items) == "2 coisas a resolver."
    assert headline(diagnose(replace(GOOD, visible=False))) == "1 coisa a resolver."
    text = summary(items, "0.1.23")
    assert text.splitlines()[0] == "WF Overlay 0.1.23: 2 coisas a resolver."
    assert "[ok] Jogo: Na tela, em 1920 x 1200." in text
    assert "[problema] Overlay: Oculto por você. Ctrl+Shift+O mostra de novo." in text


# --- de onde vêm os fatos ---


def test_mission_watcher_tells_what_it_knows(tmp_path: Path) -> None:
    log = tmp_path / "EE.log"
    watcher = MissionWatcher(EELogTail(log), MissionMatcher(r"missao=(?P<mission>\w+)", "fim"),
                             lambda name: None, lambda status: None)
    assert (watcher.status, watcher.mission) == (None, None)  # ainda não olhou
    watcher.poll()
    assert watcher.status is LogStatus.MISSING
    log.write_bytes(b"missao=Alfa\n")
    watcher.poll()
    assert (watcher.status, watcher.mission) == (LogStatus.OK, "Alfa")


def test_monitor_gathers_the_facts() -> None:
    from core.health import Monitor
    from core.worldstate import WorldState

    now = datetime(2026, 12, 25, 12, 0, tzinfo=UTC)
    monitor = Monitor(window=lambda: Rect(0, 0, 1280, 720), game_open=lambda: True, now=lambda: now)
    facts = monitor.facts()  # nada chegou ainda
    assert facts.reader == ReaderState() and facts.world_ago is None and facts.log is None
    monitor.world = WorldState(error="sem conexão", updated_at=now - timedelta(minutes=5))
    monitor.reader = lambda: READING
    monitor.lists_note, monitor.lists_ready = "sem dados", True
    facts = monitor.facts()
    assert (facts.world_error, facts.world_ago, facts.reader) == ("sem conexão", 300.0, READING)
    assert facts.window == Rect(0, 0, 1280, 720) and facts.lists_note == "sem dados"


# --- janela ---


@pytest.fixture
def window(qapp):
    from ui.health import HealthWindow

    out = HealthWindow(lambda: diagnose(facts[0]), "0.1.23")
    facts[0] = GOOD
    out.refresh()
    return out


facts = [GOOD]


def test_window_follows_the_facts(window) -> None:
    assert window.headline.text() == "Tudo funcionando."
    assert window.list.texts()["buffs"] == "Buffs: 5 na tela, 3 com nome."
    assert not window.list.buttons["buffs"].isVisibleTo(window)
    facts[0] = replace(GOOD, visible=False)
    window.refresh()
    assert window.headline.text() == "1 coisa a resolver."
    assert window.list.texts()["overlay"] == "Overlay: Oculto por você. Ctrl+Shift+O mostra de novo."
    assert window.list.buttons["overlay"].isVisibleTo(window)


def test_button_does_what_the_line_needs(window) -> None:
    asked = []
    window.action_requested.connect(asked.append)
    facts[0] = replace(GOOD, visible=False, reader=replace(READING, named=0, unnamed=True))
    window.refresh()
    window.list.buttons["overlay"].click()
    window.list.buttons["buffs"].click()
    assert asked == ["show", "buffs"]


def test_every_action_has_a_button_name() -> None:
    from ui.health import ACTIONS

    cases = [GOOD, replace(GOOD, visible=False), replace(GOOD, read_buffs=False),
             replace(GOOD, mission="", reader=replace(READING, in_mission=False)),
             replace(GOOD, reader=replace(READING, buffs_ago=None)), replace(GOOD, reader=replace(READING, named=0))]
    used = {i.action for case in cases for i in diagnose(case)} - {""}
    assert used == set(ACTIONS)


def test_copy_puts_the_summary_in_the_clipboard(window) -> None:
    from PySide6.QtGui import QGuiApplication

    window.copy_button.click()
    assert QGuiApplication.clipboard().text().startswith("WF Overlay 0.1.23: tudo funcionando.")
    assert window.copy_button.text() == "Copiado"
    facts[0] = replace(GOOD, visible=False)
    window.refresh()
    assert window.copy_button.text() == "Copiar resumo"  # mudou: o copiado ficou velho


def test_it_only_looks_while_open(window) -> None:
    assert not window._timer.isActive()
    window.open()
    assert window._timer.isActive()
    window.dismiss()
    assert not window._timer.isActive()
