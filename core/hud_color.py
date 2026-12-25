"""Cor do HUD: o jogo deixa trocar (Options > Accessibility > Customize HUD Colors).

O resto do leitor foi calibrado no ciano padrão. Aqui a cor em uso é aprendida
pelos próprios ícones, e a imagem é repintada: o que tem aquela cor vira o ciano
padrão sobre um fundo neutro. Assim as medidas dos prints reais continuam valendo.

Só leitura de tela; a cor aprendida fica na memória.
"""

from __future__ import annotations

from collections import deque

import numpy as np

from core.screen import Image

Color = tuple[int, int, int]  # azul, verde, vermelho, como na captura

CYAN = (230, 210, 60)
NEUTRAL = (45, 45, 45)
AROUND = 31  # px de 1440x900: vizinhança que diz o fundo; um ícone cobre menos da metade dela
MIN_CONTRAST = 60  # distância do traço ao fundo para dizer a cor dele
SAME = 45  # distância entre duas leituras da mesma cor
VOTES, READINGS = 3, 2  # ícones que precisam concordar, e em quantas leituras


def _background(image: Image, scale: float) -> np.ndarray:
    """O cenário atrás do HUD: o que é mais comum em volta de cada ponto."""
    import cv2

    return cv2.medianBlur(image, 2 * round(AROUND * scale / 2) + 1).astype(np.float32)


def recolor(image: Image, color: Color, scale: float) -> Image:
    """A mesma imagem com a cor do HUD trocada pelo ciano padrão e o resto apagado."""
    back = _background(image, scale)
    toward = np.float32(color) - back
    length = (toward**2).sum(axis=2) + 1
    moved = image.astype(np.float32) - back
    amount = (moved * toward).sum(axis=2) / length  # 0 = cenário, 1 = traço do ícone
    stray = np.linalg.norm(moved - amount[..., None] * toward, axis=2) / np.sqrt(length)
    amount = np.clip(amount - stray, 0, 1) * (length > MIN_CONTRAST**2)
    return (np.float32(NEUTRAL) + amount[..., None] * (np.float32(CYAN) - np.float32(NEUTRAL))).astype(np.uint8)


def drawing_color(cell: Image) -> Color | None:
    """Cor do traço de um ícone; None = nada se destaca do fundo."""
    if min(cell.shape[:2]) < 10:
        return None
    pixels = cell.astype(np.float32)
    edge = np.concatenate([pixels[0], pixels[-1], pixels[:, 0], pixels[:, -1]])
    contrast = np.linalg.norm(pixels - np.median(edge, axis=0), axis=2)
    peak = float(np.percentile(contrast, 97))
    if peak < MIN_CONTRAST:
        return None
    stroke = contrast > 0.6 * peak
    colored = stroke & (np.ptp(pixels, axis=2) > MIN_CONTRAST)
    if 4 * colored.sum() >= stroke.sum():  # o branco é o selo por cima ("55%"), não o desenho
        stroke = colored
    strongest = contrast >= np.percentile(contrast[stroke], 60)
    b, g, r = np.median(pixels[stroke & strongest], axis=0)
    return round(float(b)), round(float(g)), round(float(r))


class ColorLearner:
    """Cor em que vários ícones, de mais de uma leitura, concordam."""

    def __init__(self) -> None:
        self.color: Color | None = None
        self._seen: deque[tuple[int, Color]] = deque(maxlen=12)
        self._reading = 0

    def observe(self, colors: list[Color]) -> None:
        """Cores dos ícones de uma leitura em que o ciano padrão não achou nada."""
        self._reading += 1
        self._seen.extend((self._reading, color) for color in colors)
        for _, center in reversed(self._seen):
            near = [(n, c) for n, c in self._seen if np.linalg.norm(np.subtract(c, center)) <= SAME]
            if len(near) >= VOTES and len({n for n, _ in near}) >= READINGS:
                b, g, r = np.mean([c for _, c in near], axis=0)
                self.color = round(float(b)), round(float(g)), round(float(r))
                return
