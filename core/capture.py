"""Captura de tela passiva (mss). Só lê pixels do monitor."""

from __future__ import annotations

from dataclasses import dataclass

from config import Region


@dataclass(frozen=True)
class Frame:
    """Imagem capturada de uma região, em BGRA."""

    width: int
    height: int
    bgra: bytes


class ScreenCapture:
    """Captura regiões da tela definidas em frações (0 a 1)."""

    def grab(self, region: Region) -> Frame:
        """Captura a região e devolve o frame."""
        raise NotImplementedError

    def has_changed(self, name: str, frame: Frame) -> bool:
        """Diz se a região mudou desde a última leitura, para não reprocessar."""
        raise NotImplementedError
