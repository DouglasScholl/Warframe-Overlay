"""Peças dos painéis em missão: texto com contorno, anéis e os blocos de cada painel.

Sem moldura: o texto fica direto sobre a borda da tela, que só escurece atrás do
conteúdo (scrim). Cada bloco sabe a própria altura, se desenha e se descreve em
texto puro (plain), usado nos testes. Medidas em pixels de 1080p, vezes k.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFontMetricsF, QImage, QLinearGradient, QPainter, QPen

from ui.icons import STROKE, draw_icon
from ui.images import ImageStore
from ui.theme import BODY, EMBER, LIGHT, MIST, STRONG, THIN, VOID, font

FADED = 0.62  # opacidade do que acabou
OUTLINE = 1.2  # px: contorno escuro de texto, anéis e ícones; segura a leitura em cena clara, sem fundo
OUTLINE_ALPHA = 0.62
DARKEST = 212  # alfa do escurecido na borda da tela
SOLID = 0.45  # fração da largura antes de começar a sumir

# --- pincéis ---


@dataclass(frozen=True)
class Run:
    """Um trecho de texto numa linha."""

    text: str
    px: float
    family: str = BODY
    color: str = LIGHT


def run_width(runs: list[Run], k: float) -> float:
    return sum(QFontMetricsF(font(r.family, r.px * k)).horizontalAdvance(r.text) for r in runs)


def _outline() -> QColor:
    color = QColor(VOID)
    color.setAlphaF(OUTLINE_ALPHA)
    return color


def _outlined(p: QPainter, write: Callable[[QPointF], None], color: str, k: float) -> None:
    """Escreve o texto com o contorno. write(deslocamento) desenha com a caneta atual."""
    r = max(0.8, OUTLINE * k)
    soft = _outline()
    soft.setAlphaF(OUTLINE_ALPHA / 3)  # as oito cópias se somam
    p.setPen(soft)
    for dx, dy in ((-r, 0), (r, 0), (0, -r), (0, r), (-0.7 * r, -0.7 * r), (0.7 * r, -0.7 * r),
                   (-0.7 * r, 0.7 * r), (0.7 * r, 0.7 * r)):
        write(QPointF(dx, dy))
    p.setPen(QColor(color))
    write(QPointF(0, 0))


def draw_mark(p: QPainter, name: str, box: QRectF, k: float, color: str = LIGHT) -> None:
    """Ícone com o contorno."""
    p.save()
    p.setOpacity(p.opacity() * OUTLINE_ALPHA)
    draw_icon(p, name, box, VOID, round(STROKE + 2 * OUTLINE * k * 24 / box.width(), 1))
    p.restore()
    draw_icon(p, name, box, color)


def draw_runs(p: QPainter, runs: list[Run], x: float, baseline: float, k: float, right: bool = False) -> None:
    """Escreve os trechos em sequência a partir de x (ou terminando em x, com right)."""
    if right:
        x -= run_width(runs, k)
    for run in runs:
        face = font(run.family, run.px * k)
        p.setFont(face)
        at = QPointF(x, baseline)
        _outlined(p, lambda by, text=run.text: p.drawText(at + by, text), run.color, k)
        x += QFontMetricsF(face).horizontalAdvance(run.text)


def fit(run: Run, width: float, k: float) -> Run:
    """O trecho, com reticências se não couber em width (pixels da tela)."""
    text = QFontMetricsF(font(run.family, run.px * k)).elidedText(run.text, Qt.TextElideMode.ElideRight, width)
    return Run(text, run.px, run.family, run.color)


def _outline_ring(p: QPainter, ring: QRectF, width: float, k: float) -> None:
    """O contorno de um anel: um fio de cada lado, sem escurecer o trilho, que é translúcido."""
    p.setPen(QPen(_outline(), OUTLINE * k))
    for side in (-1, 1):
        by = side * (width + OUTLINE * k) / 2
        p.drawEllipse(ring.adjusted(-by, -by, by, by))


def draw_ring(p: QPainter, box: QRectF, fraction: float, k: float, color: str = LIGHT, width: float = 2.6) -> None:
    """Trilho apagado e, por cima, o que falta: começa no topo e anda no sentido horário."""
    w = width * k
    inset = w / 2 + OUTLINE * k
    rect = box.adjusted(inset, inset, -inset, -inset)
    track = QColor(color)
    track.setAlphaF(0.24)
    p.setBrush(Qt.BrushStyle.NoBrush)
    _outline_ring(p, rect, w, k)
    p.setPen(QPen(track, w))
    p.drawEllipse(rect)
    if fraction > 0:
        p.setPen(QPen(QColor(color), w, Qt.PenStyle.SolidLine, Qt.PenCapStyle.FlatCap))
        p.drawArc(rect, 90 * 16, -round(min(fraction, 1.0) * 360 * 16))


def draw_centered(p: QPainter, text: str, box: QRectF, px: float, k: float, family: str = BODY, color: str = LIGHT) -> None:
    p.setFont(font(family, px * k))
    if color == VOID:  # sobre o círculo branco não precisa de contorno
        p.setPen(QColor(color))
        p.drawText(box, Qt.AlignmentFlag.AlignCenter, text)
        return
    _outlined(p, lambda by: p.drawText(box.translated(by), Qt.AlignmentFlag.AlignCenter, text), color, k)


def scrim(width: int, height: int, right: bool, fade_in: float, fade_out: float) -> QImage:
    """Escurecido que some para dentro da tela e nas pontas (fade_*: frações da altura).

    As passagens seguem uma curva suave: em cena clara, um degradê reto vira uma borda.
    """
    image = QImage(max(1, width), max(1, height), QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(Qt.GlobalColor.transparent)
    steps = [i / 12 for i in range(13)]
    p = QPainter(image)
    across = QLinearGradient(width if right else 0, 0, 0 if right else width, 0)
    for t in steps:  # cheio até SOLID da largura, some até a ponta
        across.setColorAt(SOLID + (1 - SOLID) * t, QColor(6, 8, 9, round(DARKEST * (1 - _smooth(t)))))
    across.setColorAt(0, QColor(6, 8, 9, DARKEST))
    p.fillRect(image.rect(), across)
    p.setCompositionMode(QPainter.CompositionMode.CompositionMode_DestinationIn)
    down = QLinearGradient(0, 0, 0, height)
    for t in steps:
        color = QColor(0, 0, 0, round(255 * _smooth(t)))
        down.setColorAt(fade_in * t, color)
        down.setColorAt(1 - fade_out * t, color)
    p.fillRect(image.rect(), down)
    p.end()
    return image


def _smooth(t: float) -> float:
    return t * t * (3 - 2 * t)


# --- blocos ---


class Block:
    """Uma peça do painel. gap: respiro acima dela."""

    gap: float = 0

    def height(self, width: float, k: float) -> float:
        raise NotImplementedError

    def paint(self, p: QPainter, box: QRectF, k: float, right: bool) -> None:
        raise NotImplementedError

    def plain(self) -> str:
        raise NotImplementedError


@dataclass
class Heading(Block):
    """Nome do lugar em letra fina e um complemento apagado."""

    title: str
    aside: str = ""
    gap: float = 0

    def height(self, width: float, k: float) -> float:
        return 34 * k

    def paint(self, p: QPainter, box: QRectF, k: float, right: bool) -> None:
        aside = [Run("  " + self.aside, 16, BODY, MIST)] if self.aside else []
        title = fit(Run(self.title, 25, THIN), box.width() - run_width(aside, k), k)
        draw_runs(p, [title, *aside], box.right() if right else box.left(), box.top() + 25 * k, k, right)

    def plain(self) -> str:
        return " · ".join(t for t in (self.title, self.aside) if t)


@dataclass
class RingRow(Block):
    """Anel com ícone, duas linhas de texto e, na esquerda, um valor grande na ponta.

    À direita da tela a ordem se inverte: o texto encosta no anel, e o anel na borda.
    """

    icon: str
    fraction: float
    title: str
    detail: str = ""
    time: str = ""  # tempo que falta, ao lado do detalhe
    value: str = ""
    color: str = LIGHT  # EMBER avisa
    title_warns: bool = False
    big_title: bool = False
    faded: bool = False
    pitch: float = 57
    gap: float = 0

    def height(self, width: float, k: float) -> float:
        return self.pitch * k

    def paint(self, p: QPainter, box: QRectF, k: float, right: bool) -> None:
        p.save()
        p.setOpacity(p.opacity() * (FADED if self.faded else 1))
        size = min(46, self.pitch - 8) * k
        ring = QRectF(box.right() - size if right else box.left(), box.center().y() - size / 2, size, size)
        draw_ring(p, ring, self.fraction, k, self.color)
        inset = size * 0.27
        draw_mark(p, self.icon, ring.adjusted(inset, inset, -inset, -inset), k, self.color)

        value = [Run(self.value, 27, THIN)] if self.value else []
        room = box.width() - size - 14 * k - (run_width(value, k) + 14 * k if value else 0)
        x = ring.left() - 14 * k if right else ring.right() + 14 * k
        title = Run(self.title, 25, THIN) if self.big_title else Run(self.title, 18, STRONG)
        if self.title_warns:
            title = Run(title.text, title.px, title.family, EMBER)
        time = [Run(("  " if self.detail else "") + self.time, 15, STRONG, self.color)] if self.time else []
        detail = [fit(Run(self.detail, 15, BODY, MIST), room - run_width(time, k), k), *time]
        middle = box.center().y()
        single = not (self.detail or self.time)
        draw_runs(p, [fit(title, room, k)], x, middle + (6 * k if single else -3 * k), k, right)
        draw_runs(p, detail, x, middle + 17 * k, k, right)
        if value:
            draw_runs(p, value, box.right(), middle + 9 * k, k, right=True)
        p.restore()

    def plain(self) -> str:
        return " · ".join(t for t in (self.title, self.value, self.detail, self.time) if t)


@dataclass
class Items(Block):
    """Nomes em duas colunas, com a imagem de cada um; estrela = só existe neste lugar."""

    names: list[tuple[str, bool]]  # (nome, exclusivo)
    images: ImageStore | None = None
    gap: float = 6

    ROW, PICTURE, TEXT = 34, 28, 16

    def _columns(self, width: float, k: float) -> int:
        widest = max(run_width([Run(n + ("  ★" if s else ""), self.TEXT)], k) for n, s in self.names)
        return 2 if len(self.names) > 1 and 2 * (widest + 40 * k) + 16 * k <= width else 1

    def height(self, width: float, k: float) -> float:
        columns = self._columns(width, k)
        return self.ROW * k * -(-len(self.names) // columns)

    def paint(self, p: QPainter, box: QRectF, k: float, right: bool) -> None:
        columns = self._columns(box.width(), k)
        step = (box.width() + 16 * k) / columns
        # Encosta as colunas na borda da tela, com a largura do maior nome.
        widest = max(run_width([Run(n + ("  ★" if s else ""), self.TEXT)], k) for n, s in self.names) + 56 * k
        step = min(step, widest)
        for i, (name, special) in enumerate(self.names):
            row, col = divmod(i, columns)
            y = box.top() + (row + 0.5) * self.ROW * k
            side = self.PICTURE * k
            edge = box.right() - (columns - 1 - col) * step if right else box.left() + col * step
            picture = QRectF(edge - side if right else edge, y - side / 2, side, side)
            image = self.images.get(name) if self.images else None
            if image is not None:
                p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
                size = image.size().scaled(picture.size().toSize(), Qt.AspectRatioMode.KeepAspectRatio)
                place = QRectF(0, 0, size.width(), size.height())
                place.moveCenter(picture.center())
                p.drawImage(place, image)
            else:
                p.save()
                p.setOpacity(p.opacity() * 0.55)
                draw_mark(p, "resources", picture.adjusted(4 * k, 4 * k, -4 * k, -4 * k), k)
                p.restore()
            runs = [Run(name, self.TEXT, STRONG if special else BODY)]
            x = picture.left() - 8 * k if right else picture.right() + 8 * k
            if special:
                star = 14 * k
                mark = QRectF(x - star if right else x, y - star / 2, star, star)
                draw_mark(p, "star", mark, k)
                x += -star - 5 * k if right else star + 5 * k
            draw_runs(p, runs, x, y + 6 * k, k, right)

    def plain(self) -> str:
        return " · ".join(("★ " if special else "") + name for name, special in self.names)


@dataclass
class Listing(Block):
    """ "Primed Continuity, Flow, Reach": o rótulo apagado e os nomes, quebrando entre nomes."""

    label: str
    names: tuple[str, ...]
    gap: float = 0

    LINE, TEXT = 23, 16

    def _lines(self, width: float, k: float) -> list[list[Run]]:
        lines: list[list[Run]] = [[Run(self.label + " ", self.TEXT, BODY, MIST)]] if self.label else [[]]
        for i, name in enumerate(self.names):
            run = Run(name + (", " if i < len(self.names) - 1 else ""), self.TEXT)
            if lines[-1] and run_width([*lines[-1], run], k) > width:
                lines.append([])
            lines[-1].append(run)
        return lines

    def height(self, width: float, k: float) -> float:
        return self.LINE * k * len(self._lines(width, k))

    def paint(self, p: QPainter, box: QRectF, k: float, right: bool) -> None:
        for i, runs in enumerate(self._lines(box.width(), k)):
            last = runs[-1]
            runs[-1] = Run(last.text.rstrip(), last.px, last.family, last.color)
            draw_runs(p, runs, box.right() if right else box.left(), box.top() + (i * self.LINE + 17) * k, k, right)

    def plain(self) -> str:
        return " ".join(t for t in (self.label, ", ".join(self.names)) if t)


@dataclass
class Note(Block):
    """Aviso curto: algo falhou ou falta. Em brasa, com o triângulo."""

    text: str
    warns: bool = True
    gap: float = 6

    LINE, TEXT = 21, 15

    def _lines(self, width: float, k: float) -> list[str]:
        room = width - (26 * k if self.warns else 0)
        lines: list[str] = []
        for paragraph in self.text.splitlines():
            lines.append("")
            for word in paragraph.split():
                longer = f"{lines[-1]} {word}".strip()
                if lines[-1] and run_width([Run(longer, self.TEXT)], k) > room:
                    lines.append(word)
                else:
                    lines[-1] = longer
        return lines

    def height(self, width: float, k: float) -> float:
        return self.LINE * k * len(self._lines(width, k))

    def paint(self, p: QPainter, box: QRectF, k: float, right: bool) -> None:
        color = EMBER if self.warns else MIST
        lines = self._lines(box.width(), k)
        x = box.right() if right else box.left()
        if self.warns:
            side = 18 * k
            edge = x - side if right else x
            draw_mark(p, "warn", QRectF(edge, box.top() + 1 * k, side, side), k, color)
            x += -26 * k if right else 26 * k
        for i, line in enumerate(lines):
            draw_runs(p, [Run(line, self.TEXT, BODY, color)], x, box.top() + (i * self.LINE + 15) * k, k, right)

    def plain(self) -> str:
        return "\n".join(("⚠ " if self.warns else "") + line for line in self.text.splitlines())


@dataclass
class Score(Block):
    """Nota grande num anel, com o que ela mede, e ao lado o nome e duas linhas."""

    number: str
    measure: str
    fraction: float
    title: str
    lines: tuple[str, ...] = ()
    chosen: bool = True
    gap: float = 0

    SIZE = 82

    def height(self, width: float, k: float) -> float:
        return (self.SIZE + 8) * k

    def paint(self, p: QPainter, box: QRectF, k: float, right: bool) -> None:
        size = self.SIZE * k
        ring = QRectF(box.left(), box.top(), size, size)
        ink = LIGHT if self.chosen else MIST
        draw_ring(p, ring, self.fraction, k, ink, 3.6 if self.chosen else 2.6)
        draw_centered(p, self.number, ring.adjusted(0, -9 * k, 0, -9 * k), 31, k, THIN, ink)
        draw_centered(p, self.measure, ring.adjusted(0, 17 * k, 0, 17 * k), 14, k, BODY, MIST)
        x, room = ring.right() + 18 * k, box.width() - size - 18 * k
        top = ring.center().y() - (12 * k if len(self.lines) > 1 else 3 * k)
        draw_runs(p, [fit(Run(self.title, 27, THIN if not self.chosen else BODY, ink), room, k)], x, top, k)
        for i, line in enumerate(self.lines):
            draw_runs(p, [fit(Run(line, 16, BODY, MIST), room, k)], x, top + (24 + 21 * i) * k, k)

    def plain(self) -> str:
        return " · ".join((self.title, f"{self.measure} {self.number}", *self.lines))


@dataclass
class StatRow(Block):
    """Um atributo do riven: a nota dentro do anel, o valor e o nome."""

    grade: float
    value: str
    name: str
    color: str = LIGHT
    faded: bool = False
    gap: float = 0

    PITCH, SIZE = 43, 35

    def height(self, width: float, k: float) -> float:
        return self.PITCH * k

    def paint(self, p: QPainter, box: QRectF, k: float, right: bool) -> None:
        p.save()
        p.setOpacity(p.opacity() * (FADED if self.faded else 1))
        size = self.SIZE * k
        middle = box.center().y()
        ring = QRectF(box.left(), middle - size / 2, size, size)
        draw_ring(p, ring, self.grade / 100, k, self.color, 2.4)
        draw_centered(p, f"{self.grade:.0f}", ring, 14, k, STRONG, self.color)
        x = ring.right() + 14 * k
        value = Run(self.value, 19, STRONG, self.color)
        draw_runs(p, [value], x, middle + 7 * k, k)
        x += max(96 * k, run_width([value], k) + 14 * k)
        draw_runs(p, [fit(Run(self.name, 17, BODY, self.color), box.right() - x, k)], x, middle + 6 * k, k)
        p.restore()

    def plain(self) -> str:
        return f"{self.grade:.0f} · {self.value} {self.name}"


def draw_price(
    p: QPainter, circle: QRectF, text: str, k: float, best: bool, px: float = 38, background: float = 1.0
) -> None:
    """Preço num círculo: cheio e branco quando é o destaque, escuro com fio nos outros.

    background: opacidade do escuro; o branco do destaque não é fundo e não muda.
    """
    if not best:
        p.setBrush(Qt.BrushStyle.NoBrush)
        _outline_ring(p, circle, 1.4 * k, k)
    p.setPen(QPen(QColor(255, 255, 255, 0 if best else 110), 1.4 * k))
    p.setBrush(QColor(LIGHT) if best else QColor(13, 15, 16, round(240 * background)))
    p.drawEllipse(circle)
    draw_centered(p, text, circle, px, k, THIN if px > 20 else BODY, VOID if best else LIGHT)


@dataclass
class PriceRow(Block):
    """Preço do item sob o cursor."""

    price: str
    title: str
    detail: str
    usual: str = ""  # por quanto costuma sair
    gap: float = 0

    SIZE = 74

    def height(self, width: float, k: float) -> float:
        return (self.SIZE + 4) * k

    def paint(self, p: QPainter, box: QRectF, k: float, right: bool) -> None:
        size = self.SIZE * k
        circle = QRectF(box.left(), box.top() + 2 * k, size, size)
        draw_price(p, circle, self.price, k, best=True, px=30 if len(self.price) < 4 else 23)
        x, room = circle.right() + 16 * k, box.width() - size - 16 * k
        y = circle.center().y() - (12 if self.usual else 1) * k
        draw_runs(p, [fit(Run(self.title, 21), room, k)], x, y, k)
        for i, line in enumerate(filter(None, (self.detail, self.usual))):
            draw_runs(p, [fit(Run(line, 15, BODY, MIST), room, k)], x, y + (22 + 20 * i) * k, k)

    def plain(self) -> str:
        return " · ".join(filter(None, (self.title, f"{self.price}p", self.usual)))
