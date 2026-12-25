"""Marcas com prazo guardadas em disco: o que já foi feito e o que já foi avisado."""

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

from core.marks import Marks

NOW = datetime(2026, 12, 25, 12, 0, tzinfo=UTC)
LATER = NOW + timedelta(hours=5)


def test_marks_survive_and_can_be_undone(tmp_path: Path) -> None:
    path = tmp_path / "marcas.json"
    marks = Marks(path)
    assert "sortie:1" not in marks
    marks.add("sortie:1", LATER, NOW)
    marks.add("sortie:2", LATER, NOW)
    marks.remove("sortie:2")
    assert "sortie:1" in Marks(path) and "sortie:2" not in Marks(path)


def test_expired_marks_leave_the_file(tmp_path: Path) -> None:
    path = tmp_path / "marcas.json"
    Marks(path).add("velha", LATER, NOW)
    Marks(path).add("nova", LATER + timedelta(days=2), LATER + timedelta(days=1))
    assert list(json.loads(path.read_text(encoding="utf-8"))) == ["nova"]


def test_bad_file_or_folder_does_not_break(tmp_path: Path) -> None:
    path = tmp_path / "marcas.json"
    for text in ("{", "[]", '{"a": 3, "b": "ontem", "c": "2026-12-26T00:00:00"}'):
        path.write_text(text, encoding="utf-8")
        marks = Marks(path)
        assert "a" not in marks and "b" not in marks
        marks.add("x", LATER, NOW)
        assert "x" in Marks(path)
    (tmp_path / "arquivo").write_text("", encoding="utf-8")
    locked = Marks(tmp_path / "arquivo" / "marcas.json")  # não dá para gravar
    locked.add("x", LATER, NOW)
    assert "x" in locked


def test_without_a_path_nothing_is_written() -> None:
    marks = Marks()
    marks.add("x", LATER, NOW)
    assert "x" in marks
