"""Questions over keywords: the long-tail questions people actually ask about a slot's topic, found on demand by an author's click through Exa (via treg, about $0.007 a search). Research's input becomes topics and questions, which is what AI answers and search read.

CLICK ONLY, and it shares the DAILY CAP with Trending topics (50 searches for the whole team a day, India time: ``trending.KEY``). A click makes three searches for the topic: the open web, Reddit and Quora. It keeps the results whose titles read as a question (they end with "?" or begin
with how, what, why...), cleaned of the site's name, and lists them with their source and link. The author picks the ones to answer; they are kept on the slot's brief (``questions``) and the writer gets them. Nothing here writes a topic, makes a piece or sends anything. No model is used.
"""
from __future__ import annotations

import re
from datetime import datetime
from typing import Any
from urllib.parse import urlsplit

from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.content_plan import trending
from gtm.modules.research import web
from gtm.modules.sourcing.settings import load as load_settings
from gtm.platform.errors import Conflict, Unprocessable

PER_SEARCH = 8
MAX_ITEMS = 15
SITES = (None, "reddit.com", "quora.com")  # the open web, then the two places people ask
OPENERS = frozenset("how what why when where which who whom whose can could does do did is are was were should would will shall".split())
_SITE_TAIL = re.compile(r"\s*(?:[:|\-\u2013\u2014]\s*(?:r/\w+|reddit|quora|the \w+ forum|stack overflow)[^|]*)+$", re.IGNORECASE)


class QuestionItem(BaseModel):
    question: str
    url: str
    source: str
    published: str | None = None


class Questions(BaseModel):
    items: list[QuestionItem]
    searches: int = Field(description="Searches this click made.")
    calls_left_today: int
    daily_cap: int = trending.DAILY_CAP
    note: str | None = Field(None, description="Why fewer results than expected, in plain words.")


def clean_title(title: str | None) -> str:
    """A result's title without the site's name on the end ("... : r/SaaS", "- Quora"), in one line."""
    text = " ".join((title or "").split())
    return _SITE_TAIL.sub("", text).strip(" -|:")


def looks_like_question(title: str) -> bool:
    text = title.strip()
    first = re.split(r"\W+", text.lower(), maxsplit=1)[0] if text else ""
    return len(text) >= 12 and (text.endswith("?") or first in OPENERS)


def queries(topic: str) -> list[tuple[str, str | None]]:
    topic = " ".join((topic or "").split())[:200]
    return [(f"questions people ask about {topic}" if site is None else topic, site) for site in SITES]


async def find(session: AsyncSession, topic: str | None, now: datetime, *, client: Any = None) -> Questions:
    text = " ".join((topic or "").split())
    if not text:
        raise Unprocessable("Type a topic on the brief first: the questions are searched for it.")
    web_client = client if client is not None else web.client({"module": "marketing", "feature": "questions"})
    if web_client is None:
        raise Unprocessable(trending.NOT_SET_UP)
    row = await load_settings(session)
    used = trending.used_today(row.event_sweeps, now)
    left = trending.DAILY_CAP - used
    if left <= 0:
        raise Conflict(f"Today's limit of {trending.DAILY_CAP} searches is used. It starts again tomorrow (India time).")
    wanted = queries(text)
    asked = wanted[:left]
    found: dict[str, QuestionItem] = {}
    calls, problem = 0, None
    for q, site in asked:
        reply = await web_client.search_exa(q, domain=site, count=PER_SEARCH)
        calls += len(reply.calls)
        if reply.error:
            problem = reply.error
            if "treg" in reply.error:
                break
            continue
        for hit in reply.hits:
            title = clean_title(hit.title)
            key = re.sub(r"\W+", " ", title.lower()).strip()
            if key and key not in found and looks_like_question(title):
                found[key] = QuestionItem(question=title[:300], url=hit.url, source=urlsplit(hit.url).netloc.removeprefix("www."), published=hit.published)
    row.event_sweeps = {**(row.event_sweeps or {}), trending.KEY: {"day": trending.day_of(now), "calls": used + calls}}
    notes = [f"Only {len(asked)} of {len(wanted)} searches ran: today's limit is nearly used." if len(asked) < len(wanted) else "", f"A search failed: {problem}." if problem else "",
             "No questions were found for this topic." if not found and not problem else ""]  # fmt: skip
    return Questions(items=list(found.values())[:MAX_ITEMS], searches=len(asked), calls_left_today=max(left - calls, 0), note=" ".join(n for n in notes if n) or None)
