"""Configuração do WF Overlay.

Regiões de tela são frações (0 a 1) da janela do jogo, calibradas em 1440x900
(16:10). Para outras, o jogador calibra pela bandeja (core/calibration.py). Aqui não há lógica de negócio.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from core.eelog import compile_mission_pattern, compile_pattern
from core.hotkey import parse_hotkey
from core.whisper import DEFAULT_WHISPER_TEMPLATE, check_template


@dataclass(frozen=True)
class Region:
    """Retângulo da tela em frações: (x, y) é o canto superior esquerdo."""

    x: float
    y: float
    w: float
    h: float

    def __post_init__(self) -> None:
        if not (0 <= self.x < 1 and 0 <= self.y < 1):
            raise ValueError(f"origem fora da tela: {self}")
        if self.w <= 0 or self.h <= 0:
            raise ValueError(f"tamanho deve ser positivo: {self}")
        if self.x + self.w > 1 or self.y + self.h > 1:
            raise ValueError(f"região ultrapassa a tela: {self}")


FULL_SCREEN = Region(0.0, 0.0, 1.0, 1.0)

# Linhas reais (EE.log, build 2026.10.28), escritas pelo script do esquadrão:
#   "... ThemedSquadOverlay.lua: Mission name: Mariana (Earth)"            ao iniciar (anfitrião)
#   "... ThemedSquadOverlay.lua: Cached mission name=Mariana (Earth) (SolNode89)"   ao escolher o nó
#   "... Cached mission name=Yuvarium (Lua) - Omnia Fissure (SolNode309)"  fenda, em esquadrão
# A linha "Cached mission name" é a única que aparece quando se entra no
# esquadrão de outro jogador, por isso as duas são aceitas.
EELOG_MISSION_PATTERN = (
    r"ThemedSquadOverlay\.lua: (?:Mission name: |Cached mission name=)"
    r"(?P<mission>.+? \([^()]+\))"
)
# "... ===[ Game successfully connected to: /Lotus/Levels/Proc/PlayerShip/AeAg.lp ]==="
EELOG_MISSION_END_PATTERN = r"Game successfully connected to: /Lotus/Levels/Proc/PlayerShip/"

# Tela de recompensa de relíquia (EE.log real de 2026-11-15, sessão de 11 h):
#   "... ProjectionRewardChoice.lua: Relic rewards initialized"   ao mostrar as recompensas
#   "... ProjectionRewardChoice.lua: Relic reward screen shut down" ao fechar
EELOG_REWARDS_OPEN_PATTERN = r"ProjectionRewardChoice\.lua: Relic rewards initialized"
EELOG_REWARDS_CLOSE_PATTERN = r"ProjectionRewardChoice\.lua: Relic reward screen shut down"
# Combate do jogador (mesmo log): "... PlayerScript.lua: Idle -> combat" e "Combat -> idle".
EELOG_COMBAT_START_PATTERN = r"PlayerScript\.lua: Idle -> combat"
EELOG_COMBAT_END_PATTERN = r"PlayerScript\.lua: Combat -> idle"

MIN_READS_PER_SECOND = 2.0
MAX_READS_PER_SECOND = 3.0


def _default_regions() -> dict[str, Region]:
    # Calibrado com prints reais em 1440x900. O card de riven aparece em
    # posições diferentes (sobre a grade de mods ou no centro da tela de
    # reroll, onde ficam dois lado a lado), então a região cobre a faixa central
    # inteira, incluindo o canto do card onde fica o custo do mod.
    return {"riven": Region(0.03, 0.36, 0.94, 0.52)}


@dataclass(frozen=True)
class Config:
    """Parâmetros do overlay.

    reads_per_second: frequência de leitura da tela (2 a 3 por segundo).
    regions: nome da região -> retângulo em frações da tela.
    game_window_title: título exato da janela do jogo, usado só para saber
        onde ela está (posição e tamanho).
    window_poll_ms: intervalo entre consultas da posição da janela do jogo.
    hover_box: tamanho (largura, altura), em fração da janela do jogo, da área
        lida ao redor do cursor para achar o nome do item. O nome fica abaixo
        do ícone (até uns 110 px em 1440x900), por isso a área é mais alta que
        larga e vale o nome mais próximo do cursor.
    hide_from_capture: tira a janela do overlay das capturas de tela (inclusive
        a do próprio overlay), para o OCR não ler os painéis como se fossem do
        jogo. Com True, prints e gravações não mostram o overlay.
    eelog_path: caminho do EE.log; None usa %LocalAppData%\\Warframe\\EE.log.
    eelog_mission_pattern: regex que identifica a missão atual em uma linha do
        EE.log, com o grupo nomeado (?P<mission>...) no formato "Nó (Planeta)".
        Calibrada com um log real (build 2026.10.28). Com None, o log nem é
        lido e a missão é escolhida manualmente pelo ícone da bandeja.
    eelog_mission_end_pattern: regex da linha que indica a volta para a nave.
    eelog_rewards_open_pattern / eelog_rewards_close_pattern: linhas do EE.log
        que abrem e fecham a tela de recompensa de relíquia; com elas, os preços
        aparecem sem esperar a leitura do cabeçalho. None desliga.
    eelog_combat_start_pattern / eelog_combat_end_pattern: linhas que marcam
        entrada e saída de combate. None desliga.
    read_buffs: lê a fileira de buffs do HUD em missão e mostra nome e número
        de cada um. Os ícones são aprendidos sozinhos quando o jogo escreve o
        nome do buff; a tabela fica na pasta de cache, no PC do jogador.
    hide_in_combat: esconde os painéis em combate (as etiquetas de preço das
        recompensas continuam).
    combat_show_delay_ms: tempo de calma antes de os painéis voltarem, para não
        piscarem entre um tiroteio e outro.
    toggle_hotkey: atalho global que mostra/oculta o overlay (ex.: "Ctrl+Shift+O";
        modificadores Ctrl, Alt, Shift, Win; tecla A-Z, 0-9 ou F1-F24). Enquanto
        o overlay roda, o jogo não recebe essa combinação. None desliga.
    trade_hotkey: atalho global que abre/fecha a consulta de compra no
        warframe.market (mesmas regras do toggle_hotkey). None desliga.
    codex_hotkey: atalho global que abre/fecha o codex (guia de itens, drops e
        missões). Mesmas regras dos outros atalhos. None desliga.
    whisper_template: mensagem copiada ao clicar em um vendedor, com {user},
        {item} e {platinum}. Itens com rank recebem "(rank N)" no nome.
    """

    reads_per_second: float = 2.0
    regions: dict[str, Region] = field(default_factory=_default_regions)
    game_window_title: str = "Warframe"
    window_poll_ms: int = 500
    hover_box: tuple[float, float] = (0.22, 0.34)
    hide_from_capture: bool = True
    eelog_path: Path | None = None
    update_repo: str = "DouglasScholl/Warframe-Overlay"  # de onde vêm as versões novas (Releases do GitHub)
    eelog_mission_pattern: str | None = EELOG_MISSION_PATTERN
    eelog_mission_end_pattern: str | None = EELOG_MISSION_END_PATTERN
    eelog_rewards_open_pattern: str | None = EELOG_REWARDS_OPEN_PATTERN
    eelog_rewards_close_pattern: str | None = EELOG_REWARDS_CLOSE_PATTERN
    eelog_combat_start_pattern: str | None = EELOG_COMBAT_START_PATTERN
    eelog_combat_end_pattern: str | None = EELOG_COMBAT_END_PATTERN
    read_buffs: bool = True
    hide_in_combat: bool = True
    combat_show_delay_ms: int = 3000
    toggle_hotkey: str | None = "Ctrl+Shift+O"
    trade_hotkey: str | None = "Ctrl+Shift+M"
    codex_hotkey: str | None = "Ctrl+Shift+I"
    whisper_template: str = DEFAULT_WHISPER_TEMPLATE

    def __post_init__(self) -> None:
        if not MIN_READS_PER_SECOND <= self.reads_per_second <= MAX_READS_PER_SECOND:
            raise ValueError("reads_per_second deve ficar entre 2 e 3")
        if not self.game_window_title:
            raise ValueError("game_window_title não pode ser vazio")
        if self.window_poll_ms < 100:
            raise ValueError("window_poll_ms deve ser >= 100")
        if not all(0 < value <= 1 for value in self.hover_box):
            raise ValueError("hover_box deve ter frações entre 0 e 1")
        if self.eelog_mission_pattern is not None:
            compile_mission_pattern(self.eelog_mission_pattern)
        for pattern in (
            self.eelog_mission_end_pattern,
            self.eelog_rewards_open_pattern,
            self.eelog_rewards_close_pattern,
            self.eelog_combat_start_pattern,
            self.eelog_combat_end_pattern,
        ):
            if pattern is not None:
                compile_pattern(pattern)
        if self.combat_show_delay_ms < 0:
            raise ValueError("combat_show_delay_ms não pode ser negativo")
        hotkeys = [
            key
            for key in (self.toggle_hotkey, self.trade_hotkey, self.codex_hotkey)
            if key is not None
        ]
        if len({parse_hotkey(key) for key in hotkeys}) != len(hotkeys):
            raise ValueError("os atalhos (toggle, trade e codex) precisam ser diferentes")
        check_template(self.whisper_template)


DEFAULT_CONFIG = Config()
