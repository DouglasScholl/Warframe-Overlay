"""Garante que o esqueleto importa e que o ponto de entrada roda."""

import importlib

import pytest

import main

MODULES = [
    "core.capture",
    "core.ocr",
    "core.eelog",
    "core.riven",
    "core.market",
    "core.worldstate",
    "core.drops",
    "ui.overlay",
    "ui.panels",
]


@pytest.mark.parametrize("name", MODULES)
def test_module_imports(name: str) -> None:
    importlib.import_module(name)


def test_main_runs() -> None:
    assert main.main() == 0
