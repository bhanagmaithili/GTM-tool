"""What an event needs before it can be Qualified: a fit summary and the CEO's recorded decision (Go, Go small or Skip).

The fit summary lives in ``event_fit_research`` (the research-first fit check). Only a usable row counts: the retired earlier fit score (``event_fit``) does not.
"""

from __future__ import annotations

import uuid

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.events import approvals

# The fit verdict is stored as its own value; when it is recorded as the decision on the qualification approval it becomes this answer.
FIT_VERDICT_DECISION = {"go": "go", "go_small": "go_with_changes", "skip": "no_go"}
DECIDER_ROLE = "ceo"  # only the CEO records the decision; the other approvers can only comment (no delegation)


async def fit_summary_exists(session: AsyncSession, event_id: uuid.UUID) -> bool:
    """True when the event has a USABLE fit summary: a row in event_fit_research naming at least one company or giving a reason. The retired earlier fit score
    (event_fit, which rated only the companies the sweep found) no longer counts, and an empty answer with no reason is 'no usable result'."""
    if not await session.scalar(text("SELECT to_regclass('event_fit_research') IS NOT NULL")):
        return False
    return bool(
        await session.scalar(
            text(
                "SELECT EXISTS (SELECT 1 FROM event_fit_research WHERE event_id = :e "
                "AND (jsonb_array_length(companies) > 0 OR btrim(coalesce(why, '')) <> ''))"
            ),
            {"e": event_id},
        )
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
