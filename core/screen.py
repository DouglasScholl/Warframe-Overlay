"""Captura de tela passiva com mss. Só lê pixels; nada é enviado ao jogo.

As regiões são frações (0 a 1) de um retângulo de referência em pixels nativos:
a área cliente da janela do jogo ou, na falta dela, um monitor.
"""

from __future__ import annotations

import hashlib

import mss
import numpy as np

from config import Region
from core.game_window import Rect

Image = np.ndarray  # altura x largura x 3, BGR, uint8


def region_to_pixels(region: Region, bounds: Rect) -> Rect:
    """Converte a região em frações para pixels absolutos dentro de bounds."""
    return Rect(
        bounds.left + round(region.x * bounds.width),
        bounds.top + round(region.y * bounds.height),
        max(1, round(region.w * bounds.width)),
        max(1, round(region.h * bounds.height)),
    )


def image_hash(image: Image) -> bytes:
    """Hash do conteúdo da imagem (forma + pixels)."""
    digest = hashlib.blake2b(digest_size=16)
    digest.update(repr(image.shape).encode())
    digest.update(np.ascontiguousarray(image).tobytes())
    return digest.digest()


class ChangeDetector:
    """Diz se uma região mudou desde a última leitura, para não reprocessar."""

    def __init__(self) -> None:
        self._last: dict[str, bytes] = {}

    def changed(self, name: str, image: Image) -> bool:
        current = image_hash(image)
        if self._last.get(name) == current:
            return False
        self._last[name] = current
        return True

    def forget(self, name: str) -> None:
        """Força o reprocessamento da região na próxima leitura."""
        self._last.pop(name, None)


class ScreenGrabber:
    """Captura regiões da tela.

    O mss deve ser usado na mesma thread em que foi criado: crie o
    ScreenGrabber dentro da thread que vai capturar.
    """

    def __init__(self) -> None:
        # mss.MSS substitui mss.mss nas versões novas; aceita as duas.
        self._sct = mss.MSS() if hasattr(mss, "MSS") else mss.mss()

    def monitor_rect(self, monitor: int = 1) -> Rect:
        """Retângulo de um monitor (1 = principal) em pixels nativos."""
        mon = self._sct.monitors[monitor]
        return Rect(mon["left"], mon["top"], mon["width"], mon["height"])

    def capture_region(self, region: Region, bounds: Rect | None = None) -> Image:
        """Captura a região (em frações de bounds) e devolve a imagem BGR.

        Sem bounds, usa o monitor principal.
        """
        area = region_to_pixels(region, bounds or self.monitor_rect())
        shot = self._sct.grab(
            {"left": area.left, "top": area.top, "width": area.width, "height": area.height}
        )
        return np.asarray(shot)[:, :, :3].copy()

    def close(self) -> None:
        self._sct.close()

    def __enter__(self) -> ScreenGrabber:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()


def capture_region(region: Region, bounds: Rect | None = None) -> Image:
    """Captura única de uma região. Para leituras repetidas, use ScreenGrabber."""
    with ScreenGrabber() as grabber:
        return grabber.capture_region(region, bounds)
