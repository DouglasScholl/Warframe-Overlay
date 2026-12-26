"""Repassa uma gravação de buffs pelo leitor e compara com o que ele mostrou no jogo.

Uso:
    python tools/replay_buffs.py PASTA [--all]

PASTA é a criada por Gravar buffs, na bandeja. Mostra cada mudança no painel e marca
com "≠" onde o leitor de hoje entende diferente do que entendeu na hora. --all mostra
todas as leituras.
"""

from __future__ import annotations

import argparse
import shutil
import sys
import tempfile
from collections.abc import Callable, Iterator
from dataclasses import dataclass, fields, replace
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from config import Region  # noqa: E402
from core.buff_catalog import with_limits  # noqa: E402
from core.buff_memory import MEMORY_FILE, LookMemory  # noqa: E402
from core.buff_recorder import read_recording  # noqa: E402
from core.buffs import EFFECTS_FILE, BuffReader, BuffView, Registry, read_effects_table  # noqa: E402
from core.calibration import BuffLayout  # noqa: E402
from core.game_window import Rect  # noqa: E402
from core.nameless import NAMELESS_FILE, NamelessBuffs  # noqa: E402
from core.ocr import LineReader, OcrEngine  # noqa: E402
from core.screen import Image, region_to_pixels  # noqa: E402

CLOCK_SLACK = 1.5  # s
FIELDS = {field.name for field in fields(BuffView)}


@dataclass(frozen=True)
class Step:
    """Uma leitura. then: o que o painel mostrou no jogo (None = a leitura falhou); now: agora."""

    t: float
    image: str
    then: list[BuffView] | None
    now: list[BuffView]
    names: list[str]  # nomes lidos agora embaixo dos buffs


class Screen:
    """A tela do jogo, preta, só com a faixa gravada."""

    def __init__(self) -> None:
        self.image: Image = np.zeros((1, 1, 3), np.uint8)

    def show(self, image: Image, region: Region, game: Rect) -> None:
        self.image = np.zeros((game.height, game.width, 3), np.uint8)
        area = region_to_pixels(region, Rect(0, 0, game.width, game.height))
        part = self.image[area.top : area.top + image.shape[0], area.left : area.left + image.shape[1]]
        part[:] = image[: part.shape[0], : part.shape[1]]

    def capture_region(self, region: Region, bounds: Rect | None = None) -> Image:
        height, width = self.image.shape[:2]
        area = region_to_pixels(region, Rect(0, 0, width, height))
        return self.image[area.top : area.top + area.height, area.left : area.left + area.width].copy()

    def close(self) -> None:
        pass


class Names:
    """No lugar do gravador, ouve os nomes que o leitor leu."""

    def __init__(self) -> None:
        self.read: list[str] = []

    def frame(self, *args: object) -> None:
        self.read = []

    def note(self, now: float, **data: object) -> None:
        self.read += data.get("names", [])


def view_from(data: dict) -> BuffView:
    """O buff gravado, sem os campos que esta versão não conhece."""
    return BuffView(**{key: value for key, value in data.items() if key in FIELDS})


def replay(
    folder: Path, engine: LineReader, registry: Registry | None = None, before: Callable[[], None] = lambda: None,
) -> Iterator[Step]:
    """Lê a gravação de novo. before roda antes de cada leitura (nos testes, troca a cena)."""
    notes = read_recording(folder)
    if registry is None:
        registry = Registry(with_limits(read_effects_table(folder / EFFECTS_FILE)))
    with tempfile.TemporaryDirectory() as temp:  # o leitor aprende enquanto lê: não mexe na gravação
        known = Path(temp)
        for file in (MEMORY_FILE, NAMELESS_FILE):
            if (folder / file).is_file():
                shutil.copy(folder / file, known / file)
        screen, names, shown = Screen(), Names(), [[]]
        clock, layout = [0.0], [BuffLayout()]
        reader = BuffReader(
            screen, engine, registry, shown.append, interval=0, clock=lambda: clock[0],
            layout=lambda game: layout[0], memory=LookMemory(known / MEMORY_FILE),
            nameless=NamelessBuffs(known / NAMELESS_FILE),
        )
        reader.recorder = names
        for i, note in enumerate(notes):
            if note.get("clear"):
                reader.clear()
            if "image" not in note or not (folder / note["image"]).is_file():
                continue  # gravação que perdeu imagens: segue com as que há
            following = next((n for n in notes[i + 1 :] if "buffs" in n or "image" in n), {})
            then = [view_from(view) for view in following["buffs"]] if "buffs" in following else None
            game = Rect(*note["game"])
            clock[0], layout[0] = note["t"], BuffLayout(Region(*note["box"]), note["measured"])
            screen.show(cv2.imdecode(np.fromfile(folder / note["image"], np.uint8), cv2.IMREAD_COLOR),
                        Region(*note["region"]), game)
            before()
            reader.step(game)
            yield Step(note["t"], note["image"], then, list(shown[-1]), names.read)


def same(then: list[BuffView] | None, now: list[BuffView]) -> bool:
    """O painel mostrou o mesmo? O tempo desconta o que a leitura demorou, e isso muda com o PC."""
    if then is None or len(then) != len(now):
        return False
    return all(
        replace(a, duration="", nameless=0) == replace(b, duration="", nameless=0)
        and (a.duration == b.duration or abs(_seconds(a) - _seconds(b)) <= CLOCK_SLACK)
        for a, b in zip(then, now)
    )


def _seconds(view: BuffView) -> float:
    text = view.duration.removesuffix("s").replace(",", ".")
    return float(text) if text.replace(".", "").isdigit() else float("inf")


def describe(views: list[BuffView] | None) -> str:
    if views is None:
        return "(a leitura falhou)"
    parts = [
        " ".join(filter(None, [
            view.name + (f"#{view.nameless}" if view.nameless else ""), f"x{view.stacks}" if view.stacks else "",
            view.amount, view.duration if view.active else "acabou",
        ]))
        for view in views
    ]
    return " | ".join(parts) or "(vazio)"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("folder", type=Path)
    parser.add_argument("--all", action="store_true", help="mostra todas as leituras")
    args = parser.parse_args()
    total = different = 0
    last: list[tuple[str, bool]] = []
    for step in replay(args.folder, OcrEngine()):
        total += 1
        equal = same(step.then, step.now)
        different += not equal
        line_up = [(view.name, view.active) for view in step.now]
        if args.all or not equal or step.names or line_up != last:
            read = f"  nome na tela: {', '.join(step.names)}" if step.names else ""
            print(f"{step.t:7.1f}s {step.image} {'=' if equal else '≠'} {describe(step.now)}{read}")
            if not equal:
                print(f"{'':20}no jogo: {describe(step.then)}")
        last = line_up
    print(f"{total} leituras, {different} diferentes do que o painel mostrou no jogo.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
