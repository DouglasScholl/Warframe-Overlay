"""Onde ler cada coisa na tela: regiões padrão e as calibradas pelo jogador.

As padrão foram medidas em prints de 1440x900 (16:10). Em outra resolução,
proporção ou escala de HUD o jogador ajusta as caixas na janela de calibração
(ui/calibration.py) e elas ficam em calibration.json, um perfil por tamanho da
janela do jogo. Sem perfil, valem as padrão.

Buffs: o leitor (core/buff_hud.py) usa medidas em pixels do print de 1440x900. O
tamanho do HUD é medido nos próprios ícones (core/buff_search.py); a caixa do jogador
só diz onde olhar, e a altura dela é o palpite enquanto não há dois ícones para medir.
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from pathlib import Path

from config import DEFAULT_CONFIG, Region
from core.game_window import Rect

log = logging.getLogger(__name__)

CALIBRATION_FILE = "calibration.json"

HEADER_REGION = Region(0.08, 0.03, 0.40, 0.055)  # "INVENTORY / MODS", "VOID FISSURE / REWARDS"
REWARD_NAMES_REGION = Region(0.20, 0.395, 0.60, 0.055)  # nomes sob os ícones das recompensas
_REWARD_LABEL_Y = 0.50  # preço logo abaixo do nome do jogador, com a região padrão

# Prints reais de 1440x900 (2026-11-15) e 1920x1200 (2026-12-25), em pixels de 1440x900:
# ícones em y 40-60, números até y 77. O leitor procura os ícones numa área maior que
# a caixa, porque o HUD é inclinado, balança e pode ter mais de uma linha.
BUFF_BOX = Region(0.55, 40 / 900, 0.343, 37 / 900)  # do topo de um ícone ao pé do número dele
BUFF_BOX_PX = 37  # altura dela em 1440x900
BASE_HEIGHT = 900
MAX_BUFF_BOX = 0.25  # da altura da tela: caixa maior não contorna os buffs, foi um arrasto sem querer
BUFF_ABOVE, BUFF_BELOW = 45, 123  # px lidos acima e abaixo da caixa
BUFF_WIDTH, BUFF_RIGHT = 640, 154  # px: largura lida e distância até a borda direita (vida e escudo)
BOX_EDGE = 8  # px a mais à direita da caixa: ícone encostado na borda parece cortado
SMALLEST, BIGGEST = 0.6, 1.5  # tamanhos de HUD procurados, em relação ao normal da tela
MIN_SCALE, MAX_SCALE = 0.4, 5.0  # fora disso a caixa não contorna uma fileira de buffs


@dataclass(frozen=True)
class Area:
    label: str
    hint: str
    default: Region


AREAS: dict[str, Area] = {
    "buffs": Area(
        "Buffs",
        "Contorne os seus buffs, com os números. Não precisa ser justo: o tamanho é medido pelos"
        " ícones, e quem entra à esquerda também é lido. À direita, pare antes da vida.",
        BUFF_BOX,
    ),
    "riven": Area(
        "Riven",
        "Contorne a área onde os cards de riven aparecem, com o custo no canto do card.",
        DEFAULT_CONFIG.regions["riven"],
    ),
    "rewards": Area(
        "Recompensas de relíquia",
        "Contorne a faixa com os nomes dos itens, de um lado ao outro.",
        REWARD_NAMES_REGION,
    ),
    "header": Area(
        "Título da tela",
        "Contorne o título no alto à esquerda (ex.: INVENTORY / MODS). É por ele que o"
        " overlay sabe em que tela você está.",
        HEADER_REGION,
    ),
}


@dataclass(frozen=True)
class BuffLayout:
    """Onde procurar os buffs e quanto o HUD é maior que o de 1440x900."""

    box: Region = BUFF_BOX
    measured: float | None = None  # escala medida nos ícones; None = palpite pela altura da caixa

    def scale(self, game: Rect) -> float:
        if self.measured is not None:
            return self.measured
        scale = min(MAX_SCALE, max(MIN_SCALE, self.box.h * game.height / BUFF_BOX_PX))
        return 1.0 if abs(scale - 1) <= 0.02 else scale  # até 2% é só arredondamento

    def region(self, game: Rect) -> Region:
        """Área lida: a caixa, com folga acima, abaixo e à esquerda, para onde a fileira cresce."""
        scale = self.scale(game)
        return self._area(game, scale, scale)

    def search_area(self, game: Rect) -> Region:
        """Área que contém a fileira em qualquer tamanho de HUD procurado."""
        normal = game.height / BASE_HEIGHT
        return self._area(game, normal * SMALLEST, normal * BIGGEST)

    def _area(self, game: Rect, small: float, big: float) -> Region:
        if self.box == BUFF_BOX:  # padrão: medido a partir da borda direita, onde o HUD fica preso
            right = 1 - BUFF_RIGHT * small / game.width
            left = 1 - (BUFF_RIGHT + BUFF_WIDTH) * big / game.width
        else:
            right = self.box.x + self.box.w + BOX_EDGE * small / game.width
            left = min(self.box.x, right - BUFF_WIDTH * big / game.width)
        top = self.box.y - BUFF_ABOVE * big / game.height
        bottom = self.box.y + self.box.h + BUFF_BELOW * big / game.height
        return _inside(left, top, right - left, bottom - top)


def _inside(x: float, y: float, w: float, h: float) -> Region:
    """Região cortada nas bordas da tela."""
    left, top = max(0.0, x), max(0.0, y)
    # A folga evita passar de 1 por arredondamento.
    return Region(left, top, min(x + w, 1.0) - left - 1e-9, min(y + h, 1.0) - top - 1e-9)


@dataclass(frozen=True)
class Profile:
    """Caixas que o jogador ajustou para um tamanho de janela; o resto é o padrão."""

    boxes: dict[str, Region] = field(default_factory=dict)

    def box(self, key: str) -> Region:
        return self.boxes.get(key, AREAS[key].default)

    @property
    def buffs(self) -> BuffLayout:
        box = self.box("buffs")
        return BuffLayout(box) if box.h <= MAX_BUFF_BOX else BuffLayout()

    @property
    def reward_label_y(self) -> float:
        """Altura das etiquetas de preço, que acompanham a faixa dos nomes."""
        box, default = self.box("rewards"), REWARD_NAMES_REGION
        return round(min(0.95, box.y + (_REWARD_LABEL_Y - default.y) * box.h / default.h), 4)


DEFAULT_PROFILE = Profile()


class CalibrationStore:
    """Perfis em calibration.json. Ler (qualquer thread) nunca espera a gravação."""

    def __init__(self, path: Path) -> None:
        self._path = path
        self._profiles = _load(path)

    def profile(self, game: Rect) -> Profile:
        return self._profiles.get((game.width, game.height), DEFAULT_PROFILE)

    def save(self, width: int, height: int, profile: Profile) -> None:
        """Vale na hora. Perfil igual ao padrão é apagado. Levanta OSError se não gravar."""
        boxes = {key: box for key, box in profile.boxes.items() if box != AREAS[key].default}
        profiles = {size: old for size, old in self._profiles.items() if size != (width, height)}
        if boxes:
            profiles[(width, height)] = Profile(boxes)
        data = {
            f"{w}x{h}": {key: [b.x, b.y, b.w, b.h] for key, b in p.boxes.items()}  # sem arredondar: x + w não pode passar de 1
            for (w, h), p in profiles.items()
        }
        self._path.parent.mkdir(parents=True, exist_ok=True)
        temp = self._path.with_suffix(".tmp")
        temp.write_text(json.dumps(data, indent=2), encoding="utf-8")
        temp.replace(self._path)
        self._profiles = profiles


def _load(path: Path) -> dict[tuple[int, int], Profile]:
    """Perfis do arquivo; o que estiver quebrado é ignorado, sem derrubar o resto."""
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    except (OSError, ValueError):
        log.warning("%s ilegível: usando as regiões padrão", path)
        return {}
    profiles = {}
    for size, areas in raw.items() if isinstance(raw, dict) else ():
        boxes = {}
        try:
            width, height = (int(part) for part in size.split("x"))
        except ValueError:
            continue
        for key, values in areas.items() if isinstance(areas, dict) else ():
            try:
                if key in AREAS:
                    boxes[key] = Region(*(float(value) for value in values))
            except (TypeError, ValueError):
                log.warning("calibração ignorada: %s %s %s", size, key, values)
        if boxes:
            profiles[(width, height)] = Profile(boxes)
    return profiles
