"""Acha a fileira de buffs sozinho: onde ela está e de que tamanho é o HUD.

A distância entre os ícones do jogador é sempre a mesma no HUD, então ela diz o
tamanho dele. Nos prints reais de 1440x900 e 1920x1200 a medida saiu com 1 a 2% de
erro, mesmo partindo de um palpite 20% menor ou 40% maior. Por isso a caixa da
calibração só diz onde olhar: nem a altura dela, nem uma caixa no lugar errado,
desligam a leitura.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from config import Region
from core.buff_hud import HudReading, Row, find_icons, find_rows, read_hud, row_offset, to_reference
from core.calibration import BASE_HEIGHT, BuffLayout
from core.game_window import Rect
from core.hud_color import Color
from core.ocr import LineReader
from core.screen import Image

PITCH = 43  # px de 1440x900 entre dois ícones do jogador
PITCH_SLACK = 0.08  # diferença que ainda é a perspectiva do HUD e o desenho dos ícones
# Distância entre ícones / distância do ícone ao número: 1,9 a 2,1 no jogador, qualquer que
# seja o tamanho do HUD. No companheiro o número fica colado: 2,4 ou mais.
MIN_RATIO, MAX_RATIO = 1.7, 2.25
GUESSES = (1.0, 0.72, 1.4)  # tamanhos testados, em relação ao normal da tela
ENOUGH = 3  # ícones no tamanho normal: não precisa testar os outros

Capture = Callable[[Region], Image]


@dataclass(frozen=True, eq=False)
class Sight:
    """Uma leitura da fileira e com que área e escala ela foi feita."""

    layout: BuffLayout
    image: Image
    scale: float
    reading: HudReading

    @property
    def read(self) -> int:
        """Ícones com número lido."""
        return sum(slot.drawing is not None and bool(slot.value) for slot in self.reading.slots)

    @property
    def sure(self) -> bool:
        """A distância entre os ícones confirma a escala usada."""
        return self.read > 1 and any(
            len(row.icons) > 1 and abs(row.pitch / PITCH - 1) <= PITCH_SLACK for row in self.reading.rows
        )


def look(
    capture: Capture, engine: LineReader, game: Rect, layout: BuffLayout, color: Color | None = None
) -> Sight:
    image, scale = capture(layout.region(game)), layout.scale(game)
    return Sight(layout, image, scale, read_hud(engine, image, scale, color))


def _is_player(row: Row, offset: float | None) -> bool:
    return len(row.icons) > 1 and offset is not None and MIN_RATIO <= row.pitch / offset <= MAX_RATIO


def measure_scale(image: Image, normal: float) -> float | None:
    """Tamanho do HUD pela maior fileira do jogador na imagem; None = nenhuma com 2 ícones.

    normal: o tamanho esperado para a tela. Só vale para o HUD ciano: com outra cor
    aprendida, continua valendo o tamanho normal ou o da caixa.
    """
    best: tuple[int, float] | None = None
    for guess in GUESSES:
        scale = normal * guess
        reference = to_reference(image, scale)
        for row in find_rows(find_icons(reference)):
            if _is_player(row, row_offset(reference, row)) and (best is None or len(row.icons) > best[0]):
                best = len(row.icons), scale * row.pitch / PITCH
        if best is not None and best[0] >= ENOUGH:
            break
    if best is None:
        return None
    return normal if abs(best[1] / normal - 1) <= PITCH_SLACK else best[1]


def search(capture: Capture, engine: LineReader, game: Rect, seen: Sight, color: Color | None = None) -> Sight:
    """Procura a fileira na caixa e, se não der, na área padrão. Devolve a melhor leitura."""
    for box in dict.fromkeys((seen.layout.box, BuffLayout().box)):
        layout = BuffLayout(box)
        scale = measure_scale(capture(layout.search_area(game)), game.height / BASE_HEIGHT)
        if scale is None:
            continue
        found = look(capture, engine, game, BuffLayout(box, scale), color)
        if found.sure and found.read >= seen.read:
            return found
    return seen
