"""Configuração do WF Overlay.

Regiões de tela são frações (0 a 1) da janela do jogo, calibradas em 1440x900
(16:10). Outras resoluções ficam como não verificadas. Aqui não há lógica de negócio.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from core.eelog import compile_mission_pattern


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
    # PENDENTE: calibrar com prints reais em 1440x900.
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
    game_window_title: título exato da janela do jogo, usado só para saber
        onde ela está (posição e tamanho).
    window_poll_ms: intervalo entre consultas da posição da janela do jogo.
    hover_box: tamanho (largura, altura), em fração da janela do jogo, da área
        lida ao redor do cursor para achar o nome do item. Valor provisório,
        a calibrar com prints reais.
    eelog_path: caminho do EE.log; None usa %LocalAppData%\\Warframe\\EE.log.
    eelog_mission_pattern: regex que identifica a missão atual em uma linha do
        EE.log, com o grupo nomeado (?P<mission>...). NÃO INVENTAR: fica None
        até ser calibrada com um trecho real do log. Com None, o log nem é
        lido e a missão é escolhida manualmente pelo ícone da bandeja.
    """

    reads_per_second: float = 2.0
    regions: dict[str, Region] = field(default_factory=_default_regions)
    game_window_title: str = "Warframe"
    window_poll_ms: int = 500
    hover_box: tuple[float, float] = (0.30, 0.20)
    eelog_path: Path | None = None
    eelog_mission_pattern: str | None = None

    def __post_init__(self) -> None:
        if not MIN_READS_PER_SECOND <= self.reads_per_second <= MAX_READS_PER_SECOND:
            raise ValueError("reads_per_second deve ficar entre 2 e 3")
        if not self.game_window_title:
            raise ValueError("game_window_title não pode ser vazio")
        if self.window_poll_ms < 100:
            raise ValueError("window_poll_ms deve ser >= 100")
        if not all(0 < value <= 1 for value in self.hover_box):
            raise ValueError("hover_box deve ter frações entre 0 e 1")
        if self.eelog_mission_pattern is not None:
            compile_mission_pattern(self.eelog_mission_pattern)


DEFAULT_CONFIG = Config()
