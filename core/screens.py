"""Leitor de tela único: descobre em que tela o jogador está e só então lê.

Antes havia dois OCRs rodando o tempo todo, o que causava travamentos no jogo.
Agora, a cada segundo, lê-se só o cabeçalho da tela (uma faixa pequena, ~50 ms):

- "INVENTORY / MODS"       -> lê os cards de riven e dá nota;
- "VOID FISSURE / REWARDS" -> lê os nomes das recompensas e busca os preços;
- outro "INVENTORY"        -> preço do item sob o cursor;
- qualquer outra tela (inclusive em missão) -> nada é lido.

Tudo roda em UMA thread, com o OCR limitado a um núcleo.
"""

from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, replace
from pathlib import Path

from config import Config, Region
from core.buff_catalog import with_limits
from core.buff_memory import MEMORY_FILE, LookMemory
from core.buff_recorder import RECORDINGS_FOLDER, BuffRecorder
from core.buffs import (
    EFFECTS_FILE,
    BuffReader,
    BuffView,
    Registry,
    Seen,
    read_effects_table,
    sample_saver,
    save_diagnostic,
)
from core.calibration import DEFAULT_PROFILE, HEADER_REGION, REWARD_NAMES_REGION, Profile
from core.calibration_preview import CalibrationFrame, Preview, make_frame, preview
from core.game_window import Rect
from core.hover import HoverReader, Point
from core.market import ItemPrice, MarketClient, MarketItems
from core.nameless import NAMELESS_FILE, NamelessBuffs
from core.ocr import LineReader, OcrEngine, OcrSetupError, RegionGrabber, TextLine, preprocess
from core.riven import RivenCard, RivenError, RivenGrade, evaluate
from core.riven_card import parse_cards
from core.riven_data import RivenData
from core.screen import ChangeDetector, ScreenGrabber, region_to_pixels
from core.screen_kind import Screen, classify_header
from core.unknown_buffs import UNKNOWN_FILE, UnknownBuffs

log = logging.getLogger(__name__)

HEADER_INTERVAL = 1.0  # segundos entre leituras do cabeçalho
RIVEN_INTERVAL = 2.0
REWARDS_INTERVAL = 1.0
SALES_PATIENCE = 3.0  # segundos esperando por quanto as recompensas costumam sair
MAX_CARDS = 2
NO_BUFFS = "A leitura de buffs não está funcionando: veja Saúde do overlay."


@dataclass(frozen=True)
class RewardTag:
    """Preço de uma recompensa e onde desenhá-lo (frações da janela do jogo)."""

    name: str
    price: ItemPrice
    ducats: int | None
    x: float
    y: float


@dataclass(frozen=True)
class ReaderState:
    """Como está o leitor agora, para a janela de saúde. Os *_ago são segundos; None = nunca."""

    stage: str = "loading"  # "loading", "ready" ou "failed"
    problem: str = ""  # por que falhou, ou a falha da última volta
    paused: bool = False  # calibração aberta
    read_ago: float | None = None  # última volta que leu a tela do jogo
    screen: Screen = Screen.OTHER
    in_mission: bool | None = None
    buffs_ago: float | None = None  # último ícone de buff visto nesta missão
    icons: int = 0  # buffs na tela agora...
    named: int = 0  # ...e quantos deles têm nome
    unnamed: bool = False  # há um tempo sem conseguir dar nome a nenhum


class ScreenReader:
    """Um passo de leitura por chamada de step(). Sem thread própria (testável)."""

    def __init__(
        self,
        config: Config,
        grabber: RegionGrabber,
        engine: LineReader,
        locate: Callable[[], Rect | None],
        cursor: Callable[[], Point | None],
        riven_data: RivenData | None,
        items: MarketItems | None,
        client: MarketClient,
        on_rivens: Callable[[list[RivenGrade], str], None],
        on_rewards: Callable[[list[RewardTag]], None],
        on_price: Callable[[ItemPrice | None], None],
        clock: Callable[[], float] = time.monotonic,
        buffs: BuffReader | None = None,
        profile: Callable[[Rect], Profile] = lambda game: DEFAULT_PROFILE,
    ) -> None:
        self._config = config
        self._profile = profile
        self.buffs = buffs
        self._grabber = grabber
        self._engine = engine
        self._locate = locate
        self.riven_data = riven_data
        self.items = items
        self._client = client
        self._on_rivens = on_rivens
        self._on_rewards = on_rewards
        self._on_price = on_price
        self._clock = clock
        self._detector = ChangeDetector()
        self._hover = (
            HoverReader(items, client, grabber, engine, cursor, locate, on_price, config.hover_box)
            if items is not None
            else None
        )
        self.screen = Screen.OTHER
        self._header_at = float("-inf")
        self._riven_at = float("-inf")
        self._rewards_at = float("-inf")
        self._cards: tuple[RivenCard, ...] = ()
        self._shown: set[str] = set()  # rivens cuja nota está no painel
        self._reward_names: tuple[str, ...] = ()
        self._reward_region: Region | None = None
        self.read_at: float | None = None  # última volta com o jogo na tela
        # Aviso do EE.log: True = tela de recompensa aberta, False = fechou,
        # None = sem aviso (vale o cabeçalho lido na tela).
        self.log_rewards: bool | None = None
        # EE.log: True = em missão, False = na nave, None = sem log (lê sempre).
        self.in_mission: bool | None = None
        self._leaving: Screen | None = None  # tela vista uma vez ao sair de uma de interesse

    def step(self) -> None:
        game = self._locate()
        if game is None:
            self.read_at = None
            self._set_screen(Screen.OTHER)
            if self.buffs is not None and self.in_mission is None:
                self.buffs.clear()  # sem EE.log não dá para saber se a missão continua
            return
        now = self._clock()
        if self.log_rewards is True:
            self._set_screen(Screen.REWARDS)  # sem esperar o cabeçalho
        elif self.log_rewards is False:
            self.log_rewards = None
            if self.screen is Screen.REWARDS:
                self._set_screen(Screen.OTHER)
                self._detector.forget("header")
        elif now - self._header_at >= HEADER_INTERVAL:
            self._header_at = now
            image = self._grabber.capture_region(self._profile(game).box("header"), game)
            if self._detector.changed("header", image) or self._leaving is not None:
                self._from_header(classify_header(self._engine.read_text(image)))

        if self.screen is Screen.MODS:
            self._read_rivens(game, now)
        elif self.screen is Screen.REWARDS:
            self._read_rewards(game, now)
        elif self.screen is Screen.INVENTORY and self._hover is not None:
            self._hover.step()
        elif self.screen is Screen.OTHER and self.buffs is not None and self.in_mission is not False:
            # Só em missão: na nave e no mapa de navegação há ícones azuis que não são buffs.
            self.buffs.step(game)
        self.read_at = now

    def _from_header(self, screen: Screen) -> None:
        """Troca de tela pelo cabeçalho, com cuidado para não piscar.

        Entrar numa tela de interesse é imediato. Sair dela exige duas leituras
        seguidas de outra tela: na tela de reroll o cabeçalho fica escurecido e
        o OCR às vezes erra uma leitura, o que apagava o painel do riven.
        """
        if screen is self.screen or self.screen is Screen.OTHER:
            self._leaving = None
            self._set_screen(screen)
            return
        if self._leaving is screen:
            self._leaving = None
            self._set_screen(screen)
        else:
            self._leaving = screen  # confirma na próxima leitura

    def _set_screen(self, screen: Screen) -> None:
        if screen is self.screen:
            return
        previous, self.screen = self.screen, screen
        if previous is Screen.OTHER and self.buffs is not None and self.in_mission is None:
            # Com EE.log a lista vale a missão inteira (menu e alt-tab não apagam);
            # quem zera é reset_buffs, ao começar outra missão ou voltar à nave.
            self.buffs.clear()
        for name in ("riven", "rewards"):
            self._detector.forget(name)
        self._riven_at = self._rewards_at = float("-inf")
        if previous is Screen.MODS:
            self._cards = ()
            self._shown = set()
            self._on_rivens([], "")
        elif previous is Screen.REWARDS:
            self._reward_names = ()
            self._on_rewards([])
        elif previous is Screen.INVENTORY:
            self._on_price(None)

    def _lines(self, name: str, region: Region, game: Rect) -> list[TextLine] | None:
        """Linhas do OCR da região, ou None se a imagem não mudou."""
        image = self._grabber.capture_region(region, game)
        if not self._detector.changed(name, image):
            return None
        return self._engine.read_preprocessed(preprocess(image, self._engine.settings))

    def _read_rivens(self, game: Rect, now: float) -> None:
        if self.riven_data is None or now - self._riven_at < RIVEN_INTERVAL:
            return
        self._riven_at = now
        lines = self._lines("riven", self._profile(game).box("riven"), game)
        if lines is None:
            return
        cards = tuple(p.card for p in parse_cards(lines, self.riven_data)[:MAX_CARDS])
        if cards == self._cards:
            return
        self._cards = cards
        grades, note = [], ""
        for card in cards:
            try:
                grades.append(evaluate(card, self.riven_data))
            except RivenError as exc:
                note = f"riven: {exc}"
                # Fica no console para diagnóstico: é o que o OCR leu de fato.
                log.warning("%s | card=%s | linhas=%s", note, card, [line.text for line in lines])
        # O OCR erra um dígito de vez em quando. Uma leitura pior que a que já
        # está na tela (menos cards avaliados, dos mesmos rivens) é descartada,
        # para o painel não ficar piscando entre resultado e erro.
        titles = {grade.name for grade in grades}
        seen = {card.title or card.weapon for card in cards}
        if len(grades) < len(self._shown) and seen & self._shown:
            return
        self._shown = titles
        self._on_rivens(grades, "" if grades else note)

    def _read_rewards(self, game: Rect, now: float) -> None:
        if self.items is None or now - self._rewards_at < REWARDS_INTERVAL:
            return
        self._rewards_at = now
        profile = self._profile(game)
        region = profile.box("rewards")
        if region != self._reward_region:  # recalibrado: refaz as etiquetas no lugar novo
            self._reward_region, self._reward_names = region, ()
            self._detector.forget("rewards")
        lines = self._lines("rewards", region, game)
        if lines is None:
            return
        found = sorted(self.items.locate(lines), key=lambda pair: pair[1].left)
        names = tuple(item.name for item, _ in found)
        # Uma leitura vazia ou igual à anterior não apaga o que já está na tela:
        # os preços ficam até a tela de recompensas sair.
        if not names or names == self._reward_names:
            return
        self._reward_names = names
        area = region_to_pixels(region, game)
        tags = []
        for item, box in found:
            center = area.left - game.left + box.left + box.width / 2
            tags.append(
                RewardTag(
                    item.name,
                    self._client.lowest_sell(item),
                    item.ducats,
                    center / game.width,
                    profile.reward_label_y,
                )
            )
        self._on_rewards(list(tags))
        # Por quanto costuma sair chega logo depois, sem segurar os preços.
        started, known = self._clock(), False
        for i, (item, _) in enumerate(found):
            if self._clock() - started > SALES_PATIENCE:
                break  # site lento: a tela pode fechar, e os preços precisam sair com ela
            sales = self._client.sales(item)
            if sales is not None:
                tags[i], known = replace(tags[i], price=replace(tags[i].price, sales=sales)), True
        if known:
            self._on_rewards(list(tags))


class ScreenWorker(threading.Thread):
    """Roda o ScreenReader em uma thread própria.

    load: chamado nesta thread para buscar os dados (rede/cache); devolve
        (dados de riven ou None, itens do market ou None).
    Os callbacks rodam NA THREAD DO WORKER: use sinais Qt.
    """

    def __init__(
        self,
        config: Config,
        locate: Callable[[], Rect | None],
        cursor: Callable[[], Point | None],
        client: MarketClient,
        load: Callable[[], tuple[RivenData | None, MarketItems | None]],
        on_rivens: Callable[[list[RivenGrade], str], None],
        on_rewards: Callable[[list[RewardTag]], None],
        on_price: Callable[[ItemPrice | None], None],
        on_note: Callable[[str], None],
        tick_seconds: float = 0.5,
        on_buffs: Callable[[list[BuffView]], None] | None = None,
        on_unnamed: Callable[[int], None] = lambda count: None,
        buff_folder: Path | None = None,
        engine_factory: Callable[[], LineReader] = OcrEngine,
        grabber_factory: Callable[[], RegionGrabber] = ScreenGrabber,
        profile: Callable[[Rect], Profile] = lambda game: DEFAULT_PROFILE,
    ) -> None:
        super().__init__(name="wf-overlay-screen", daemon=True)
        self._profile = profile
        self._paused = False
        self._frame_request: tuple[float, Callable[[CalibrationFrame | None, str], None]] | None = None
        self._preview_request: tuple[CalibrationFrame, Profile, str, Callable[[Preview], None]] | None = None
        self._config = config
        self._locate = locate
        self._cursor = cursor
        self._client = client
        self._load = load
        self._callbacks = (on_rivens, on_rewards, on_price)
        self._on_note = on_note
        self._tick = tick_seconds
        self._engine_factory = engine_factory
        self._grabber_factory = grabber_factory
        self._stop_event = threading.Event()
        self._log_rewards: bool | None = None
        self._on_buffs = on_buffs
        self._on_unnamed = on_unnamed
        self._buff_folder = buff_folder
        self._diagnostic: tuple[float, Callable[[str], None]] | None = None
        self._recording: tuple[bool, Callable[[bool, str, Path | None], None]] | None = None
        self._reset_buffs = False
        self._in_mission: bool | None = None
        self._reload_buffs = False
        self._stage, self._problem = "loading", ""
        self._reader: ScreenReader | None = None

    def state(self) -> ReaderState:
        """Como o leitor está agora (qualquer thread: só lê valores prontos)."""
        reader, now = self._reader, time.monotonic()
        base = ReaderState(self._stage, self._problem, self._paused, in_mission=self._in_mission)
        if reader is None:
            return base
        buffs = reader.buffs
        seen = buffs.seen if buffs else Seen()
        return replace(
            base,
            read_ago=None if reader.read_at is None else now - reader.read_at,
            screen=reader.screen,
            buffs_ago=None if seen.at is None else now - seen.at,
            icons=seen.icons,
            named=seen.named,
            unnamed=buffs is not None and buffs.unnamed,
        )

    def _failed(self, problem: str) -> None:
        self._stage, self._problem = "failed", problem
        self._on_note(problem)

    def reload_buffs(self) -> None:
        """O editor de buffs salvou: recarrega o cadastro (qualquer thread)."""
        self._reload_buffs = True

    def reset_buffs(self, in_mission: bool | None = None) -> None:
        """Missão nova ou volta para a nave (EE.log): a lista de buffs recomeça.

        in_mission: True = começou uma missão; False = voltou para a nave (o painel
        some e a fileira deixa de ser lida). Qualquer thread.
        """
        self._in_mission = in_mission
        self._reset_buffs = True

    def request_diagnostic(self, on_done: Callable[[str], None], delay: float = 5.0) -> None:
        """Pede para gravar o diagnóstico do HUD daqui a `delay` segundos (qualquer thread).

        A espera dá tempo de voltar ao jogo depois de clicar no menu da bandeja:
        a captura pega o que estiver na tela. on_done recebe uma mensagem curta
        (onde salvou, ou o erro), na thread do leitor.
        """
        self._diagnostic = (time.monotonic() + delay, on_done)

    def set_recording(self, on: bool, tell: Callable[[bool, str, Path | None], None]) -> None:
        """Começa ou para de gravar o que o leitor de buffs vê (qualquer thread).

        tell(gravando, aviso, pasta) é chamado quando começa e quando termina, a pedido
        ou sozinho, na thread do leitor; pasta None = não há gravação.
        """
        if self._stage == "failed":
            tell(False, NO_BUFFS, None)
        else:
            self._recording = (on, tell)

    def _record(self, buffs: BuffReader | None) -> None:
        """Atende o pedido de gravar e encerra a gravação que chegou ao fim."""
        if self._recording is None:
            return
        on, tell = self._recording
        if buffs is None or self._buff_folder is None:
            self._recording = None
            tell(False, NO_BUFFS, None)
        elif on and buffs.recorder is None:
            known = (self._buff_folder / name for name in (EFFECTS_FILE, MEMORY_FILE, NAMELESS_FILE))
            buffs.recorder = BuffRecorder(self._buff_folder / RECORDINGS_FOLDER, known)
            tell(True, "", None)
        elif buffs.recorder is not None and (not on or buffs.recorder.over(time.monotonic())):
            done, buffs.recorder, self._recording = buffs.recorder, None, None
            tell(False, done.summary(), done.folder)
        elif not on:
            self._recording = None  # já tinha acabado sozinha

    def request_frame(
        self, on_done: Callable[[CalibrationFrame | None, str], None], delay: float = 5.0
    ) -> None:
        """Pede um print da janela do jogo para a calibração (qualquer thread).

        on_done(print ou None, erro) roda na thread do leitor. O print fica só na memória.
        """
        self._frame_request = (time.monotonic() + delay, on_done)

    def request_preview(
        self, frame: CalibrationFrame, profile: Profile, key: str, on_done: Callable[[Preview], None]
    ) -> None:
        """Mostra o que seria lido no print com essas caixas. Só o pedido mais novo é atendido."""
        self._preview_request = (frame, profile, key, on_done)

    def set_paused(self, paused: bool) -> None:
        """Calibração aberta por cima do jogo: não lê a tela (qualquer thread)."""
        self._paused = paused

    def _calibrate(self, grabber: RegionGrabber, engine: LineReader, reader: ScreenReader) -> None:
        """Atende os pedidos da janela de calibração, se houver."""
        pending = self._frame_request
        if pending is not None and time.monotonic() >= pending[0]:
            self._frame_request = None
            game = self._locate()
            if game is None:
                pending[1](None, "Jogo não encontrado: abra o Warframe (borderless ou janela) e tente de novo.")
            else:
                try:
                    pending[1](make_frame(grabber, engine, game, self._profile(game)), "")
                except Exception:
                    log.exception("falha ao capturar para a calibração")
                    pending[1](None, "Não foi possível capturar a tela do jogo.")
        request, self._preview_request = self._preview_request, None
        if request is not None:
            frame, profile, key, on_done = request
            on_done(preview(frame, profile, key, engine, reader.riven_data, reader.items))

    def stop(self) -> None:
        self._stop_event.set()

    def set_reward_screen(self, is_open: bool) -> None:
        """Aviso do EE.log de que a tela de recompensa abriu ou fechou (qualquer thread)."""
        self._log_rewards = is_open

    def _save_diagnostic(self, grabber: RegionGrabber, engine: LineReader) -> str:
        game = self._locate()
        if game is None:
            return "Jogo não encontrado: abra o Warframe (borderless ou janela) e tente de novo."
        if self._buff_folder is None:
            return "Pasta do overlay indisponível."
        try:
            path = save_diagnostic(grabber, engine, game, self._buff_folder / "diagnostico", self._profile(game).buffs)
        except Exception as exc:  # diagnóstico nunca derruba a leitura
            log.exception("falha ao salvar o diagnóstico")
            return f"Não foi possível salvar o diagnóstico ({exc})."
        return f"Diagnóstico salvo em {path}"

    def run(self) -> None:
        riven_data, items = self._load()
        try:
            grabber = self._grabber_factory()
            engine = self._engine_factory()
        except OcrSetupError as exc:
            log.error("%s", exc)
            self._failed("OCR: rode instalar.bat com Python 3.12")
            return
        except Exception:
            log.exception("captura de tela ou OCR indisponível")
            self._failed("captura de tela ou OCR indisponível")
            return
        buffs = None
        if self._on_buffs is not None and self._buff_folder is not None:
            buffs = BuffReader(
                grabber, engine, Registry(with_limits(read_effects_table(self._buff_folder / EFFECTS_FILE))),
                self._on_buffs, save_sample=sample_saver(self._buff_folder / "samples"),
                layout=lambda game: self._profile(game).buffs, on_unnamed=self._on_unnamed,
                on_unknown=UnknownBuffs(self._buff_folder / UNKNOWN_FILE).saw,
                memory=LookMemory(self._buff_folder / MEMORY_FILE),
                save_lost=sample_saver(self._buff_folder / "nomes_perdidos"),
                nameless=NamelessBuffs(self._buff_folder / NAMELESS_FILE),
            )
        reader = ScreenReader(
            self._config, grabber, engine, self._locate, self._cursor,
            riven_data, items, self._client, *self._callbacks, buffs=buffs, profile=self._profile,
        )
        self._stage, self._reader = "ready", reader
        try:
            while not self._stop_event.is_set():
                started = time.perf_counter()
                hint, self._log_rewards = self._log_rewards, None
                if hint is not None:
                    reader.log_rewards = hint
                if self._reload_buffs and reader.buffs is not None and self._buff_folder is not None:
                    self._reload_buffs = False
                    reader.buffs.reload(
                        Registry(with_limits(read_effects_table(self._buff_folder / EFFECTS_FILE)))
                    )
                if self._reset_buffs and reader.buffs is not None:
                    self._reset_buffs = False
                    reader.in_mission = self._in_mission
                    reader.buffs.reset()
                pending = self._diagnostic
                if pending is not None and time.monotonic() >= pending[0]:
                    self._diagnostic = None
                    pending[1](self._save_diagnostic(grabber, engine))
                try:
                    self._record(reader.buffs)
                    self._calibrate(grabber, engine, reader)
                    if not self._paused:
                        reader.step()
                    self._problem = ""
                except Exception as exc:
                    log.exception("falha na leitura de tela")
                    self._problem = f"a última leitura falhou ({type(exc).__name__})"
                self._stop_event.wait(max(0.05, self._tick - (time.perf_counter() - started)))
        finally:
            grabber.close()
