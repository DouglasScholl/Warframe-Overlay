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
from dataclasses import dataclass
from enum import Enum
from pathlib import Path

from config import Config, Region
from core.buff_catalog import with_limits
from core.buffs import (
    EFFECTS_FILE,
    BuffReader,
    BuffView,
    Registry,
    read_effects_table,
    sample_saver,
    save_diagnostic,
)
from core.game_window import Rect
from core.hover import HoverReader, Point
from core.market import ItemPrice, MarketClient, MarketItems
from core.ocr import LineReader, OcrEngine, OcrSetupError, RegionGrabber, TextLine, preprocess
from core.riven import RivenCard, RivenError, RivenGrade, evaluate
from core.riven_card import parse_cards
from core.riven_data import RivenData, normalize
from core.screen import ChangeDetector, ScreenGrabber, region_to_pixels

log = logging.getLogger(__name__)

# Calibrado em prints 1440x900.
HEADER_REGION = Region(0.08, 0.03, 0.40, 0.055)  # "INVENTORY / MODS", "VOID FISSURE / REWARDS"
REWARD_NAMES_REGION = Region(0.20, 0.395, 0.60, 0.055)  # nomes sob os ícones das recompensas
REWARD_LABEL_Y = 0.50  # onde desenhar o preço: logo abaixo do nome do jogador

HEADER_INTERVAL = 1.0  # segundos entre leituras do cabeçalho
RIVEN_INTERVAL = 2.0
REWARDS_INTERVAL = 1.0
MAX_CARDS = 2


class Screen(Enum):
    OTHER = "outra"
    MODS = "mods"
    REWARDS = "recompensas"
    INVENTORY = "inventário"


def classify_header(text: str) -> Screen:
    """Tela atual pelo texto do cabeçalho, tolerando os erros vistos no OCR
    ("NVENTORY/MOOS", "JID FISSURE/REWARDS")."""
    key = normalize(text)
    if "fissure" in key or "rewards" in key:
        return Screen.REWARDS
    if any(mark in key for mark in ("mods", "m0ds", "moos", "mod5")):
        return Screen.MODS
    if "nventory" in key:
        return Screen.INVENTORY
    return Screen.OTHER


@dataclass(frozen=True)
class RewardTag:
    """Preço de uma recompensa e onde desenhá-lo (frações da janela do jogo)."""

    name: str
    price: ItemPrice
    ducats: int | None
    x: float
    y: float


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
    ) -> None:
        self._config = config
        self.buffs = buffs
        self._grabber = grabber
        self._engine = engine
        self._locate = locate
        self._riven_data = riven_data
        self._items = items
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
        # Aviso do EE.log: True = tela de recompensa aberta, False = fechou,
        # None = sem aviso (vale o cabeçalho lido na tela).
        self.log_rewards: bool | None = None
        # EE.log: True = em missão, False = na nave, None = sem log (lê sempre).
        self.in_mission: bool | None = None
        self._leaving: Screen | None = None  # tela vista uma vez ao sair de uma de interesse

    def step(self) -> None:
        game = self._locate()
        if game is None:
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
            image = self._grabber.capture_region(HEADER_REGION, game)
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
        if self._riven_data is None or now - self._riven_at < RIVEN_INTERVAL:
            return
        self._riven_at = now
        lines = self._lines("riven", self._config.regions["riven"], game)
        if lines is None:
            return
        cards = tuple(p.card for p in parse_cards(lines, self._riven_data)[:MAX_CARDS])
        if cards == self._cards:
            return
        self._cards = cards
        grades, note = [], ""
        for card in cards:
            try:
                grades.append(evaluate(card, self._riven_data))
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
        if self._items is None or now - self._rewards_at < REWARDS_INTERVAL:
            return
        self._rewards_at = now
        lines = self._lines("rewards", REWARD_NAMES_REGION, game)
        if lines is None:
            return
        found = sorted(self._items.locate(lines), key=lambda pair: pair[1].left)
        names = tuple(item.name for item, _ in found)
        # Uma leitura vazia ou igual à anterior não apaga o que já está na tela:
        # os preços ficam até a tela de recompensas sair.
        if not names or names == self._reward_names:
            return
        self._reward_names = names
        area = region_to_pixels(REWARD_NAMES_REGION, game)
        tags = []
        for item, box in found:
            center = area.left - game.left + box.left + box.width / 2
            tags.append(
                RewardTag(
                    item.name,
                    self._client.lowest_sell(item),
                    item.ducats,
                    center / game.width,
                    REWARD_LABEL_Y,
                )
            )
        self._on_rewards(tags)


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
        buff_folder: Path | None = None,
        engine_factory: Callable[[], LineReader] = OcrEngine,
        grabber_factory: Callable[[], RegionGrabber] = ScreenGrabber,
    ) -> None:
        super().__init__(name="wf-overlay-screen", daemon=True)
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
        self._buff_folder = buff_folder
        self._diagnostic: tuple[float, Callable[[str], None]] | None = None
        self._reset_buffs = False
        self._in_mission: bool | None = None
        self._reload_buffs = False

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
            path = save_diagnostic(grabber, engine, game, self._buff_folder / "diagnostico")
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
            self._on_note("OCR: rode instalar.bat com Python 3.12")
            return
        except Exception:
            log.exception("captura de tela ou OCR indisponível")
            self._on_note("captura de tela ou OCR indisponível")
            return
        buffs = None
        if self._on_buffs is not None and self._buff_folder is not None:
            buffs = BuffReader(
                grabber, engine, Registry(with_limits(read_effects_table(self._buff_folder / EFFECTS_FILE))),
                self._on_buffs, save_sample=sample_saver(self._buff_folder / "samples"),
            )
        reader = ScreenReader(
            self._config, grabber, engine, self._locate, self._cursor,
            riven_data, items, self._client, *self._callbacks, buffs=buffs,
        )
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
                    reader.step()
                except Exception:
                    log.exception("falha na leitura de tela")
                self._stop_event.wait(max(0.05, self._tick - (time.perf_counter() - started)))
        finally:
            grabber.close()
