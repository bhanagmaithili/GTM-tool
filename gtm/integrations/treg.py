"""treg.to REST client: web searches and page reads, paid per call from the team's prepaid treg balance.

Docs: https://treg.to/integrate.md, and the public catalog (https://treg.to/catalog/endpoints/<id>) gives each
endpoint's price. One token reaches every provider; treg holds their keys. A response says what the call cost in
``X-Treg-Cost-Micro`` (micro-USD), a provider's failure costs nothing, and ``X-Treg-Route-Max-Cost`` makes treg refuse
a call that would cost more instead of charging it. treg marks its own refusals (a spent balance, a bad token) with
``X-Treg-Error: 1``; their bodies carry the team's balance and a top-up link, so they're never passed on.

A search asks Serper (Google's results, $0.001) and falls back to TinyFish's own index (free). A page read asks
TinyFish (free) and falls back to Crawl4AI ($0.00015) when TinyFish fails or brings back next to nothing.
"""
from __future__ import annotations

import re
import time
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal
from typing import Any

import httpx

BASE_URL = "https://treg.to"
MAX_COST_USD = "0.01"  # per call: anything dearer is refused, not charged
PAGE_CHARS = 12_000  # what a page read keeps: about 3,000 words
SHORT = 300  # a page read shorter than this (in characters) is tried again elsewhere
HITS = 10

# treg's own refusals that no other provider gets round: stop instead of falling back.
_STOP = {"insufficient_balance": "the team's treg balance has run out", "platform_daily_cap_reached": "treg's daily spending cap was reached",
         "tag_spend_cap_reached": "this person's treg spending cap was reached", "tag_blocked": "treg has blocked this person's calls"}  # fmt: skip


@dataclass
class Call:
    """One call to treg, as the AI usage log records it."""

    endpoint: str
    cost: Decimal
    ok: bool
    latency_ms: int


@dataclass
class Hit:
    url: str
    title: str
    snippet: str = ""
    published: str | None = None  # as the provider gives it ("2 days ago", "Oct 2, 2026")


@dataclass
class Page:
    url: str
    title: str
    text: str
    published: str | None = None


@dataclass
class Reply:
    """What a search (``hits``) or a page read (``page``) came back with, the calls it took, and why it failed if it did."""

    hits: list[Hit] = field(default_factory=list)
    page: Page | None = None
    calls: list[Call] = field(default_factory=list)
    error: str | None = None


def clean(markdown: str) -> str:
    """A page's markdown as plain reading text: links and images reduced to their words, blank runs collapsed, cut at PAGE_CHARS."""
    text = re.sub(r"!\[[^\]]*\]\([^)]*\)", "", markdown)
    text = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", text)
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n\s*\n\s*\n+", "\n\n", text).strip()
    return text if len(text) <= PAGE_CHARS else f"{text[:PAGE_CHARS].rstrip()}\n[cut at {PAGE_CHARS:,} characters]"


def _hit(row: Any) -> Hit | None:
    if not isinstance(row, dict):
        return None
    url = row.get("link") or row.get("url") or ""
    if not url.startswith(("http://", "https://")):
        return None
    snippet = " ".join(str(row.get("snippet") or row.get("description") or "").split())[:400]
    return Hit(url, " ".join(str(row.get("title") or "").split()), snippet, row.get("date") or row.get("published_date") or None)


class TregClient:
    def __init__(self, token: str, *, tags: dict[str, str] | None = None, timeout: float = 45.0, transport: httpx.AsyncBaseTransport | None = None):
        # Tags ride on every call so treg's ledger splits spend the way ours does: letters, digits and . _ - : only.
        self._headers = {"X-Treg-Token": token, "X-Treg-Route-Max-Cost": MAX_COST_USD}
        if tags:
            self._headers["X-Treg-Meta"] = ", ".join(f"{key}={value}" for key, value in tags.items())
        self._timeout = timeout
        self._transport = transport

    async def _call(self, endpoint: str, *, params: dict[str, str] | None = None, body: dict[str, Any] | None = None) -> tuple[Any, Call, str | None]:
        """The provider's answer (None when it failed), the call as billed, and why treg refused it when nothing else can help."""
        started = time.monotonic()
        try:
            async with httpx.AsyncClient(base_url=BASE_URL, headers=self._headers, timeout=self._timeout, transport=self._transport) as http:
                if body is None:
                    response = await http.get(f"/call/{endpoint}", params=params)
                else:
                    response = await http.post(f"/call/{endpoint}", json=body)
        except httpx.HTTPError:
            return None, Call(endpoint, Decimal(0), False, int((time.monotonic() - started) * 1000)), None
        call = Call(endpoint, Decimal(response.headers.get("x-treg-cost-micro") or 0) / 1_000_000, response.is_success,
                    int((time.monotonic() - started) * 1000))  # fmt: skip
        try:
            data = response.json()
        except ValueError:
            data = None
        if response.headers.get("x-treg-error") == "1":
            code = data.get("error") if isinstance(data, dict) else None
            stop = "treg rejected the token" if response.status_code == 401 else _STOP.get(code or "")
            return None, call, stop
        call.ok = response.is_success and data is not None
        return (data if call.ok else None), call, None

    async def search(self, query: str, *, recent: bool = False) -> Reply:
        """Up to ten results for a query (``recent``: from the last month only)."""
        reply = Reply()
        answered = False
        serper = {"q": query, "num": HITS, **({"tbs": "qdr:m"} if recent else {})}
        tinyfish = {"query": query, "domain_type": "web", **({"after_date": (date.today() - timedelta(days=31)).isoformat()} if recent else {})}
        for endpoint, params, body in (("serper.web.search", None, serper), ("tinyfish.web.search", tinyfish, None)):
            data, call, stop = await self._call(endpoint, params=params, body=body)
            reply.calls.append(call)
            if stop:
                reply.error = stop
                return reply
            if isinstance(data, dict):
                answered = True
                rows = [*(data.get("organic") or []), *(data.get("topStories") or [])] if endpoint == "serper.web.search" else data.get("results") or []
                reply.hits = [hit for row in rows if (hit := _hit(row))][:HITS]
                if reply.hits:
                    return reply
        if not answered:
            reply.error = "the search providers didn't answer"
        return reply

    async def search_exa(self, query: str, *, domain: str | None = None, count: int = 5) -> Reply:
        """Exa's index through treg ($0.007 a call): for what Google's results didn't settle. ``domain`` keeps it to one site."""
        reply = Reply()
        body: dict[str, Any] = {"query": query, "numResults": count, **({"includeDomains": [domain]} if domain else {})}
        data, call, stop = await self._call("exa.web.search", body=body)
        reply.calls.append(call)
        if stop:
            reply.error = stop
        elif isinstance(data, dict):
            reply.hits = [hit for row in data.get("results") or [] if (hit := _hit(row))][:count]
        else:
            reply.error = "Exa didn't answer"
        return reply

    async def read(self, url: str) -> Reply:
        """One page as text, from TinyFish's reader or, when that fails or finds next to nothing, Crawl4AI's."""
        reply = Reply()
        data, call, stop = await self._call("tinyfish.web.fetch", body={"urls": [url], "format": "markdown"})
        reply.calls.append(call)
        if stop:
            reply.error = stop
            return reply
        found = next(iter(data.get("results") or []), None) if isinstance(data, dict) else None
        if isinstance(found, dict):
            reply.page = Page(url, " ".join(str(found.get("title") or "").split()), clean(str(found.get("text") or "")), found.get("published_date"))
        if reply.page is None or len(reply.page.text) < SHORT:
            data, call, stop = await self._call("crawl4ai.web.scrape", body={"url": url, "format": "md"})
            reply.calls.append(call)
            if stop:
                reply.error = stop
                return reply
            text = clean(str(data.get("markdown") or "")) if isinstance(data, dict) else ""
            if len(text) > len(reply.page.text if reply.page else ""):
                heading = next((line.lstrip("# ").strip() for line in text.splitlines() if line.startswith("#")), "")
                reply.page = Page(url, (reply.page.title if reply.page else "") or heading, text, reply.page.published if reply.page else None)
        if reply.page is None or not reply.page.text:
            reply.page = None
            reply.error = "the page couldn't be read"
        return reply
