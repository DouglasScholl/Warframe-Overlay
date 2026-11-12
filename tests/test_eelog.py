"""Testes do tail e do matcher.

As linhas usadas aqui são texto qualquer: NÃO representam o formato real do
EE.log. A regex real será calibrada com um trecho fornecido pelo usuário.
"""

from pathlib import Path

import pytest

from core.eelog import (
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


def test_default_log_path(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LOCALAPPDATA", "/tmp/appdata")
    assert default_log_path() == Path("/tmp/appdata") / "Warframe" / "EE.log"
    monkeypatch.delenv("LOCALAPPDATA")
    assert default_log_path() is None
