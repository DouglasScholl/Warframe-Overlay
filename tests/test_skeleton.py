"""Garante que os stubs do core importam."""

import importlib

import pytest

MODULES = [
    "core.screen",
    "core.ocr",
    "core.eelog",
    "core.riven",
    "core.market",
    "core.worldstate",
    "core.drops",
    "core.game_window",
    "core.http",
]


@pytest.mark.parametrize("name", MODULES)
def test_module_imports(name: str) -> None:
    importlib.import_module(name)
