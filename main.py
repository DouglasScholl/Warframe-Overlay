"""Ponto de entrada do WF Overlay.

Abre a janela do overlay sobre o jogo e o ícone na bandeja. Ciclos do mundo,
Baro e a tabela de drops vêm de APIs públicas. O mapa atual vem do EE.log
(quando a regex estiver calibrada) ou da escolha manual pela bandeja. A leitura
de tela alimenta o avaliador de riven (região dos cards) e o preço (área ao
redor do cursor, cuja posição é lida pelo Qt).

Uso:
    python main.py          acompanha a janela do jogo
    python main.py --demo   sem o jogo: cobre o monitor principal com dados de exemplo
"""

from __future__ import annotations

import logging
import logging.handlers
import os
import signal
import sys
import threading
from collections.abc import Callable
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path

from PySide6.QtCore import QCoreApplication, QEvent, Qt
from PySide6.QtWidgets import QApplication, QSystemTrayIcon

from config import DEFAULT_CONFIG, Config
from core.buff_catalog import sync_catalog
from core.buffs import BuffView
from core.calibration import CALIBRATION_FILE, CalibrationStore
from core.codex import CodexClient, CodexContext, CodexIndex, CodexLookup
from core.drops import DropTableLoader, default_cache_dir
from core.eelog import EELogTail, MissionMatcher, MissionWatcher, ToggleMatcher, default_log_path
from core.fissures import Fissure, FissureFilter
from core.game_window import Rect, find_game_rect, game_area, is_game_running, to_logical
from core.health import Monitor, diagnose
from core.hover import CursorState
from core.item_images import ItemImages
from core.item_names import ItemNames
from core.market import ItemPrice, MarketClient
from core.marks import MARKS_FILE, Marks
from core.notices import Notice, NoticeWatcher
from core.offers import Offer, wished
from core.trade import TradeLookup
from core.updater import install_kind
from core.version import VERSION
from core.process import lower_priority
from core.resources import ResourcesLoader
from core.riven import RivenGrade, StatGrade
from core.riven_data import RivenDataLoader
from core.sales import Sales
from core.screens import RewardTag, ScreenWorker
from core.settings import PANELS, UserSettings, default_settings_path, load_settings, save_settings
from core.today import Task
from core.worldstate import (
    BaroStatus,
    WorldCycle,
    WorldState,
    WorldStateClient,
    WorldStatePoller,
)
from ui.buff_editor import BuffEditorWindow
from ui.calibration import CalibrationController, CalibrationWindow
from ui.capture import CaptureShield
from ui.codex import CodexWindow
from ui.cursor import CursorTracker
from ui.fissures import FissuresWindow
from ui.health import HealthWindow
from ui.hotkey import GlobalHotkey
from ui.images import ImageStore
from ui.mission import MissionController
from ui.mission_loot import MissionLoot
from ui.mission_window import MissionWindow
from ui.overlay import OverlayWindow
from ui.settings import SettingsWindow
from ui.signals import OverlaySignals
from ui.theme import load_fonts
from ui.today import TodayWindow
from ui.tracker import GameWindowTracker, qt_screens
from ui.trade import TradeWindow
from ui.tray import TrayIcon, make_icon
from ui.update import UpdateController, UpdateWindow
from ui.welcome import WelcomeWindow


class GameLocator:
    """Onde está a imagem do jogo, com a resolução escolhida nas configurações.

    É consultado pela interface e pela thread do leitor; trocar a resolução vale na hora.
    """

    def __init__(self, title: str, resolution: str) -> None:
        self._title = title
        self.resolution = resolution

    def window(self) -> Rect | None:
        return find_game_rect(self._title)

    def native(self) -> Rect | None:
        """Em pixels da tela, para capturar."""
        window = self.window()
        return game_area(window, self.resolution) if window else None

    def logical(self) -> Rect | None:
        """Em coordenadas do Qt, para posicionar os painéis."""
        area = self.native()
        return to_logical(area, qt_screens()) if area else None


class Preferences:
    """As preferências salvas. Cada janela grava só o que é dela."""

    def __init__(self, settings: UserSettings, path: Path) -> None:
        self.current = settings
        self._path = path

    def save(self, new: UserSettings) -> None:
        """Da janela de configurações, que não conhece o filtro das fendas nem a lista de desejos."""
        self._write(replace(new, fissures=self.current.fissures, wishes=self.current.wishes))

    def save_fissures(self, wanted: FissureFilter) -> None:
        self._write(replace(self.current, fissures=wanted))

    def save_wishes(self, wishes: tuple[str, ...]) -> None:
        self._write(replace(self.current, wishes=wishes))

    def _write(self, settings: UserSettings) -> None:
        self.current = settings
        try:
            save_settings(settings, self._path)
        except OSError:
            logging.getLogger(__name__).exception("não foi possível salvar %s", self._path)


def locate_primary_screen() -> Rect:
    geo = QApplication.primaryScreen().geometry()
    return Rect(geo.x(), geo.y(), geo.width(), geo.height())


def emit_demo_data(signals: OverlaySignals) -> None:
    """Dados inventados, só para ver os painéis sem o jogo."""
    demo_stat = StatGrade("(demo) Stat", "%", 120.5, False, 100.0, 122.2, 92.3)
    signals.riven_changed.emit([RivenGrade("(demo) Arma", 8, False, (demo_stat,), 92.3)])
    signals.price_changed.emit(ItemPrice("(demo) Item", 15, sales=Sales(12, 210)))
    signals.drops_changed.emit(
        MissionLoot("(demo) Nó (Planeta)", "Planeta", ("(demo) Recurso A", "(demo) Recurso B"), ())
    )
    signals.rewards_changed.emit(
        [
            RewardTag("(demo) Item", ItemPrice("(demo) Item", 5, sales=Sales(4, 40)), 45, 0.42, 0.5),
            RewardTag("(demo) Melhor", ItemPrice("(demo) Melhor", 38, sales=Sales(35, 90)), 65, 0.58, 0.5),
        ]
    )
    signals.buffs_changed.emit(
        [
            BuffView("(demo) Buff", 3, "Critical Chance", "+6%", "13,5s"),
            BuffView("(demo) Energia", None, "Energy Recovery", "", "23,9s"),
            BuffView("(demo) Debuff", None, "armadura", "", "6,0s", debuff=True),
            BuffView("(demo) Acabou", attribute="Fire Rate", active=False),
        ]
    )
    now = datetime.now(UTC)
    signals.cycles_changed.emit([
            WorldCycle("(demo) Ciclo", "day", now + timedelta(minutes=26), now - timedelta(minutes=74)),
            WorldCycle("(demo) Outro", "night", now + timedelta(minutes=40), now - timedelta(minutes=10)),
        ])
    signals.baro_changed.emit(
        BaroStatus(
            "(demo) Relay",
            now - timedelta(days=1),
            now + timedelta(days=1),
            ("(demo) Arma",),
            ("Primed (demo) Mod A", "Primed (demo) Mod B"),
        )
    )
    signals.fissures_changed.emit(
        [Fissure("(demo)", "Axi", "(demo) Missão", "(demo) Nó", now - timedelta(minutes=20), now + timedelta(minutes=70))]
    )
    def task(kind: str, title: str, detail: str = "", steps: tuple[tuple[str, str], ...] = ()) -> Task:
        return Task(f"demo:{kind}:{title}", kind, title, now, now + timedelta(hours=9), detail, steps)

    signals.tasks_changed.emit(
        [
            task("sortie", "Sortie", "(demo) Chefe", (("(demo) Missão", "(demo) condição"),)),
            task("archon", "Caçada do Archon", "(demo) Archon", (("(demo) Missão", ""),)),
            task("steel", "Loja do Steel Path", "", (("(demo) Item", "75 Steel Essence"),)),
            task("daily", "(demo) Ato do dia", "(demo) o que fazer"),
            task("weekly", "(demo) Ato da semana", "(demo) o que fazer"),
        ]
    )
    signals.offers_changed.emit(
        [Offer("invasion", "demo", "invasão em (demo) Nó, lado Corpus", ("(demo) Item",), now)]
    )
    signals.notice.emit(Notice("baro", "(demo) Baro chegou", "(demo) Relay", now, now + timedelta(days=2)))


def publish_world(signals: OverlaySignals, state: WorldState, watcher: NoticeWatcher, now: datetime) -> None:
    """Repassa o estado do mundo à UI. Roda na thread do poller; os sinais Qt
    entregam na thread da interface."""
    signals.cycles_changed.emit(list(state.cycles))
    signals.baro_changed.emit(state.baro)
    signals.fissures_changed.emit(list(state.fissures))
    signals.world_note_changed.emit(state.error or "")
    signals.tasks_changed.emit(list(state.tasks))
    signals.offers_changed.emit(list(state.all_offers()))
    for notice in watcher.update(state, now):
        signals.notice.emit(notice)


def publish_reward_notices(
    signals: OverlaySignals, tags: list[RewardTag], watcher: NoticeWatcher, now: datetime
) -> None:
    """Recompensas na tela: avisa se alguma está na lista de desejos. Roda na thread da interface."""
    for notice in watcher.rewards([tag.name for tag in tags], now):
        signals.notice.emit(notice)


def start_today(
    signals: OverlaySignals, tray: TrayIcon, marks: Marks, wishes: tuple[str, ...]
) -> tuple[TodayWindow, Callable[[tuple[str, ...]], None]]:
    """Janela "Hoje no Warframe". A função devolvida troca a lista de desejos dela."""
    window = TodayWindow(marks)
    offers: list[Offer] = []

    def show() -> None:
        window.set_wished(wished(offers, wishes, datetime.now(UTC)))

    def set_offers(found: list[Offer]) -> None:
        offers[:] = found
        show()

    def set_wishes(new: tuple[str, ...]) -> None:
        nonlocal wishes
        wishes = new
        show()

    signals.tasks_changed.connect(window.set_tasks)
    signals.offers_changed.connect(set_offers)
    tray.today_requested.connect(window.open)
    return window, set_wishes


def help_actions(tray: TrayIcon, overlay: OverlayWindow) -> dict[str, Callable[[], None]]:
    """O que faz o botão de cada linha da janela de saúde."""
    return {
        "show": lambda: overlay.set_user_visible(True),
        "mission": tray.pick_mission_requested.emit,
        "settings": tray.settings_requested.emit,
        "calibrate": tray.calibration_requested.emit,
        "buffs": tray.buffs_requested.emit,
    }


def start_help(
    monitor: Monitor,
    tray: TrayIcon,
    overlay: OverlayWindow,
    settings_window: SettingsWindow,
    preferences: Preferences,
    window: Callable[[], Rect | None],
    first_run: bool,
    on_first_done: Callable[[], None],
) -> tuple[HealthWindow, WelcomeWindow]:
    """Saúde do overlay e o passo a passo, que abre sozinho só na primeira vez."""

    def check():
        return diagnose(monitor.facts())

    health, welcome = HealthWindow(check, VERSION), WelcomeWindow(preferences.current, check)
    actions = help_actions(tray, overlay)
    for source in (health, welcome):
        source.action_requested.connect(lambda action: actions[action]())
    welcome.chosen.connect(settings_window.choose)

    def guide() -> None:
        health.hide()
        welcome.set_settings(preferences.current)
        welcome.set_window(window())
        welcome.open()

    health.guide_requested.connect(guide)
    tray.health_requested.connect(health.open)
    if first_run:
        welcome.finished.connect(on_first_done, Qt.ConnectionType.SingleShotConnection)
        guide()
    return health, welcome


def start_mission_tracking(
    config: Config,
    signals: OverlaySignals,
    tray: TrayIcon,
    app: QApplication,
    mission_window: MissionWindow,
    on_reward_screen: Callable[[bool], None] | None = None,
    on_new_mission: Callable[[bool], None] | None = None,
    game_open: Callable[[], bool] = lambda: False,
    monitor: Monitor | None = None,
) -> MissionController:
    """Liga mapa atual e recursos: dados em segundo plano, EE.log se calibrado."""
    matcher = MissionMatcher(config.eelog_mission_pattern, config.eelog_mission_end_pattern)
    controller = MissionController(
        signals, log_calibrated=matcher.calibrated, ask=mission_window.ask, parent=app
    )
    tray.pick_mission_requested.connect(controller.choose_manually)

    def load() -> None:
        controller.resources_loaded.emit(ResourcesLoader(default_cache_dir()).load())
        controller.table_loaded.emit(DropTableLoader(default_cache_dir()).load())

    threading.Thread(target=load, name="wf-overlay-mission-data", daemon=True).start()

    def on_rewards(is_open: bool) -> None:
        if is_open:
            signals.combat_changed.emit(False)  # a missão acabou: painéis de volta
        if on_reward_screen is not None:
            on_reward_screen(is_open)

    def on_mission(mission: str) -> None:
        logging.getLogger(__name__).info("EE.log: %s", "missão começou" if mission else "fora de missão")
        if not mission:
            signals.combat_changed.emit(False)  # voltou para a nave
        if on_new_mission is not None:
            on_new_mission(bool(mission))  # lista de buffs do zero; na nave, painel some
        controller.mission_detected.emit(mission)

    toggles = tuple(
        (toggle, callback)
        for toggle, callback in (
            (
                ToggleMatcher(config.eelog_rewards_open_pattern, config.eelog_rewards_close_pattern),
                on_rewards,
            ),
            (
                ToggleMatcher(config.eelog_combat_start_pattern, config.eelog_combat_end_pattern),
                signals.combat_changed.emit,
            ),
        )
        if toggle.calibrated
    )
    log_path = config.eelog_path or default_log_path()
    if (matcher.calibrated or toggles) and log_path is not None:
        watcher = MissionWatcher(
            EELogTail(log_path),
            matcher,
            on_mission,
            controller.log_status_changed.emit,
            toggles=toggles,
            game_open=game_open,
        )
        app.aboutToQuit.connect(watcher.stop)
        if monitor is not None:
            monitor.log = watcher
        if on_new_mission is not None:
            # Com o EE.log, começa "fora de missão": o painel de buffs só liga quando
            # o log mostrar uma missão, nova ou já em andamento (por isso antes do start).
            on_new_mission(False)
            # Escolher a missão à mão também conta: o log pode não ter mostrado a atual.
            controller.mission_chosen.connect(lambda name: on_new_mission(True))
        watcher.start()
    return controller


def start_screen_reading(
    config: Config,
    signals: OverlaySignals,
    app: QApplication,
    client: MarketClient,
    calibration: CalibrationStore,
    locator: GameLocator,
    monitor: Monitor,
) -> ScreenWorker:
    """Liga a leitura de tela: uma thread só, que lê conforme a tela do jogo."""
    cursor = CursorState()
    tracker = CursorTracker(cursor, 500, parent=app)

    def load():
        riven = RivenDataLoader(default_cache_dir()).load()
        market = client.load_items()
        notes = [note for note in (riven.note, market.note) if note]
        signals.riven_note_changed.emit(riven.note or "")
        signals.price_note_changed.emit(market.note or "")
        monitor.lists_note, monitor.lists_ready = "; ".join(notes), True
        if notes:
            logging.getLogger(__name__).warning("dados incompletos: %s", monitor.lists_note)
        return riven.data, market.items

    def on_rivens(grades: list[RivenGrade], note: str) -> None:
        signals.riven_changed.emit(grades)
        signals.riven_note_changed.emit(note or "")

    worker = ScreenWorker(
        config,
        locator.native,
        cursor.get,
        client,
        load,
        on_rivens,
        signals.rewards_changed.emit,
        signals.price_changed.emit,
        lambda note: signals.riven_note_changed.emit(note or ""),
        on_buffs=signals.buffs_changed.emit if config.read_buffs else None,
        on_unnamed=signals.buffs_unnamed_changed.emit,
        buff_folder=buff_folder(),
        profile=calibration.profile,
    )
    monitor.reader = worker.state
    app.aboutToQuit.connect(worker.stop)
    tracker.start()
    worker.start()
    return worker


def start_recording(
    signals: OverlaySignals, tray: TrayIcon, set_recording: Callable[[bool, Callable[[bool, str, Path | None], None]], None]
) -> None:
    """Gravar buffs, na bandeja. O leitor responde na thread dele: a volta passa pelo sinal."""

    def tell(on: bool, text: str, folder: Path | None) -> None:
        signals.recording_changed.emit(on, text, str(folder or ""))

    signals.recording_changed.connect(tray.show_recording)
    tray.recording_requested.connect(lambda on: set_recording(on, tell))


def start_trade(
    config: Config, signals: OverlaySignals, app: QApplication, client: MarketClient, images: ImageStore
) -> TradeWindow:
    """Consulta de compra: janela aberta pelo atalho; a rede só começa na primeira vez."""
    window = TradeWindow(config.whisper_template, images)
    lookup = TradeLookup(client, signals.trade_items_changed.emit, signals.trade_offers_changed.emit)
    signals.trade_items_changed.connect(window.set_items)
    signals.trade_offers_changed.connect(window.show_offers)
    window.offers_requested.connect(lookup.request_offers)
    app.aboutToQuit.connect(lookup.stop)

    def toggle() -> None:
        if lookup.ident is None:  # ainda não iniciada
            lookup.start()
        window.toggle()

    hotkey = GlobalHotkey(config.trade_hotkey, parent=app)
    hotkey.activated.connect(toggle)
    if not hotkey.register():
        logging.getLogger(__name__).info("consulta de compra sem atalho (%s)", config.trade_hotkey)
    app.aboutToQuit.connect(hotkey.unregister)
    return window


def start_codex(
    config: Config,
    signals: OverlaySignals,
    app: QApplication,
    market: MarketClient,
    images: ImageStore,
    wishes: tuple[str, ...],
) -> CodexWindow:
    """Codex: janela aberta pelo atalho; a rede só começa na primeira vez."""
    window = CodexWindow(images, wishes)

    def prepare(context: CodexContext) -> None:
        # Recompensas de missão e recursos por planeta: do cache em disco quando possível.
        context.drops = DropTableLoader(default_cache_dir()).load().table
        context.resources = ResourcesLoader(default_cache_dir()).load().resources

    lookup = CodexLookup(
        CodexClient(default_cache_dir()),
        signals.codex_index_changed.emit,
        signals.codex_card_changed.emit,
        prepare,
        market,
    )
    signals.codex_index_changed.connect(window.set_index)
    signals.codex_card_changed.connect(window.show_card)
    window.card_requested.connect(lookup.request)
    app.aboutToQuit.connect(lookup.stop)

    def toggle() -> None:
        if lookup.ident is None:  # ainda não iniciada
            lookup.start()
        window.toggle()

    hotkey = GlobalHotkey(config.codex_hotkey, parent=app)
    hotkey.activated.connect(toggle)
    if not hotkey.register():
        logging.getLogger(__name__).info("codex sem atalho (%s)", config.codex_hotkey)
    app.aboutToQuit.connect(hotkey.unregister)
    return window


def shared_index() -> Callable[[], CodexIndex | None]:
    """O índice do Codex, carregado uma vez só para as imagens e para os nomes (threads diferentes)."""
    client, lock = CodexClient(default_cache_dir()), threading.Lock()
    kept: CodexIndex | None = None

    def load() -> CodexIndex | None:
        nonlocal kept
        with lock:
            if kept is None:
                kept = client.load_index()[0]
            return kept

    return load


def start_images(
    signals: OverlaySignals, app: QApplication, load_index: Callable[[], CodexIndex | None]
) -> ImageStore:
    """Imagens dos itens: a interface pede, a thread do core baixa e guarda em disco."""
    store = ImageStore(app)
    loader = ItemImages(default_cache_dir(), load_index, signals.image_ready.emit)
    signals.image_ready.connect(store.add)
    store.wanted.connect(loader.request)
    app.aboutToQuit.connect(loader.stop)
    loader.start()
    return store


def bring_new_buffs(folder: Path) -> None:
    """Depois de atualizar, os buffs novos do catálogo já entram no cadastro."""
    try:
        added = sync_catalog(folder)
    except OSError as exc:
        logging.warning("não foi possível trazer os buffs novos do catálogo: %s", exc)
        return
    if added:
        logging.info("%d buffs novos do catálogo entraram no cadastro", added)


def buff_folder() -> Path:
    """Pasta dos buffs aprendidos, do efeitos.json e do índice da wiki."""
    return default_cache_dir().parent / "buffs"


def log_path() -> Path:
    return default_settings_path().parent / "overlay.log"


def setup_logging() -> None:
    """Console no modo de desenvolvimento; arquivo no .exe, que não tem console."""
    fmt = "%(asctime)s %(name)s: %(message)s"
    if getattr(sys, "frozen", False):
        # Sem console, stdout/stderr vêm como None; algumas bibliotecas escrevem neles.
        for name in ("stdout", "stderr"):
            if getattr(sys, name) is None:
                setattr(sys, name, open(os.devnull, "w", encoding="utf-8"))
        path = log_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        handler = logging.handlers.RotatingFileHandler(
            path, maxBytes=1_000_000, backupCount=2, encoding="utf-8"
        )
        logging.basicConfig(level=logging.INFO, format=fmt, handlers=[handler])
    else:
        logging.basicConfig(level=logging.INFO, format=fmt)


def start_updates(config: Config, tray: TrayIcon, app: QApplication, automatic: bool) -> UpdateController:
    """Liga "Procurar atualizações" ao menu; automatic = também consulta sozinho, 1x por dia."""
    controller = UpdateController(
        config.update_repo, VERSION, install_kind(), default_settings_path().parent, tray, app.quit, parent=app
    )
    tray.update_requested.connect(controller.check_now)
    controller.start(automatic)
    return controller


def selftest() -> int:
    """Confere se o pacote está completo: Qt, ícone, telas e o OCR com seus modelos.

    Usado pelo build (GitHub Actions) para não publicar um .exe quebrado.
    """
    import numpy as np

    from core.ocr import OcrEngine

    app = QApplication.instance() or QApplication(sys.argv[:1])
    app.setWindowIcon(make_icon())
    if not load_fonts():
        print("selftest: fontes não foram empacotadas")
        return 1
    settings = UserSettings()
    windows = [
        OverlayWindow(), CodexWindow(), TradeWindow("{user} {item} {platinum}"), UpdateWindow(), CalibrationWindow(),
        MissionWindow(), TodayWindow(Marks()), HealthWindow(list, VERSION), WelcomeWindow(settings, list),
    ]
    engine = OcrEngine()
    engine.read_preprocessed(np.zeros((32, 96, 3), np.uint8))
    for window in windows:
        window.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    from core.buff_icons import load_bank

    if not len(load_bank()):
        print("selftest: ícones dos buffs não foram empacotados")
        return 1
    from core.http import tls_context

    if len(tls_context().get_ca_certs()) < 50:
        print("selftest: certificados não foram empacotados")
        return 1
    print(f"selftest ok (v{VERSION})")
    return 0


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    demo = "--demo" in args
    settings_path = default_settings_path()
    settings = load_settings(settings_path)
    config = settings.apply(DEFAULT_CONFIG)

    setup_logging()
    if "--selftest" in args:
        return selftest()
    lower_priority()  # o jogo tem a CPU primeiro
    first_run = not settings_path.exists()
    if first_run and not demo:
        try:
            save_settings(settings, settings_path)  # o aviso da bandeja aparece só uma vez
        except OSError:
            pass
    app = QApplication(sys.argv[:1])
    app.setApplicationName("WF Overlay")
    app.setWindowIcon(make_icon())
    app.setQuitOnLastWindowClosed(False)
    signal.signal(signal.SIGINT, signal.SIG_DFL)  # Ctrl+C no terminal encerra

    shield = CaptureShield(app, config.hide_from_capture and not demo)
    signals = OverlaySignals()
    load_index = shared_index()
    images = ImageStore(app) if demo else start_images(signals, app, load_index)
    overlay = OverlayWindow(
        hide_in_combat=config.hide_in_combat,
        combat_show_delay_ms=config.combat_show_delay_ms,
        images=images,
    )
    overlay.connect_signals(signals)

    locator = GameLocator(config.game_window_title, settings.resolution)
    locate = locate_primary_screen if demo else locator.logical
    tracker = GameWindowTracker(locate, config.window_poll_ms)
    tracker.rect_changed.connect(overlay.set_game_rect)

    for key in PANELS:
        overlay.set_panel_enabled(key, settings.panel_enabled(key))
    overlay.set_look(settings.hud_size, settings.hud_background)
    settings_window = SettingsWindow(settings, overlay.set_panel_enabled)
    settings_window.look_changed.connect(overlay.set_look)

    preferences = Preferences(settings, settings_path)
    marks = Marks() if demo else Marks(settings_path.parent / MARKS_FILE)
    watcher = NoticeWatcher(settings.notices, settings.fissures, settings.wishes, marks)
    overlay.fissures.set_filter(settings.fissures)
    overlay.rewards.set_ducat_limit(settings.ducat_limit)
    overlay.rewards.set_wishes(settings.wishes)
    overlay.baro.set_wishes(settings.wishes)
    signals.rewards_changed.connect(lambda tags: publish_reward_notices(signals, tags, watcher, datetime.now(UTC)))
    fissures_window = FissuresWindow(settings.fissures)
    signals.fissures_changed.connect(lambda found: fissures_window.set_fissures(found, datetime.now(UTC)))

    def on_fissures(wanted: FissureFilter) -> None:
        overlay.fissures.set_filter(wanted)
        watcher.fissures = wanted
        preferences.save_fissures(wanted)

    fissures_window.changed.connect(on_fissures)

    tray = TrayIcon(overlay)
    _, set_today_wishes = start_today(signals, tray, marks, settings.wishes)

    def on_wishes(wishes: tuple[str, ...]) -> None:
        set_today_wishes(wishes)
        overlay.rewards.set_wishes(wishes)
        overlay.baro.set_wishes(wishes)
        watcher.wishes = wishes
        preferences.save_wishes(wishes)

    def on_saved(new: UserSettings) -> None:
        locator.resolution = new.resolution
        shield.set_hide(new.hide_from_capture and not demo)
        watcher.enabled = new.notices
        overlay.rewards.set_ducat_limit(new.ducat_limit)
        preferences.save(new)

    settings_window.saved.connect(on_saved)

    tray.settings_requested.connect(lambda: settings_window.set_window(locator.window()))
    tray.settings_requested.connect(settings_window.open)
    if not demo:
        bring_new_buffs(buff_folder())
    buff_editor = BuffEditorWindow(buff_folder(), lambda: None)
    tray.buffs_requested.connect(buff_editor.open)
    tray.fissures_requested.connect(fissures_window.open)
    mission_window = MissionWindow()
    signals.message.connect(tray.notify)
    if QSystemTrayIcon.isSystemTrayAvailable():
        tray.show()
    else:
        print("Bandeja do sistema indisponível: feche com Ctrl+C no terminal.")

    shown_hotkey = None
    if config.toggle_hotkey:
        hotkey = GlobalHotkey(config.toggle_hotkey, parent=app)
        hotkey.activated.connect(overlay.toggle)
        if hotkey.register():
            shown_hotkey = config.toggle_hotkey
            tray.setToolTip(f"WF Overlay ({config.toggle_hotkey} mostra/oculta)")
        app.aboutToQuit.connect(hotkey.unregister)

    def game_open() -> bool:
        return is_game_running(config.game_window_title)

    monitor = Monitor(
        window=locate_primary_screen if demo else locator.window,
        game_open=game_open,
        visible=overlay.user_visible,
        hotkey=shown_hotkey,
        read_buffs=config.read_buffs,
        panels_off=lambda: tuple(text for key, text in PANELS.items() if not preferences.current.panel_enabled(key)),
    )

    if demo:
        emit_demo_data(signals)
    else:
        names = ItemNames(lambda: index.names if (index := load_index()) else {})
        app.aboutToQuit.connect(names.stop)
        names.start()

        def on_world(state: WorldState) -> None:
            monitor.world = state
            publish_world(signals, state, watcher, datetime.now(UTC))

        poller = WorldStatePoller(WorldStateClient(names=lambda: names.current, cache_dir=default_cache_dir()), on_world)
        app.aboutToQuit.connect(poller.stop)
        poller.start()
        market = MarketClient(default_cache_dir())  # um cliente só: limite de 3 req/s no total
        calibration = CalibrationStore(default_settings_path().parent / CALIBRATION_FILE)
        screen = start_screen_reading(config, signals, app, market, calibration, locator, monitor)
        calibrator = CalibrationController(screen, calibration, signals.message.emit, parent=app)
        tray.calibration_requested.connect(calibrator.start)
        buff_editor.set_on_saved(screen.reload_buffs)
        def diagnostic() -> None:
            signals.message.emit("Volte para o jogo: o HUD será capturado em 5 segundos.")
            screen.request_diagnostic(signals.message.emit)

        tray.diagnostic_requested.connect(diagnostic)
        start_recording(signals, tray, screen.set_recording)
        start_mission_tracking(
            config, signals, tray, app, mission_window, screen.set_reward_screen, screen.reset_buffs,
            game_open=game_open, monitor=monitor,
        )
        if config.trade_hotkey:
            start_trade(config, signals, app, market, images)
        if config.codex_hotkey:
            codex = start_codex(config, signals, app, market, images, settings.wishes)
            codex.wishes_changed.connect(on_wishes)
    start_help(
        monitor, tray, overlay, settings_window, preferences, monitor.window, first_run and not demo,
        on_first_done=lambda: tray.notify(
            "O ícone do overlay, um planeta branco com um anel, fica aqui na bandeja (talvez escondido na setinha ^). "
            "Clique com o botão direito para o resto.",
            "WF Overlay rodando",
        ),
    )
    start_updates(config, tray, app, automatic=settings.check_updates and not demo)
    tracker.start()
    code = app.exec()
    # Fecha as janelas antes do QApplication sumir; se o coletor do Python as
    # apagar depois dele, o processo cai na saída.
    for widget in QApplication.topLevelWidgets():
        widget.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    return code


if __name__ == "__main__":
    sys.exit(main())
