"""Preferências do jogador, num settings.json na pasta do overlay.

Ficam aqui só as escolhas feitas na tela de configurações: quais painéis
aparecem, comportamento em missão e atalhos. O resto continua em config.py.
Arquivo ausente ou inválido = valores padrão; nunca derruba o programa.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field, fields, replace
from pathlib import Path

from config import Config
from core.game_window import RESOLUTIONS

# Painéis que o jogador pode ligar ou desligar: chave -> nome na tela.
PANELS: dict[str, str] = {
    "riven": "Riven (nota do roll)",
    "market": "Preço sob o cursor",
    "rewards": "Preços das relíquias",
    "drops": "Recursos do mapa",
    "cycles": "Ciclos do mundo",
    "baro": "Baro Ki'Teer",
    "buffs": "Buffs ativos",
}
SETTINGS_FILE = "settings.json"


def default_settings_path() -> Path:
    base = os.environ.get("LOCALAPPDATA")
    root = Path(base) if base else Path.home() / ".cache"
    return root / "wf-overlay" / SETTINGS_FILE


@dataclass
class UserSettings:
    panels: dict[str, bool] = field(default_factory=lambda: {key: True for key in PANELS})
    hide_in_combat: bool = True
    read_buffs: bool = True
    hide_from_capture: bool = True
    check_updates: bool = True  # consulta o GitHub uma vez por dia ao abrir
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
    panels = raw.get("panels")
    if isinstance(panels, dict):
        for key in PANELS:
            if isinstance(panels.get(key), bool):
                settings.panels[key] = panels[key]
    for name in ("hide_in_combat", "read_buffs", "hide_from_capture", "check_updates"):
        if isinstance(raw.get(name), bool):
            setattr(settings, name, raw[name])
    for name in ("toggle_hotkey", "trade_hotkey", "codex_hotkey"):
        if name in raw:
            setattr(settings, name, _hotkey(raw[name], getattr(settings, name)))
    if raw.get("resolution") in RESOLUTIONS:
        settings.resolution = raw["resolution"]
    if settings.validate() is not None:
        defaults = UserSettings()
        for name in ("toggle_hotkey", "trade_hotkey", "codex_hotkey"):
            setattr(settings, name, getattr(defaults, name))
    return settings


def save_settings(settings: UserSettings, path: Path) -> None:
    """Grava de forma atômica. Levanta OSError se não conseguir."""
    data = {f.name: getattr(settings, f.name) for f in fields(settings)}
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    temp.replace(path)
