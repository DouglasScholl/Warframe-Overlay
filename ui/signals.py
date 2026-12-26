"""Sinais Qt por onde a interface recebe dados já prontos do core."""

from __future__ import annotations

from PySide6.QtCore import QObject, Signal


class OverlaySignals(QObject):
    """Único canal de entrada de dados da UI. Emita None para limpar um painel."""

    riven_changed = Signal(list)  # list[RivenGrade]: vazio limpa; 2 = comparação
    riven_note_changed = Signal(str)  # aviso curto do riven; "" limpa
    price_changed = Signal(object)  # ItemPrice | None
    price_note_changed = Signal(str)  # aviso curto do preço; "" limpa
    drops_changed = Signal(object)  # MissionLoot | None
    rewards_changed = Signal(list)  # list[RewardTag]: preços sob as recompensas
    drops_note_changed = Signal(str)  # aviso curto de mapa/drops; "" limpa
    cycles_changed = Signal(list)  # list[WorldCycle]
    baro_changed = Signal(object)  # BaroStatus | None
    fissures_changed = Signal(list)  # list[Fissure]: todas; o painel aplica o filtro
    tasks_changed = Signal(list)  # list[Task]: sortie, Archon, Nightwave e Steel Path
    offers_changed = Signal(list)  # list[Offer]: Baro, Varzia, invasões e alertas
    notice = Signal(object)  # Notice: aparece no canto por alguns segundos
    world_note_changed = Signal(str)  # aviso curto de ciclos/Baro/fendas; "" limpa
    trade_items_changed = Signal(object, str)  # MarketItems | None, aviso curto
    trade_offers_changed = Signal(object)  # OffersResult
    buffs_changed = Signal(list)  # list[BuffView]: vazio esconde o painel
    buffs_unnamed_changed = Signal(int)  # buffs na tela sem nenhum reconhecido; 0 = nada a avisar
    message = Signal(str)  # aviso para mostrar na bandeja (ex.: diagnóstico salvo)
    recording_changed = Signal(bool, str, str)  # gravando os buffs?, aviso, pasta da gravação ("" = nenhuma)
    combat_changed = Signal(bool)  # EE.log: entrou (True) ou saiu (False) de combate
    codex_index_changed = Signal(object, str)  # CodexIndex | None, aviso curto
    codex_card_changed = Signal(object)  # CardResult
    image_ready = Signal(str, str)  # chave do item, arquivo da imagem no disco
