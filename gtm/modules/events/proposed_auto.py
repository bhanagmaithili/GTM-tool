"""E52-1 / E52-2: what a finished sweep does for an event that is still Proposed.

- The sweep may report the event's own date and website (``output["event"]`` = {date_start, date_end, website}). They are written onto a Proposed event, into BLANK fields only:
  a value a person typed is never overwritten, and an event past Proposed is left alone.
- The fit score starts by itself, once, for a Proposed event that has participants and no fit yet, when the ``events.fit_score`` slot is usable. A slot that is off or has no agent ID
  means nothing is started and nothing is spent. The same function never flips a switch.
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.events.models import EventRecord
from gtm.platform.errors import Conflict

PROPOSED = "Proposed"


def _day(value: Any) -> date | None:
    try:
        return date.fromisoformat(str(value)[:10]) if value else None
    except ValueError:
        return None


def _site(value: Any) -> str | None:
    text = str(value or "").strip()
    return text[:500] if text.lower().startswith(("http://", "https://")) else None


def fill_facts(event: EventRecord, found: Any, now: datetime) -> list[str]:
    """Fill the blank date and website of a Proposed event from the sweep. Returns the names of the fields it wrote."""
    if event.status != PROPOSED or not isinstance(found, dict):
        return []
    wrote: list[str] = []
    start, end, site = _day(found.get("date_start")), _day(found.get("date_end")), _site(found.get("website"))
    if event.date_start is None and start is not None:
        event.date_start = start
        wrote.append("date_start")
        if event.date_end is None and end is not None and end >= start:
            event.date_end = end
            wrote.append("date_end")
    if not (event.website or "").strip() and site:
        event.website = site
        wrote.append("website")
    if wrote:
        event.updated_at = now
    return wrote


async def auto_fit(session: AsyncSession, event: EventRecord, now: datetime) -> bool:
    """Start the fit score once for a Proposed event that has participants and has never been scored. True when a run was queued."""
    from gtm.modules.events import accounts_fit as fit
    from gtm.modules.events.accounts_models import EventFitRecord
    from gtm.modules.sourcing.models import StudioRunRecord

    if event.status != PROPOSED:
        return False
    if await session.scalar(select(EventFitRecord.id).where(EventFitRecord.event_id == event.id).limit(1)) is not None:
        return False
    if (
        await session.scalar(
            select(StudioRunRecord.id)
            .where(
                StudioRunRecord.job_slot == fit.FIT_SLOT, StudioRunRecord.request["event_id"].astext == str(event.id)
            )
            .limit(1)
        )
        is not None
    ):
        return False  # one has been asked for before (by a person or by this): never again by itself
    if not await fit.fit_chunks(session, event.id):
        return False  # nobody to score yet
    try:
        await fit.queue_fit(session, event, now)
    except Conflict:  # the slot is off or has no agent ID, or a run is going
        return False
    return True
