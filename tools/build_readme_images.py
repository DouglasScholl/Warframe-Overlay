"""Gera as imagens do README em docs/img, com o desenho de verdade do overlay.

Os dados são de exemplo e o fundo é nosso: nada de arte da Digital Extremes, prints
de jogador ou nomes de outras pessoas no repositório. Rode de novo quando o visual
mudar: python -m tools.build_readme_images
"""

from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import math
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFontMetricsF, QImage, QLinearGradient, QPainter, QPainterPath, QPen, QRadialGradient
from PySide6.QtWidgets import QApplication, QWidget

import ui.panels
import ui.window
from core.buffs import BuffView
from core.codex import CardResult, CodexCard, IndexEntry, Row, Section, Source
from core.fissures import Fissure, FissureFilter
from core.eelog import LogStatus
from core.game_window import Rect
from core.health import Facts, diagnose
from core.market import ItemPrice, MarketItem, MarketItems, OffersResult, SellOffer
from core.marks import Marks
from core.notices import Notice
from core.offers import Offer
from core.riven import RivenGrade, StatGrade
from core.sales import Sales
from core.screens import ReaderState, RewardTag
from core.today import Task
from core.version import VERSION
from core.whisper import DEFAULT_WHISPER_TEMPLATE
from core.worldstate import BaroStatus, WorldCycle
from ui.codex import CodexWindow
from ui.health import HealthWindow
from ui.hud import Run, draw_icon, draw_price, draw_ring, draw_runs
from ui.overlay import OverlayWindow
from ui.theme import BODY, EMBER, LIGHT, MIST, STRONG, THIN, VOID, font
from ui.today import TodayWindow
from ui.trade import TradeWindow
from ui.tray import draw_mark

OUT = Path(__file__).resolve().parents[1] / "docs" / "img"
K = 2.0  # pixels da imagem por pixel de 1080p: nítido em tela de alta densidade
NOW = datetime(2026, 12, 25, 15, 0, tzinfo=UTC)
CORNER = 18
TABS = {
    "baixar": "Baixar",
    "funcoes": "Funções",
    "seguranca": "Segurança",
    "instalar": "Instalar",
    "perguntas": "Perguntas",
    "contribuir": "Contribuir",
}


def hours(value: float) -> timedelta:
    return timedelta(hours=value)


# --- fundo ---


def canvas(width: float, height: float) -> QImage:
    image = QImage(round(width * K), round(height * K), QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(Qt.GlobalColor.transparent)
    return image


def painter(image: QImage) -> QPainter:
    p = QPainter(image)
    p.setRenderHints(
        QPainter.RenderHint.Antialiasing
        | QPainter.RenderHint.TextAntialiasing
        | QPainter.RenderHint.SmoothPixmapTransform
    )
    return p


def clip(p: QPainter, box: QRectF) -> None:
    """Cantos redondos, transparentes: serve no tema claro e no escuro do GitHub."""
    path = QPainterPath()
    path.addRoundedRect(box, CORNER * K, CORNER * K)
    p.setClipPath(path)


def orbits(p: QPainter, center: QPointF, radii: tuple[float, ...], alpha: int = 34) -> None:
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.setPen(QPen(QColor(255, 255, 255, alpha), 1.2 * K))
    for radius in radii:
        p.drawEllipse(center, radius * K, radius * K)


def stars(p: QPainter, width: float, height: float, count: int) -> None:
    """Pontos sempre nos mesmos lugares, para a imagem só mudar quando o desenho muda."""
    p.setPen(Qt.PenStyle.NoPen)
    for i in range(count):
        x, y = (i * 0.754877666) % 1, (i * 0.569840291) % 1
        p.setBrush(QColor(255, 255, 255, 30 + i * 53 % 90))
        size = (0.6 + i * 37 % 10 / 10) * K
        p.drawEllipse(QPointF(x * width * K, y * height * K), size, size)


def scene(width: float, height: float, planet: tuple[float, float, float]) -> QImage:
    """Um céu qualquer no lugar do jogo; planet: centro e raio, em pixels de 1080p."""
    image = canvas(width, height)
    p = painter(image)
    box = QRectF(image.rect())
    clip(p, box)
    sky = QLinearGradient(0, 0, box.width(), box.height())
    sky.setColorAt(0, QColor("#39444b"))
    sky.setColorAt(1, QColor("#1d2428"))
    p.fillRect(box, sky)
    stars(p, width, height, round(width * height / 7000))
    x, y, r = (value * K for value in planet)
    ball = QRadialGradient(QPointF(x - r * 0.5, y - r * 0.6), r * 1.7)
    ball.setColorAt(0, QColor("#7d8b92"))
    ball.setColorAt(0.55, QColor("#4a565c"))
    ball.setColorAt(1, QColor("#1a2023"))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(ball)
    p.drawEllipse(QPointF(x, y), r, r)
    orbits(p, QPointF(x, y), (planet[2] * 1.25, planet[2] * 1.6), 40)
    p.end()
    return image


def save(image: QImage, name: str) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    image.save(str(OUT / f"{name}.png"), "PNG", 0)  # 0 = o menor arquivo; PNG não perde nada
    print(f"{name}.png  {image.width()}x{image.height()}  {(OUT / f'{name}.png').stat().st_size // 1024} KB")


# --- capa ---


def banner() -> QImage:
    """A marca, o nome e o que o overlay acompanha, cada coisa na sua órbita."""
    width, height = 1280, 420
    image = canvas(width, height)
    p = painter(image)
    box = QRectF(image.rect())
    clip(p, box)
    p.fillRect(box, QColor(VOID))
    stars(p, width, height, 70)
    sun = QPointF(940 * K, 210 * K)
    glow = QRadialGradient(sun, 420 * K)
    glow.setColorAt(0, QColor(120, 136, 144, 70))
    glow.setColorAt(1, QColor(120, 136, 144, 0))
    p.fillRect(box, glow)
    orbits(p, sun, (118, 196, 290), 46)

    side = 184 * K
    draw_mark(p, QRectF(sun.x() - side / 2, sun.y() - side / 2, side, side))

    def place(radius: float, degrees: float) -> QPointF:
        angle = math.radians(degrees)
        return QPointF(sun.x() + radius * K * math.cos(angle), sun.y() - radius * K * math.sin(angle))

    def ring(at: QPointF, size: float, icon: str, fraction: float, color: str = LIGHT) -> None:
        half = size * K / 2
        around = QRectF(at.x() - half, at.y() - half, 2 * half, 2 * half)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(VOID))
        p.drawEllipse(around)
        draw_ring(p, around, fraction, K, color, width=3)
        inset = half * 0.54
        draw_icon(p, icon, around.adjusted(inset, inset, -inset, -inset), color)

    ring(place(118, 35), 48, "energy", 0.8)
    ring(place(118, 200), 48, "aim", 0.55)
    ring(place(196, 118), 56, "moon", 0.4)
    ring(place(196, 338), 56, "fissure", 0.7)
    ring(place(290, 168), 52, "haste", 0.08, EMBER)  # acabando: o único caso em que há cor
    ring(place(290, 28), 60, "baro", 0.9)
    at, half = place(196, 238), 34 * K
    draw_price(p, QRectF(at.x() - half, at.y() - half, 2 * half, 2 * half), "38", K, best=True, px=28)

    left = 72 * K
    draw_runs(p, [Run("WF Overlay", 82, THIN)], left, 196 * K, K)
    draw_runs(p, [Run("Olha a tela. Nunca toca no jogo.", 27, BODY, MIST)], left + 4 * K, 246 * K, K)
    draw_runs(p, [Run("Buffs, rivens, preços e relógios do Warframe", 18, BODY, MIST)], left + 4 * K, 300 * K, K)
    p.end()
    return image


def tab(text: str, main: bool) -> QImage:
    """Botão de navegação: cápsula, como nas janelas. Branca só a principal."""
    size = 17
    words = QFontMetricsF(font(STRONG, size * K)).horizontalAdvance(text) / K
    width, height = words + 40, 42
    image = canvas(width, height)
    p = painter(image)
    box = QRectF(image.rect()).adjusted(K, K, -K, -K)
    p.setBrush(QColor(LIGHT if main else VOID))
    p.setPen(QPen(QColor(VOID if main else "#5b6468"), 1.4 * K))
    p.drawRoundedRect(box, box.height() / 2, box.height() / 2)
    p.setFont(font(STRONG, size * K))
    p.setPen(QColor(VOID if main else LIGHT))
    p.drawText(box, Qt.AlignmentFlag.AlignCenter, text)
    p.end()
    return image


# --- em missão ---


def hud(fill: Callable[[OverlayWindow], None], width: float, height: float, x: float, y: float,
        planet: tuple[float, float, float]) -> QImage:
    """Um pedaço da tela de 1920x1080 com o overlay por cima, a partir de (x, y)."""
    overlay = OverlayWindow()
    overlay.set_game_rect(Rect(0, 0, round(1920 * K), round(1080 * K)))
    fill(overlay)
    image = scene(width, height, planet)
    p = painter(image)
    clip(p, QRectF(image.rect()))
    p.drawPixmap(round(-x * K), round(-y * K), overlay.grab())
    p.end()
    return image


def buffs(overlay: OverlayWindow) -> None:
    lasting = [
        BuffView("Arcane Energize", None, "Energy Recovery", "", "14,2s"),
        BuffView("Galvanized Chamber", 4, "Multishot", "+120%", "17,8s"),
        BuffView("Haste Mote", None, "Attack Speed", "", "∞", "55%"),
        BuffView("Molt Augmented", 180, "Ability Strength", "+43.2%", "∞"),
        BuffView("Arcane Velocity", None, "Fire Rate", "+120%", "9,0s"),
    ]
    overlay.buffs.update_buffs(lasting)  # o anel mede pelo maior tempo já visto
    overlay.buffs.update_buffs([
        BuffView("Arcane Energize", None, "Energy Recovery", "", "9,6s"),
        BuffView("Galvanized Chamber", 4, "Multishot", "+120%", "12,3s"),
        *lasting[2:4],
        BuffView("Arcane Velocity", None, "Fire Rate", "+120%", "2,1s"),
    ])


def world(overlay: OverlayWindow) -> None:
    def fissure(kind: str, tier: str, mission: str, node: str, left: float) -> Fissure:
        return Fissure(kind, tier, mission, node, NOW - hours(0.4), NOW + hours(left), kind == "steel")

    overlay.fissures.set_filter(FissureFilter())
    overlay.fissures.update_fissures([
        fissure("steel", "Axi", "Capture", "Ukko (Void)", 1.4),
        fissure("normal", "Neo", "Survival", "Ani (Void)", 1.1),
        fissure("normal", "Lith", "Exterminate", "Cervantes (Earth)", 0.7),
    ])
    overlay.cycles.update_cycles([
        WorldCycle("Cetus", "night", NOW + hours(0.62), NOW - hours(0.22)),
        WorldCycle("Orb Vallis", "warm", NOW + hours(0.08), NOW - hours(0.03)),
    ])
    overlay.baro.set_wishes(("Primed Flow",))
    overlay.baro.update_baro(BaroStatus(
        "Kronia Relay (Saturn)", NOW - hours(1), NOW + hours(47), ("Prisma Grakata", "Machete Wraith"),
        ("Primed Flow", "Primed Reach"), ("Prisma Grakata", "Machete Wraith", "Primed Flow", "Primed Reach"),
    ))
    overlay.notices.add(Notice("baro", "Baro chegou", "Kronia Relay (Saturn)", NOW - hours(1), NOW + hours(47)))


def riven(overlay: OverlayWindow) -> None:
    def stat(name: str, value: float, grade: float, tag: str, curse: bool = False) -> StatGrade:
        return StatGrade(name, "%", value, curse, 0, 1, grade, tag)

    overlay.riven.update_grades([
        RivenGrade("Torid", 8, False, (
            stat("Critical Damage", 141.2, 82, "WeaponCritDamageMod"),
            stat("Toxin", 104.9, 61, "WeaponToxinDamageMod"),
            stat("Critical Chance", 176.4, 74, "WeaponCritChanceMod"),
        ), 72.0, "Torid Toxi-critatis"),
        RivenGrade("Torid", 8, False, (
            stat("Zoom", 71.8, 98, "WeaponZoomFovMod"),
            stat("Critical Chance", 186.1, 90, "WeaponCritChanceMod"),
            stat("Fire Rate", -48.2, 35, "WeaponFireRateMod", curse=True),
        ), 74.0, "Torid Hera-critacan"),
    ])


REWARDS = (
    ("Lex Prime Barrel", 5, 15, 4, 92),
    ("Nikana Prime Blade", 10, 65, 9, 139),
    ("Akstiletto Prime Barrel", 4, 45, 3, 60),
    ("Ash Prime Systems", 14, 65, 11, 231),
)


def relic() -> QImage:
    places = (0.31, 0.437, 0.563, 0.69)

    def fill(overlay: OverlayWindow) -> None:
        overlay.rewards.set_wishes(("Nikana Prime",))
        overlay.rewards.set_tags([
            RewardTag(name, ItemPrice(name, price, sales=Sales(usual, week)), ducats, at, 0.5)
            for (name, price, ducats, usual, week), at in zip(REWARDS, places, strict=True)
        ])

    x, width = 460, 1000
    image = hud(fill, width, 290, x, 476, (500, 420, 330))
    p = painter(image)
    for (name, *_), at in zip(REWARDS, places, strict=True):  # no jogo, quem escreve o nome é o jogo
        p.setFont(font(BODY, 17 * K))
        p.setPen(QColor(MIST))
        middle = (at * 1920 - x) * K
        p.drawText(QRectF(middle - 120 * K, 22 * K, 240 * K, 30 * K), Qt.AlignmentFlag.AlignCenter, name)
    p.end()
    return image


# --- janelas ---


def framed(window: QWidget, width: float, margin: float = 36) -> QImage:
    """A janela centrada no fundo de exemplo."""
    window.show()
    QApplication.processEvents()  # o texto só quebra linha, e a altura só fecha, com a janela aberta
    window.refit()
    if focused := window.focusWidget():
        focused.clearFocus()  # botão com foco muda de tom
    QApplication.processEvents()
    picture = window.grab()
    height = picture.height() / K + 2 * margin
    image = scene(width, height, (width * 0.86, height * 0.95, height * 0.5))
    p = painter(image)
    p.drawPixmap(round((image.width() - picture.width()) / 2), round(margin * K), picture)
    p.end()
    return image


def market() -> QImage:
    item = MarketItem("Primed Flow", "primed_flow", None, 10)
    window = TradeWindow(DEFAULT_WHISPER_TEMPLATE)
    window.set_items(MarketItems([item]), "")
    window.search.setText("Primed Flow")
    window._choose_first()
    prices = ((28, 1, True), (30, 2, True), (30, 1, True), (32, 1, False))
    offers = tuple(SellOffer(f"Tenno{i}", price, count, 0, online) for i, (price, count, online) in enumerate(prices, 1))
    window.show_offers(OffersResult(item, 0, offers, tax=1_000_000, sales=Sales(30, 458)))
    return framed(window, 1000)


def codex() -> QImage:
    entry = IndexEntry("Nikana Prime", "Melee", "Nikana Prime", "")
    card = CodexCard(
        "Nikana Prime", "Corpo a corpo", "Ficha de exemplo. No overlay, aqui vêm a descrição e a foto do item.",
        (("Maestria", "MR 12"), ("Fabricação", "12h"), ("Comercializável", "só as peças"), ("Vaulted", "sim")),
        (Section("Como construir", (
            Row("Blade", ("65 ducats",), "", (Source("Meso N4 Relic (Radiant)", 10.0),)),
            Row("Hilt", ("100 ducats",), "", (Source("Axi N2 Relic (Radiant)", 10.0),)),
        )),),
    )
    window = CodexWindow(wishes=("Nikana Prime",))
    window._max_scroll = round(440 * K)
    window.open_entry(entry)
    window.show_card(CardResult(entry, card, price=ItemPrice("Nikana Prime Set", 40, sales=Sales(40, 250)), tax=6000))
    return framed(window, 1000)


def today() -> QImage:
    def task(kind: str, title: str, left: float, total: float, detail: str = "", *steps: tuple[str, str]) -> Task:
        return Task(f"{kind}:{title}", kind, title, NOW - hours(total - left), NOW + hours(left), detail, steps)

    tasks = [
        task("sortie", "Sortie", 9, 24, "Vay Hek", ("Rescue, Larissa (Neptune)", "Weapon Restriction: Sniper Only"),
             ("Defense, Hydron (Sedna)", "Eximus Stronghold"), ("Assassination, Oro (Earth)", "Enemy Armor")),
        task("archon", "Caçada do Archon", 62, 168, "Archon Amar", ("Mobile Defense, Augustus (Mars)", ""),
             ("Defense, Tharsis (Mars)", ""), ("Assassination, War (Mars)", "")),
        task("steel", "Loja do Steel Path", 62, 168, "", ("Umbra Forma Blueprint", "150 Steel Essence")),
        task("daily", "Kill 150 Enemies with a Melee Weapon", 10, 72, "1.000"),
        task("daily", "Open 3 Lockers", 34, 72, "1.000"),
        task("weekly", "Complete any 15 missions", 62, 168, "4.500"),
        task("weekly", "Kill 30 Eximus", 62, 168, "4.500"),
        task("weekly", "Complete 3 Sorties", 62, 168, "7.000"),
    ]
    marks = Marks()
    for done in (tasks[0], tasks[3], tasks[6]):
        marks.add(done.key, done.expires_at, NOW)
    window = TodayWindow(marks, now=lambda: NOW)
    window.set_tasks(tasks)
    window.set_wished([
        ("Orokin Catalyst", Offer("invasion", "1", "invasão em Pallas (Ceres), lado Corpus", (), NOW)),
        ("Nautilus Prime", Offer("varzia", "2", "com a Varzia", (), NOW, NOW + hours(317))),
    ])
    return framed(window, 1100)


def health() -> QImage:
    facts = Facts(
        visible=True, hotkey="Ctrl+Shift+O", window=Rect(0, 0, 1920, 1080), game_open=True, log=LogStatus.OK,
        mission="Hydron (Sedna)",
        reader=ReaderState("ready", read_ago=0.4, in_mission=True, buffs_ago=0.5, icons=5, named=0, unnamed=True),
        read_buffs=True, panels_off=(), world_error="", world_ago=40.0, lists_ready=True, lists_note="",
    )
    window = HealthWindow(lambda: diagnose(facts), VERSION)
    window.refresh()
    return framed(window, 1000)


def main() -> None:
    app = QApplication.instance() or QApplication([])  # guardado: sem ele o Qt fecha
    ui.window.window_scale = lambda: K  # as janelas no mesmo tamanho dos painéis
    ui.panels._now = lambda: NOW  # os relógios param, e a imagem sai sempre igual
    save(banner(), "banner")
    for name, text in TABS.items():
        save(tab(text, main=name == "baixar"), f"aba-{name}")
    save(hud(buffs, 1000, 400, 0, 425, (760, 330, 230)), "buffs")
    save(hud(world, 1000, 640, 920, 105, (230, 520, 280)), "mundo")
    save(hud(riven, 1000, 520, 0, 116, (760, 430, 280)), "riven")
    save(relic(), "reliquia")
    save(market(), "market")
    save(codex(), "codex")
    save(today(), "hoje")
    save(health(), "saude")


if __name__ == "__main__":
    main()
