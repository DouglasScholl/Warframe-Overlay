"""Gravação de cache: duas threads no mesmo arquivo não podem se atrapalhar."""

import threading
from pathlib import Path

import pytest

from core.drops import CACHE_DATA, DropTableLoader
from core.files import write_atomic
from core.resources import ResourcesLoader
from core.riven_data import CACHE_MODS, RivenDataLoader


def in_other_thread(action) -> None:
    thread = threading.Thread(target=action)
    thread.start()
    thread.join()


@pytest.fixture
def interleaved(monkeypatch: pytest.MonkeyPatch):
    """Roda `other` inteiro, em outra thread, entre o gravar e o trocar da primeira gravação."""

    def install(other) -> None:
        original, pending = Path.replace, [other]

        def replace(self: Path, target):
            if pending:
                in_other_thread(pending.pop())
            return original(self, target)

        monkeypatch.setattr(Path, "replace", replace)

    return install


def test_the_last_writer_wins_with_a_whole_file(tmp_path: Path, interleaved) -> None:
    path = tmp_path / "pasta" / "dados.json"
    interleaved(lambda: write_atomic(path, b"segundo"))
    write_atomic(path, b"primeiro")
    assert path.read_bytes() == b"primeiro"
    assert [p.name for p in path.parent.iterdir()] == ["dados.json"]  # nenhum temporário esquecido


def test_a_failed_write_keeps_the_old_file_and_leaves_no_leftover(tmp_path: Path, monkeypatch) -> None:
    path = tmp_path / "dados.json"
    write_atomic(path, b"bom")

    def fail(self, target):
        raise PermissionError("em uso")

    monkeypatch.setattr(Path, "replace", fail)
    with pytest.raises(OSError):
        write_atomic(path, b"novo")
    assert path.read_bytes() == b"bom"
    assert [p.name for p in tmp_path.iterdir()] == ["dados.json"]


def test_drop_cache_survives_two_threads_writing(tmp_path: Path, interleaved) -> None:
    loader = DropTableLoader(tmp_path)
    interleaved(lambda: loader._write_cache(b"da outra", "h2"))
    loader._write_cache(b"desta", "h1")
    assert (tmp_path / CACHE_DATA).read_bytes() == b"desta"


def test_riven_cache_survives_two_threads_writing(tmp_path: Path, interleaved) -> None:
    loader = RivenDataLoader(tmp_path)
    interleaved(lambda: loader._write_cache(b"armas 2", b"mods 2"))
    loader._write_cache(b"armas 1", b"mods 1")
    assert (tmp_path / CACHE_MODS).read_bytes() == b"mods 1"


def test_resource_cache_survives_two_threads_writing(tmp_path: Path, interleaved) -> None:
    body = b'[{"name": "Orokin Cell", "description": "Location: Saturn, Ceres, and Derelict"}]'
    newer = body + b"\n"
    interleaved(lambda: ResourcesLoader(tmp_path, fetch=lambda url, timeout: body).load())
    ResourcesLoader(tmp_path, fetch=lambda url, timeout: newer).load()
    assert [p.read_bytes() for p in tmp_path.iterdir()] == [newer]
