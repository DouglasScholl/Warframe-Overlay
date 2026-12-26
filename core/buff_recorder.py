"""Gravador de buffs: guarda o que o leitor viu numa missão, para repassar a leitura depois.

Um print mostra um instante, e os erros de nome e de tempo acontecem na passagem de
um para o outro. A gravação tem todos: cada leitura deixa a imagem da faixa dos buffs
(a mesma que o leitor já tinha capturado: gravar não captura nada a mais) e uma linha
em leitura.jsonl com o que foi entendido. tools/replay_buffs.py lê tudo de novo.

Só entra a faixa lida, sem os nomes do esquadrão. Fica na pasta do overlay e não sai
da máquina.
"""

from __future__ import annotations

import json
import logging
import shutil
import time
from collections.abc import Iterable
from pathlib import Path

import cv2

from core.calibration import BuffLayout
from core.game_window import Rect
from core.screen import Image

log = logging.getLogger(__name__)

RECORDINGS_FOLDER = "gravacoes"
NOTES_FILE = "leitura.jsonl"
SECONDS = 300.0  # para sozinho; em 1440x900 são uns 35 MB
# Sem reduzir a cor, que é por onde o leitor acha os ícones. Ainda assim, uns 6% dos números
# saem diferentes ao repassar; o que foi lido na hora está em leitura.jsonl, sem perda.
JPEG = (
    cv2.IMWRITE_JPEG_QUALITY, 95, cv2.IMWRITE_JPEG_SAMPLING_FACTOR, cv2.IMWRITE_JPEG_SAMPLING_FACTOR_444,
)


class BuffRecorder:
    """Uma gravação. A pasta só nasce na primeira leitura, e o tempo conta dali.

    known: arquivos que o leitor já tinha (cadastro, desenhos aprendidos), copiados junto.
    Erro de disco encerra a gravação, nunca a leitura.
    """

    def __init__(self, root: Path, known: Iterable[Path] = ()) -> None:
        self._root = root
        self._known = tuple(known)
        self.folder: Path | None = None
        self._started = self._last = 0.0
        self._images = 0
        self._problem = ""

    def frame(self, now: float, image: Image, layout: BuffLayout, calibrated: BuffLayout, game: Rect) -> None:
        """A imagem de uma leitura. layout: a área lida; calibrated: a que o jogador calibrou."""
        if self._problem:
            return
        try:
            if self.folder is None:
                self._start(now)
            ok, data = cv2.imencode(".jpg", image, JPEG)
            if not ok:
                raise OSError("imagem recusada")
            name = f"{self._images + 1:04}.jpg"
            (self.folder / name).write_bytes(data.tobytes())
            self._images += 1
        except OSError as exc:
            self._fail(exc)
            return
        region, box = layout.region(game), calibrated.box
        self.note(
            now, image=name, region=[region.x, region.y, region.w, region.h],
            game=[game.left, game.top, game.width, game.height],
            box=[box.x, box.y, box.w, box.h], measured=calibrated.measured,
        )

    def note(self, now: float, **data: object) -> None:
        """O que o leitor entendeu, ou o que aconteceu com ele. Antes da primeira imagem, nada."""
        if self.folder is None or self._problem:
            return
        self._last = now
        line = json.dumps({"t": round(now - self._started, 3), **data}, ensure_ascii=False)
        try:
            with (self.folder / NOTES_FILE).open("a", encoding="utf-8") as file:
                file.write(line + "\n")
        except OSError as exc:
            self._fail(exc)

    def over(self, now: float) -> bool:
        return bool(self._problem) or (self.folder is not None and now - self._started >= SECONDS)

    def summary(self) -> str:
        """Como terminou, para o aviso da bandeja."""
        size = 0.0
        try:
            if self.folder is not None and not self._problem:
                size = sum(file.stat().st_size for file in self.folder.iterdir()) / 1e6
        except OSError as exc:
            self._fail(exc)
        if self._problem:
            return f"Não foi possível gravar os buffs ({self._problem})."
        if self.folder is None:
            return "Nada foi gravado: a leitura de buffs só acontece em missão."
        minutes, seconds = divmod(round(self._last - self._started), 60)
        return f"Gravação salva: {f'{minutes}min ' if minutes else ''}{seconds}s, {size:.0f} MB."

    def _start(self, now: float) -> None:
        folder = self._root / time.strftime("%Y%m%d-%H%M%S")
        folder.mkdir(parents=True)
        for file in self._known:
            if file.is_file():
                shutil.copy(file, folder / file.name)
        self.folder, self._started, self._last = folder, now, now

    def _fail(self, exc: OSError) -> None:
        log.warning("gravação dos buffs interrompida: %s", exc)
        self._problem = exc.strerror or str(exc)


def read_recording(folder: Path) -> list[dict]:
    """As linhas de leitura.jsonl. A última pode ter ficado pela metade: sai."""
    notes = []
    for line in (folder / NOTES_FILE).read_text(encoding="utf-8").splitlines():
        try:
            notes.append(json.loads(line))
        except ValueError:
            break
    return notes
