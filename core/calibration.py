"""Onde ler cada coisa na tela: regiões padrão e as calibradas pelo jogador.

As padrão foram medidas em prints de 1440x900 (16:10). Em outra resolução,
proporção ou escala de HUD o jogador ajusta as caixas na janela de calibração
(ui/calibration.py) e elas ficam em calibration.json, um perfil por tamanho da
janela do jogo. Sem perfil, valem as padrão.

Buffs: o leitor (core/buffs.py) usa medidas em pixels do print de 1440x900. A
caixa que o jogador ajusta contorna só ícones e números, e dela saem a fileira,
a faixa do nome e a escala que traz o recorte de volta ao tamanho de referência.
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

# Print real em 1440x900 (2026-11-15): 7 buffs de x 997 a 1275, ícones em y 40-60,
# números em y 60-77, nome ("Wellspring") em y 85-97. O placar do jogador começa em
# x ~1296 e fica de fora. O nome aparece entre y 85 e 112 conforme o print: faixa alta.
BUFF_ROW_REGION = Region(0.55, 0.025, 0.343, 0.07)
BUFF_NAME_REGION = Region(0.62, 0.093, 0.273, 0.045)
BUFF_BOX = Region(0.55, 40 / 900, 0.343, 37 / 900)  # do topo dos ícones ao pé dos números
REFERENCE_ROW_PX = 63  # altura de BUFF_ROW_REGION em 1440x900
MIN_SCALE, MAX_SCALE = 0.4, 5.0  # fora disso a caixa não contorna uma fileira de buffs


@dataclass(frozen=True)
class Area:
    label: str
    hint: str
    default: Region


AREAS: dict[str, Area] = {
    "buffs": Area(
        "Buffs",
        "Do topo dos ícones ao pé dos números. À esquerda, deixe espaço para novos buffs;"
        " à direita, pare antes da vida e do escudo.",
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
    """Recortes da fileira de buffs e quanto eles são maiores que os de 1440x900."""

    row: Region = BUFF_ROW_REGION
    name: Region = BUFF_NAME_REGION
    row_height: float = BUFF_ROW_REGION.h  # altura da fileira antes de cortar na borda da tela
    cut_top: float = 0.0  # parte da fileira que ficaria acima da tela (fração da altura)

    def scale(self, game: Rect) -> float:
        return min(MAX_SCALE, max(MIN_SCALE, self.row_height * game.height / REFERENCE_ROW_PX))


def buff_layout(box: Region) -> BuffLayout:
    """Fileira e faixa do nome a partir da caixa de ícones e números."""
    scale = box.h / BUFF_BOX.h
    top = box.y - (BUFF_BOX.y - BUFF_ROW_REGION.y) * scale
    height = BUFF_ROW_REGION.h * scale
    name_top = min(box.y + (BUFF_NAME_REGION.y - BUFF_BOX.y) * scale, 0.99)
    name_left = box.x + box.w * (BUFF_NAME_REGION.x - BUFF_BOX.x) / BUFF_BOX.w
    return BuffLayout(
        _inside(box.x, top, box.w, height),
        _inside(name_left, name_top, box.x + box.w - name_left, BUFF_NAME_REGION.h * scale),
        height,
        max(0.0, -top),
    )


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
        box = self.boxes.get("buffs")
        return buff_layout(box) if box else BuffLayout()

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
