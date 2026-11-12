"""Janela do overlay: transparente, sempre no topo e click-through.

Será um QWidget do PySide6. Nunca recebe nem envia input ao jogo.
"""

from __future__ import annotations

from ui.panels import Panel


class OverlayWindow:
    """Janela que hospeda os painéis dos módulos."""

    def add_panel(self, panel: Panel) -> None:
        """Adiciona um painel à janela."""
        raise NotImplementedError

    def show(self) -> None:
        """Exibe o overlay sobre o jogo (borderless ou windowed)."""
        raise NotImplementedError
