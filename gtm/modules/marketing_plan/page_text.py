"""The visible text of one live page, for the claims audit (Studio's agent has no web tool).

GET only; https on beacon.li / www.beacon.li (and any host passed in, e.g. the Framer staging host from settings); a redirect is followed only to another allowed host; 10 s timeout; at most 200 KB read; no cookies.
Never raises: a page that cannot be read comes back as an empty item with an ``error``. Nothing is sent or changed.
"""
from __future__ import annotations

import asyncio
import ipaddress
import re
import socket
from html.parser import HTMLParser
from typing import Any, Iterable
from urllib.parse import urljoin, urlsplit

import httpx

HOSTS = frozenset({"beacon.li", "www.beacon.li"})
TIMEOUT = 10.0
MAX_BYTES = 200 * 1024
MAX_REDIRECTS = 3
SKIP = {"script", "style", "noscript", "template", "svg", "head"}


class _Text(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.depth = 0

    def handle_starttag(self, tag: str, attrs: Any) -> None:
        if tag in SKIP:
            self.depth += 1

    def handle_endtag(self, tag: str) -> None:
        if tag in SKIP and self.depth:
            self.depth -= 1

    def handle_data(self, data: str) -> None:
        if not self.depth and data.strip():
            self.parts.append(data.strip())


VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr"}
_HIDDEN = re.compile(r"display\s*:\s*none|visibility\s*:\s*hidden", re.I)


class _Shown(_Text):
    """The text a reader can see: also skips an element marked hidden (the hidden attribute, aria-hidden, an inline display:none or visibility:hidden) with everything inside it. A class that a style sheet hides cannot be seen from here."""

    def __init__(self) -> None:
        super().__init__()
        self.stack: list[bool] = []  # per open element: is it hidden (or inside a hidden one)

    def handle_starttag(self, tag: str, attrs: Any) -> None:
        if tag in VOID:
            return
        a = dict(attrs)
        hidden = tag in SKIP or "hidden" in a or str(a.get("aria-hidden") or "").lower() == "true" or bool(_HIDDEN.search(str(a.get("style") or "")))
        self.stack.append(hidden)
        self.depth += hidden

    def handle_endtag(self, tag: str) -> None:
        if tag not in VOID and self.stack:
            self.depth -= self.stack.pop()


def visible_text(html: str, strict: bool = False) -> str:
    parser = _Shown() if strict else _Text()
    parser.feed(html)
    return re.sub(r"\s+", " ", " ".join(parser.parts)).strip()


def allowed(url: str, hosts: Iterable[str] = ()) -> bool:
    parts = urlsplit(url or "")
    return parts.scheme == "https" and (parts.hostname or "").lower() in (HOSTS | {h.lower() for h in hosts})


async def resolve(host: str) -> list[str]:
    """Every address a name resolves to (the one place the fetcher asks DNS; a test replaces it)."""
    found = await asyncio.get_running_loop().getaddrinfo(host, 443, type=socket.SOCK_STREAM)
    return sorted({row[4][0].split("%")[0] for row in found})


async def pinned(url: str) -> str | None:
    """The address to connect to for a watched https page, or None. https on the default port, no credentials, and EVERY address the name resolves to is public (never loopback, private, link-local or reserved).
    The caller connects to the address returned here, not to the name, so a name that answers differently a second time (DNS rebinding) changes nothing."""
    parts = urlsplit(url or "")
    host = (parts.hostname or "").lower()
    if parts.scheme != "https" or not host or parts.port not in (None, 443) or parts.username or parts.password:
        return None
    try:
        addresses = [ipaddress.ip_address(a) for a in await resolve(host)]
    except (OSError, ValueError):
        return None
    return str(addresses[0]) if addresses and all(a.is_global for a in addresses) else None


async def public_ok(url: str) -> bool:
    return await pinned(url) is not None


async def fetch(url: str, hosts: Iterable[str] = (), client: httpx.AsyncClient | None = None, public: bool = False, raw: bool = False) -> dict[str, Any]:
    """{item_id, url, text} and, when the page could not be read, ``error`` (text is then empty). ``public`` allows any public https host on ``hosts`` (the community scout's watch list) instead of beacon.li:
    each hop is resolved once, checked, and connected to by that address (Host header and TLS name stay the original), so the check and the connection cannot disagree.
    A caller that supplies its own ``client`` must have built it with follow_redirects=False (redirects are followed here, hop by hop, each one checked); one that follows redirects is refused."""
    item: dict[str, Any] = {"item_id": url, "url": url, "text": ""}
    if client is not None and client.follow_redirects:
        item["error"] = "the client must not follow redirects on its own"
        return item
    wanted = {h.lower() for h in hosts}

    async def ok(target: str) -> str | bool:
        """The address to connect to (public mode) or True; False when the page may not be read."""
        if not public:
            return allowed(target, hosts)
        return (await pinned(target) or False) if (urlsplit(target).hostname or "").lower() in wanted else False

    first = await ok(url)
    if not first:
        item["error"] = "address not allowed (a public https address is needed)" if public else "address not allowed (https on beacon.li only)"
        return item
    own = client is None
    http = client or httpx.AsyncClient(timeout=TIMEOUT, follow_redirects=False, trust_env=False)  # a fresh client keeps no cookies
    try:
        current, address = url, first
        for _ in range(MAX_REDIRECTS + 1):
            headers = {"Accept": "text/html", "User-Agent": "BeaconCRM-PageReader/1.0"}
            target, extensions = current, {}
            if public:  # connect to the checked address; the name stays in the Host header and the TLS name
                parts = urlsplit(current)
                ip = f"[{address}]" if ":" in str(address) else str(address)
                target = parts._replace(netloc=ip).geturl()
                headers["Host"] = parts.hostname or ""
                extensions = {"sni_hostname": parts.hostname or ""}
            async with http.stream("GET", target, timeout=TIMEOUT, headers=headers, extensions=extensions) as response:
                if response.is_redirect:
                    current = urljoin(current, response.headers.get("location", ""))
                    address = await ok(current)
                    if not address:
                        item["error"] = "redirected off the allowed hosts"
                        return item
                    continue
                if response.status_code != 200:
                    item["error"] = f"page answered {response.status_code}"
                    return item
                body = b""
                async for chunk in response.aiter_bytes():
                    body += chunk
                    if len(body) >= MAX_BYTES:
                        body = body[:MAX_BYTES]
                        break
                html = body.decode(response.encoding or "utf-8", errors="replace")
                item["text"] = visible_text(html)
                if raw:  # the finding check also reads the source: text a reader cannot see, and what is shown, from the same single read
                    item["html"], item["shown"] = html, visible_text(html, strict=True)
                if not item["text"]:
                    item["error"] = "no visible text"
                return item
        item["error"] = "too many redirects"
    except Exception as problem:  # noqa: BLE001 - a page that cannot be read never stops the audit
        item["error"] = f"could not be read ({type(problem).__name__})"
    finally:
        if own:
            await http.aclose()
    return item
