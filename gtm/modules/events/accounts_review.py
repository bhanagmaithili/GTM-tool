"""The review queue: reading it, and the approve, ignore and re-open decisions (rules in accounts_review_state)."""
from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.events import accounts_flags as flags_lib
from gtm.modules.events import accounts_review_state as state
from gtm.modules.events import accounts_review_bulk as bulk
from gtm.modules.events import accounts_service as service
from gtm.modules.events import accounts_vocab as v
from gtm.modules.events.accounts_models import EventAccountRecord
from gtm.modules.events.accounts_review_schemas import EventReopenAllDone, EventReviewDone, EventReviewQueue
from gtm.platform import workspace
from gtm.platform.auth import Actor
from gtm.platform.errors import Conflict, Unprocessable
from gtm.platform.types import utc_now_naive

_a = EventAccountRecord


async def queue(session: AsyncSession, event_id: uuid.UUID, which: str, actor: Actor) -> EventReviewQueue:
    """The rows in one review state, grouped like the list, with how many are in each state."""
    await service.event_of(session, event_id)
    items = await service.items_of(session, await service.rows_of(session, event_id, (which,)), actor.user_id)
    by_group: dict[str, int] = {g: 0 for g in v.GROUPS}
    for item in items:
        by_group[item.group] += 1
    counts = await service.review_counts(session, event_id)
    return EventReviewQueue(event_id=event_id, state=which, can_approve=state.may_approve(actor), pending=counts["pending"], ignored=counts["ignored"], approved=counts["approved"], by_group=by_group, groups=await bulk.group_counts(session, event_id), items=items)  # type: ignore[arg-type]


async def approve(session: AsyncSession, event_id: uuid.UUID, row_id: uuid.UUID, actor_id: uuid.UUID, comment: str | None) -> EventReviewDone:
    """Add a waiting company to the event's list. It must be tied to a real account first."""
    row = await service.row_of(session, event_id, row_id)
    if row.review_state == state.APPROVED:
        raise Conflict("That company is already on the event's list.")
    if row.review_state == state.IGNORED:
        raise Conflict("That company was ignored. Re-open it first, then approve it.")
    if row.account_id is None:
        raise Unprocessable("Link the account first: this company isn't tied to an account in the CRM yet, and only a real account can join the list.")
    if await flags_lib.deleted_ids(session, [row.account_id]):
        raise Unprocessable(flags_lib.DELETED_WORDS)
    state.append(session, row, state.APPROVED, actor_id, utc_now_naive(), (comment or "").strip()[:2000] or None)
    await session.commit()
    return EventReviewDone(row_id=row.id, review_state=state.APPROVED)


async def ignore(session: AsyncSession, event_id: uuid.UUID, row_id: uuid.UUID, actor_id: uuid.UUID, comment: str | None) -> EventReviewDone:
    why = state.require_comment(comment, "ignore a company")
    row = await service.row_of(session, event_id, row_id)
    if row.review_state != state.PENDING:
        raise Conflict("Only a company waiting for review can be ignored.")
    state.append(session, row, state.IGNORED, actor_id, utc_now_naive(), why)
    await session.commit()
    return EventReviewDone(row_id=row.id, review_state=state.IGNORED)


async def reopen(session: AsyncSession, event_id: uuid.UUID, row_id: uuid.UUID, actor_id: uuid.UUID, comment: str | None) -> EventReviewDone:
    """Put an ignored company back in the queue."""
    why = state.require_comment(comment, "re-open a company")
    row = await service.row_of(session, event_id, row_id)
    if row.review_state != state.IGNORED:
        raise Conflict("Only an ignored company can be re-opened.")
    state.append(session, row, state.PENDING, actor_id, utc_now_naive(), why)
    await session.commit()
    return EventReviewDone(row_id=row.id, review_state=state.PENDING)


async def reopen_all(session: AsyncSession, event_id: uuid.UUID, actor_id: uuid.UUID, comment: str | None) -> EventReopenAllDone:
    """Send this event's imported rows back to review without importing again: owners and matches stay, each row gets a history line. Admin-level only (the API checks)."""
    why = state.require_comment(comment, "send the imported accounts back to review")
    await service.event_of(session, event_id)
    rows = (await session.scalars(select(_a).where(_a.event_id == event_id, _a.source == "import", _a.review_state != state.PENDING, workspace.mine(_a.workspace, session)).order_by(_a.created_at, _a.id))).all()
    at = utc_now_naive()
    for row in rows:
        state.append(session, row, state.PENDING, actor_id, at, why)
    await session.commit()
    return EventReopenAllDone(reopened=len(rows))
