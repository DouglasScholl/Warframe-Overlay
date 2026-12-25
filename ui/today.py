"""Janela "Hoje no Warframe": o que fazer hoje e nesta semana, com a marca de quem já fez.

O overlay não sabe o que o jogador já fez, porque o jogo não conta: um clique na
linha marca, outro desmarca.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime, timedelta

from PySide6.QtCore import QPoint, QRectF, QSize, Qt, QTimer
from PySide6.QtGui import QColor, QHideEvent, QPainter, QPaintEvent, QShowEvent
from PySide6.QtWidgets import QCheckBox, QHBoxLayout, QListWidget, QSizePolicy, QVBoxLayout

from core.marks import Marks
from core.offers import Offer
from core.today import Task, open_tasks
from core.worldstate import fraction_left, time_left
from ui.hud import Run, draw_ring, draw_runs, fit, run_width
from ui.icons import draw_icon
from ui.theme import ASH, BODY, EMBER, FIELD, LIGHT, STRONG, VOID
from ui.window import CardWindow, RowList, RowView

WIDTH = 1000
HURRY = timedelta(hours=1)  # faltando menos que isso, avisa
BIG = ("sortie", "archon", "steel")
MAX_WISHED = 3.5


class TaskRow(QCheckBox):
    """Uma tarefa: o anel mostra quanto tempo resta e enche de branco quando feita."""

    def __init__(self, task: Task, k: float, now: Callable[[], datetime]) -> None:
        super().__init__()
        self.task, self._k, self._now = task, k, now
        self._big = task.kind in BIG
        steps = [text for step in task.steps for text in step if text]
        self.setAccessibleName(", ".join(text for text in (task.title, task.detail, *steps) if text))
        self.setToolTip("" if self._big else task.title)  # a linha pode cortar um ato comprido
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def _lines(self) -> list[Run]:
        """As missões, cada uma com a sua condição embaixo."""
        return [
            Run(text, px, BODY, color)
            for step in self.task.steps
            for text, px, color in zip(step, (15.5, 14.5), (LIGHT, ASH))
            if text
        ]

    def sizeHint(self) -> QSize:  # noqa: N802 (nome do Qt)
        height = 46 + sum(self._pitch(run) for run in self._lines()) + 12 if self._big else 40
        return QSize(round(300 * self._k), round(height * self._k))

    minimumSizeHint = sizeHint  # noqa: N815 (nome do Qt)

    @staticmethod
    def _pitch(run: Run) -> float:
        return 27 if run.color == LIGHT else 18  # a condição fica junto da missão dela

    def hitButton(self, pos: QPoint) -> bool:  # noqa: N802 (nome do Qt)
        return self.rect().contains(pos)

    def time_text(self) -> str:
        return time_left(self.task.expires_at, self._now())

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802 (nome do Qt)
        p, k, task, now = QPainter(self), self._k, self.task, self._now()
        p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.TextAntialiasing)
        done = self.isChecked()
        if self.underMouse() or self.hasFocus():
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(FIELD))
            radius = min(self.height() / 2, 26 * k)
            p.drawRoundedRect(QRectF(self.rect()), radius, radius)
        color = EMBER if not done and task.expires_at - now < HURRY else LIGHT
        side, top = (42 * k, 5 * k) if self._big else (26 * k, (self.height() - 26 * k) / 2)
        ring = QRectF(7 * k, top, side, side)
        if done:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(LIGHT))
            p.drawEllipse(ring.adjusted(k, k, -k, -k))
            inset = side * 0.24
            draw_icon(p, "check", ring.adjusted(inset, inset, -inset, -inset), VOID)
        else:
            draw_ring(p, ring, fraction_left(task.starts_at, task.expires_at, now) or 0, k, color)

        left, right = ring.right() + 14 * k, self.width() - 14 * k
        baseline = ring.center().y() + 5.5 * k
        ink = ASH if done else LIGHT
        time = Run(self.time_text(), 15, BODY, ASH if done else color)
        draw_runs(p, [time], right, baseline, k, right=True)
        if self._big:
            title = Run(task.title, 18, STRONG, ink)
            detail = fit(
                Run(task.detail, 15, BODY, ASH), right - left - run_width([title, time], k) - 26 * k, k
            )
            draw_runs(p, [title], left, baseline, k)
            draw_runs(p, [detail], left + run_width([title], k) + 10 * k, baseline, k)
            y = 46 * k
            for run in self._lines():
                y += self._pitch(run) * k
                draw_runs(p, [fit(Run(run.text, run.px, run.family, ASH if done else run.color), right - left, k)],
                          left, y - 3 * k, k)
        else:
            right -= 72 * k  # coluna do tempo
            points = Run(task.detail, 15, BODY, ASH)
            draw_runs(p, [points], right, baseline, k, right=True)
            room = right - run_width([points], k) - 14 * k - left
            draw_runs(p, [fit(Run(task.title, 15.5, BODY, ink), room, k)], left, baseline, k)


class TodayWindow(CardWindow):
    """Só exibe o que chega por set_tasks e set_wished; as marcas ficam em core/marks.py."""

    def __init__(self, marks: Marks, now: Callable[[], datetime] = lambda: datetime.now(UTC)) -> None:
        super().__init__("Hoje no Warframe", "hoje", WIDTH)
        self._marks, self._now = marks, now
        self._tasks: list[Task] = []
        self._wished: list[tuple[str, Offer]] = []
        self.rows: dict[str, TaskRow] = {}

        columns = QHBoxLayout()
        columns.setSpacing(self.px(28))
        left, right = QVBoxLayout(), QVBoxLayout()
        for column in (left, right):
            column.setSpacing(self.px(4))
        self._big, self._daily, self._weekly = QVBoxLayout(), QVBoxLayout(), QVBoxLayout()
        self._big.setSpacing(self.px(8))
        for group in (self._daily, self._weekly):
            group.setSpacing(0)
        left.addLayout(self._big)
        self.wished_title = self.label("Da sua lista, agora", "section")
        self.wished = RowList(self.k)  # só para ler: nenhuma linha se acende
        self.wished.setSelectionMode(QListWidget.SelectionMode.NoSelection)
        self.wished.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.wished.setCursor(Qt.CursorShape.ArrowCursor)
        self.wished.viewport().setCursor(Qt.CursorShape.ArrowCursor)
        left.addStretch(1)
        self.daily_title = self.label("Nightwave, hoje", "section")
        self.weekly_title = self.label("Nightwave, nesta semana", "section")
        right.addWidget(self.daily_title)
        right.addLayout(self._daily)
        right.addSpacing(self.px(10))
        right.addWidget(self.weekly_title)
        right.addLayout(self._weekly)
        right.addStretch(1)
        columns.addLayout(left, 10)
        columns.addLayout(right, 12)
        self.body.addLayout(columns)
        self.body.addWidget(self.wished_title)
        self.body.addWidget(self.wished)
        self.status = self.label(name="hint", wrap=True)
        self.body.addWidget(self.status)

        self._timer = QTimer(self)
        self._timer.setInterval(20_000)  # o tempo anda e o que vence sai, mesmo sem resposta nova
        self._timer.timeout.connect(self._refresh)
        self._show_wished()
        self._refresh()

    def set_tasks(self, tasks: list[Task]) -> None:
        self._tasks = tasks
        self._refresh()

    def set_wished(self, found: list[tuple[str, Offer]]) -> None:
        """Itens da lista de desejos que dá para pegar agora, e onde."""
        self._wished = found
        self._show_wished()
        self.refit()

    def _refresh(self) -> None:
        shown = open_tasks(self._tasks, self._now())
        if [task.key for task in shown] != list(self.rows):
            self._rebuild(shown)
        for row in self.rows.values():
            row.update()
        self._count()

    def _rebuild(self, tasks: list[Task]) -> None:
        for row in self.rows.values():
            row.setParent(None)
            row.deleteLater()
        self.rows = {}
        for task in tasks:
            row = TaskRow(task, self.k, self._now)
            row.setChecked(task.key in self._marks)
            row.toggled.connect(lambda done, task=task: self._mark(task, done))
            (self._big if task.kind in BIG else self._daily if task.kind == "daily" else self._weekly).addWidget(row)
            self.rows[task.key] = row
        kinds = {task.kind for task in tasks}
        self.daily_title.setVisible("daily" in kinds)
        self.weekly_title.setVisible("weekly" in kinds)
        self.refit()

    def _mark(self, task: Task, done: bool) -> None:
        if done:
            self._marks.add(task.key, task.expires_at, self._now())
        else:
            self._marks.remove(task.key)
        self._count()

    def _count(self) -> None:
        done = sum(row.isChecked() for row in self.rows.values())
        self.status.setText(
            f"{done} de {len(self.rows)} feitos. A marca some quando o jogo troca a tarefa."
            if self.rows else "A lista de hoje ainda não chegou."
        )

    def _show_wished(self) -> None:
        self.wished.clear()
        now = self._now()
        for name, offer in self._wished:
            left = f", {time_left(offer.expires_at, now)}" if offer.expires_at else ""
            self.wished.add(RowView(name, offer.where + left), None)
        self.wished.fit(MAX_WISHED)
        for part in (self.wished_title, self.wished):
            part.setVisible(bool(self._wished))

    def showEvent(self, event: QShowEvent) -> None:  # noqa: N802 (nome do Qt)
        super().showEvent(event)
        self._timer.start()

    def hideEvent(self, event: QHideEvent) -> None:  # noqa: N802 (nome do Qt)
        super().hideEvent(event)
        self._timer.stop()

    def open(self) -> None:
        self._refresh()
        self.show_at(0.08)
        self.setFocus()
