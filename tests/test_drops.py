import json
from pathlib import Path

import pytest

from core.drops import (
    DATA_URL,
    INFO_URL,
    Drop,
    DropDataError,
    DropTableLoader,
    parse_mission_rewards,
)
from core.http import HttpError

# Recorte real do missionRewards.json do WFCD (baixado em 2026-11-12).
SAMPLE = (Path(__file__).parent / "fixtures" / "mission_rewards_sample.json").read_bytes()
INFO = b'{"hash":"cd6b137f8ab16e36cb5a9f888cc62a09","timestamp":1792821389125,"modified":1792695853000}'
HASH = "cd6b137f8ab16e36cb5a9f888cc62a09"


class FakeFetch:
    def __init__(self, routes: dict[str, bytes | Exception]) -> None:
        self.routes = routes
        self.calls: list[str] = []

    def __call__(self, url: str, timeout: float) -> bytes:
        self.calls.append(url)
        response = self.routes[url]
        if isinstance(response, Exception):
            raise response
        return response


def test_parses_real_sample_with_rotations() -> None:
    table = parse_mission_rewards(SAMPLE)
    hydron = table.find("Hydron (Sedna)")
    assert hydron is not None
    assert (hydron.planet, hydron.node, hydron.game_mode, hydron.is_event) == (
        "Sedna",
        "Hydron",
        "Defense",
        False,
    )
    assert [(r.name, len(r.drops)) for r in hydron.rotations] == [("A", 10), ("B", 16), ("C", 18)]
    assert Drop("Vitality", "Uncommon", 10.0) in hydron.rotations[0].drops


def test_mission_without_rotations_and_sorted_by_chance() -> None:
    elion = parse_mission_rewards(SAMPLE).find("Elion (Mercury)")
    assert elion is not None
    assert [r.name for r in elion.rotations] == [""]
    chances = [d.chance for d in elion.rotations[0].drops]
    assert len(chances) == 15
    assert chances == sorted(chances, reverse=True)


def test_find_ignores_case_and_accepts_unique_node_name() -> None:
    table = parse_mission_rewards(SAMPLE)
    assert table.find("hydron").label == "Hydron (Sedna)"
    assert table.find("  HYDRON   (sedna) ").label == "Hydron (Sedna)"
    assert table.find("Nao Existe") is None


def test_ambiguous_node_name_needs_planet() -> None:
    table = parse_mission_rewards(SAMPLE)
    assert table.find("Cephalon Capture") is None
    assert table.find("Cephalon Capture (Neptune)").planet == "Neptune"


def test_labels_are_sorted() -> None:
    assert parse_mission_rewards(SAMPLE).labels() == [
        "Cephalon Capture (Neptune)",
        "Cephalon Capture (Saturn)",
        "Elion (Mercury)",
        "Hydron (Sedna)",
    ]


def test_malformed_mission_is_skipped() -> None:
    data = json.loads(SAMPLE)
    data["missionRewards"]["Sedna"]["Quebrada"] = {"gameMode": "X"}
    data["missionRewards"]["Sedna"]["Pior"] = "oops"
    table = parse_mission_rewards(json.dumps(data).encode())
    assert len(table.missions) == 4


@pytest.mark.parametrize("body", [b"<html>", b"{}", b'{"missionRewards": []}', b'{"missionRewards": {}}'])
def test_unusable_table_is_an_error(body: bytes) -> None:
    with pytest.raises(DropDataError):
        parse_mission_rewards(body)


def test_first_load_downloads_and_writes_cache(tmp_path: Path) -> None:
    fetch = FakeFetch({INFO_URL: INFO, DATA_URL: SAMPLE})
    result = DropTableLoader(tmp_path / "cache", fetch).load()
    assert result.note == ""
    assert result.table.find("Hydron") is not None
    assert fetch.calls == [INFO_URL, DATA_URL]
    assert (tmp_path / "cache" / "missionRewards.json").read_bytes() == SAMPLE
    assert (tmp_path / "cache" / "missionRewards.hash").read_text() == HASH


def test_fresh_cache_skips_the_big_download(tmp_path: Path) -> None:
    DropTableLoader(tmp_path, FakeFetch({INFO_URL: INFO, DATA_URL: SAMPLE})).load()
    fetch = FakeFetch({INFO_URL: INFO})
    result = DropTableLoader(tmp_path, fetch).load()
    assert result.note == ""
    assert result.table.find("Hydron") is not None
    assert fetch.calls == [INFO_URL]


def test_changed_hash_downloads_again(tmp_path: Path) -> None:
    DropTableLoader(tmp_path, FakeFetch({INFO_URL: INFO, DATA_URL: SAMPLE})).load()
    fetch = FakeFetch({INFO_URL: b'{"hash":"novo"}', DATA_URL: SAMPLE})
    DropTableLoader(tmp_path, fetch).load()
    assert fetch.calls == [INFO_URL, DATA_URL]
    assert (tmp_path / "missionRewards.hash").read_text() == "novo"


def test_offline_uses_cache_with_note(tmp_path: Path) -> None:
    DropTableLoader(tmp_path, FakeFetch({INFO_URL: INFO, DATA_URL: SAMPLE})).load()
    result = DropTableLoader(tmp_path, FakeFetch({INFO_URL: HttpError("sem conexão")})).load()
    assert result.table.find("Hydron") is not None
    assert result.note == "drops do cache (sem conexão)"


def test_offline_without_cache_reports_short_error(tmp_path: Path) -> None:
    result = DropTableLoader(tmp_path, FakeFetch({INFO_URL: HttpError("tempo esgotado")})).load()
    assert result.table is None
    assert result.note == "sem tabela de drops (tempo esgotado)"


def test_bad_download_keeps_old_cache(tmp_path: Path) -> None:
    DropTableLoader(tmp_path, FakeFetch({INFO_URL: INFO, DATA_URL: SAMPLE})).load()
    fetch = FakeFetch({INFO_URL: b'{"hash":"novo"}', DATA_URL: b"<html>erro</html>"})
    result = DropTableLoader(tmp_path, fetch).load()
    assert result.table.find("Hydron") is not None
    assert result.note == "drops do cache (tabela de drops inesperada)"
    assert (tmp_path / "missionRewards.json").read_bytes() == SAMPLE


def test_bad_info_and_no_cache(tmp_path: Path) -> None:
    result = DropTableLoader(tmp_path, FakeFetch({INFO_URL: b"[]"})).load()
    assert result.table is None
    assert result.note == "sem tabela de drops (resposta inesperada)"
