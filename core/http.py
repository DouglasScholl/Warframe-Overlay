"""GET HTTP mínimo para as APIs públicas. Nenhum dado do jogador é enviado."""

from __future__ import annotations

import functools
import gzip
import logging
import ssl
import urllib.error
import urllib.request
from urllib.parse import urlsplit

import certifi

log = logging.getLogger(__name__)

USER_AGENT = "wf-overlay"


class HttpError(Exception):
    """Falha de rede. A mensagem é curta e pode ir direto para o overlay.

    status: o código que o site respondeu; None quando a resposta nem chegou.
    """

    def __init__(self, message: str, status: int | None = None) -> None:
        super().__init__(message)
        self.status = status


@functools.cache
def tls_context() -> ssl.SSLContext:
    """Certificados do sistema mais os da Mozilla (certifi).

    O Windows só baixa um certificado-raiz quando o navegador precisa dele, e o
    Python não pede esse download: num Windows recém-instalado, sites válidos eram
    recusados. Os do sistema continuam valendo (antivírus e redes de empresa).
    """
    context = ssl.create_default_context()
    context.load_verify_locations(certifi.where())
    return context


def failure_text(exc: BaseException) -> str:
    """Motivo curto de uma falha de rede, para mostrar ao jogador."""
    reason = getattr(exc, "reason", None)
    if isinstance(reason, BaseException):
        exc = reason
    if isinstance(exc, ssl.SSLCertVerificationError):
        return "certificado recusado (confira a data e a hora do Windows)"
    if isinstance(exc, ssl.SSLError):
        return "falha na conexão segura"
    if isinstance(exc, TimeoutError):
        return "tempo esgotado"
    if isinstance(exc, PermissionError):
        return "conexão bloqueada (firewall ou antivírus)"
    return "sem conexão"


def http_get(url: str, timeout: float) -> bytes:
    """GET com timeout e gzip. Levanta HttpError com mensagem curta."""
    request = urllib.request.Request(
        url, headers={"User-Agent": USER_AGENT, "Accept-Encoding": "gzip"}
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout, context=tls_context()) as response:
            body = response.read()
            if response.headers.get("Content-Encoding") == "gzip":
                body = gzip.decompress(body)
            return body
    except urllib.error.HTTPError as exc:
        raise HttpError(f"API respondeu {exc.code}", exc.code) from exc
    except (OSError, EOFError) as exc:  # inclui URLError, timeout e TLS
        # Só o site, sem o resto do endereço; a causa exata fica no log.
        log.warning("falha ao acessar %s: %r", urlsplit(url).hostname, exc)
        raise HttpError(failure_text(exc)) from exc
