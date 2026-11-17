"""What an event needs before it can be Qualified: a fit summary and the CEO's recorded decision (Go, Go small or Skip).

The fit summary lives in ``event_fit_research`` (the research-first fit check, F3). Until that table exists in a database the old ``event_fit`` row (the earlier
fit score) counts, so this works on both shapes: F3 adds the table and nothing here changes. ``fit_summary_exists`` is the one place that says "a fit summary exists".
"""

from __future__ import annotations

import uuid

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.events import approvals
from gtm.modules.events.accounts_models import EventFitRecord

# The fit verdict is stored as its own value; when it is recorded as the decision on the qualification approval it becomes this answer.
FIT_VERDICT_DECISION = {"go": "go", "go_small": "go_with_changes", "skip": "no_go"}
DECIDER_ROLE = "ceo"  # only the CEO records the decision; the other approvers can only comment (no delegation)


async def fit_summary_exists(session: AsyncSession, event_id: uuid.UUID) -> bool:
    """True when the event has a fit summary: a row in event_fit_research, or (while that table is not there) the earlier event_fit row."""
    if await session.scalar(text("SELECT to_regclass('event_fit_research') IS NOT NULL")):
        if await session.scalar(
            text(
                "SELECT EXISTS (SELECT 1 FROM event_fit_research WHERE event_id = :e "
                "AND (jsonb_array_length(companies) > 0 OR btrim(coalesce(why, '')) <> ''))"  # an empty answer with no reason is not a fit summary
            ),
            {"e": event_id},
        ):
            return True
    return (
        await session.scalar(select(EventFitRecord.id).where(EventFitRecord.event_id == event_id).limit(1)) is not None
    )


async def missing_for_qualified(session: AsyncSession, event_id: uuid.UUID) -> list[str]:
    """What stops the move to Qualified, in plain words (empty when nothing does)."""
    missing: list[str] = []
    if not await approvals.fit_check_on(session):
        return missing  # the fit check is off (day one): an event moves to Qualified as it always did
    if not await fit_summary_exists(session, event_id):
        missing.append("a fit summary")
    if not await approvals.recorded_go(session, event_id):
        missing.append("the CEO's recorded decision (Go or Go small)")
    return missing
