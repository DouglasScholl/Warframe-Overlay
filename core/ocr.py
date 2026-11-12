"""OCR local (RapidOCR; Tesseract como alternativa). Nada sai da máquina."""

from __future__ import annotations

from core.capture import Frame


class OcrEngine:
    """Extrai texto em inglês de um frame."""

    def read_lines(self, frame: Frame) -> list[str]:
        """Devolve as linhas de texto encontradas, de cima para baixo."""
        raise NotImplementedError
