"""Suggest new topics, step one: look at what already ranks and who else is writing about it, so the Research agent can suggest topics from real pages instead of Search Console queries (which only show what Beacon already gets impressions for).

CLICK ONLY, on the shared DAILY CAP (``trending.KEY``, 50 searches for the whole team a day, India time). A click makes: one Google search for the subject (treg, about $0.001) and keeps the top 3 results; then one Exa search (about $0.007) for each of up to two competitors in the claims library,
each keeping its best result. The results are saved on the slot's brief (``web_sources``, outside the Plan fields, so saving the brief never wipes them) with a kept flag: the author unticks what is off-topic (manual filtering). The agent is only given the KEPT ones, as its sources and the first three pages
it fetches (``v2_research``). Nothing here writes a topic, runs the agent, sends or posts anything. No model is used here.
"""
from __future__ import annotations

from datetime import datetime
from typing import Any
from urllib.parse import urlsplit

from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.content_plan import schemas, trending
from gtm.modules.content_plan.schemas import WebSource
from gtm.modules.content_sequences.models import ContentRunRecord as Run
from gtm.modules.marketing_backlog import inputs
from gtm.modules.research import web
from gtm.modules.sourcing.settings import load as load_settings
from gtm.platform.errors import Conflict, Unprocessable

SERP_KEEP = 3
RIVALS = 2
MAX_SOURCES = 8
KEY = "web_sources"  # on run.brief: [{title, url, summary, kind, kept}]; not a SlotBrief field, so saving the brief keeps it


class WebSourcesFound(BaseModel):
    items: list[WebSource]
    searches: int = Field(description="Searches this click made.")
    calls_left_today: int
    daily_cap: int = trending.DAILY_CAP
    note: str | None = Field(None, description="Why fewer results than expected, in plain words.")


def of(run: Run) -> list[WebSource]:
    """The slot's saved web sources (those that still read as valid ones)."""
    raw = (run.brief or {}).get(KEY) if isinstance(run.brief, dict) else None
    out: list[WebSource] = []
    for row in raw if isinstance(raw, list) else []:
        try:
            out.append(WebSource(**row))
        except Exception:  # noqa: BLE001 - a bad saved row is left out, never fails the page
            continue
    return out[:MAX_SOURCES]


def kept_sources(brief: dict[str, Any] | None) -> list[dict[str, str]]:
    """The kept sources as the Research agent's source library entries ({title, url, summary}), for the builder."""
    out = []
    for row in (brief or {}).get(KEY) or []:
        if isinstance(row, dict) and row.get("kept", True) and str(row.get("url") or "").startswith(("http://", "https://")):
            out.append({"title": str(row.get("title") or row["url"])[:200], "url": str(row["url"]), "summary": str(row.get("summary") or "")[:400]})
    return out


def subject_of(run: Run, topic: str | None) -> str:
    typed = " ".join((topic or "").split())
    return typed[:200] or " ".join(str((run.brief or {}).get("topic") or "").split())[:200] or (run.channel_key or "").strip()


def _put(run: Run, items: list[WebSource]) -> None:
    run.brief = {**(run.brief if isinstance(run.brief, dict) else {}), KEY: [i.model_dump() for i in items]}


async def find(session: AsyncSession, run: Run, topic: str | None, now: datetime, *, client: Any = None) -> WebSourcesFound:
    if run.slot_state not in ("to_plan", "in_queue") or run.piece_id is not None:
        raise Conflict("This slot has already started; new topics are for a slot that has not been drafted yet.")
    subject = subject_of(run, topic)
    if not subject:
        raise Unprocessable("Type a topic on the brief first: the web is searched for it.")
    web_client = client if client is not None else web.client({"module": "marketing", "feature": "new_topics"})
    if web_client is None:
        raise Unprocessable(trending.NOT_SET_UP)
    row = await load_settings(session)
    used = trending.used_today(row.event_sweeps, now)
    left = trending.DAILY_CAP - used
    if left <= 0:
        raise Conflict(f"Today's limit of {trending.DAILY_CAP} searches is used. It starts again tomorrow (India time).")
    found: dict[str, WebSource] = {}
    calls, problem, searches = 0, None, 0
    serp = await web_client.search(subject)
    searches += 1
    calls += len(serp.calls)
    if serp.error:
        problem = serp.error
    for hit in serp.hits[:SERP_KEEP]:
        found.setdefault(hit.url, WebSource(title=hit.title or hit.url, url=hit.url, summary=hit.snippet[:400], kind="google"))
    names = [] if (problem and "treg" in problem) else (await inputs.claim_competitors(session))[:RIVALS]
    for name in names:
        if left - calls <= 0:
            break
        reply = await web_client.search_exa(f"{name} {subject}", count=3)
        searches += 1
        calls += len(reply.calls)
        if reply.error:
            problem = reply.error
            if "treg" in reply.error:
                break
            continue
        best = next((h for h in reply.hits if h.url not in found), None)
        if best is not None:
            found[best.url] = WebSource(title=best.title or best.url, url=best.url, summary=f"{name}: {best.snippet}"[:400], kind="competitor")
    items: list[WebSource] = []
    for source in list(found.values())[:MAX_SOURCES]:
        try:
            schemas.clean_urls([source.url])  # only public web addresses go to the agent, which fetches them
        except ValueError:
            continue
        items.append(source)
    _put(run, items)
    row.event_sweeps = {**(row.event_sweeps or {}), trending.KEY: {"day": trending.day_of(now), "calls": used + calls}}
    notes = [f"A search failed: {problem}." if problem else "", "Nothing was found for this topic." if not items and not problem else ""]
    return WebSourcesFound(items=items, searches=searches, calls_left_today=max(left - calls, 0), note=" ".join(n for n in notes if n) or None)


async def keep(session: AsyncSession, run: Run, kept_urls: list[str]) -> list[WebSource]:
    """Tick or untick the saved sources: exactly the listed addresses are kept. Only a source already saved on the slot can be named (this never adds a page)."""
    if run.slot_state not in ("to_plan", "in_queue") or run.piece_id is not None:
        raise Conflict("This slot has already started; its sources can't change.")
    wanted = set(kept_urls)
    items = [WebSource(**{**i.model_dump(), "kept": i.url in wanted}) for i in of(run)]
    _put(run, items)
    return items
