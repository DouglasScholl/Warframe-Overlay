"""Nome que o jogo mostra para cada item, a partir do identificador interno.

A API às vezes deduz o nome pelo identificador, e ele sai errado: "Prime Epitaph
Sidearm Weapon" é a Epitaph Prime. O índice do WFCD, o mesmo do Codex, tem o par
certo.
"""

from __future__ import annotations

import threading
from collections.abc import Callable, Mapping

RETRY_SECONDS = 600.0


def ref_key(ref: str) -> str:
    """O mesmo item aparece com e sem "StoreItems" no caminho, conforme quem o oferece."""
    return ref.replace("/Lotus/StoreItems/", "/Lotus/", 1)


class ItemNames(threading.Thread):
    """Carrega os nomes uma vez, em segundo plano. Até lá, `current` fica vazio."""

    def __init__(
        self, load: Callable[[], Mapping[str, str]], wait: Callable[[float], object] | None = None
    ) -> None:
        super().__init__(name="wf-overlay-names", daemon=True)
        self.current: Mapping[str, str] = {}
        self._load = load
        self._stop_event = threading.Event()
        self._wait = wait or self._stop_event.wait

    def stop(self) -> None:
        self._stop_event.set()

    def run(self) -> None:
        while not self._stop_event.is_set():
            self.current = self._load()
            if self.current:
                return
            self._wait(RETRY_SECONDS)  # sem rede: tenta de novo mais tarde
