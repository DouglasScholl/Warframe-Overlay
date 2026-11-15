"""Reconhecimento do ícone do buff pelas imagens do WFCD (warframe-items).

O ícone que o HUD mostra para um arcano ou uma habilidade é o mesmo desenho da
imagem do item no WFCD (branco ou ciano sobre fundo transparente). Cada imagem
vira uma "impressão" pequena (24x24, normalizada) gerada por
tools/build_buff_catalog.py e guardada em core/data/buff_icons.npz; durante o
jogo o ícone recortado do HUD é comparado com elas, sem rede.

Medido nos prints reais 23 e 24 (1440x900) contra 552 imagens: Roar, Molt
Augmented (2x) e Arcane Battery (2x) ficaram em 1º lugar, com 0,65 a 0,93 de
semelhança e folga de 0,04 a 0,24 para o 2º. Mods e focus não têm o desenho do
HUD no WFCD: esses continuam só pelo nome.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import numpy as np

from core.screen import Image

ICONS_FILE = Path(__file__).parent / "data" / "buff_icons.npz"
PRINT_PX = 24
ICON_BAND = 0.6  # parte de cima da fileira: desenho do ícone, sem o número de baixo
MIN_SCORE = 0.6  # abaixo disso não é nenhum ícone conhecido
MIN_MARGIN = 0.03  # folga mínima para o 2º colocado; menos que isso é ambíguo


def _normalize(intensity: np.ndarray) -> np.ndarray | None:
    """Recorta o desenho, centraliza num quadrado, reduz a 24x24, suaviza e normaliza."""
    import cv2

    peak = float(intensity.max()) if intensity.size else 0.0
    if peak <= 0:
        return None
    ys, xs = np.nonzero(intensity > 0.25 * peak)
    shape = intensity[ys.min() : ys.max() + 1, xs.min() : xs.max() + 1].astype(np.float32)
    h, w = shape.shape
    side = max(h, w)
    square = np.zeros((side, side), np.float32)
    square[(side - h) // 2 : (side - h) // 2 + h, (side - w) // 2 : (side - w) // 2 + w] = shape
    small = cv2.resize(square, (PRINT_PX, PRINT_PX), interpolation=cv2.INTER_AREA)
    small = cv2.GaussianBlur(small, (5, 5), 0).ravel()
    small -= small.mean()
    norm = float(np.linalg.norm(small))
    return small / norm if norm else None


def reference_print(rgba: np.ndarray) -> np.ndarray | None:
    """Impressão de uma imagem do WFCD (RGBA): brilho do desenho vezes a transparência."""
    data = rgba.astype(np.float32) / 255
    return _normalize(data[:, :, :3].max(axis=2) * data[:, :, 3])


def hud_print(row: Image, slot: tuple[int, int]) -> np.ndarray | None:
    """Impressão do ícone na fileira do HUD (BGR): só o ciano, que o cenário quase não tem."""
    x0, x1 = max(0, slot[0] - 3), min(row.shape[1], slot[1] + 3)
    band = row[: max(1, round(row.shape[0] * ICON_BAND)), x0:x1].astype(np.float32)
    cyan = np.clip(np.minimum(band[:, :, 0], band[:, :, 1]) - band[:, :, 2], 0, None)
    return _normalize(cyan)


@dataclass(frozen=True)
class Guess:
    name: str
    score: float
    margin: float  # para o 2º colocado

    @property
    def sure(self) -> bool:
        return self.score >= MIN_SCORE and self.margin >= MIN_MARGIN


class IconBank:
    """Impressões por nome. `only` limita aos buffs cadastrados (chaves normalizadas)."""

    def __init__(self, names: list[str], prints: np.ndarray) -> None:
        self.names = list(names)
        self.prints = prints.astype(np.float32).reshape(len(self.names), -1) if self.names else np.zeros((0, PRINT_PX * PRINT_PX), np.float32)

    def __len__(self) -> int:
        return len(self.names)

    def only(self, keep) -> IconBank:
        rows = [i for i, name in enumerate(self.names) if keep(name)]
        return IconBank([self.names[i] for i in rows], self.prints[rows])

    def guess(self, sample: np.ndarray | None) -> Guess | None:
        if sample is None or not self.names:
            return None
        scores = self.prints @ sample
        order = np.argsort(scores)[::-1]
        best = float(scores[order[0]])
        second = float(scores[order[1]]) if len(order) > 1 else -1.0
        return Guess(self.names[int(order[0])], best, best - second)


def save_bank(path: Path, names: list[str], prints: list[np.ndarray]) -> None:
    """Grava em int8 (cabe ~550 ícones em ~320 KB)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    matrix = np.stack(prints) if prints else np.zeros((0, PRINT_PX * PRINT_PX), np.float32)
    np.savez_compressed(path, names=np.array(names), prints=np.round(matrix * 127 / max(1e-6, float(np.abs(matrix).max()) if matrix.size else 1)).astype(np.int8))


def load_bank(path: Path = ICONS_FILE) -> IconBank:
    try:
        with np.load(path) as data:
            names = [str(n) for n in data["names"]]
            prints = data["prints"].astype(np.float32)
    except (OSError, KeyError, ValueError):
        return IconBank([], np.zeros((0, PRINT_PX * PRINT_PX), np.float32))
    norms = np.linalg.norm(prints, axis=1, keepdims=True)
    return IconBank(names, prints / np.where(norms == 0, 1, norms))
