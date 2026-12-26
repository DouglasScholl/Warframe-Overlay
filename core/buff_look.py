"""Saber se dois recortes do HUD são o mesmo ícone, pelo desenho.

O jogo muda os ícones de lugar e de linha o tempo todo, e só escreve o nome quando
o buff entra. Para um buff sem prazo, o desenho é a única coisa que diz que ele
continua ali depois que a fila se reorganiza.

O que se guarda é o ciano em volta do ícone (ou o vermelho, se é um debuff), de tamanho fixo, e a comparação
aceita alguns pixels de folga. Recortar no contorno do desenho não serve: com
cenário claro atrás a cor só acha parte dos traços, o recorte muda de tamanho e o
desenho sai esticado. Medido com oito ícones reais sobre quatro cenários reais
(2026-12-25), 240 vezes cada:

- mesmo ícone: 0,63 ou mais em 99% das vezes (Molt Augmented: 0,75);
- ícones diferentes: 0,55 no máximo.

Sem montagem, em três prints reais da mesma conta: 0,94 a 0,98 e 0,61 no máximo.
Pelo contorno, o Molt Augmented não se reconhecia em 20% das vezes.
"""

from __future__ import annotations

import numpy as np

from core.screen import Image

HALF_W, HALF_H = 26, 24  # px de 1440x900 guardados para cada lado do centro
SLACK_X, SLACK_Y = 8, 6  # folga: o HUD balança e o centro achado varia
SAME = 0.65  # daqui para cima é o mesmo ícone que estava na tela
SURE = 0.75  # e daqui para cima, o de um buff que já tinha acabado: há arcanos quase iguais
BELOW_BADGE = HALF_H - 2  # o selo cobre o desenho até aqui
BADGE_LEFT, BADGE_BOTTOM = 4, 3  # px do centro até onde o selo começa e acaba (à direita vai até a borda)
BADGE_PENALTY = 0.1  # só com a parte de baixo, ícones diferentes chegam a 0,70
MAX_INK = 160  # brilho do cenário não pesa mais que o traço do ícone
MIN_INK, MIN_PIXELS = 50, 40  # menos traço que isso não é um desenho
MAX_FILL = 0.75  # vermelho em mais que isso do lugar do ícone é o cenário


def red_ink(image: Image) -> np.ndarray:
    """O vermelho dos debuffs (azul e verde iguais, visto em 2026-12-25). Terra e fogo têm mais verde que azul."""
    part = image.astype(np.float32)
    blue, green, red = part[:, :, 0], part[:, :, 1], part[:, :, 2]
    return np.clip(red - np.maximum(blue, green) - np.abs(green - blue), 0, MAX_INK)


def is_red(color: tuple[int, int, int]) -> bool:
    """Esta cor (azul, verde, vermelho) é a dos debuffs?"""
    return bool(red_ink(np.array([[color]], np.uint8))[0, 0] > MIN_INK)


def portrait(image: Image, x: float, y: float) -> np.ndarray | None:
    """Desenho em volta de (x, y) na imagem em 1440x900; None = nada em ciano nem em vermelho ali.

    O de um debuff vem negativo: assim ele nunca se parece com o de um buff de mesma forma.
    """
    left, top = round(x) - HALF_W, round(y) - HALF_H
    height, width = image.shape[:2]
    x0, y0, x1, y1 = max(0, left), max(0, top), min(width, left + 2 * HALF_W), min(height, top + 2 * HALF_H)
    if x1 <= x0 or y1 <= y0:
        return None
    part = image[y0:y1, x0:x1].astype(np.float32)
    cyan = np.clip(np.minimum(part[:, :, 0], part[:, :, 1]) - part[:, :, 2], 0, MAX_INK)
    for ink, most in ((cyan, 1.0), (-red_ink(part), MAX_FILL)):
        look = np.zeros((2 * HALF_H, 2 * HALF_W), np.float32)
        look[y0 - top : y1 - top, x0 - left : x1 - left] = ink
        inner = np.abs(look[SLACK_Y:-SLACK_Y, SLACK_X:-SLACK_X])
        if MIN_PIXELS <= np.count_nonzero(inner > MIN_INK) <= most * inner.size:
            return look
    return None


def is_debuff(look: np.ndarray | None) -> bool:
    """O desenho guardado é vermelho?"""
    return look is not None and float(look.sum()) < 0


def likeness(known: np.ndarray | None, seen: np.ndarray | None, badge: bool = False) -> float:
    """Quanto o desenho visto é o conhecido (SAME ou mais: é ele). badge: um dos dois tem selo em cima."""
    import cv2

    if known is None or seen is None:
        return 0.0
    top = BELOW_BADGE if badge else SLACK_Y
    inner = known[top:-SLACK_Y, SLACK_X:-SLACK_X]
    if np.ptp(inner) < MIN_INK:
        return 0.0
    score = float(cv2.matchTemplate(seen[top - SLACK_Y :], inner, cv2.TM_CCOEFF_NORMED).max())
    return score - BADGE_PENALTY if badge else score


def covered_likeness(known: np.ndarray, seen: np.ndarray) -> float:
    """Semelhança só do que o selo não tapa: o canto de cima, à direita, não conta.

    Mais exigente que likeness(badge=True), que descarta também o canto da esquerda. Em sete
    prints reais (2026-12-25): iguais, 0,90 ou mais; diferentes, 0,80 no máximo, fora dois
    trevos que o jogo desenha quase iguais (0,88).
    """
    import cv2

    inner = known[SLACK_Y:-SLACK_Y, SLACK_X:-SLACK_X]
    mask = np.ones_like(inner)
    mask[: HALF_H - SLACK_Y - BADGE_BOTTOM + 1, HALF_W - SLACK_X - BADGE_LEFT :] = 0
    if np.ptp(inner * mask) < MIN_INK:
        return 0.0
    scores = cv2.matchTemplate(seen, inner, cv2.TM_CCOEFF_NORMED, mask=mask)
    scores = scores[np.isfinite(scores)]  # sem nenhum traço embaixo da máscara, a conta divide por zero
    return float(scores.max()) if scores.size else 0.0
