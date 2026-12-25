"""Falhas de rede: a mensagem diz o motivo certo e a causa vai para o log."""

import socket
import ssl
import urllib.error
import urllib.request

import pytest

from core import http
from core.http import HttpError, http_get, tls_context


@pytest.mark.parametrize(("error", "text"), [
    (urllib.error.URLError(ssl.SSLCertVerificationError(1, "unable to get local issuer")), "certificado recusado"),
    (urllib.error.URLError(ssl.SSLError(1, "handshake")), "conexão segura"),
    (urllib.error.URLError(PermissionError(10013, "bloqueado")), "bloqueada"),
    (urllib.error.URLError(TimeoutError()), "tempo esgotado"),
    (TimeoutError(), "tempo esgotado"),
    (urllib.error.URLError(socket.gaierror(11001, "getaddrinfo failed")), "sem conexão"),
    (ConnectionResetError(), "sem conexão"),
    (urllib.error.HTTPError("https://x", 403, "", {}, None), "API respondeu 403"),
])
def test_message_tells_the_reason(monkeypatch, caplog, error: Exception, text: str) -> None:
    def fail(*args, **kwargs):
        raise error

    monkeypatch.setattr(urllib.request, "urlopen", fail)
    with pytest.raises(HttpError, match=text):
        http_get("https://api.exemplo.com/segredo?x=1", 1)
    if not isinstance(error, urllib.error.HTTPError):
        assert "api.exemplo.com" in caplog.text and "segredo" not in caplog.text


@pytest.mark.parametrize(("error", "status"), [
    (urllib.error.HTTPError("https://x", 404, "", {}, None), 404), (ConnectionResetError(), None),
])
def test_failure_carries_the_status_of_the_site(monkeypatch, error: Exception, status: int | None) -> None:
    def fail(*args, **kwargs):
        raise error

    monkeypatch.setattr(urllib.request, "urlopen", fail)
    with pytest.raises(HttpError) as caught:
        http_get("https://x", 1)
    assert caught.value.status == status


def test_empty_system_store_still_has_roots_and_verification(monkeypatch) -> None:
    empty = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    assert not empty.get_ca_certs()
    monkeypatch.setattr(http.ssl, "create_default_context", lambda: empty)
    tls_context.cache_clear()
    try:
        context = tls_context()
        assert len(context.get_ca_certs()) > 50
        assert context.verify_mode is ssl.CERT_REQUIRED and context.check_hostname
    finally:
        tls_context.cache_clear()
