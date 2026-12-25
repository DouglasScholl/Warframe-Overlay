"""Onde está a janela do jogo: posição e tamanho, nada além disso.

Usa apenas consultas de geometria do Windows (FindWindowW, IsIconic,
GetClientRect, ClientToScreen), por polling. Não usa hooks, não lê memória e
não envia mensagens nem input para o jogo.
"""

from __future__ import annotations

import sys
from dataclasses import dataclass


@dataclass(frozen=True)
class Rect:
    """Retângulo em pixels: canto superior esquerdo e tamanho."""

    left: int
    top: int
    width: int
    height: int


# Resoluções da lista das configurações, das mais comuns no PC.
RESOLUTIONS = (
    "1280x720", "1280x800", "1366x768", "1440x900", "1600x900", "1680x1050", "1920x1080", "1920x1200",
    "2560x1080", "2560x1440", "2560x1600", "2880x1800", "3440x1440", "3840x1600", "3840x2160", "5120x1440",
)


def game_area(window: Rect, resolution: str = "") -> Rect:
    """Parte da janela onde está a imagem do jogo.

    resolution: a escolhida pelo jogador ("1920x1080"); "" = a janela toda. Se a
    proporção dela não é a da janela, a imagem fica centralizada entre faixas pretas.
    """
    if resolution not in RESOLUTIONS:
        return window
    width, height = (int(part) for part in resolution.split("x"))
    scale = min(window.width / width, window.height / height)
    w, h = round(width * scale), round(height * scale)
    if abs(w - window.width) <= 2 and abs(h - window.height) <= 2:
        return window
    return Rect(window.left + (window.width - w) // 2, window.top + (window.height - h) // 2, w, h)


@dataclass(frozen=True)
class ScreenInfo:
    """Um monitor como o Qt o descreve.

    left/top: origem em pixels nativos. width/height: tamanho em pixels
    lógicos. scale: fator de escala do monitor (ex.: 1.25 para 125%).
    """

    left: int
    top: int
    width: int
    height: int
    scale: float


def is_game_running(title: str) -> bool:
    """A janela do jogo existe, mesmo minimizada (quando find_game_rect não acha nada)."""
    if sys.platform != "win32":
        return False

    import ctypes
    from ctypes import wintypes

    user32 = ctypes.windll.user32
    user32.FindWindowW.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR]
    user32.FindWindowW.restype = wintypes.HWND
    return bool(user32.FindWindowW(None, title))


def find_game_rect(title: str) -> Rect | None:
    """Área cliente da janela do jogo em pixels nativos da tela.

    Devolve None se a janela não existe, está minimizada ou fora do Windows.
    """
    if sys.platform != "win32":
        return None

    import ctypes
    from ctypes import wintypes

    user32 = ctypes.windll.user32
    user32.FindWindowW.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR]
    user32.FindWindowW.restype = wintypes.HWND
    user32.IsIconic.argtypes = [wintypes.HWND]
    user32.GetClientRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
    user32.ClientToScreen.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.POINT)]

    hwnd = user32.FindWindowW(None, title)
    if not hwnd or user32.IsIconic(hwnd):
        return None

    client = wintypes.RECT()
    origin = wintypes.POINT(0, 0)
    if not user32.GetClientRect(hwnd, ctypes.byref(client)):
        return None
    if not user32.ClientToScreen(hwnd, ctypes.byref(origin)):
        return None
    if client.right <= 0 or client.bottom <= 0:
        return None
    return Rect(origin.x, origin.y, client.right, client.bottom)


def to_native(point: tuple[int, int], screens: list[ScreenInfo]) -> tuple[int, int]:
    """Converte um ponto em coordenadas lógicas do Qt para pixels nativos.

    Inverso de to_logical: usa o monitor que contém o ponto (ou o primeiro).
    """
    if not screens:
        return point
    x, y = point
    screen = screens[0]
    for candidate in screens:
        if (
            candidate.left <= x < candidate.left + candidate.width
            and candidate.top <= y < candidate.top + candidate.height
        ):
            screen = candidate
            break
    scale = screen.scale or 1.0
    return (
        round(screen.left + (x - screen.left) * scale),
        round(screen.top + (y - screen.top) * scale),
    )


def to_logical(rect: Rect, screens: list[ScreenInfo]) -> Rect:
    """Converte pixels nativos para as coordenadas lógicas do Qt.

    Escolhe o monitor que contém o centro do retângulo; sem monitores, ou se
    nenhum contiver o centro, usa o primeiro (ou devolve o retângulo como veio).
    """
    if not screens:
        return rect
    cx = rect.left + rect.width / 2
    cy = rect.top + rect.height / 2
    screen = screens[0]
    for candidate in screens:
        native_w = candidate.width * candidate.scale
        native_h = candidate.height * candidate.scale
        if (
            candidate.left <= cx < candidate.left + native_w
            and candidate.top <= cy < candidate.top + native_h
        ):
            screen = candidate
            break
    scale = screen.scale or 1.0
    return Rect(
        round(screen.left + (rect.left - screen.left) / scale),
        round(screen.top + (rect.top - screen.top) / scale),
        round(rect.width / scale),
        round(rect.height / scale),
    )
