"""Who shows up for a topic: before writing a blog, which sites and companies come up for its main query, and which of them are tracked competitors or Beacon. Harika's step 3 ("where competitors and Beacon are appearing").

CLICK ONLY, on the shared DAILY CAP (``trending.KEY``, 50 searches for the whole team a day, India time). A click makes two searches for the topic: one Google search (treg, about $0.001) and one Exa search (about $0.007), keeps the first 12 distinct pages and marks each as Beacon, a
tracked competitor (the claims library, and the AI answers channel's "Competitors tracked") or another site. Beside them it lists the AI answers audit's open gaps that read like the topic (the question, the engine and who was cited instead), read from what BeaconTrack already collected. It asks
no AI engine anything, writes nothing, drafts nothing and sends nothing: no model is used here.
"""
from __future__ import annotations

import re
from datetime import datetime
from typing import Any
from urllib.parse import urlsplit

from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.content_plan import trending
from gtm.modules.marketing_backlog import inputs
from gtm.modules.marketing_organic import common, reads_ai
from gtm.modules.marketing_organic.schemas import GapOut
from gtm.modules.marketing_plan import audits_in_ai_answers as ai_audit
from gtm.modules.marketing_plan.audit_models import FindingRecord
from gtm.modules.research import web
from gtm.modules.sourcing.settings import load as load_settings
from gtm.platform.errors import Conflict, Unprocessable

MAX_ITEMS = 12
MAX_GAPS = 5
EXA_COUNT = 10
SHARED = 2  # a gap reads like the topic when its question shares this many words with it (or all of them, for a short topic)
STOP = frozenset("about their there which these those with from that this what when your have been into than then them they will would could should does".split())


class SiteRow(BaseModel):
    title: str
    url: str
    site: str
    kind: str = Field(description="beacon, competitor or other.")
    competitor: str | None = Field(None, description="The tracked competitor's name, for a competitor.")


class AiGap(BaseModel):
    prompt: str
    engine: str
    cited_instead: list[str] = Field(default_factory=list)


class WhoShowsUp(BaseModel):
    items: list[SiteRow]
    ai_gaps: list[AiGap]
    beacon_found: bool
    searches: int = Field(description="Searches this click made.")
    calls_left_today: int
    daily_cap: int = trending.DAILY_CAP
    note: str | None = Field(None, description="Why fewer results than expected, in plain words.")


def host_of(url: str) -> str:
    return (urlsplit(url).hostname or "").lower().removeprefix("www.")


def _on(host: str, domain: str) -> bool:
    return bool(domain) and (host == domain or host.endswith("." + domain))


def classify(url: str, competitors: list[ai_audit.Competitor]) -> tuple[str, str | None]:
    """("beacon" | "competitor" | "other", the competitor's name). A competitor with an address is matched on it; one named only is matched when its name (spaces removed) is in the site's name."""
    host = host_of(url)
    if any(_on(host, d) for d in ai_audit.BEACON_DOMAINS):
        return "beacon", None
    for rival in competitors:
        if _on(host, rival.domain or ""):
            return "competitor", rival.name
    squashed = re.sub(r"[^a-z0-9]", "", host.split(".")[0])
    for rival in competitors:
        name = re.sub(r"[^a-z0-9]", "", rival.name.lower())
        if not rival.domain and len(name) >= 4 and name in squashed:
            return "competitor", rival.name
    return "other", None


async def tracked_competitors(session: AsyncSession) -> list[ai_audit.Competitor]:
    """The AI answers channel's "Competitors tracked" (names, with an address when typed) plus the claims library's competitor names."""
    found = {c.name.lower(): c for c in ai_audit.competitors_of((await ai_audit._tracking(session)).get("competitors"))}  # noqa: SLF001 - the one reader of that section
    for name in await inputs.claim_competitors(session):
        found.setdefault(name.lower(), ai_audit.Competitor(name))
    return list(found.values())


def _words(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9]+", text.lower()) if len(w) >= 4 and w not in STOP}


def reads_like(topic: str, question: str) -> bool:
    mine, theirs = _words(topic), _words(question)
    return bool(mine) and len(mine & theirs) >= min(SHARED, len(mine))


async def matching_gaps(session: AsyncSession, topic: str) -> list[AiGap]:
    audit = await common.audit_of(session, reads_ai.KEY)
    if audit is None:
        return []
    rows = (await session.scalars(select(FindingRecord).where(FindingRecord.audit_id == audit.id, FindingRecord.status == "open").order_by(FindingRecord.last_seen_at.desc()))).all()
    gaps: list[GapOut] = [reads_ai._gap(f, {}) for f in rows if reads_like(topic, f.title)]  # noqa: SLF001 - the page's own reading of a finding
    return [AiGap(prompt=g.prompt, engine=g.engine, cited_instead=g.cited_instead) for g in gaps[:MAX_GAPS]]


async def find(session: AsyncSession, topic: str | None, now: datetime, *, client: Any = None) -> WhoShowsUp:
    text = " ".join((topic or "").split())[:200]
    if not text:
        raise Unprocessable("Type a topic on the brief first: the web is searched for it.")
    web_client = client if client is not None else web.client({"module": "marketing", "feature": "who_shows_up"})
    if web_client is None:
        raise Unprocessable(trending.NOT_SET_UP)
    row = await load_settings(session)
    used = trending.used_today(row.event_sweeps, now)
    left = trending.DAILY_CAP - used
    if left <= 0:
        raise Conflict(f"Today's limit of {trending.DAILY_CAP} searches is used. It starts again tomorrow (India time).")
    rivals = await tracked_competitors(session)
    seen: dict[str, SiteRow] = {}
    calls, problem, searches = 0, None, 0
    for ask in (lambda: web_client.search(text), lambda: web_client.search_exa(f"companies and websites for {text}", count=EXA_COUNT)):
        if left - calls <= 0:
            break
        reply = await ask()
        searches += 1
        calls += len(reply.calls)
        if reply.error:
            problem = reply.error
            if "treg" in reply.error:
                break  # the team's balance or the token: the next search would fail the same way
            continue
        for hit in reply.hits:
            if hit.url in seen or not hit.url.startswith(("http://", "https://")):
                continue
            kind, name = classify(hit.url, rivals)
            seen[hit.url] = SiteRow(title=hit.title or hit.url, url=hit.url, site=host_of(hit.url), kind=kind, competitor=name)
    items = list(seen.values())[:MAX_ITEMS]
    row.event_sweeps = {**(row.event_sweeps or {}), trending.KEY: {"day": trending.day_of(now), "calls": used + calls}}
    notes = [f"A search failed: {problem}." if problem else "", "Nothing was found for this topic." if not items and not problem else "",
             "No competitors are set, so none can be marked. Add them under AI-answers tracking." if not rivals else ""]  # fmt: skip
    return WhoShowsUp(items=items, ai_gaps=await matching_gaps(session, text), beacon_found=any(i.kind == "beacon" for i in items), searches=searches, calls_left_today=max(left - calls, 0), note=" ".join(n for n in notes if n) or None)
