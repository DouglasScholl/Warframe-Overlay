"""GET HTTP mínimo para as APIs públicas. Nenhum dado do jogador é enviado."""

from __future__ import annotations

import gzip
import socket
import urllib.error
import urllib.request

USER_AGENT = "wf-overlay"


class HttpError(Exception):
    """Falha de rede. A mensagem é curta e pode ir direto para o overlay."""


def http_get(url: str, timeout: float) -> bytes:
    """GET com timeout e gzip. Levanta HttpError com mensagem curta."""
    request = urllib.request.Request(
        url, headers={"User-Agent": USER_AGENT, "Accept-Encoding": "gzip"}
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            body = response.read()
            if response.headers.get("Content-Encoding") == "gzip":
                body = gzip.decompress(body)
            return body
    except urllib.error.HTTPError as exc:
        raise HttpError(f"API respondeu {exc.code}") from exc
    except (TimeoutError, socket.timeout) as exc:
        raise HttpError("tempo esgotado") from exc
    except urllib.error.URLError as exc:
        if isinstance(exc.reason, (TimeoutError, socket.timeout)):
            raise HttpError("tempo esgotado") from exc
        raise HttpError("sem conexão") from exc
    except (OSError, EOFError) as exc:
        raise HttpError("sem conexão") from exc
