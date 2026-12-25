"""Links e imagens das páginas públicas do repositório apontam para algo que existe."""

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
PAGES = ("README.md", "CONTRIBUTING.md", "SECURITY.md")
LINK = re.compile(r'\]\(([^)\s]+)\)|(?:src|href)="([^"]+)"')


@pytest.mark.parametrize("page", PAGES)
def test_local_links_exist(page: str) -> None:
    text = (ROOT / page).read_text(encoding="utf-8")
    links = [a or b for a, b in LINK.findall(text)]
    assert links
    for link in links:
        if link.startswith(("https://", "../../")):  # ../../ é a página do repositório no GitHub
            continue
        path, _, anchor = link.partition("#")
        target = ROOT / (path or page)
        assert target.exists(), link
        if anchor:
            assert f'<a id="{anchor}"></a>' in target.read_text(encoding="utf-8"), link


def test_readme_keeps_the_notice() -> None:
    """Regra 8 de docs/REGRAS.md."""
    text = (ROOT / "README.md").read_text(encoding="utf-8")
    assert "sem vínculo nem aval da Digital Extremes" in text
    assert "por sua conta e risco" in text
