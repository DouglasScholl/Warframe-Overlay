from pathlib import Path

import pytest

from core.codex import CodexIndex, IndexEntry
from core.http import HttpError
from core.item_images import MAX_FAILURES, ItemImages, file_key, image_name, safe_name

PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 20
INDEX = CodexIndex([
    IndexEntry("Ash Prime", "Warframes", "Ash Prime", "AshPrime.png"),
    IndexEntry("Ferrite", "Misc", "Ferrite", "ComponentFerrite.png"),
    IndexEntry("Hydron (Sedna)", "Node", "Hydron"),
])


def test_name_comes_from_the_item_or_from_the_part() -> None:
    assert image_name("Ferrite", INDEX) == "ComponentFerrite.png"
    assert image_name("Ash Prime Set", INDEX) == "AshPrime.png"  # item do market
    assert image_name(file_key("Barrel.png"), None) == "Barrel.png"
    assert image_name("Não existe", INDEX) == image_name("Hydron (Sedna)", INDEX) == image_name("X", None) == ""


@pytest.mark.parametrize("name", ["../a.png", "a/b.png", "a\\b.png", "C:a.png", ".png", "a.exe", "", "a\n.png"])
def test_names_that_are_not_a_plain_image_are_refused(name: str) -> None:
    assert not safe_name(name)


def make(tmp_path: Path, answer, ready=lambda key, path: None) -> tuple[ItemImages, list[str]]:
    urls: list[str] = []

    def fetch(url: str, timeout: float) -> bytes:
        urls.append(url)
        if isinstance(answer, Exception):
            raise answer
        return answer

    return ItemImages(tmp_path, lambda: INDEX, ready, fetch, pause=lambda s: None), urls


def test_downloads_once_and_then_uses_the_disk(tmp_path: Path) -> None:
    images, urls = make(tmp_path, PNG)
    path = images.find("Ferrite")
    assert path.read_bytes() == PNG and images.find("Ferrite") == path
    assert urls == ["https://cdn.warframestat.us/img/ComponentFerrite.png"]
    again, urls = make(tmp_path, PNG)
    assert again.find("Ferrite") == path and urls == []


def test_a_page_in_place_of_the_image_is_not_kept(tmp_path: Path) -> None:
    images, _ = make(tmp_path, b"<html>")
    assert images.find("Ferrite") is None
    assert not list(tmp_path.rglob("*.png*"))


def test_offline_stops_trying(tmp_path: Path) -> None:
    images, urls = make(tmp_path, HttpError("sem conexão"))
    for i in range(MAX_FAILURES + 3):
        assert images.find(file_key(f"a{i}.png")) is None
    assert len(urls) == MAX_FAILURES


def test_thread_answers_requests(tmp_path: Path) -> None:
    ready: list[tuple[str, str]] = []
    images, _ = make(tmp_path, PNG, lambda key, path: ready.append((key, path)))
    images.request("Ferrite")
    images.request("Não existe")
    images.stop()
    images.start()
    images.join(5)
    assert ready == [("Ferrite", str(tmp_path / "img" / "ComponentFerrite.png"))]
