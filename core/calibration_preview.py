"""O que o overlay leria num print com as caixas atuais: a prova da calibração.

Usa os mesmos leitores do jogo ao vivo sobre um print parado. Roda na thread do
leitor de tela; a janela (ui/calibration.py) só desenha o resultado. O print fica
na memória e nunca é gravado nem enviado.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from config import FULL_SCREEN, Region
from core.buff_hud import name_strip
from core.buff_icons import hud_print, load_bank
from core.buff_search import look, search
from core.buffs import AUTO_MARGIN, AUTO_SCORE, read_names
from core.calibration import BUFF_BOX_PX, Profile
from core.game_window import Rect
from core.market import MarketItems
from core.ocr import LineReader, RegionGrabber, TextLine, preprocess
from core.riven_card import parse_cards
from core.riven_data import RivenData
from core.screen import Image, region_to_pixels
from core.screen_kind import Screen, classify_header

log = logging.getLogger(__name__)

MIN_SIDE = 480  # print menor que isso não é a tela do jogo
SCREEN_AREA = {Screen.MODS: "riven", Screen.REWARDS: "rewards", Screen.OTHER: "buffs", Screen.INVENTORY: "header"}


@dataclass(frozen=True, eq=False)
class CalibrationFrame:
    """Print da janela do jogo inteira (BGR) e a área que ele provavelmente mostra."""

    image: Image
    suggested: str = "buffs"

    @property
    def rect(self) -> Rect:
        return Rect(0, 0, self.image.shape[1], self.image.shape[0])

    def crop(self, region: Region) -> Image:
        area = region_to_pixels(region, self.rect)
        return self.image[area.top : area.top + area.height, area.left : area.left + area.width]


@dataclass(frozen=True)
class Preview:
    key: str
    ok: bool
    text: str
    marks: tuple[Region, ...] = ()  # o que foi achado, em frações da tela


def make_frame(grabber: RegionGrabber, engine: LineReader, game: Rect, profile: Profile) -> CalibrationFrame:
    image = grabber.capture_region(FULL_SCREEN, game)
    title = CalibrationFrame(image).crop(profile.box("header"))
    return CalibrationFrame(image, SCREEN_AREA[classify_header(engine.read_text(title))])


def load_frame(path: Path) -> CalibrationFrame:
    """Print salvo (PNG ou JPG). Levanta ValueError com mensagem curta."""
    import cv2

    try:
        # imdecode em vez de imread: no Windows, imread falha com acentos no caminho.
        image = cv2.imdecode(np.fromfile(path, np.uint8), cv2.IMREAD_COLOR)
    except (OSError, cv2.error):
        image = None
    if image is None:
        raise ValueError("Não consegui abrir esse arquivo como imagem.")
    if min(image.shape[:2]) < MIN_SIDE:
        raise ValueError("Esse print é pequeno demais: use um print da tela inteira do jogo.")
    return CalibrationFrame(image)


def preview(
    frame: CalibrationFrame,
    profile: Profile,
    key: str,
    engine: LineReader,
    riven_data: RivenData | None,
    items: MarketItems | None,
) -> Preview:
    try:
        if key == "buffs":
            return _buffs(frame, profile, engine)
        crop = frame.crop(profile.box(key))
        if key == "header":
            text = " ".join(engine.read_text(crop).split())
            screen = classify_header(text)
            known = screen is not Screen.OTHER
            return Preview(key, known, f"Lido: “{text}”. " + (
                f"Tela reconhecida: {screen.value}." if known else "Nenhuma tela conhecida."))
        lines = engine.read_preprocessed(preprocess(crop, engine.settings))
        if key == "riven":
            return _rivens(frame, profile, lines, riven_data)
        return _rewards(frame, profile, lines, items)
    except Exception:
        log.exception("falha na prévia da calibração (%s)", key)
        return Preview(key, False, "Erro ao ler o print (veja o overlay.log).")


def _marks(frame: CalibrationFrame, region: Region, boxes: list[Rect]) -> tuple[Region, ...]:
    """Caixas em pixels do recorte -> frações da tela."""
    area, full = region_to_pixels(region, frame.rect), frame.rect
    marks = []
    for box in boxes:
        x = max(0.0, (area.left + box.left) / full.width)
        y = max(0.0, (area.top + box.top) / full.height)
        w, h = min(box.width / full.width, 1 - x), min(box.height / full.height, 1 - y)
        if w > 0 and h > 0:
            marks.append(Region(x, y, w * (1 - 1e-9), h * (1 - 1e-9)))
    return tuple(marks)


def _buffs(frame: CalibrationFrame, profile: Profile, engine: LineReader) -> Preview:
    sight = look(frame.crop, engine, frame.rect, profile.buffs)
    if not sight.sure:
        sight = search(frame.crop, engine, frame.rect, sight)
    region, scale, image, reading = sight.layout.region(frame.rect), sight.scale, sight.image, sight.reading
    slots = reading.slots
    if not slots:
        return Preview("buffs", False, "Nenhum buff neste print. Capture de novo em missão, com alguns ativos.")
    bank = load_bank()
    known = []
    for slot in slots:
        guess = bank.guess(hud_print(slot.drawing)) if slot.drawing is not None else None
        if guess and guess.score >= AUTO_SCORE and guess.margin >= AUTO_MARGIN:
            known.append(guess.name)
    outside = sight.layout.box != profile.box("buffs")
    parts = ["Fora da caixa, na área padrão"] if outside else []
    parts += [f"{len(slots)} ícone{'s' if len(slots) > 1 else ''}"]
    parts.append("números: " + "  ".join(slot.value for slot in slots if slot.value))
    if known:
        parts.append("reconhecidos: " + ", ".join(known))
    strip = name_strip(image, scale, reading)
    names = [name for name, _, _ in read_names(engine, strip[0], scale)] if strip else []
    if names:
        parts.append(f"nome: {', '.join(names)}")
    if reading.team:
        parts.append("ignorados (companheiro ou equipe): " + str(sum(len(row.icons) for row in reading.team)))
    marks = [
        Rect(round((slot.x - slot.width / 2) * scale), round((slot.y - 14) * scale),
             round(slot.width * scale), round(BUFF_BOX_PX * scale))
        for slot in slots
    ]
    return Preview("buffs", True, " · ".join(parts), _marks(frame, region, marks))


def _rivens(
    frame: CalibrationFrame, profile: Profile, lines: list[TextLine], data: RivenData | None
) -> Preview:
    marks = _marks(frame, profile.box("riven"), [line.box for line in lines])
    if data is None:
        return Preview("riven", False, "Os dados de riven ainda não carregaram. Tente de novo daqui a pouco.", marks)
    cards = [parsed.card for parsed in parse_cards(lines, data)]
    if not cards:
        return Preview("riven", False, f"Nenhum riven reconhecido ({len(lines)} linhas de texto lidas).", marks)
    return Preview("riven", True, "Lido: " + " · ".join(
        f"{card.title or card.weapon} ({len(card.stats)} stats)" for card in cards), marks)


def _rewards(
    frame: CalibrationFrame, profile: Profile, lines: list[TextLine], items: MarketItems | None
) -> Preview:
    if items is None:
        return Preview("rewards", False, "A lista do market ainda não carregou. Tente de novo daqui a pouco.",
                       _marks(frame, profile.box("rewards"), [line.box for line in lines]))
    found = items.locate(lines)
    if not found:
        return Preview("rewards", False, f"Nenhum item reconhecido ({len(lines)} linhas de texto lidas).",
                       _marks(frame, profile.box("rewards"), [line.box for line in lines]))
    return Preview("rewards", True, "Lido: " + " · ".join(item.name for item, _ in found),
                   _marks(frame, profile.box("rewards"), [box for _, box in found]))
