"""Texto do whisper copiado na consulta de compra. Sem dependências: a config usa."""

from __future__ import annotations

# Formato do botão "copiar" do site. Placeholders: {user}, {item}, {platinum}.
DEFAULT_WHISPER_TEMPLATE = (
    '/w {user} Hi! I want to buy: "{item}" for {platinum} platinum. (warframe.market)'
)


def check_template(template: str) -> None:
    """Levanta ValueError se o modelo de whisper não puder ser preenchido."""
    try:
        template.format(user="u", item="i", platinum=1)
    except (KeyError, IndexError, ValueError) as exc:
        raise ValueError(f"whisper_template inválido: {exc}") from exc
    for field in ("{user}", "{item}", "{platinum}"):
        if field not in template:
            raise ValueError(f"whisper_template precisa de {field}")


def whisper(template: str, user: str, item_name: str, platinum: int, rank: int | None) -> str:
    """Mensagem pronta para colar no chat. Itens com rank levam "(rank N)" no nome."""
    item = f"{item_name} (rank {rank})" if rank is not None else item_name
    return template.format(user=user, item=item, platinum=platinum)
