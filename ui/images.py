"""Imagens de itens para a interface: pede ao core e guarda as que chegaram.

A interface não usa rede nem espera: pixmap() devolve o que já tem e, se ainda
não tem, emite `wanted`; quando a imagem fica pronta no disco, sai `changed`.
"""

from __future__ import annotations

from PySide6.QtCore import QObject, Qt, Signal, Slot
from PySide6.QtGui import QImage


class ImageStore(QObject):
    wanted = Signal(str)  # chave (core/item_images.py)
    changed = Signal(str)

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._images: dict[str, QImage] = {}
        self._asked: set[str] = set()

    @Slot(str, str)
    def add(self, key: str, path: str) -> None:
        image = QImage(path)
        if image.isNull():
            return
        # Os originais têm 512 px; nenhuma tela mostra mais que isto.
        self._images[key] = image.scaled(
            400, 400, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation
        )
        self.changed.emit(key)

    def get(self, key: str) -> QImage | None:
        if not key:
            return None
        image = self._images.get(key)
        if image is None and key not in self._asked:
            self._asked.add(key)
            self.wanted.emit(key)
        return image
