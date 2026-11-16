"""The Approvals page's reads and its one write that isn't a decision (a comment). Sends nothing.

Everything here is about approval requests: the request, its answers, who is still needed, and a short summary of its event plus the
event's files as Drive links. It reads no checklist, logistics, lead, pass or account row, so it is safe to show to Finance.
Who may answer is still ``approvals.may_decide`` (named in the request's chain, or admin-level when no chain was set).
"""
from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.events import approvals, detail, documents
from gtm.modules.events.finance_schemas import FinanceApproval, FinanceApprovals, FinanceEventSummary
from gtm.modules.events.models import EventApprovalDecisionRecord, EventApprovalRecord, EventRecord
from gtm.platform.auth import Actor
from gtm.platform.errors import Forbidden, NotFound, Unprocessable

# Who may read the page: Finance (``view_event_finance``), the people who run events, and who set events up. Admins hold every capability.
READ_CAPABILITIES = ("view_event_finance", "manage_events", "manage_sourcing")
OPEN = (approvals.WAITING, approvals.MORE_INFO)
COMMENT = "comment"  # a note on a request: never a yes or a no, never changes its status (the same word the event card uses)


def require_reader(actor: Actor) -> None:
    if not any(actor.can(capability) for capability in READ_CAPABILITIES):
        raise Forbidden("Seeing event approvals isn't part of your role.")


async def listing(session: AsyncSession, actor: Actor, *, only_waiting: bool, limit: int = 200) -> FinanceApprovals:
    query = select(EventApprovalRecord).order_by(EventApprovalRecord.created_at.desc(), EventApprovalRecord.id)
    if only_waiting:
        query = query.where(EventApprovalRecord.status.in_(OPEN))
    rows = list((await session.scalars(query.limit(limit))).all())
    everything = list((await session.scalars(select(EventApprovalRecord.status))).all())
    return FinanceApprovals(items=await views(session, rows, actor), waiting=sum(1 for s in everything if s in OPEN), total=len(everything))


async def one(session: AsyncSession, approval_id: uuid.UUID, actor: Actor) -> FinanceApproval:
    row = await session.get(EventApprovalRecord, approval_id)
    if row is None:
        raise NotFound("That approval doesn't exist.")
    return (await views(session, [row], actor))[0]


async def views(session: AsyncSession, rows: list[EventApprovalRecord], actor: Actor) -> list[FinanceApproval]:
    """The approval views the event page builds (``detail.approval_views``), with the event's summary and its documents beside each."""
    if not rows:
        return []
    base = {view.id: view for view in await detail.approval_views(session, rows, actor)}
    event_ids = {row.event_id for row in rows}
    events = {e.id: e for e in (await session.scalars(select(EventRecord).where(EventRecord.id.in_(event_ids)))).all()}
    files = {event_id: [detail.document_view(d) for d in await documents.listing(session, event_id)] for event_id in event_ids}
    out: list[FinanceApproval] = []
    for row in rows:
        view, event = base[row.id], events.get(row.event_id)
        if event is None:
            continue
        out.append(FinanceApproval(
            id=row.id, event=FinanceEventSummary(id=event.id, name=event.name, date_start=event.date_start, date_end=event.date_end, organiser=event.organiser, city=event.city, location=event.location),
            kind=row.kind, status=row.status, amount_cents=row.amount_cents, currency=row.currency, purpose=row.description, vendor=row.vendor or event.organiser, note=row.note, requested_by=view.requested_by,
            created_at=row.created_at, decided_at=row.decided_at, outcome=row.outcome, decisions=view.decisions, still_needed=view.waiting_on, can_decide=view.can_decide, documents=files[row.event_id],
        ))  # fmt: skip
    return out


async def comment(session: AsyncSession, approval_id: uuid.UUID, actor: Actor, *, text: str, now: datetime) -> EventApprovalRecord:
    """A note on the request, kept with who and when. Not an answer: the status and the step never change. The caller commits."""
    row = await session.get(EventApprovalRecord, approval_id)
    if row is None:
        raise NotFound("That approval doesn't exist.")
    text = (text or "").strip()
    if not text:
        raise Unprocessable("Write the comment.")
    session.add(EventApprovalDecisionRecord(id=uuid.uuid4(), approval_id=row.id, step=row.step, decided_by_id=actor.user_id, decision=COMMENT, reason=text, decided_at=now, workspace=row.workspace))
    await session.flush()
    return row
