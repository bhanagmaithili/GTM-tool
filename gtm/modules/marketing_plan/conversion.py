"""Section 4, Conversion (CP1c): leads per source in the period and the funnel behind them.

Nothing is typed in. Leads are counted from the lead intake (``inbound_leads``) by the attribution key an admin maps to a source; the funnel steps after
"in the CRM" read the marketing cohort (first touch, meetings). A funnel step with no data behind it yet (an Advocacy ask log, a Tier 1 field, the Events
funnel) says so instead of showing zero.
"""
from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import and_, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.intake.models import InboundLeadRecord as Lead
from gtm.modules.marketing import cohort
from gtm.modules.marketing_plan.models import MotionRecord, SourceRecord
from gtm.modules.marketing_plan.sources import read_key as parse_key

# Stages in order. A stage's step is computed only for the two website and paid motions; the others wait for data that does not exist yet.
STAGES = {
    "be-found": ("Leads", "With a known source", "In the CRM", "Touched within 1 hour", "Meetings"),
    "be-there": ("Leads", "With a known source", "In the CRM", "Touched within 1 hour", "Meetings"),
    "abm": ("Accounts touched", "Accounts responding", "Signals in the CRM", "Meetings", "Opportunities"),
    "advocacy": ("Asks sent", "Agreed", "Published or given", "Expansion meetings", "Opportunities"),
    "events": ("Accounts invited", "Replies", "Meetings booked", "Leads captured", "Opportunities"),
}
WAITING = {
    "abm": "Waiting for the Tier 1 account field (ABM hunt list build).",
    "advocacy": "No ask log yet; asks are tracked by hand outside the CRM.",
    "events": "The Events funnel is not read here yet.",
}


def _like(value: str) -> str:
    """A prefix pattern with the LIKE wildcards in the value escaped (the backslash first, it is the escape character)."""
    return value[:-1].replace("\\", "\\\\").replace("%", r"\%").replace("_", r"\_") + "%"


def landing_path_match(value: str):
    """A lead's landing page matched by its path: no host, no query, no fragment, case and one trailing / ignored. A value ending in * matches by its start (/compare/*). Used by Counted by rules and experiment groups."""
    path = func.lower(func.regexp_replace(func.regexp_replace(func.regexp_replace(func.coalesce(Lead.attribution["landing_page_url"].astext, ""), r"^[A-Za-z]+://[^/]+", ""), r"[?#].*$", ""), r"(.)/$", r"\1"))
    value = value.lower()
    if value.endswith("*"):
        return path.like(_like(value), escape="\\")
    return path == (value[:-1] if len(value) > 1 and value.endswith("/") else value)


def _one(field: str, value: str):
    """channel and form are columns of the lead, lead_type is kept in what was sent (raw), and the rest are in its attribution. A value ending in * matches by its start (channel=linkedin_ads:*)."""
    if field in ("channel", "form"):
        column = getattr(Lead, field)
        return column.like(_like(value), escape="\\") if value.endswith("*") else column == value
    if field == "landing_page_url":
        return landing_path_match(value)
    return (Lead.raw["lead_type"].astext if field == "lead_type" else Lead.attribution[field].astext) == value


def _match(rule: list[tuple[str, tuple[str, ...]]]):
    """A lead counts when it meets every condition of the rule (;), and for each condition any of its values (|)."""
    return and_(*[or_(*[_one(field, v) for v in values]) for field, values in rule])


def _utc(moment: datetime) -> datetime:
    return moment.replace(tzinfo=timezone.utc)


def _sales_side():
    """Leads that count: not Partnerships ones, and never a test lead (internal address playing a lead, listed under Tests, left out of every count)."""
    return and_(or_(Lead.side.is_(None), Lead.side != "partnership"), Lead.is_test.is_(False))


async def counts(session: AsyncSession, sources: list[SourceRecord], start: datetime, end: datetime) -> dict[uuid.UUID, int | None]:
    """Leads received in the period per source; None when the source has no mapping yet, so the page can say 'not mapped' rather than 0."""
    found: dict[uuid.UUID, int | None] = {}
    for s in sources:
        key = parse_key(s.attribution_key)
        found[s.id] = None if key is None else int(await session.scalar(
            select(func.count()).select_from(Lead).where(Lead.received_at >= _utc(start), Lead.received_at < _utc(end), _sales_side(), _match(key))) or 0)
    return found


async def funnel(session: AsyncSession, motion: MotionRecord, sources: list[SourceRecord], start: datetime, end: datetime) -> list[dict]:
    names = STAGES.get(motion.key, STAGES["be-found"])
    if motion.key in WAITING:
        return [{"label": n, "count": None, "note": WAITING[motion.key]} for n in names]
    keys = [k for s in sources if (k := parse_key(s.attribution_key))]
    if not keys:
        return [{"label": n, "count": None, "note": "Map the lead sources to the lead fields to count them."} for n in names]
    rows = (await session.execute(
        select(Lead.id, Lead.attribution, Lead.channel, Lead.account_id).where(
            Lead.received_at >= _utc(start), Lead.received_at < _utc(end), _sales_side(), or_(*[_match(k) for k in keys])))).all()
    accounts = {r.account_id for r in rows if r.account_id}
    reached = {lead.id: lead for lead in await cohort.leads(session, 0) if lead.id in accounts}
    touched = sum(1 for a in accounts if a in reached and (h := reached[a].hours_to_first_touch) is not None and h <= 1)
    meetings = sum(1 for a in accounts if a in reached and reached[a].meeting)
    known = sum(1 for r in rows if r.attribution or r.channel)
    values = [len(rows), known, len(accounts), touched, meetings]
    notes = [None, None, None, "Calendar hours from arriving in the CRM to the first touch.", None]
    return [{"label": n, "count": c, "note": x} for n, c, x in zip(names, values, notes)]


async def source_rows(session: AsyncSession, motion: MotionRecord) -> list[SourceRecord]:
    return list((await session.scalars(select(SourceRecord).where(SourceRecord.motion_id == motion.id).order_by(SourceRecord.sort_order, SourceRecord.source))).all())


def _record_sources() -> dict[str, str]:
    """The sources that are counted from CRM records, not one lead field, and where each number comes from (attribution_rules.json "records", stripped of its "record: " lead-in)."""
    found = json.loads((Path(__file__).parent / "attribution_rules.json").read_text(encoding="utf-8")).get("records", {})
    return {name: str(text).removeprefix("record: ").strip() for name, text in found.items()}


RECORD_SOURCES = _record_sources()


def records_of(source: SourceRecord) -> str | None:
    """Where a source's number comes from when it is a record-counted one with no lead-field rule yet; None for anything an admin can still map."""
    return None if source.attribution_key else RECORD_SOURCES.get(source.source)
