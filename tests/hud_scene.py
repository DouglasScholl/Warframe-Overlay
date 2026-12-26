"""HUD de mentira para os testes de buffs: ícones em ciano com o número embaixo.

As posições são as dos prints reais, em pixels de 1440x900, na área que o leitor
captura. Em vez de texto, cada número é uma mancha branca sobre um fundo com um
tom de vermelho próprio, e o Engine devolve o texto daquele tom.
"""

from __future__ import annotations

import cv2
import numpy as np

from core.game_window import Rect
from core.ocr import Preprocess, TextLine

CYAN = (230, 210, 60)
RED = (40, 40, 225)
YELLOW = (40, 190, 220)  # buffs do Tauron
BACK = (40, 45, 50)
WIDTH, HEIGHT = 640, 200
Y = 50  # centro dos ícones da primeira linha


def blank(w: int = WIDTH, h: int = HEIGHT) -> np.ndarray:
    image = np.zeros((h, w, 3), np.uint8)
    image[:] = BACK
    return image


def shape_of(kind: str) -> np.ndarray:
    """Desenho de 20x20 (True = traço)."""
    mask = np.zeros((20, 20), bool)
    if kind == "box":
        mask[:] = True
        mask[4:16, 4:16] = False
    elif kind == "cross":
        mask[8:12, :] = mask[:, 8:12] = True
    elif kind == "diag":
        for i in range(20):
            mask[i, i : i + 4] = True
    elif kind == "blob":  # não se parece com nenhum dos outros
        mask[0:5, 0:5] = mask[15:20, 0:5] = mask[7:13, 14:20] = mask[4:16, 2:4] = mask[9:11, 2:18] = True
    elif kind == "worn":  # a "box" com um cenário claro engolindo dois lados: o recorte muda de tamanho
        mask[:] = shape_of("box")
        mask[:, 13:] = mask[:4, :] = False
    elif kind == "grid":  # quadradinhos, como o ícone largo do Molt Augmented
        for top, left in ((0, 0), (0, 11), (11, 0), (11, 11)):
            mask[top : top + 9, left : left + 9] = True
            mask[top + 3 : top + 6, left + 3 : left + 6] = False
    elif kind == "faint":  # a "grid" quando a cor só pega parte dos traços
        mask[:] = shape_of("grid")
        mask[:6, :] = False
        mask[:, 18:] = False
    return mask


class Scene:
    """Imagem do HUD e o que está escrito em cada lugar dela."""

    def __init__(self, image: np.ndarray | None = None) -> None:
        self.image = blank() if image is None else image
        self.texts: dict[int, str] = {}
        self.names: dict[tuple[int, int, int], str] = {}  # cor do texto -> nome
        self.debuff_name = ""  # o nome escrito em vermelho

    def icon(self, x: float, y: float, kind: str, value: str = "", *, color=CYAN, gap: int = 22, half: int = 20) -> None:
        """Ícone com centro em (x, y) e o número `gap` px abaixo dele."""
        left, top = round(x) - 10, round(y) - 10
        self.image[top : top + 20, left : left + 20][shape_of(kind)] = color
        if value:
            tone = 100 + len(self.texts)
            self.texts[tone] = value
            cy = round(y) + gap
            self.image[cy - 9 : cy + 9, round(x) - half : round(x) + half, 2] = tone
            self.image[cy - 4 : cy + 4, left + 2 : left + 18] = 250

    def row(self, icons: list[tuple[float, str, str]], y: float = Y, slope: float = 0.0, **options) -> Scene:
        """icons: (x, desenho, número). slope: quanto a linha desce por px para a direita."""
        for x, kind, value in icons:
            self.icon(x, y + slope * (x - WIDTH), kind, value, **options)
        return self

    def write_name(self, text: str, x: float, y: float = Y, color=CYAN, *, last: bool = False, arrow: bool = True) -> None:
        """Nome do buff cujo ícone está em (x, y), como na gravação de 2026-12-25.

        Uma seta aponta o ícone. O texto fica centrado nela, menos o do último ícone da fila
        (last), que termina junto com ele. Vem na cor do ícone, e não em branco como os números.
        """
        tone = list(color)
        tone[tone.index(min(tone))] += 12 * len(self.names)  # diz ao Engine qual é qual
        self.names[tuple(tone)] = text
        if color == RED:
            self.debuff_name = text
        x, y = round(x), round(y)
        left = x - 36 if last else x - 20
        self.image[y + 46 : y + 54, left : left + 40] = tone
        if arrow:
            for dy, half in ((38, 0), (39, 1), (40, 2), (41, 2)):
                self.image[y + dy, x - half : x + half + 1] = tone


class Engine:
    """Lê a cena: o tom de vermelho da célula diz o número; a cor do bloco comprido, o nome."""

    settings = Preprocess()

    def __init__(self) -> None:
        self.scene = Scene()
        self.reads = 0
        self.text = ""

    def read_line(self, image: np.ndarray) -> tuple[str, float]:
        self.reads += 1
        if np.ptp(image, axis=2).max() == 0 and image.max() > 100:  # em cinza só vem o nome de um debuff
            return self.scene.debuff_name, 0.99
        return self.scene.texts.get(round(float(np.median(image[:, :, 2]))), ""), 0.99

    def read_text(self, image: np.ndarray) -> str:
        return self.text

    def read_preprocessed(self, image: np.ndarray) -> list[TextLine]:
        if image.ndim != 3 or not self.scene.names:
            return []
        count, _, stats, _ = cv2.connectedComponentsWithStats((image.max(axis=2) > 180).astype(np.uint8))
        lines = []
        for x, y, w, h, _ in stats[1:count].tolist():
            if w < 3.5 * h:
                continue  # seta, número ou ícone da linha de baixo
            seen = image[y + h // 2, x + w // 2].astype(int)
            tone = min(self.scene.names, key=lambda color: np.abs(seen - color).sum())
            lines.append(TextLine(self.scene.names[tone], 0.99 - len(lines) / 100, Rect(x, y, w, h)))
        return lines


def put(screen: np.ndarray, scene: Scene, left: float, top: float, scale: float) -> None:
    """Cola a cena na tela inteira, no tamanho dado (sem misturar os tons)."""
    size = (round(scene.image.shape[1] * scale), round(scene.image.shape[0] * scale))
    part = cv2.resize(scene.image, size, interpolation=cv2.INTER_NEAREST)
    x, y = round(left), round(top)
    cut = max(0, -y)
    part = part[cut : screen.shape[0] - y, : screen.shape[1] - x]
    screen[max(0, y) : max(0, y) + part.shape[0], x : x + part.shape[1]] = part
