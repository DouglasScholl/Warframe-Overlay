"""Configuração do WF Overlay.

Regiões de tela são frações (0 a 1) do monitor, com base em 1920x1080, para
funcionar em outras resoluções após calibração. Aqui não há lógica de negócio.
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class Region:
    """Retângulo da tela em frações: (x, y) é o canto superior esquerdo."""

    x: float
    y: float
    w: float
    h: float

    def __post_init__(self) -> None:
        if not (0 <= self.x < 1 and 0 <= self.y < 1):
            raise ValueError(f"origem fora da tela: {self}")
        if self.w <= 0 or self.h <= 0:
            raise ValueError(f"tamanho deve ser positivo: {self}")
        if self.x + self.w > 1 or self.y + self.h > 1:
            raise ValueError(f"região ultrapassa a tela: {self}")


FULL_SCREEN = Region(0.0, 0.0, 1.0, 1.0)

MIN_READS_PER_SECOND = 2.0
MAX_READS_PER_SECOND = 3.0


def _default_regions() -> dict[str, Region]:
    # PENDENTE: calibrar com prints reais em 1920x1080.
    # Até lá, cada região cobre a tela inteira (nenhum layout foi inventado).
    return {
        "riven": FULL_SCREEN,
        "item_hover": FULL_SCREEN,
    }


@dataclass(frozen=True)
class Config:
    """Parâmetros do overlay.

    reads_per_second: frequência de leitura da tela (2 a 3 por segundo).
    regions: nome da região -> retângulo em frações da tela.
    """

    reads_per_second: float = 2.0
    regions: dict[str, Region] = field(default_factory=_default_regions)

    def __post_init__(self) -> None:
        if not MIN_READS_PER_SECOND <= self.reads_per_second <= MAX_READS_PER_SECOND:
            raise ValueError("reads_per_second deve ficar entre 2 e 3")


DEFAULT_CONFIG = Config()
