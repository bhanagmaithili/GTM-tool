"""Our own web tools for a research run, when TREG_TOKEN is set.

Claude then searches and reads pages through treg (``gtm.integrations.treg``) instead of Anthropic's server tools: the
providers cost $0–0.001 a search instead of $0.01, and Claude reads trimmed results (titles, links, dates and
snippets; a page as text cut at about 3,000 words) instead of whole pages, which is most of what a run used to cost in
tokens. The tools keep the server tools' names, so the prompts read the same either way. A run gets a fixed number of
searches and page reads, and every result is a source its brief can cite.
"""
from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from typing import Any

from gtm.integrations import treg
from gtm.modules.research.sources import Registry
from gtm.platform.config import get_settings

log = logging.getLogger(__name__)

NAMES = ("web_search", "web_fetch")
TOOLS: list[dict[str, Any]] = [
    {"name": "web_search", "description": "Search the web (Google's results). Returns up to ten results, each with its title, URL, date when known and "
                                          "a snippet. One thing per search; several searches can go in one turn.",
     "input_schema": {"type": "object", "additionalProperties": False, "required": ["query"], "properties": {
         "query": {"type": "string", "description": "What to search for, as you'd type it into Google."},
         "recent": {"type": "boolean", "description": "Only pages from the last month, for news."}}}},
    {"name": "web_fetch", "description": "Read one web page as text, cut at about 3,000 words. Use it on the most useful results: careers pages and job "
                                         "posts, press releases, the about page, reviews.",
     "input_schema": {"type": "object", "additionalProperties": False, "required": ["url"], "properties": {
         "url": {"type": "string", "description": "The page's full URL, as a search result gave it."}}}},
]  # fmt: skip
_LEFT_OUT = {"web_search": "searches", "web_fetch": "page reads"}


def client(tags: dict[str, str]) -> treg.TregClient | None:
    """A run's treg client, or None when TREG_TOKEN isn't set (research then uses Anthropic's web tools). Tests swap it."""
    token = get_settings().treg_token
    return treg.TregClient(token, tags=tags) if token else None


@dataclass
class Used:
    """One turn's searches and page reads: a tool result for each, in the order Claude asked, and the calls they took."""

    results: list[dict[str, Any]]
    calls: list[treg.Call]
    searches: int


def _result(block: Any, text: str, error: bool = False) -> dict[str, Any]:
    return {"type": "tool_result", "tool_use_id": block.id, "content": text, **({"is_error": True} if error else {})}


class Browser:
    def __init__(self, web: treg.TregClient, registry: Registry, *, searches: int, fetches: int) -> None:
        self._web = web
        self._registry = registry
        self._left = {"web_search": searches, "web_fetch": fetches}

    def tools(self) -> list[dict[str, Any]]:
        return [tool for tool in TOOLS if self._left[tool["name"]] > 0]

    async def _ask(self, block: Any) -> treg.Reply:
        asked = block.input if isinstance(block.input, dict) else {}
        if block.name == "web_search":
            query = " ".join(str(asked.get("query") or "").split())
            return await self._web.search(query, recent=bool(asked.get("recent"))) if query else treg.Reply(error="the search had no query")
        url = str(asked.get("url") or "").strip()
        return await self._web.read(url) if url.startswith(("http://", "https://")) else treg.Reply(error="that isn't a web address")

    def _answer(self, block: Any, reply: treg.Reply) -> dict[str, Any]:
        """The tool result Claude reads; every page in it becomes a source the brief can cite."""
        if reply.error:
            log.warning("research %s failed: %s", block.name, reply.error)  # a spent balance shows here first
            again = "Try other words." if block.name == "web_search" else "Use what the search results say, or read another page."
            return _result(block, f"That didn't work: {reply.error}. {again}", error=True)
        if block.name == "web_fetch" and reply.page:
            page = reply.page
            self._registry.add_web(page.url, page.title, page.published)
            head = [f"Title: {page.title}" if page.title else "", f"URL: {page.url}", f"Published: {page.published}" if page.published else ""]
            return _result(block, "\n".join(line for line in head if line) + f"\n\n{page.text}")
        if not reply.hits:
            return _result(block, "No results. Try other words.")
        lines = []
        for number, hit in enumerate(reply.hits, 1):
            self._registry.add_web(hit.url, hit.title, hit.published)
            parts = [f"{number}. {hit.title}" + (f" ({hit.published})" if hit.published else ""), hit.url, hit.snippet]
            lines.append("\n".join(part for part in parts if part))
        return _result(block, "\n\n".join(lines))

    async def use(self, blocks: list[Any]) -> Used:
        """Run one turn's searches and page reads at once, within what's left of the run's allowance."""
        allowed = []
        for block in blocks:
            ok = self._left[block.name] > 0
            self._left[block.name] -= int(ok)
            allowed.append(ok)
        replies = iter(await asyncio.gather(*(self._ask(block) for block, ok in zip(blocks, allowed, strict=True) if ok)))
        used = Used([], [], 0)
        for block, ok in zip(blocks, allowed, strict=True):
            if not ok:
                used.results.append(_result(block, f"No {_LEFT_OUT[block.name]} left in this run. Hand in the brief with what you have.", error=True))
                continue
            reply = next(replies)
            used.calls += reply.calls
            used.searches += block.name == "web_search"
            used.results.append(self._answer(block, reply))
        return used
