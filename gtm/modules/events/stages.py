"""Moving an event through its stages, and the rules a move has to meet (service layer, so no screen can skip them)."""
from __future__ import annotations

import logging
import uuid
from datetime import datetime

from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.events import approvals, checklist, documents, fit_gate, fit_seed, hooks
from gtm.modules.events import vocabulary as v
from gtm.modules.events.models import EventRecord, EventStatusHistoryRecord
from gtm.platform.errors import Unprocessable

logger = logging.getLogger(__name__)


async def confirmed_gate(session: AsyncSession, event: EventRecord) -> list[str]:
    """What stops the event being Confirmed: a recorded finance approval and, for a tradeshow (the organiser's agreement), an attached agreement."""
    missing = []
    if not await approvals.has_finance_approval(session, event.id):
        missing.append("a finance approval")
    if event.type in v.BOOTH_TYPES and not await documents.has_agreement(session, event.id):
        missing.append("the agreement attached")
    return missing


# An event reaches Qualified only with a fit summary and the CEO's recorded decision (a qualification approval answered Go or Go small, with who, when and why).
# The gate is on ENTERING Qualified, so every event already at Qualified or later when it shipped is grandfathered: never asked again, free to move on.
GO_STAGES = frozenset({"Qualified"})


async def move(session: AsyncSession, event: EventRecord, to_status: str, actor_id: uuid.UUID | None, now: datetime, *, reason: str | None = None) -> EventRecord:
    """Move one stage forward, or back with a reason. The caller commits."""
    if to_status not in v.STATUSES:
        raise Unprocessable("That isn't an event stage.")
    current = event.status or v.STATUSES[0]
    if to_status == current:
        return event
    forward = v.rank(to_status) - v.rank(current)
    if forward > 1:
        raise Unprocessable(f"An event moves one stage at a time: from {current} the next stage is {v.STATUSES[v.rank(current) + 1]}.")
    if forward < 0 and not (reason or "").strip():
        raise Unprocessable("Say why it goes back.")
    if forward == 1:
        open_items = checklist.open_required(await checklist.items(session, event.id), current)
        if open_items:
            raise Unprocessable(f"{current} can't close while required checklist items are open: " + "; ".join(i.label for i in open_items) + ".")
        if to_status in GO_STAGES:
            lacking = await fit_gate.missing_for_qualified(session, event.id)
            if lacking:
                raise Unprocessable(f"An event can't be {to_status} without " + " and ".join(lacking) + ".")
        if to_status == v.CONFIRMED:
            missing = await confirmed_gate(session, event)
            if missing:
                raise Unprocessable("An event can't be Confirmed without " + " and ".join(missing) + ".")
    event.status, event.updated_at = to_status, now
    session.add(EventStatusHistoryRecord(id=uuid.uuid4(), event_id=event.id, from_status=current, to_status=to_status, changed_by_id=actor_id, changed_at=now, reason=(reason or "").strip() or None, source="user", workspace=event.workspace))
    await session.flush()
    if to_status == "Qualified" and forward == 1:
        await fit_seed.on_qualified(session, event, actor_id, now)  # the researched companies seed the list (F6); never stops the move
    if to_status == v.STATUSES[-1] and forward == 1:  # Done: the post-event review is scheduled for five days on (E49-1)
        from gtm.modules.events import post_review

        try:
            async with session.begin_nested():
                await post_review.schedule(session, event, now)
        except Exception:  # scheduling a review never stops an event being finished
            logger.warning("post-event review not scheduled for %s", event.id, exc_info=True)
    if to_status == v.CONFIRMED and forward == 1:
        try:
            async with session.begin_nested():
                await hooks.event_confirmed(session, event, now)
        except Exception:  # a hook never stops an event being confirmed
            logger.warning("event confirmed hook failed for %s", event.id, exc_info=True)
    return event
