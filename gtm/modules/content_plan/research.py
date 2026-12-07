"""Research sets: suggest a keyword set for a slot from the stored query-level Search Console rows, let the researcher edit, approve or reject it (M-2.8).

Suggestions are impressions and clicks only. Nothing here calls a paid service or an agent; the rows were synced already.
"""
from __future__ import annotations

import uuid
from datetime import date, datetime, timedelta

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.content_plan import flag
from gtm.modules.content_plan.models import ContentResearchSetRecord as ResearchSet
from gtm.modules.content_plan.schemas import MAX_KEYWORDS, MIN_IMPRESSIONS_OPTIONS, SUGGESTION_OPTIONS, ResearchItem, ResearchKeyword, ResearchSetView
from gtm.modules.content_sequences.models import ContentRunRecord as Run
from gtm.modules.content_sequences import run_template
from gtm.modules.content_sequences.models import ContentSequenceRecord as Sequence
from gtm.modules.google_sync.models import SearchQueryRow as Query
from gtm.platform.errors import Conflict, NotFound, Unprocessable
from gtm.platform.identity import UserRecord

WEEKS = 12
_SHORT = 4  # a topic word shorter than this is too loose to match a query on


def topic_of(run: Run, asked: str | None = None) -> str | None:
    brief = run.brief if isinstance(run.brief, dict) else {}
    return (asked or brief.get("topic") or run.theme or "").strip() or None


async def slot(session: AsyncSession, run_id: uuid.UUID) -> tuple[Run, Sequence | None]:
    """A planned slot on a channel whose new flow is on; anything else is not Research's to touch."""
    run = await session.get(Run, run_id)
    if run is None:
        raise NotFound("That slot doesn't exist.")
    if run.slot_state is None:
        raise Conflict("That run is not a planned slot.")
    seq = await session.get(Sequence, run.sequence_id) if run.sequence_id is not None else None
    if not await flag.is_on(session, run_template.channel_name(run, seq)):
        raise Conflict("The new flow is off for this channel.")
    return run, seq


async def suggest_keywords(session: AsyncSession, today: date, *, min_impressions: int, count: int, topic: str | None) -> list[ResearchKeyword]:
    if min_impressions not in MIN_IMPRESSIONS_OPTIONS or count not in SUGGESTION_OPTIONS:
        raise Unprocessable(f"Minimum impressions is one of {', '.join(map(str, MIN_IMPRESSIONS_OPTIONS))}; suggestions one of {', '.join(map(str, SUGGESTION_OPTIONS))}.")
    impressions, clicks = func.sum(Query.impressions), func.sum(Query.clicks)
    query = select(Query.query, impressions, clicks).where(Query.week_start >= today - timedelta(weeks=WEEKS)).group_by(Query.query).having(impressions >= min_impressions)
    words = [w for w in (topic or "").lower().replace("-", " ").split() if len(w) >= _SHORT]
    if words:
        query = query.where(or_(*[func.lower(Query.query).contains(w, autoescape=True) for w in words]))
    rows = (await session.execute(query.order_by(impressions.desc(), Query.query).limit(count))).all()
    return [ResearchKeyword(keyword=r[0], impressions=int(r[1] or 0), clicks=int(r[2] or 0), source="search_console") for r in rows]


async def set_topic(session: AsyncSession, run: Run, topic: str | None, questions: list[str] | None) -> None:
    """The researcher picks or types the topic, and the questions to answer, for a slot that has not started. They go on the slot's brief like the owner's own; the owner still completes and saves the brief in Plan."""
    if run.slot_state == "triggered":
        raise Conflict("This slot has already started; its topic can't change here.")
    brief = dict(run.brief if isinstance(run.brief, dict) else {})
    if topic is not None:
        brief["topic"] = " ".join(topic.split())[:300]
    if questions is not None:
        kept = list(dict.fromkeys(" ".join(q.split()) for q in questions if q and q.strip()))
        if any(len(q) > 300 for q in kept):
            raise Unprocessable("Each question is at most 300 characters.")
        brief["questions"] = kept[:20]
    run.brief = brief
    await session.flush()


async def get_set(session: AsyncSession, run_id: uuid.UUID) -> ResearchSet | None:
    return await session.scalar(select(ResearchSet).where(ResearchSet.run_id == run_id))


async def suggest(session: AsyncSession, run: Run, actor_id: uuid.UUID, now: datetime, *, min_impressions: int, count: int, topic: str | None) -> ResearchSet:
    found = await suggest_keywords(session, now.date(), min_impressions=min_impressions, count=count, topic=topic_of(run, topic))
    row = await get_set(session, run.id)
    if row is not None and row.state == "approved":
        raise Conflict("This set is approved. Reject it first to suggest a new one.")
    if row is None:
        row = ResearchSet(id=uuid.uuid4(), run_id=run.id)
        session.add(row)
    row.keywords, row.state, row.min_impressions = [k.model_dump() for k in found], "suggested", min_impressions
    row.suggested_at, row.suggested_by_id, row.approved_by_id, row.approved_at, row.updated_at = now, actor_id, None, None, now
    await session.flush()
    return row


async def edit(session: AsyncSession, run: Run, keywords: list[ResearchKeyword], now: datetime) -> ResearchSet:
    """The researcher's own list. Editing an approved or rejected set puts it back to suggested: it has to be approved again."""
    row = await get_set(session, run.id)
    if row is None:
        row = ResearchSet(id=uuid.uuid4(), run_id=run.id, keywords=[])
        session.add(row)
    known = {str(k.get("keyword", "")).lower(): k for k in row.keywords or []}
    seen: dict[str, dict] = {}
    for k in keywords:
        text = " ".join(k.keyword.split())
        if not text or text.lower() in seen:
            continue
        was = known.get(text.lower())
        seen[text.lower()] = {"keyword": text, "impressions": int(was["impressions"]) if was else 0, "clicks": int(was["clicks"]) if was else 0, "source": was["source"] if was else "hand", **({x: was.get(x) for x in ("intent", "priority", "why")} if was else {})}  # the agent's own words stay with a keyword the researcher kept
    if not seen:
        raise Unprocessable("A keyword set needs at least one keyword.")
    if len(seen) > MAX_KEYWORDS:
        raise Unprocessable(f"A keyword set holds at most {MAX_KEYWORDS} keywords.")
    row.keywords, row.state, row.approved_by_id, row.approved_at, row.updated_at = list(seen.values()), "suggested", None, None, now
    await session.flush()
    return row


async def decide(session: AsyncSession, run: Run, actor_id: uuid.UUID, now: datetime, *, approve: bool) -> ResearchSet:
    row = await get_set(session, run.id)
    if row is None or not row.keywords:
        raise Conflict("There is no keyword set to decide on yet.")
    if approve and row.state != "suggested":
        raise Conflict("Only a suggested set can be approved.")
    if not approve and row.state == "rejected":
        raise Conflict("This set is already rejected.")
    row.state, row.updated_at = "approved" if approve else "rejected", now
    row.approved_by_id, row.approved_at = (actor_id, now) if approve else (None, None)
    await session.flush()
    return row


def view(row: ResearchSet | None, names: dict[uuid.UUID, str]) -> ResearchSetView | None:
    if row is None:
        return None
    return ResearchSetView(id=row.id, state=row.state, keywords=[ResearchKeyword(**k) for k in row.keywords or []], min_impressions=row.min_impressions, suggested_at=row.suggested_at,
                           approved_by_name=names.get(row.approved_by_id) if row.approved_by_id else None, approved_at=row.approved_at)  # fmt: skip


async def names_of(session: AsyncSession, ids: set[uuid.UUID]) -> dict[uuid.UUID, str]:
    if not ids:
        return {}
    return {r.id: r.name for r in (await session.execute(select(UserRecord.id, UserRecord.name).where(UserRecord.id.in_(ids)))).all()}


def _agent_view(run: Run) -> dict:
    """The slot's Suggest new topics fields for the Research screen: the web sources found (with their kept flags), the research run's status and its suggested themes."""
    from gtm.modules.content_plan import research_agent, topic_sources  # lazy: both import this module

    view = research_agent.slot_view(run)
    return {"web_sources": topic_sources.of(run), "research_status": view["research_status"], "research_themes": view["research_themes"]}


async def items(session: AsyncSession, *, channel: str | None = None, state: str | None = None) -> tuple[list[ResearchItem], list[str]]:
    """The planned slots of channels on the new flow, soonest first, each with its research set if it has one."""
    on = await flag.channels_on(session)
    if not on:
        return [], []
    rows = (await session.execute(select(Run, Sequence).outerjoin(Sequence, Sequence.id == Run.sequence_id).where(Run.slot_state.is_not(None)).order_by(Run.publish_on.nulls_last(), Run.period_start))).all()
    rows = [(r, s) for r, s in rows if flag.norm(run_template.channel_name(r, s)) in on]
    shown = await flag.shown_names(session)
    channels = sorted({(flag.display(s.channel) if s is not None else shown.get(r.channel_key or "", r.channel_key)) for r, s in rows if run_template.channel_name(r, s)}, key=flag.norm)
    sets = {r.run_id: r for r in (await session.scalars(select(ResearchSet).where(ResearchSet.run_id.in_([r.id for r, _ in rows])))).all()} if rows else {}
    names = await names_of(session, {s.approved_by_id for s in sets.values() if s.approved_by_id})
    out = []
    for run, seq in rows:
        if channel and flag.norm(flag.display(run_template.channel_name(run, seq))) != flag.norm(flag.display(channel)):
            continue
        row = sets.get(run.id)
        if state and (row.state if row else "none") != state:
            continue
        out.append(ResearchItem(run_id=run.id, channel=(flag.display(run_template.channel_name(run, seq)) if seq is not None else shown.get(run.channel_key or "", run.channel_key)) or "", sequence_name=run_template.sequence_name(run, seq), publish_on=run.publish_on, slot_state=run.slot_state, topic=topic_of(run), research=view(row, names), questions=[str(q) for q in ((run.brief or {}).get("questions") or [])] if isinstance(run.brief, dict) else [], **_agent_view(run)))
    return out, channels


def keyword_items(run: object, row: ResearchSet | None) -> list[dict]:
    """What the run's research inputs get from Plan: the approved keyword set, and any keywords the owner typed by hand. In the pipeline's {title, url, summary, source} shape."""
    brief = getattr(run, "brief", None)
    brief = brief if isinstance(brief, dict) else {}
    out = []
    if brief.get("keyword_source") == "approved_set" and row is not None and row.state == "approved":
        words = "; ".join(f"{k['keyword']} ({int(k.get('impressions') or 0)} impressions, {int(k.get('clicks') or 0)} clicks)" for k in row.keywords or [])
        out.append({"title": "Approved keyword set for this slot", "url": None, "summary": words[:1500], "source": "research set"})
    elif brief.get("keyword_source") == "hand" and brief.get("hand_keywords"):
        out.append({"title": "Keywords from the owner", "url": None, "summary": "; ".join(str(k) for k in brief["hand_keywords"])[:1500], "source": "slot brief"})
    return out


async def run_items(session: AsyncSession, run: object) -> list[dict]:
    if getattr(run, "slot_state", None) is None:
        return []
    return keyword_items(run, await get_set(session, run.id))  # type: ignore[attr-defined]
