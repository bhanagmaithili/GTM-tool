"""Google Trends for a slot's topic (Harika's blog step 1): is interest in the topic rising or falling, and which related searches are rising, found on demand by an author's click through SerpApi (Google Trends).

CLICK ONLY. A click makes two SerpApi searches for the topic (related queries, then interest over time over the last 12 months), and every one counts against the SerpApi account's monthly searches, so the CRM keeps its own small DAILY LIMIT of 5 searches for the whole team
(India time, counted in the Marketing settings map). The key is the one saved on Settings > Integrations > SerpApi (Google Trends), read whether or not that card's own switch is on.
It lists what Google Trends said (the direction, the change, rising and top related searches) and nothing more: it writes no topic, makes no piece and sends nothing. No model is used here.
"""
from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.integrations.serpapi import SerpApiClient, SerpApiError
from gtm.modules.content_plan import trending
from gtm.modules.sourcing.settings import load as load_settings
from gtm.modules.tool_sync import service as tool_service
from gtm.platform.errors import Conflict, Unprocessable

DAILY_LIMIT = 5
KEY = "content_trends_usage"  # {"day": "2026-12-01", "calls": 2} in the Marketing settings map
SEARCHES_PER_CLICK = 2
MAX_RELATED = 8
RECENT = 8  # weeks compared with the weeks before them
STEADY_WITHIN = 10.0  # a change of less than this many percent reads as steady
NOT_SET_UP = "Google Trends is not set up: no SerpApi key is saved. An admin adds it under Settings > Integrations."


class Related(BaseModel):
    query: str
    value: str = Field(description="Google's own figure: a percentage for a rising search ('+250%', 'Breakout'), 0 to 100 for a top one.")


class Trends(BaseModel):
    direction: str | None = Field(None, description="rising, falling or steady over the last weeks against the weeks before; None when Google Trends had too little data.")
    change_pct: int | None = None
    rising: list[Related]
    top: list[Related]
    searches: int = Field(description="SerpApi searches this click made.")
    calls_left_today: int
    daily_limit: int = DAILY_LIMIT
    note: str | None = Field(None, description="Why fewer results than expected, in plain words.")


def used_today(settings: dict[str, Any] | None, now: datetime) -> int:
    stored = (settings or {}).get(KEY)
    return int(stored.get("calls") or 0) if isinstance(stored, dict) and stored.get("day") == trending.day_of(now) else 0


def direction_of(points: list[float]) -> tuple[str | None, int | None]:
    """The last weeks against the weeks before them: ("rising" | "falling" | "steady", the change in percent), or (None, None) with too little data to say."""
    if len(points) < 4:
        return None, None
    span = min(RECENT, len(points) // 2)
    recent, before = points[-span:], points[-2 * span : -span]
    now, then = sum(recent) / span, sum(before) / span
    if then == 0:
        return ("rising", None) if now > 0 else (None, None)
    change = (now - then) / then * 100
    return ("steady" if abs(change) < STEADY_WITHIN else "rising" if change > 0 else "falling"), round(change)


def _timeline(data: Any) -> list[float]:
    rows = ((data or {}).get("interest_over_time") or {}).get("timeline_data") if isinstance(data, dict) else None
    out: list[float] = []
    for row in rows if isinstance(rows, list) else []:
        values = row.get("values") if isinstance(row, dict) else None
        first = values[0] if isinstance(values, list) and values and isinstance(values[0], dict) else {}
        number = first.get("extracted_value")
        if isinstance(number, (int, float)) and not isinstance(number, bool):
            out.append(float(number))
    return out


def _related(data: Any, which: str) -> list[Related]:
    block = (data or {}).get("related_queries") if isinstance(data, dict) else None
    rows = block.get(which) if isinstance(block, dict) else None
    return [Related(query=str(r["query"])[:120], value=str(r.get("value") or "")[:20]) for r in (rows if isinstance(rows, list) else [])[:MAX_RELATED] if isinstance(r, dict) and r.get("query")]


async def saved_key(session: AsyncSession) -> str | None:
    return tool_service._secrets(await tool_service.peek(session, "serpapi")).get("api_key") or None  # noqa: SLF001 - the one reader of a saved key, as Prospeo's fill does


async def find(session: AsyncSession, topic: str | None, now: datetime, *, client: SerpApiClient | None = None) -> Trends:
    text = " ".join((topic or "").split())[:100]
    if not text:
        raise Unprocessable("Type a topic on the brief first: Google Trends is searched for it.")
    if client is None:
        key = await saved_key(session)
        if not key:
            raise Unprocessable(NOT_SET_UP)
        client = SerpApiClient(key)
    row = await load_settings(session)
    used = used_today(row.event_sweeps, now)
    if DAILY_LIMIT - used < SEARCHES_PER_CLICK:
        raise Conflict(f"Today's limit of {DAILY_LIMIT} Google Trends searches is used. It starts again tomorrow (India time).")
    rising: list[Related] = []
    top: list[Related] = []
    points: list[float] = []
    calls, problem = 0, None
    try:
        calls += 1
        related = await client.trends(text, "RELATED_QUERIES")
        rising, top = _related(related.data, "rising"), _related(related.data, "top")
    except SerpApiError as error:
        problem = str(error)
    if not (problem and ("rejected" in problem or "out of searches" in problem)):  # a key that is refused or an account out of searches would fail the next search the same way
        try:
            calls += 1
            points = _timeline((await client.trends(text, "TIMESERIES")).data)
        except SerpApiError as error:
            problem = problem or str(error)
    row.event_sweeps = {**(row.event_sweeps or {}), KEY: {"day": trending.day_of(now), "calls": used + calls}}
    direction, change = direction_of(points)
    notes = [problem or "", "Google Trends had too little data on this topic to say whether interest is rising or falling." if direction is None and not problem else ""]
    return Trends(direction=direction, change_pct=change, rising=rising, top=top, searches=calls, calls_left_today=max(DAILY_LIMIT - used - calls, 0), note=" ".join(n for n in notes if n) or None)
