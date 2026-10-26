"""Checks for URLs that come from users, imports, vendors or the LLM.

Two different questions get asked about such a URL:

* **Is it safe to store and render as a link?** Only ``http``/``https`` (or no
  scheme at all, which the UI treats as https). ``javascript:``, ``data:`` and
  ``vbscript:`` run inside the CRM's origin when clicked, where the session
  token lives in localStorage — a prospect's LinkedIn field set to
  ``javascript:...`` used to become a clickable link for every viewer.
* **Is it safe for the server to fetch?** Only ``http``/``https`` to a public
  address. A user-editable company domain or LinkedIn URL must never let the
  backend reach in-cluster services (Qdrant, Redis, the Kubernetes API) or a
  cloud metadata endpoint — including via a redirect.
"""
from __future__ import annotations

import asyncio
import ipaddress
import re
import socket
from typing import Optional
from urllib.parse import urlsplit

_WEB_SCHEMES = {"http", "https"}

# Browsers drop tab/CR/LF anywhere in a URL and ignore leading C0 controls and
# spaces, so "java\tscript:alert(1)" is still a javascript: URL when clicked.
_STRIPPED_ANYWHERE = re.compile(r"[\t\r\n]")
_LEADING_JUNK = re.compile(r"^[\x00-\x20]+")
_SCHEME = re.compile(r"^([A-Za-z][A-Za-z0-9+.\-]*):")


class UnsafeURLError(ValueError):
    """Raised when a URL may not be stored, rendered or fetched."""


def _clean(value: str) -> str:
    return _LEADING_JUNK.sub("", _STRIPPED_ANYWHERE.sub("", value)).strip()


def _scheme_of(value: str) -> Optional[str]:
    match = _SCHEME.match(value)
    if not match:
        return None
    scheme = match.group(1).lower()
    # "www.example.com:8080/path" parses as scheme "www.example.com"; real
    # schemes we care about never contain a dot, so treat it as a bare host.
    if "." in scheme:
        return None
    return scheme


def clean_web_url(value: Optional[str]) -> Optional[str]:
    """Return a cleaned web URL for storage, or raise UnsafeURLError.

    Empty input becomes None. Scheme-less values ("linkedin.com/in/jane") are
    kept as they are because imports have always stored them that way; only a
    non-web scheme is rejected.
    """
    if value is None:
        return None
    cleaned = _clean(str(value))
    if not cleaned:
        return None
    scheme = _scheme_of(cleaned)
    if scheme is not None and scheme not in _WEB_SCHEMES:
        raise UnsafeURLError(f"Only http(s) links are allowed, got a '{scheme}:' URL")
    return cleaned


def safe_web_url_or_none(value: Optional[str]) -> Optional[str]:
    """Like clean_web_url, but drops an unsafe value instead of raising.

    For bulk imports and vendor data, where one bad cell should not fail the
    whole row.
    """
    try:
        return clean_web_url(value)
    except UnsafeURLError:
        return None


def _is_public_ip(raw: str) -> bool:
    ip = ipaddress.ip_address(raw.split("%", 1)[0])
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped:
        ip = ip.ipv4_mapped
    return ip.is_global and not ip.is_multicast


def _host_and_port(url: str) -> tuple[str, int]:
    parts = urlsplit(url)
    scheme = (parts.scheme or "").lower()
    if scheme not in _WEB_SCHEMES:
        raise UnsafeURLError(f"Only http(s) URLs can be fetched, got '{scheme or 'no scheme'}'")
    host = parts.hostname
    if not host:
        raise UnsafeURLError("URL has no host")
    try:
        port = parts.port or (443 if scheme == "https" else 80)
    except ValueError as exc:
        raise UnsafeURLError("URL has an invalid port") from exc
    return host, port


def _check_addresses(host: str, infos: list) -> None:
    if not infos:
        raise UnsafeURLError(f"{host} does not resolve")
    for info in infos:
        address = info[4][0]
        if not _is_public_ip(address):
            raise UnsafeURLError(f"{host} resolves to a non-public address")


def ensure_public_http_url(url: str) -> str:
    """Raise UnsafeURLError unless ``url`` is http(s) to a public address.

    Blocking (does DNS); call ``ensure_public_http_url_async`` from async code.
    """
    host, port = _host_and_port(url)
    try:
        infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except socket.gaierror as exc:
        raise UnsafeURLError(f"{host} does not resolve") from exc
    _check_addresses(host, infos)
    return url


async def ensure_public_http_url_async(url: str) -> str:
    """Async variant of ensure_public_http_url (DNS on the event loop's resolver)."""
    host, port = _host_and_port(url)
    loop = asyncio.get_running_loop()
    try:
        infos = await loop.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except socket.gaierror as exc:
        raise UnsafeURLError(f"{host} does not resolve") from exc
    _check_addresses(host, infos)
    return url


async def public_url_request_hook(request) -> None:
    """httpx ``event_hooks={"request": [...]}`` hook for an AsyncClient.

    httpx runs request hooks for every hop of a redirect chain, so a public
    URL that 302s to http://10.0.0.5/ is stopped at the second hop.
    """
    await ensure_public_http_url_async(str(request.url))


def public_url_request_hook_sync(request) -> None:
    """Same as public_url_request_hook, for a synchronous httpx.Client."""
    ensure_public_http_url(str(request.url))
