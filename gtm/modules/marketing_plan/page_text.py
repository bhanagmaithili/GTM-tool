"""The visible text of one live page, for the claims audit (Studio's agent has no web tool).

GET only; https on beacon.li / www.beacon.li (and any host passed in, e.g. the Framer staging host from settings); a redirect is followed only to another allowed host; 10 s timeout; at most 200 KB read; no cookies.
Never raises: a page that cannot be read comes back as an empty item with an ``error``. Nothing is sent or changed.
"""
from __future__ import annotations

import re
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


def visible_text(html: str) -> str:
    parser = _Text()
    parser.feed(html)
    return re.sub(r"\s+", " ", " ".join(parser.parts)).strip()


def allowed(url: str, hosts: Iterable[str] = ()) -> bool:
    parts = urlsplit(url or "")
    return parts.scheme == "https" and (parts.hostname or "").lower() in (HOSTS | {h.lower() for h in hosts})


async def fetch(url: str, hosts: Iterable[str] = (), client: httpx.AsyncClient | None = None) -> dict[str, Any]:
    """{item_id, url, text} and, when the page could not be read, ``error`` (text is then empty)."""
    item: dict[str, Any] = {"item_id": url, "url": url, "text": ""}
    if not allowed(url, hosts):
        item["error"] = "address not allowed (https on beacon.li only)"
        return item
    own = client is None
    http = client or httpx.AsyncClient(timeout=TIMEOUT, follow_redirects=False)  # a fresh client keeps no cookies
    try:
        current = url
        for _ in range(MAX_REDIRECTS + 1):
            async with http.stream("GET", current, timeout=TIMEOUT, headers={"Accept": "text/html"}) as response:
                if response.is_redirect:
                    current = urljoin(current, response.headers.get("location", ""))
                    if not allowed(current, hosts):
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
                item["text"] = visible_text(body.decode(response.encoding or "utf-8", errors="replace"))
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
