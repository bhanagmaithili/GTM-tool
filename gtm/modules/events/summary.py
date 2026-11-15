"""The weekly status of one event, computed on request: nothing is sent."""
from __future__ import annotations

from datetime import date

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.events import approvals, checklist
from gtm.modules.events import vocabulary as v
from gtm.modules.events.models import EventApprovalRecord, EventRecord
from gtm.platform.identity import UserRecord


async def of(session: AsyncSession, event: EventRecord, today: date) -> dict:
    stages: dict[str, dict[str, int]] = {s: {"done": 0, "open": 0, "overdue": 0} for s in v.STATUSES}
    for item in await checklist.items(session, event.id):
        bucket = stages.get(item.stage)
        if bucket is None:
            continue
        if item.status in v.CLOSED_ITEM:
            bucket["done"] += 1
        else:
            bucket["open"] += 1
            if item.due_date and item.due_date < today:
                bucket["overdue"] += 1
    waiting = list((await session.scalars(select(EventApprovalRecord).where(EventApprovalRecord.event_id == event.id, EventApprovalRecord.status.in_((approvals.WAITING, approvals.MORE_INFO))).order_by(EventApprovalRecord.created_at))).all())
    next_approvals = []
    for row in waiting:
        who = await approvals.current_approvers(session, row)
        names = list((await session.scalars(select(UserRecord.name).where(UserRecord.id.in_(who)))).all()) if who else []
        next_approvals.append({"id": row.id, "kind": row.kind, "status": row.status, "description": row.description, "amount_cents": row.amount_cents, "currency": row.currency, "waiting_on": names})
    return {
        "event_id": event.id, "status": event.status, "as_of": today, "days_to_start": (event.date_start - today).days if event.date_start else None, "stages": stages,
        "done": sum(s["done"] for s in stages.values()), "open": sum(s["open"] for s in stages.values()), "overdue": sum(s["overdue"] for s in stages.values()), "next_approvals": next_approvals,
    }
