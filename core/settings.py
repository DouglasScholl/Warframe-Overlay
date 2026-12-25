"""Preferências do jogador, num settings.json na pasta do overlay.

Ficam aqui só as escolhas feitas nas janelas: quais painéis e avisos aparecem,
a aparência, o filtro das fendas, a lista de desejos, comportamento em missão e atalhos. O resto continua em config.py.
Arquivo ausente ou inválido = valores padrão; nunca derruba o programa.
"""

from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, field, replace
from pathlib import Path

from config import Config
from core.fissures import FissureFilter, filter_from
from core.game_window import RESOLUTIONS
from core.notices import NOTICES

# Painéis que o jogador pode ligar ou desligar: chave -> nome na tela.
PANELS: dict[str, str] = {
    "riven": "Riven (nota do roll)",
    "market": "Preço sob o cursor",
    "rewards": "Preços das relíquias",
    "drops": "Recursos do mapa",
    "fissures": "Fendas do Void",
    "cycles": "Ciclos do mundo",
    "baro": "Baro Ki'Teer",
    "buffs": "Buffs ativos",
}
SETTINGS_FILE = "settings.json"
DUCAT_LIMIT, MAX_DUCAT_LIMIT = 10, 100  # platinas por 100 ducats
MIN_HUD_SIZE = 60  # %: menor que isso não se lê


def default_settings_path() -> Path:
    base = os.environ.get("LOCALAPPDATA")
    root = Path(base) if base else Path.home() / ".cache"
    return root / "wf-overlay" / SETTINGS_FILE


@dataclass
class UserSettings:
    panels: dict[str, bool] = field(default_factory=lambda: {key: True for key in PANELS})
    notices: dict[str, bool] = field(default_factory=lambda: {key: True for key in NOTICES})
    fissures: FissureFilter = FissureFilter()
    hide_in_combat: bool = True
    read_buffs: bool = True
    hide_from_capture: bool = True
    check_updates: bool = True  # consulta o GitHub uma vez por dia ao abrir
    wishes: tuple[str, ...] = ()  # itens marcados no Codex
    ducat_limit: int = DUCAT_LIMIT  # platinas que 100 ducats valem; 0 = não comparar
    hud_size: int = 100  # % do tamanho normal das informações em missão
    hud_background: int = 100  # % do escurecido atrás delas; 0 = sem fundo
    resolution: str = ""  # resolução do jogo ("1920x1080"); "" = o tamanho da janela
    toggle_hotkey: str | None = "Ctrl+Shift+O"
    trade_hotkey: str | None = "Ctrl+Shift+M"
    codex_hotkey: str | None = "Ctrl+Shift+I"

    def panel_enabled(self, key: str) -> bool:
        return self.panels.get(key, True)

    def apply(self, config: Config) -> Config:
        """Config com as preferências por cima. Combinação inválida = config original."""
        try:
            return self.apply_strict(config)
        except ValueError:
            return config

    def validate(self) -> str | None:
        """Mensagem curta se as preferências não formam uma config válida."""
        try:
            self.apply_strict(Config())
        except ValueError as exc:
            return str(exc)
        return None

    def apply_strict(self, config: Config) -> Config:
        """Como apply, mas levanta ValueError se a combinação for inválida."""
        return replace(
            config,
            hide_in_combat=self.hide_in_combat,
            read_buffs=self.read_buffs,
            hide_from_capture=self.hide_from_capture,
            toggle_hotkey=self.toggle_hotkey,
            trade_hotkey=self.trade_hotkey,
            codex_hotkey=self.codex_hotkey,
        )


def _hotkey(value: object, default: str | None) -> str | None:
    if value is None:
        return None
    return value.strip() or None if isinstance(value, str) else default


def load_settings(path: Path) -> UserSettings:
    """Lê o arquivo; campos ausentes ou de tipo errado ficam com o padrão."""
    settings = UserSettings()
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return settings
    if not isinstance(raw, dict):
        return settings
    for name in ("panels", "notices"):
        saved, current = raw.get(name), getattr(settings, name)
        if isinstance(saved, dict):
            current.update({key: saved[key] for key in current if isinstance(saved.get(key), bool)})
    settings.fissures = filter_from(raw.get("fissures"))
    for name in ("hide_in_combat", "read_buffs", "hide_from_capture", "check_updates"):
        if isinstance(raw.get(name), bool):
            setattr(settings, name, raw[name])
    for name in ("toggle_hotkey", "trade_hotkey", "codex_hotkey"):
        if name in raw:
            setattr(settings, name, _hotkey(raw[name], getattr(settings, name)))
    wishes = raw.get("wishes")
    if isinstance(wishes, list):
        settings.wishes = tuple(dict.fromkeys(w for w in wishes if isinstance(w, str) and w.strip()))
    limit = raw.get("ducat_limit")
    if isinstance(limit, int) and not isinstance(limit, bool) and 0 <= limit <= MAX_DUCAT_LIMIT:
        settings.ducat_limit = limit
    for name, lowest in (("hud_size", MIN_HUD_SIZE), ("hud_background", 0)):
        percent = raw.get(name)
        if isinstance(percent, int) and not isinstance(percent, bool) and lowest <= percent <= 100:
            setattr(settings, name, percent)
    if raw.get("resolution") in RESOLUTIONS:
        settings.resolution = raw["resolution"]
    if settings.validate() is not None:
        defaults = UserSettings()
        for name in ("toggle_hotkey", "trade_hotkey", "codex_hotkey"):
            setattr(settings, name, getattr(defaults, name))
    return settings


def save_settings(settings: UserSettings, path: Path) -> None:
    """Grava de forma atômica. Levanta OSError se não conseguir."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(asdict(settings), indent=2, ensure_ascii=False), encoding="utf-8")
    temp.replace(path)
