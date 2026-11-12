"""Avaliador de roll de riven: tela (captura + OCR) -> nota contra os ranges.

Os campos do riven e o layout do card dependem de prints reais.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class RivenGrade:
    """Resultado da avaliação. Campos a definir com amostras reais."""

    summary: str


class RivenEvaluator:
    """Detecta um riven no texto lido e avalia o roll."""

    def detect(self, lines: list[str]) -> bool:
        """Diz se o texto lido da tela é de um card de riven."""
        raise NotImplementedError

    def evaluate(self, lines: list[str]) -> RivenGrade:
        """Avalia o roll contra os ranges conhecidos."""
        raise NotImplementedError
