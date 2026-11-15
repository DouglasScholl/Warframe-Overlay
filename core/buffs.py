"""Buffs ativos, lidos da tela, com uma tabela de ícones que se monta sozinha.

O jogo mostra os buffs como uma fileira de ícones azuis no alto à direita, com
um número embaixo (duração, valor ou acúmulos). Quando um buff é ganho, o nome
aparece escrito por alguns segundos logo abaixo da fileira ("Molt Augmented").
Quando isso acontece e há exatamente um ícone novo na fileira, o par
ícone -> nome é guardado na biblioteca local (pasta de cache do overlay, no PC
do jogador). Depois disso, o ícone é reconhecido sozinho.

Só leitura de tela. Nenhuma imagem sai da máquina nem vai para o repositório.

REGIÕES NÃO VERIFICADAS: estimadas a olho a partir de um único print em
1440x900 (2026-11-15). As amostras salvas em buffs/samples servem para calibrar.
"""

from __future__ import annotations

import json
import re
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from config import Region
from core.game_window import Rect
from core.ocr import LineReader, RegionGrabber, TextLine
from core.screen import ChangeDetector, Image

# Fileira de ícones (com o número embaixo e o selo em cima) e a faixa do nome.
BUFF_ROW_REGION = Region(0.55, 0.025, 0.335, 0.07)
BUFF_NAME_REGION = Region(0.62, 0.093, 0.265, 0.03)
ICON_BAND = 0.62  # parte de cima da fileira onde ficam os ícones (o resto é o número)
MIN_ICON_PX, MAX_ICON_PX = 8, 48
SIGNATURE_PX = 16
MATCH_THRESHOLD = 0.80
SAME_ICON_THRESHOLD = 0.90
MAX_SAMPLES = 40
RECENT_SECONDS = 3.0  # quanto tempo um ícone conta como "novo" à espera do nome
_NAME = re.compile(r"^[A-Za-z][A-Za-z'’ -]{2,40}$")


@dataclass(frozen=True)
class BuffView:
    """Um buff para o painel. name None = ícone ainda não aprendido."""

    name: str | None
    value: str = ""  # número embaixo do ícone: "25,8", "14%", "x3"
    badge: str = ""  # selo em cima do ícone: "x2", "120%"


# --- ícones ---


def icon_mask(image: Image) -> np.ndarray:
    """Pixels azuis do HUD (B e G altos, R baixo). Texto branco e cenário ficam de fora."""
    b = image[:, :, 0].astype(np.int16)
    g = image[:, :, 1].astype(np.int16)
    r = image[:, :, 2].astype(np.int16)
    return (b > 140) & (g > 110) & (r < 130) & (b - r > 60)


def find_icons(image: Image, gap: int = 4) -> list[tuple[int, int]]:
    """Colunas (x0, x1) de cada ícone na faixa de cima da fileira, da esquerda para a direita."""
    band = icon_mask(image[: max(1, round(image.shape[0] * ICON_BAND))])
    columns = np.flatnonzero(band.sum(axis=0) >= 2)
    slots: list[tuple[int, int]] = []
    for x in columns:
        if slots and x - slots[-1][1] <= gap:
            slots[-1] = (slots[-1][0], int(x))
        else:
            slots.append((int(x), int(x)))
    return [(a, b + 1) for a, b in slots if MIN_ICON_PX <= b + 1 - a <= MAX_ICON_PX]


def signature(image: Image, slot: tuple[int, int]) -> np.ndarray:
    """Assinatura do ícone: a máscara azul recortada e reduzida para 16x16, normalizada."""
    band = icon_mask(image[: max(1, round(image.shape[0] * ICON_BAND)), slot[0] : slot[1]])
    rows = np.flatnonzero(band.any(axis=1))
    if rows.size:
        band = band[rows[0] : rows[-1] + 1]
    h, w = band.shape
    ys = (np.arange(SIGNATURE_PX) * h // SIGNATURE_PX).clip(0, h - 1)
    xs = (np.arange(SIGNATURE_PX) * w // SIGNATURE_PX).clip(0, w - 1)
    small = band[np.ix_(ys, xs)].astype(np.float32).ravel()
    small -= small.mean()
    norm = float(np.linalg.norm(small))
    return small / norm if norm else small


def similarity(a: np.ndarray, b: np.ndarray) -> float:
    return float(np.dot(a, b)) if a.shape == b.shape else 0.0


# --- biblioteca local ---


class BuffLibrary:
    """Ícones aprendidos (nome -> assinaturas), num JSON na pasta de cache."""

    def __init__(self, folder: Path) -> None:
        self.folder = folder
        self._path = folder / "library.json"
        self._entries: list[tuple[str, np.ndarray]] = []
        try:
            raw = json.loads(self._path.read_text(encoding="utf-8"))
            for item in raw:
                self._entries.append((str(item["name"]), np.asarray(item["sig"], np.float32)))
        except (OSError, ValueError, KeyError, TypeError):
            pass

    def __len__(self) -> int:
        return len(self._entries)

    def names(self) -> list[str]:
        return sorted({name for name, _ in self._entries})

    def match(self, sig: np.ndarray) -> str | None:
        best, best_score = None, MATCH_THRESHOLD
        for name, known in self._entries:
            score = similarity(sig, known)
            if score >= best_score:
                best, best_score = name, score
        return best

    def learn(self, name: str, sig: np.ndarray) -> bool:
        """Guarda o par. Ignora se o ícone já é conhecido com esse mesmo nome."""
        if self.match(sig) == name:
            return False
        self._entries.append((name, sig.astype(np.float32)))
        try:
            self.folder.mkdir(parents=True, exist_ok=True)
            data = [{"name": n, "sig": [round(float(v), 4) for v in s]} for n, s in self._entries]
            temp = self._path.with_suffix(".tmp")
            temp.write_text(json.dumps(data), encoding="utf-8")
            temp.replace(self._path)
        except OSError:
            pass
        return True


# --- leitura ---


def clean_name(text: str) -> str | None:
    text = " ".join(text.split())
    return text if _NAME.match(text) else None


def _center_x(line: TextLine) -> float:
    return line.box.left + line.box.width / 2


def _center_y(line: TextLine) -> float:
    return line.box.top + line.box.height / 2


class BuffReader:
    """Um passo por chamada de step(). Sem thread própria (testável).

    on_buffs recebe a lista quando ela muda; lista vazia = nenhum buff na tela.
    save_sample(nome, imagem da fileira, imagem do nome) guarda amostras para calibrar.
    """

    def __init__(
        self,
        grabber: RegionGrabber,
        engine: LineReader,
        library: BuffLibrary,
        on_buffs: Callable[[list[BuffView]], None],
        interval: float = 1.0,
        clock: Callable[[], float] = time.monotonic,
        save_sample: Callable[[str, Image, Image], None] | None = None,
    ) -> None:
        self._grabber = grabber
        self._engine = engine
        self.library = library
        self._on_buffs = on_buffs
        self._interval = interval
        self._clock = clock
        self._save_sample = save_sample
        self._detector = ChangeDetector()
        self._at = float("-inf")
        self._previous: list[np.ndarray] = []
        self._recent: list[tuple[float, np.ndarray]] = []  # ícones que acabaram de surgir
        self._shown: list[BuffView] | None = None
        self._last_name: str | None = None

    def clear(self) -> None:
        if self._shown:
            self._on_buffs([])
        self._shown = None
        self._previous = []
        self._recent = []
        self._detector.forget("buffs")

    def step(self, game: Rect) -> None:
        now = self._clock()
        if now - self._at < self._interval:
            return
        self._at = now
        row = self._grabber.capture_region(BUFF_ROW_REGION, game)
        if not self._detector.changed("buffs", row):
            self._recent = [(t, sig) for t, sig in self._recent if now - t <= RECENT_SECONDS]
            if self._recent:
                self._learn(row, game)  # o nome pode aparecer depois do ícone
            return
        slots = find_icons(row)
        if not slots:
            self._publish([])
            self._previous = []
            return
        sigs = [signature(row, slot) for slot in slots]
        self._recent = [(t, sig) for t, sig in self._recent if now - t <= RECENT_SECONDS]
        for sig in sigs:
            if all(similarity(sig, old) < SAME_ICON_THRESHOLD for old in self._previous):
                self._recent.append((now, sig))
        self._previous = sigs
        if self._recent:
            self._learn(row, game)
        lines = self._engine.read_preprocessed(row)
        band_y = row.shape[0] * ICON_BAND
        views = []
        for slot, sig in zip(slots, sigs):
            near = [ln for ln in lines if slot[0] - 6 <= _center_x(ln) <= slot[1] + 6]
            value = " ".join(ln.text for ln in near if _center_y(ln) >= band_y)
            badge = " ".join(ln.text for ln in near if _center_y(ln) < band_y * 0.5)
            views.append(BuffView(self.library.match(sig), value.strip(), badge.strip()))
        self._publish(views)

    def _learn(self, row: Image, game: Rect) -> None:
        """Nome escrito na tela + um único ícone no lote mais novo (últimos segundos) = par aprendido."""
        image = self._grabber.capture_region(BUFF_NAME_REGION, game)
        if not self._detector.changed("buff-name", image):
            return
        name = clean_name(self._engine.read_text(image))
        if name is None or name == self._last_name:
            return
        self._last_name = name
        newest = max(t for t, _ in self._recent)
        batch = [sig for t, sig in self._recent if t == newest]  # ícones que surgiram juntos por último
        if len(batch) != 1:
            return  # dois buffs novos ao mesmo tempo: não dá para saber qual é qual
        if self.library.learn(name, batch[0]):
            self._recent = []
            if self._save_sample is not None:
                self._save_sample(name, row, image)

    def _publish(self, views: list[BuffView]) -> None:
        if views != self._shown:
            self._shown = views
            self._on_buffs(views)


def sample_saver(folder: Path, limit: int = MAX_SAMPLES) -> Callable[[str, Image, Image], None]:
    """Guarda até `limit` pares de recortes (fileira e nome) em PNG, para calibrar as regiões."""

    def save(name: str, row: Image, label: Image) -> None:
        try:
            import cv2

            folder.mkdir(parents=True, exist_ok=True)
            if len(list(folder.glob("*_row.png"))) >= limit:
                return
            stem = f"{int(time.time())}_{re.sub(r'[^A-Za-z0-9]+', '_', name)}"
            cv2.imwrite(str(folder / f"{stem}_row.png"), row)
            cv2.imwrite(str(folder / f"{stem}_name.png"), label)
        except Exception:  # amostra é só ajuda para calibrar; nunca derruba a leitura
            pass

    return save


# --- diagnóstico (menu da bandeja) ---

# Faixa do alto da tela com a fileira de buffs, sem a lista de nicks do squad
# (que fica além de 90% da largura).
DIAGNOSTIC_REGION = Region(0.45, 0.0, 0.45, 0.2)


def save_diagnostic(grabber: RegionGrabber, engine: LineReader, game: Rect, folder: Path) -> Path:
    """Grava o que o leitor de buffs vê agora, para calibrar as regiões.

    Arquivos: hud.png (faixa do HUD), row.png e name.png (regiões lidas),
    row_mask.png (pixels considerados ícone) e info.json (ícones achados e OCR).
    Levanta OSError se não conseguir gravar.
    """
    import cv2

    stamp = time.strftime("%Y%m%d-%H%M%S")
    out = folder / stamp
    out.mkdir(parents=True, exist_ok=True)
    hud = grabber.capture_region(DIAGNOSTIC_REGION, game)
    row = grabber.capture_region(BUFF_ROW_REGION, game)
    name = grabber.capture_region(BUFF_NAME_REGION, game)
    mask = icon_mask(row).astype(np.uint8) * 255
    for file, image in (("hud.png", hud), ("row.png", row), ("name.png", name), ("row_mask.png", mask)):
        if not cv2.imwrite(str(out / file), image):
            raise OSError(f"não foi possível gravar {file}")
    lines = engine.read_preprocessed(row)
    info = {
        "game": [game.left, game.top, game.width, game.height],
        "row_region": [BUFF_ROW_REGION.x, BUFF_ROW_REGION.y, BUFF_ROW_REGION.w, BUFF_ROW_REGION.h],
        "row_size": [int(row.shape[1]), int(row.shape[0])],
        "icons": [list(slot) for slot in find_icons(row)],
        "ocr_row": [
            {"text": ln.text, "box": [ln.box.left, ln.box.top, ln.box.width, ln.box.height]}
            for ln in lines
        ],
        "ocr_name": engine.read_text(name),
    }
    (out / "info.json").write_text(json.dumps(info, indent=2, ensure_ascii=False), encoding="utf-8")
    return out
