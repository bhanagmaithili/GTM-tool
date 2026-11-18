"""event_fit_score: the event and its confirmed participants, so the agent checks account fit for that one event. ``event_data`` {event: {id, name, date_start, date_end, location, edition_year}, participants: [{company_id, domain, role, edition_year, titles}] (at most CAP),
participants_total, fit: {summary, recommendation, scored_at} of the last fit score or None}. Company ids and domains only: no people, no costs. No event given (a timed or manual run) or no participants: "No data yet". Read-only."""
from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.events import accounts_fit as fit
from gtm.modules.events.accounts_models import EventFitRecord
from gtm.modules.events.models import EventRecord

CAP = 50


async def event_of(session: AsyncSession, event: dict | None) -> EventRecord | None:
    try:
        return await session.get(EventRecord, uuid.UUID(str((event or {}).get("id")))) if event else None
    except ValueError:
        return None


async def inputs(session: AsyncSession, subject: dict | None, event: dict | None) -> tuple[dict[str, Any], str | None]:
    row = await event_of(session, event)
    if row is None:
        return {}, "No data yet: no event given."
    rows = await fit._participants(session, row.id)
    if not rows:
        return {}, "No data yet: the event has no confirmed participants."
    participants = [{"company_id": str(p.company_id), "domain": domain, "role": p.role, "edition_year": p.edition_year, "titles": [x["title"] for x in (p.people or []) if x.get("title")] or ([p.title] if p.title else [])} for p, domain in rows[:CAP]]
    last = await session.scalar(select(EventFitRecord).where(EventFitRecord.event_id == row.id).order_by(EventFitRecord.scored_at.desc()).limit(1))
    scored = {"summary": last.summary, "recommendation": last.recommendation, "scored_at": last.scored_at.isoformat()} if last else None
    return {"event_data": {"event": fit._event_view(row), "participants": participants, "participants_total": len(rows), "fit": scored}}, None
