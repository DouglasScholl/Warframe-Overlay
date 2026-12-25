"""Testes do tail e do matcher.

As linhas usadas aqui são texto qualquer: NÃO representam o formato real do
EE.log. A regex real será calibrada com um trecho fornecido pelo usuário.
"""

from pathlib import Path

import pytest

from config import EELOG_MISSION_END_PATTERN, EELOG_MISSION_PATTERN
from core.eelog import (
    NO_MISSION,
    EELogTail,
    LogStatus,
    MissionMatcher,
    MissionWatcher,
    compile_mission_pattern,
    default_log_path,
)

TEST_PATTERN = r"^teste-missao=(?P<mission>.+)$"


def append(path: Path, data: bytes) -> None:
    with path.open("ab") as handle:
        handle.write(data)


def test_starts_at_end_of_existing_file(tmp_path: Path) -> None:
    log = tmp_path / "EE.log"
    log.write_bytes(b"antiga 1\nantiga 2\n")
    tail = EELogTail(log)
    assert tail.read_new_lines() == []
    assert tail.status is LogStatus.OK

    append(log, b"nova 1\r\nnova 2\n")
    assert tail.read_new_lines() == ["nova 1", "nova 2"]
    assert tail.read_new_lines() == []


def test_incomplete_line_waits_for_newline(tmp_path: Path) -> None:
    log = tmp_path / "EE.log"
    log.write_bytes(b"x\n")
    tail = EELogTail(log)
    tail.read_new_lines()

    append(log, b"completa\nparci")
    assert tail.read_new_lines() == ["completa"]
    assert tail.read_new_lines() == []
    append(log, b"al\n")
    assert tail.read_new_lines() == ["parcial"]


def test_missing_file_then_created_is_read_from_start(tmp_path: Path) -> None:
    log = tmp_path / "EE.log"
    tail = EELogTail(log)
    assert tail.read_new_lines() == []
    assert tail.status is LogStatus.MISSING

    log.write_bytes(b"primeira\nsegunda\n")
    assert tail.read_new_lines() == ["primeira", "segunda"]
    assert tail.status is LogStatus.OK


def test_empty_file(tmp_path: Path) -> None:
    log = tmp_path / "EE.log"
    log.write_bytes(b"")
    tail = EELogTail(log)
    assert tail.read_new_lines() == []
    assert tail.status is LogStatus.EMPTY

    append(log, b"primeira\n")
    assert tail.read_new_lines() == ["primeira"]
    assert tail.status is LogStatus.OK


def test_rotated_file_is_read_from_start(tmp_path: Path) -> None:
    log = tmp_path / "EE.log"
    log.write_bytes(b"sessao antiga, bem comprida\n" * 10)
    tail = EELogTail(log)
    tail.read_new_lines()

    log.write_bytes(b"sessao nova\n")  # jogo reiniciou: arquivo recriado, menor
    assert tail.read_new_lines() == ["sessao nova"]


def test_file_deleted_while_running(tmp_path: Path) -> None:
    log = tmp_path / "EE.log"
    log.write_bytes(b"x\n")
    tail = EELogTail(log)
    tail.read_new_lines()

    log.unlink()
    assert tail.read_new_lines() == []
    assert tail.status is LogStatus.MISSING

    log.write_bytes(b"de volta\n")
    assert tail.read_new_lines() == ["de volta"]


def test_invalid_bytes_do_not_crash(tmp_path: Path) -> None:
    log = tmp_path / "EE.log"
    log.write_bytes(b"")
    tail = EELogTail(log)
    tail.read_new_lines()
    append(log, b"ok \xff\xfe fim\n")
    assert tail.read_new_lines() == ["ok �� fim"]


def test_huge_line_without_newline_is_skipped(tmp_path: Path) -> None:
    log = tmp_path / "EE.log"
    log.write_bytes(b"")
    tail = EELogTail(log, max_read_bytes=8)
    tail.read_new_lines()
    append(log, b"0123456789abcdef")
    assert tail.read_new_lines() == []
    append(log, b"\nfim\n")
    assert tail.read_new_lines() == []  # segundo pedaço da linha gigante, descartado
    assert tail.read_new_lines() == ["", "fim"]  # fim da linha gigante e a linha seguinte


def test_never_writes_to_the_log(tmp_path: Path) -> None:
    log = tmp_path / "EE.log"
    content = b"linha 1\nlinha 2\n"
    log.write_bytes(content)
    log.chmod(0o444)
    tail = EELogTail(log)
    tail.read_new_lines()
    tail.read_new_lines()
    assert log.read_bytes() == content


def test_matcher_without_pattern_is_not_calibrated() -> None:
    matcher = MissionMatcher(None)
    assert not matcher.calibrated
    assert matcher.find(["teste-missao=Qualquer"]) is None


def test_matcher_returns_last_match() -> None:
    matcher = MissionMatcher(TEST_PATTERN)
    assert matcher.calibrated
    lines = ["ruido", "teste-missao=Primeira", "ruido", "teste-missao= Segunda ", "ruido"]
    assert matcher.find(lines) == "Segunda"
    assert matcher.find(["ruido"]) is None


@pytest.mark.parametrize("pattern", ["(sem fechar", r"sem grupo nomeado (.+)"])
def test_pattern_must_be_valid_and_have_mission_group(pattern: str) -> None:
    with pytest.raises(ValueError):
        compile_mission_pattern(pattern)


def test_watcher_reports_status_changes_and_new_missions(tmp_path: Path) -> None:
    log = tmp_path / "EE.log"
    missions: list[str] = []
    statuses: list[LogStatus] = []
    watcher = MissionWatcher(
        EELogTail(log), MissionMatcher(TEST_PATTERN), missions.append, statuses.append
    )

    watcher.poll()
    watcher.poll()
    assert statuses == [LogStatus.MISSING]

    log.write_bytes(b"teste-missao=Alfa\n")
    watcher.poll()
    append(log, b"ruido\nteste-missao=Alfa\n")
    watcher.poll()
    append(log, b"teste-missao=Beta\n")
    watcher.poll()

    assert statuses == [LogStatus.MISSING, LogStatus.OK]
    assert missions == ["Alfa", "Beta"]


# --- overlay aberto com a missão já em andamento ---


def resumed(log: Path, *lines: str, noise: int = 0) -> tuple[MissionWatcher, list]:
    """Watcher ligado com o log já escrito; `noise` = linhas sem evento depois delas."""
    from config import DEFAULT_CONFIG as c
    from core.eelog import ToggleMatcher

    log.write_bytes("".join(f"{line}\r\n" for line in [*lines, *["1.000 Sys [Info]: ruido" * 4] * noise]).encode())
    events: list = []
    combat = ToggleMatcher(c.eelog_combat_start_pattern, c.eelog_combat_end_pattern)
    watcher = MissionWatcher(
        EELogTail(log), real_matcher(), events.append, lambda status: None, toggles=((combat, events.append),)
    )
    watcher.resume()
    return watcher, events


MARIANA = "70.725 Script [Info]: ThemedSquadOverlay.lua: Mission name: Mariana (Earth)"
SHIP = "116.579 Sys [Info]: ===[ Game successfully connected to: /Lotus/Levels/Proc/PlayerShip/AeAg.lp ]==="


def test_overlay_opened_mid_mission_finds_it(tmp_path: Path) -> None:
    log = tmp_path / "EE.log"
    watcher, events = resumed(log, SHIP, MARIANA, COMBAT_LINES[0])
    assert events == ["Mariana (Earth)", True]
    append(log, (SHIP + "\r\n").encode())
    watcher.poll()  # segue daí, sem repetir nem pular nada
    assert events == ["Mariana (Earth)", True, NO_MISSION]


def test_overlay_opened_on_the_ship_ignores_the_last_mission(tmp_path: Path) -> None:
    # O combate da missão que já acabou também não vale mais.
    assert resumed(tmp_path / "EE.log", MARIANA, COMBAT_LINES[0], SHIP)[1] == [NO_MISSION]


def test_long_mission_is_found_far_back_in_the_log(tmp_path: Path) -> None:
    _, events = resumed(tmp_path / "EE.log", MARIANA, noise=25_000)  # ~2,3 MB depois do começo da missão
    assert events == ["Mariana (Earth)"]


def test_resume_without_any_event_or_file(tmp_path: Path) -> None:
    watcher, events = resumed(tmp_path / "EE.log", "ruido", COMBAT_LINES[0])
    assert events == []
    (tmp_path / "EE.log").unlink()
    watcher.resume()
    assert events == []


def test_line_being_written_during_resume_is_read_whole(tmp_path: Path) -> None:
    log = tmp_path / "EE.log"
    log.write_bytes(f"{MARIANA}\r\n{SHIP[:40]}".encode())
    events: list[str] = []
    watcher = MissionWatcher(EELogTail(log), real_matcher(), events.append, lambda status: None)
    watcher.resume()
    append(log, f"{SHIP[40:]}\r\n".encode())
    watcher.poll()
    assert events == ["Mariana (Earth)", NO_MISSION]


def test_game_reopened_after_closing_mid_mission_starts_out_of_it(tmp_path: Path) -> None:
    log = tmp_path / "EE.log"
    watcher, events = resumed(log, MARIANA, noise=5)
    log.write_bytes(b"0.000 Sys [Info]: log novo\r\n")  # o jogo recria o arquivo ao abrir
    watcher.poll()
    assert events == ["Mariana (Earth)", NO_MISSION]


def test_run_only_looks_back_when_the_game_is_open(tmp_path: Path) -> None:
    log = tmp_path / "EE.log"
    log.write_bytes(f"{MARIANA}\r\n".encode())
    for is_open, expected in ((False, []), (True, ["Mariana (Earth)"])):  # jogo fechado: log da sessão passada
        events: list[str] = []
        watcher = MissionWatcher(
            EELogTail(log), real_matcher(), events.append, lambda status: None,
            interval_seconds=0.01, game_open=lambda: is_open,
        )
        watcher.start()
        watcher.join(0.2)
        watcher.stop()
        watcher.join(2)
        assert events == expected


def test_default_log_path(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LOCALAPPDATA", "/tmp/appdata")
    assert default_log_path() == Path("/tmp/appdata") / "Warframe" / "EE.log"
    monkeypatch.delenv("LOCALAPPDATA")
    assert default_log_path() is None


# --- regex calibradas com log real -------------------------------------------

# Linhas reais de um EE.log (build 2026.10.28), filtradas e sem dados pessoais:
# duas missões solo (Mariana, Plains of Eidolon) e uma fenda em esquadrão (Yuvarium).
REAL_LINES = (Path(__file__).parent / "fixtures" / "eelog_missions.txt").read_text().splitlines()


def real_matcher() -> MissionMatcher:
    return MissionMatcher(EELOG_MISSION_PATTERN, EELOG_MISSION_END_PATTERN)


@pytest.mark.parametrize(
    ("line", "mission"),
    [
        ("70.725 Script [Info]: ThemedSquadOverlay.lua: Mission name: Mariana (Earth)", "Mariana (Earth)"),
        (
            "65.835 Script [Info]: ThemedSquadOverlay.lua: Cached mission name=Mariana (Earth) (SolNode89)",
            "Mariana (Earth)",
        ),
        (
            "132.359 Script [Info]: ThemedSquadOverlay.lua: Mission name: Plains of Eidolon (Earth)",
            "Plains of Eidolon (Earth)",
        ),
        (
            "522.620 Script [Info]: ThemedSquadOverlay.lua: Cached mission name=Yuvarium (Lua) - Omnia Fissure (SolNode309)",
            "Yuvarium (Lua)",
        ),
    ],
)
def test_real_mission_lines(line: str, mission: str) -> None:
    assert line in REAL_LINES
    assert real_matcher().find([line]) == mission


def test_real_lines_that_are_not_missions() -> None:
    matcher = real_matcher()
    for line in REAL_LINES:
        if "MissionIntro.lua" in line or "Pending mission" in line or "NodeRollOver" in line:
            assert matcher.find([line]) is None


def test_return_to_ship_clears_the_mission() -> None:
    ship = "116.579 Sys [Info]: ===[ Game successfully connected to: /Lotus/Levels/Proc/PlayerShip/AeAg.lp ]==="
    level = (
        "75.253 Sys [Info]: ===[ Game successfully connected to: "
        "/Lotus/Levels/Proc/Grineer/GrineerOceanExterminateAnywhere/CxAZEiEiwnquqqqA.lp ]==="
    )
    assert ship in REAL_LINES and level in REAL_LINES
    matcher = real_matcher()
    assert matcher.find([ship]) == NO_MISSION
    assert matcher.find([level]) is None


def test_whole_real_session_in_order(tmp_path: Path) -> None:
    log = tmp_path / "EE.log"
    log.write_bytes(b"")
    events: list[str] = []
    watcher = MissionWatcher(EELogTail(log), real_matcher(), events.append, lambda status: None)
    watcher.poll()
    for line in REAL_LINES:  # uma linha por consulta, como o jogo escreve
        append(log, (line + "\r\n").encode())
        watcher.poll()
    assert events == [
        NO_MISSION,  # login: nave
        "Mariana (Earth)",
        NO_MISSION,
        "Plains of Eidolon (Earth)",
        NO_MISSION,
        "Yuvarium (Lua)",
        NO_MISSION,
    ]


# Linhas reais do EE.log (2026-11-15); só o tempo e o texto do jogo, sem dados pessoais.
REWARD_LINES = [
    "15785.784 Sys [Info]: VoidProjections: OpenVoidProjectionRewardScreen - PostMigration: 0",
    "15790.814 Script [Info]: ProjectionRewardChoice.lua: Relic rewards initialized",
    "15806.657 Script [Info]: ProjectionRewardChoice.lua: Relic reward screen shut down",
]
COMBAT_LINES = [
    "1617.450 Script [Info]: PlayerScript.lua: Idle -> combat",
    "1626.074 Script [Info]: PlayerScript.lua: Combat -> idle",
    "!22775.604 Script [Info]: PlayerScript.lua: Idle -> combat",
]


def test_toggle_matcher_with_real_lines() -> None:
    from config import DEFAULT_CONFIG as c
    from core.eelog import ToggleMatcher

    rewards = ToggleMatcher(c.eelog_rewards_open_pattern, c.eelog_rewards_close_pattern)
    assert rewards.find(REWARD_LINES[:1]) is None
    assert rewards.find(REWARD_LINES[:2]) is True
    assert rewards.find(REWARD_LINES) is False  # vale o último evento
    combat = ToggleMatcher(c.eelog_combat_start_pattern, c.eelog_combat_end_pattern)
    assert combat.find(COMBAT_LINES[:1]) is True
    assert combat.find(COMBAT_LINES[:2]) is False
    assert combat.find(COMBAT_LINES) is True  # linha com "!" na frente também vale
    assert not ToggleMatcher(None, "x").calibrated and ToggleMatcher(None, "x").find(COMBAT_LINES) is None


def test_watcher_reports_toggles_only_on_change() -> None:
    from config import DEFAULT_CONFIG as c
    from core.eelog import MissionMatcher, MissionWatcher, ToggleMatcher

    class Tail:
        status = LogStatus.OK

        def __init__(self) -> None:
            self.batches = [COMBAT_LINES[:1], COMBAT_LINES[:1], COMBAT_LINES[1:2], []]

        def read_new_lines(self) -> list[str]:
            return self.batches.pop(0)

    events: list[bool] = []
    watcher = MissionWatcher(
        Tail(), MissionMatcher(None), lambda m: None, lambda s: None,
        toggles=((ToggleMatcher(c.eelog_combat_start_pattern, c.eelog_combat_end_pattern), events.append),),
    )
    for _ in range(4):
        watcher.poll()
    assert events == [True, False]
