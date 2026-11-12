from pathlib import Path

import pytest

from core.http import HttpError
from core.resources import (
    ITEMS_URL,
    ResourceDataError,
    ResourcesLoader,
    parse_resources,
    split_mission,
)

# Recorte real de api.warframestat.us/items (2026-11-12): nome e descrição.
SAMPLE = (Path(__file__).parent / "fixtures" / "item_descriptions_sample.json").read_bytes()


def test_resources_by_planet_from_real_descriptions() -> None:
    resources = parse_resources(SAMPLE)
    assert resources.for_place("Lua") == [
        "Copernics",
        "Detonite Ampule",
        "Ferrite",
        "Neurodes",
        "Oxium",
        "Rubedo",
    ]
    assert "Salvage" in resources.for_place("Mars")
    assert resources.for_place("Mars").count("Salvage") == 1  # sem repetição
    assert "Oxium" in resources.for_place("jupiter")


def test_the_void_and_node_specific_places() -> None:
    resources = parse_resources(SAMPLE)
    assert "Ferrite" in resources.for_place("Void")  # "and the Void" na descrição
    assert resources.for_place("Yuvarium") == ["Lua Thrax Plasm"]
    assert resources.for_place("Planeta Inexistente") == []


def test_split_mission() -> None:
    assert split_mission("Yuvarium (Lua)") == ("Yuvarium", "Lua")
    assert split_mission("Plains of Eidolon (Earth)") == ("Plains of Eidolon", "Earth")
    assert split_mission("sem planeta") is None


@pytest.mark.parametrize("body", [b"<html>", b"{}", b"[]", b'[{"name": "X", "description": "nada"}]'])
def test_unusable_data_is_an_error(body: bytes) -> None:
    with pytest.raises(ResourceDataError):
        parse_resources(body)


def test_loader_caches_for_a_week_and_survives_offline(tmp_path: Path) -> None:
    calls: list[str] = []

    def fetch(url: str, timeout: float) -> bytes:
        calls.append(url)
        return SAMPLE

    assert ResourcesLoader(tmp_path, fetch).load().resources.for_place("Lua")
    assert ResourcesLoader(tmp_path, fetch).load().note == ""
    assert calls == [ITEMS_URL]

    def offline(url: str, timeout: float) -> bytes:
        raise HttpError("sem conexão")

    stale = ResourcesLoader(tmp_path, offline, now=lambda: 9e12).load()
    assert stale.resources.for_place("Lua") and stale.note == "recursos do cache (sem conexão)"
    empty = ResourcesLoader(tmp_path / "vazio", offline).load()
    assert empty.resources is None and empty.note == "sem lista de recursos (sem conexão)"
