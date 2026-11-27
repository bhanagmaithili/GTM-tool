"""Trending topics for the LinkedIn channels (company page and founder posts): current news and public discussion, found on demand by an author's click through Exa (via treg, about $0.007 a search), not from Search Console.

CLICK ONLY: nothing runs by itself. A click makes up to three searches (the default themes), or one when the author typed a topic. A DAILY CAP (50 searches for the whole team, counted from the day's calls, in IST) stops it; the count is kept in the Marketing settings map (no table, no migration).
It lists what was found (title, source, date, a snippet, the search it matched) and nothing more: it writes no topic, makes no piece and sends nothing. WHY a result matters to Beacon and the best format are a person's (or Studio's) call: no model is used here.
"""
from __future__ import annotations

import re
from datetime import date, datetime, timedelta
from typing import Any
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.integrations import treg
from gtm.modules.research import web
from gtm.modules.sourcing.settings import load as load_settings
from gtm.platform.errors import Conflict, Unprocessable

DAILY_CAP = 50
KEY = "content_trending_usage"  # {"day": "2026-11-27", "calls": 12} in the Marketing settings map
PER_SEARCH = 5
MAX_AGE_DAYS = 45
MAX_ITEMS = 12
IST = ZoneInfo("Asia/Kolkata")
THEMES = ("SaaS industry news", "AI news for enterprise software", "customer onboarding and implementation news")
NOT_SET_UP = "Web search is not set up (no treg token), so trending topics cannot be found."


class TrendingItem(BaseModel):
    title: str
    url: str
    source: str
    published: str | None = None
    snippet: str = ""
    matched: str = Field(description="The search that found it.")


class Trending(BaseModel):
    items: list[TrendingItem]
    searches: int = Field(description="Searches this click made.")
    calls_left_today: int
    daily_cap: int = DAILY_CAP
    note: str | None = Field(None, description="Why fewer results than expected, in plain words.")


def day_of(now: datetime) -> str:
    return now.replace(tzinfo=ZoneInfo("UTC")).astimezone(IST).date().isoformat()


def used_today(settings: dict[str, Any] | None, now: datetime) -> int:
    stored = (settings or {}).get(KEY)
    return int(stored.get("calls") or 0) if isinstance(stored, dict) and stored.get("day") == day_of(now) else 0


_AGO = re.compile(r"(\d+)\s*(hour|day|week|month|year)s?\s+ago", re.IGNORECASE)
_DAYS = {"hour": 0, "day": 1, "week": 7, "month": 30, "year": 365}


def age_days(published: str | None, today: date) -> int | None:
    """How old a result is, in days, when the provider's date can be read ("2 days ago", "2026-11-20", "Nov 3, 2026"); None when it cannot."""
    text = (published or "").strip()
    if not text:
        return None
    if m := _AGO.search(text):
        return int(m.group(1)) * _DAYS[m.group(2).lower()]
    for pattern in ("%Y-%m-%d", "%b %d, %Y", "%B %d, %Y"):
        for chunk in (text[:10], text):
            try:
                return (today - datetime.strptime(chunk, pattern).date()).days
            except ValueError:
                continue
    return None


def queries(topic: str | None, now: datetime) -> list[str]:
    when = now.strftime("%B %Y")
    topic = " ".join((topic or "").split())[:200]
    return [f"latest news about {topic} {when}"] if topic else [f"{theme} {when}" for theme in THEMES]


async def find(session: AsyncSession, topic: str | None, now: datetime, *, client: Any = None) -> Trending:
    """One click: the searches the cap allows, their results deduplicated, the stale ones dropped. Counts every call it made, answered or not."""
    web_client = client if client is not None else web.client({"module": "marketing", "feature": "trending"})
    if web_client is None:
        raise Unprocessable(NOT_SET_UP)
    row = await load_settings(session)
    left = DAILY_CAP - used_today(row.event_sweeps, now)
    if left <= 0:
        raise Conflict(f"Today's limit of {DAILY_CAP} searches is used. It starts again tomorrow (India time).")
    wanted = queries(topic, now)
    asked = wanted[:left]
    items: dict[str, TrendingItem] = {}
    calls, problem = 0, None
    for q in asked:
        reply = await web_client.search_exa(q, count=PER_SEARCH)
        calls += len(reply.calls)
        if reply.error:
            problem = reply.error
            if reply.error.startswith("treg") or "treg" in reply.error:
                break  # the team's balance or the token: the next search would fail the same way
            continue
        for hit in reply.hits:
            age = age_days(hit.published, now.date())
            if hit.url in items or (age is not None and age > MAX_AGE_DAYS):
                continue
            items[hit.url] = TrendingItem(title=hit.title or hit.url, url=hit.url, source=urlsplit(hit.url).netloc.removeprefix("www."), published=hit.published, snippet=hit.snippet, matched=q.rsplit(" ", 2)[0])
    row.event_sweeps = {**(row.event_sweeps or {}), KEY: {"day": day_of(now), "calls": used_today(row.event_sweeps, now) + calls}}
    notes = [f"Only {len(asked)} of {len(wanted)} searches ran: today's limit is nearly used." if len(asked) < len(wanted) else "", f"A search failed: {problem}." if problem else "",
             "Nothing recent was found." if not items and not problem else ""]  # fmt: skip
    return Trending(items=list(items.values())[:MAX_ITEMS], searches=len(asked), calls_left_today=max(left - calls, 0), note=" ".join(n for n in notes if n) or None)
