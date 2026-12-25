"""Preço no warframe.market (API pública), no máximo 3 requisições por segundo.

- Lista de itens (nome -> slug): baixada uma vez e guardada em disco por 24 h.
- Preço: menor oferta de venda entre jogadores online, do endpoint de "top
  orders" do item, com cache curto em memória.
- Preço típico: vendas fechadas dos últimos dias (core/sales.py), da API v1.

Só se envia o slug do item consultado; nenhum dado do jogador sai da máquina.
As chamadas bloqueiam: use fora da thread da interface.
"""

from __future__ import annotations

import difflib
import json
import logging
import os
import re
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from core.files import write_atomic
from core.game_window import Rect
from core.http import HttpError, http_get
from core.ocr import TextLine
from core.sales import DaySales, Sales, parse_statistics, summarize

log = logging.getLogger(__name__)

ITEMS_URL = "https://api.warframe.market/v2/items"
TOP_ORDERS_URL = "https://api.warframe.market/v2/orders/item/{slug}/top"
ITEM_URL = "https://api.warframe.market/v2/item/{slug}"
STATISTICS_URL = "https://api.warframe.market/v1/items/{slug}/statistics"  # não existe na v2
CACHE_ITEMS = "marketItems.json"
ITEMS_MAX_AGE_SECONDS = 24 * 3600
SALES_TTL_SECONDS = 6 * 3600  # as estatísticas ganham uma linha por dia
SALES_PAUSE_SECONDS = 600  # estatísticas fora do ar: tempo sem insistir
SALES_TIMEOUT_SECONDS = 4.0  # são um complemento: não seguram a tela
MAX_REQUESTS_PER_SECOND = 3.0
ONLINE_STATUSES = frozenset({"ingame", "online"})
MIN_NAME_LENGTH = 4


class MarketDataError(Exception):
    """Resposta inutilizável. Mensagem curta, própria para o overlay."""


@dataclass(frozen=True)
class MarketItem:
    name: str
    slug: str
    ducats: int | None = None
    max_rank: int | None = None  # mods e arcanos; None = item sem rank


@dataclass(frozen=True)
class ItemPrice:
    """Menor preço de venda (platina) entre jogadores online.

    lowest_sell None sem erro = ninguém online vendendo. error = mensagem curta.
    sales: por quanto costuma sair; None = não se sabe.
    """

    item_name: str
    lowest_sell: int | None
    error: str | None = None
    sales: Sales | None = None


_NOT_ALNUM = re.compile(r"[^a-z0-9]+")


def _normalize(text: str) -> str:
    """Só letras e dígitos, em minúsculas: o OCR come espaços ("ParisPrime String")."""
    return _NOT_ALNUM.sub("", text.casefold())


def _union(a: Rect, b: Rect) -> Rect:
    left, top = min(a.left, b.left), min(a.top, b.top)
    right = max(a.left + a.width, b.left + b.width)
    bottom = max(a.top + a.height, b.top + b.height)
    return Rect(left, top, right - left, bottom - top)


def _stacked(upper: TextLine, lower: TextLine) -> bool:
    """Diz se lower é a linha logo abaixo de upper (nome quebrado em duas linhas)."""
    step = lower.box.top - upper.box.top
    center_gap = abs(
        (upper.box.left + upper.box.width / 2) - (lower.box.left + lower.box.width / 2)
    )
    return 0 < step < 2.2 * upper.box.height and center_gap < 0.6 * max(
        upper.box.width, lower.box.width
    )


class MarketItems:
    """Itens do market indexados pelo nome em inglês."""

    def __init__(self, items: list[MarketItem]) -> None:
        self._by_name = {_normalize(item.name): item for item in items}

    def __len__(self) -> int:
        return len(self._by_name)

    def find(self, name: str) -> MarketItem | None:
        return self._by_name.get(_normalize(name))

    def search(self, query: str, limit: int = 8) -> list[MarketItem]:
        """Itens cujo nome contém o texto digitado: começo do nome primeiro, depois os mais curtos."""
        key = _normalize(query)
        if len(key) < 2:
            return []
        hits = [(not norm.startswith(key), len(norm), item.name, item)
                for norm, item in self._by_name.items() if key in norm]
        hits.sort(key=lambda hit: hit[:3])
        return [hit[3] for hit in hits[:limit]]

    def _match(self, text: str, cutoff: float) -> MarketItem | None:
        key = _normalize(text)
        if len(key) < MIN_NAME_LENGTH:
            return None
        if key in self._by_name:
            return self._by_name[key]
        close = difflib.get_close_matches(key, self._by_name, n=1, cutoff=cutoff)
        return self._by_name[close[0]] if close else None

    def locate(self, lines: list[TextLine], cutoff: float = 0.85) -> list[tuple[MarketItem, Rect]]:
        """Itens citados nas linhas do OCR, com a posição de cada nome.

        Nomes quebrados em duas linhas ("Burston Prime" / "Receiver") são
        testados primeiro, para a metade de cima não casar sozinha com outro
        item parecido.
        """
        found: list[tuple[MarketItem, Rect]] = []
        used: set[int] = set()
        for i, upper in enumerate(lines):
            for j, lower in enumerate(lines):
                if i == j or i in used or j in used or not _stacked(upper, lower):
                    continue
                item = self._match(f"{upper.text} {lower.text}", cutoff)
                if item is not None:
                    found.append((item, _union(upper.box, lower.box)))
                    used.update((i, j))
        for i, line in enumerate(lines):
            if i in used:
                continue
            item = self._match(line.text, cutoff)
            if item is not None:
                found.append((item, line.box))
        return found

    def nearest(
        self,
        lines: list[TextLine],
        point: tuple[float, float],
        max_dx: float = float("inf"),
        max_dy: float = float("inf"),
        cutoff: float = 0.85,
    ) -> MarketItem | None:
        """O item cujo nome está mais perto do ponto (o cursor), ou None.

        max_dx/max_dy limitam a distância até o centro do nome: com o cursor
        sobre um item que não é vendável, o vizinho não deve ser escolhido.
        """
        best: tuple[float, MarketItem] | None = None
        for item, box in self.locate(lines, cutoff):
            dx = (box.left + box.width / 2) - point[0]
            dy = (box.top + box.height / 2) - point[1]
            if abs(dx) > max_dx or abs(dy) > max_dy:
                continue
            distance = dx * dx + dy * dy
            if best is None or distance < best[0]:
                best = (distance, item)
        return best[1] if best else None


def parse_items(body: bytes) -> MarketItems:
    """Interpreta /v2/items. Itens malformados são ignorados."""
    try:
        data = json.loads(body)["data"]
        if not isinstance(data, list):
            raise TypeError
    except (ValueError, KeyError, TypeError) as exc:
        raise MarketDataError("lista de itens inesperada") from exc
    items = []
    for raw in data:
        try:
            ducats = raw.get("ducats")
            max_rank = raw.get("maxRank")
            items.append(
                MarketItem(
                    str(raw["i18n"]["en"]["name"]),
                    str(raw["slug"]),
                    int(ducats) if isinstance(ducats, (int, float)) else None,
                    int(max_rank) if isinstance(max_rank, (int, float)) and max_rank > 0 else None,
                )
            )
        except (KeyError, TypeError):
            continue
    if not items:
        raise MarketDataError("lista de itens inesperada")
    return MarketItems(items)


@dataclass(frozen=True)
class SellOffer:
    """Oferta de venda de um jogador online. ingame=False: no site, fora do jogo."""

    user: str
    platinum: int
    quantity: int
    rank: int | None
    ingame: bool


def parse_sell_offers(body: bytes) -> list[SellOffer]:
    """Ofertas de venda visíveis de jogadores online, da mais barata à mais cara."""
    try:
        sell = json.loads(body)["data"]["sell"]
        if not isinstance(sell, list):
            raise TypeError
    except (ValueError, KeyError, TypeError) as exc:
        raise MarketDataError("resposta inesperada") from exc
    offers = []
    for order in sell:
        try:
            status = order["user"]["status"]
            if order["type"] != "sell" or not order["visible"] or status not in ONLINE_STATUSES:
                continue
            rank = order.get("rank")
            offers.append(
                SellOffer(
                    str(order["user"].get("ingameName") or ""),
                    int(order["platinum"]),
                    int(order.get("quantity", 1)),
                    int(rank) if isinstance(rank, int) else None,
                    status == "ingame",
                )
            )
        except (KeyError, TypeError, ValueError):
            continue
    offers.sort(key=lambda offer: (offer.platinum, not offer.ingame))
    return offers


def parse_lowest_sell(body: bytes) -> int | None:
    """Menor preço entre as ofertas de venda visíveis de jogadores online."""
    offers = parse_sell_offers(body)
    return offers[0].platinum if offers else None


class RateLimiter:
    """Garante um intervalo mínimo entre requisições (padrão: 3 por segundo)."""

    def __init__(
        self,
        max_per_second: float = MAX_REQUESTS_PER_SECOND,
        monotonic: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        if not 0 < max_per_second <= MAX_REQUESTS_PER_SECOND:
            raise ValueError("max_per_second deve ficar entre 0 e 3")
        self._interval = 1.0 / max_per_second
        self._monotonic = monotonic
        self._sleep = sleep
        self._lock = threading.Lock()
        self._next_allowed = 0.0

    def wait(self) -> None:
        """Bloqueia até a próxima requisição ser permitida."""
        with self._lock:
            now = self._monotonic()
            delay = self._next_allowed - now
            if delay > 0:
                self._sleep(delay)
                now += delay
            self._next_allowed = now + self._interval


@dataclass(frozen=True)
class MarketItemsResult:
    """items é None quando não há lista; note é um aviso curto para o overlay."""

    items: MarketItems | None
    note: str = ""


@dataclass(frozen=True)
class OffersResult:
    """Vendedores online de um item (no rank pedido). error = mensagem curta.

    tax: taxa de troca em créditos (campo tradingTax do warframe.market), se conhecida.
    """

    item: MarketItem
    rank: int | None
    offers: tuple[SellOffer, ...]
    error: str | None = None
    tax: int | None = None
    sales: Sales | None = None


def parse_trading_tax(body: bytes) -> int | None:
    """Taxa de troca (créditos) da ficha /v2/item/{slug}; None se o campo não vier."""
    try:
        tax = json.loads(body)["data"].get("tradingTax")
    except (ValueError, KeyError, TypeError, AttributeError) as exc:
        raise MarketDataError("resposta inesperada") from exc
    return int(tax) if isinstance(tax, (int, float)) and tax >= 0 else None


class MarketClient:
    """Acesso ao warframe.market com limite de requisições e caches."""

    def __init__(
        self,
        cache_dir: Path,
        fetch: Callable[[str, float], bytes] = http_get,
        limiter: RateLimiter | None = None,
        price_ttl_seconds: float = 60.0,
        timeout_seconds: float = 8.0,
        monotonic: Callable[[], float] = time.monotonic,
        now: Callable[[], float] = time.time,
    ) -> None:
        self._cache_dir = cache_dir
        self._fetch = fetch
        self._limiter = limiter or RateLimiter()
        self._price_ttl = price_ttl_seconds
        self._timeout = timeout_seconds
        self._monotonic = monotonic
        self._now = now
        self._prices: dict[str, tuple[float, ItemPrice]] = {}
        self._offers: dict[tuple[str, int | None], tuple[float, OffersResult]] = {}
        self._taxes: dict[str, int | None] = {}
        self._sales: dict[str, tuple[float, list[DaySales] | None]] = {}
        self._sales_paused_until = float("-inf")

    def _get(self, url: str, timeout: float | None = None) -> bytes:
        self._limiter.wait()
        return self._fetch(url, timeout or self._timeout)

    def load_items(self) -> MarketItemsResult:
        """Lista de itens, do cache em disco se tiver menos de 24 h. Não levanta exceção."""
        path = self._cache_dir / CACHE_ITEMS
        cached: MarketItems | None = None
        try:
            cached = parse_items(path.read_bytes())
            if self._now() - os.path.getmtime(path) < ITEMS_MAX_AGE_SECONDS:
                return MarketItemsResult(cached)
        except (OSError, MarketDataError):
            pass
        try:
            body = self._get(ITEMS_URL)
            items = parse_items(body)
        except (HttpError, MarketDataError) as exc:
            if cached:
                return MarketItemsResult(cached, f"itens do cache ({exc})")
            return MarketItemsResult(None, f"sem lista de itens ({exc})")
        try:
            write_atomic(path, body)
        except OSError:
            pass
        return MarketItemsResult(items)

    def lowest_sell(self, item: MarketItem) -> ItemPrice:
        """Menor preço de venda online. Não levanta exceção; erros também ficam em cache."""
        now = self._monotonic()
        hit = self._prices.get(item.slug)
        if hit and now - hit[0] < self._price_ttl:
            return hit[1]
        try:
            body = self._get(TOP_ORDERS_URL.format(slug=item.slug))
            price = ItemPrice(item.name, parse_lowest_sell(body))
        except (HttpError, MarketDataError) as exc:
            price = ItemPrice(item.name, None, str(exc))
        self._prices[item.slug] = (self._monotonic(), price)
        return price

    def sell_offers(self, item: MarketItem, rank: int | None = None) -> OffersResult:
        """Vendedores online mais baratos (até 5, como a API devolve). Não levanta exceção.

        rank filtra pelo rank do mod/arcano; None = sem filtro.
        """
        key = (item.slug, rank)
        now = self._monotonic()
        hit = self._offers.get(key)
        if hit and now - hit[0] < self._price_ttl:
            return hit[1]
        url = TOP_ORDERS_URL.format(slug=item.slug)
        if rank is not None:
            url += f"?rank={rank}"
        try:
            result = OffersResult(item, rank, tuple(parse_sell_offers(self._get(url))))
        except (HttpError, MarketDataError) as exc:
            result = OffersResult(item, rank, (), str(exc))
        self._offers[key] = (self._monotonic(), result)
        return result

    def sales(self, item: MarketItem, rank: int | None = None) -> Sales | None:
        """Por quanto o item costuma sair. None = não se sabe. Não levanta exceção.

        Uma consulta serve para todos os ranks. Com o site sem responder, fica um tempo
        sem perguntar: numa relíquia, quatro esperas seguidas travariam a leitura.
        """
        now = self._monotonic()
        hit = self._sales.get(item.slug)
        if hit is None or now - hit[0] >= SALES_TTL_SECONDS:
            if now < self._sales_paused_until:
                return None
            try:
                days = parse_statistics(self._get(STATISTICS_URL.format(slug=item.slug), SALES_TIMEOUT_SECONDS))
            except HttpError as exc:
                log.info("sem as estatísticas do market: %s", exc)
                self._sales_paused_until = self._monotonic() + SALES_PAUSE_SECONDS
                return None
            except ValueError:
                log.info("estatísticas inesperadas para %s", item.slug)
                days = None
            hit = self._sales[item.slug] = (self._monotonic(), days)
        if hit[1] is None:
            return None
        return summarize(hit[1], rank, datetime.fromtimestamp(self._now(), UTC))

    def trading_tax(self, item: MarketItem) -> int | None:
        """Taxa de troca em créditos. Muda pouco: fica em memória até fechar o programa.

        Não levanta exceção; em erro devolve None (e tenta de novo na próxima vez).
        """
        if item.slug in self._taxes:
            return self._taxes[item.slug]
        try:
            tax = parse_trading_tax(self._get(ITEM_URL.format(slug=item.slug)))
        except (HttpError, MarketDataError):
            return None
        self._taxes[item.slug] = tax
        return tax
