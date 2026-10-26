"""URL safety helpers: what may be stored/rendered as a link, and what the
server may fetch.

Pure-logic tests: DNS is stubbed, no network.
"""
from __future__ import annotations

import asyncio
import socket

import pytest

from app.core import url_safety
from app.core.url_safety import (
    UnsafeURLError,
    clean_web_url,
    ensure_public_http_url,
    ensure_public_http_url_async,
    safe_web_url_or_none,
)


@pytest.mark.parametrize(
    "value",
    [
        "javascript:alert(document.domain)",
        "JavaScript:alert(1)",
        "  javascript:alert(1)",
        "java\tscript:alert(1)",
        "java\nscript:alert(1)",
        "\x01javascript:alert(1)",
        "data:text/html,<script>alert(1)</script>",
        "vbscript:msgbox(1)",
        "file:///etc/passwd",
    ],
)
def test_non_web_schemes_are_rejected(value):
    with pytest.raises(UnsafeURLError):
        clean_web_url(value)
    assert safe_web_url_or_none(value) is None


@pytest.mark.parametrize(
    "value, expected",
    [
        ("https://www.linkedin.com/in/jane", "https://www.linkedin.com/in/jane"),
        ("http://example.com", "http://example.com"),
        ("  https://example.com/a  ", "https://example.com/a"),
        # Imports have always stored scheme-less values; keep them.
        ("linkedin.com/in/jane", "linkedin.com/in/jane"),
        ("www.example.com:8080/path", "www.example.com:8080/path"),
    ],
)
def test_web_urls_are_kept(value, expected):
    assert clean_web_url(value) == expected


@pytest.mark.parametrize("value", [None, "", "   ", "\t\n"])
def test_empty_values_become_none(value):
    assert clean_web_url(value) is None


def _fake_getaddrinfo(address):
    def fake(host, port, *args, **kwargs):
        family = socket.AF_INET6 if ":" in address else socket.AF_INET
        return [(family, socket.SOCK_STREAM, 6, "", (address, port))]

    return fake


@pytest.mark.parametrize(
    "address",
    ["10.0.0.5", "127.0.0.1", "169.254.169.254", "192.168.1.10", "172.16.0.2", "::1", "::ffff:10.0.0.5", "0.0.0.0"],
)
def test_private_addresses_are_not_fetched(monkeypatch, address):
    monkeypatch.setattr(url_safety.socket, "getaddrinfo", _fake_getaddrinfo(address))
    with pytest.raises(UnsafeURLError):
        ensure_public_http_url("https://acme.example/")


def test_public_address_is_fetched(monkeypatch):
    monkeypatch.setattr(url_safety.socket, "getaddrinfo", _fake_getaddrinfo("93.184.216.34"))
    assert ensure_public_http_url("https://acme.example/about") == "https://acme.example/about"


@pytest.mark.parametrize("url", ["ftp://acme.example/", "file:///etc/passwd", "gopher://x", "acme.example", "http://"])
def test_non_http_or_hostless_urls_are_not_fetched(url):
    with pytest.raises(UnsafeURLError):
        ensure_public_http_url(url)


def test_unresolvable_host_is_not_fetched(monkeypatch):
    def fail(*args, **kwargs):
        raise socket.gaierror("nope")

    monkeypatch.setattr(url_safety.socket, "getaddrinfo", fail)
    with pytest.raises(UnsafeURLError):
        ensure_public_http_url("https://does-not-exist.example/")


def test_async_variant_blocks_private_addresses():
    class Loop:
        async def getaddrinfo(self, host, port, **kwargs):
            return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("10.1.2.3", port))]

    async def run():
        original = asyncio.get_running_loop
        asyncio.get_running_loop = lambda: Loop()  # type: ignore[assignment]
        try:
            await ensure_public_http_url_async("http://qdrant.internal:6333/")
        finally:
            asyncio.get_running_loop = original  # type: ignore[assignment]

    with pytest.raises(UnsafeURLError):
        asyncio.run(run())
