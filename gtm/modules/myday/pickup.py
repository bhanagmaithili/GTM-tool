"""Marketing's My day (D7): leads marketing handed to Sales that Sales hasn't picked up yet. Counts only, read-only.

Marketing owns programs, not contacts, so it has no follow-ups of its own to list; what it watches is whether the leads it
brought in are being worked. A lead is waiting when it was handed over within the window and the person it went to has not
touched anyone at the account since; it is overdue once its pickup window (24 hours, or the reminder's own time) has run out.
"""
from __future__ import annotations

from datetime import datetime, timedelta

from pydantic import BaseModel
from sqlalchemy import String, column, exists, func, select, table
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.ext.asyncio import AsyncSession

LEAD_WINDOW = timedelta(days=7)
PICKUP_WITHIN = timedelta(hours=24)

_assignments = table("marketing_assignment_reminders", column("company_id", UUID), column("user_id", UUID), column("assigned_at"), column("remind_at"), column("status", String))
_contacts = table("contacts", column("id", UUID), column("company_id", UUID))
_activities = table("activities", column("contact_id", UUID), column("created_by_id", UUID), column("created_at"))


class MyDayPickupCounts(BaseModel):
    waiting: int
    overdue: int


async def counts(session: AsyncSession, now: datetime) -> MyDayPickupCounts:
    a = _assignments
    touched = exists().where(
        _activities.c.created_by_id == a.c.user_id, _activities.c.created_at >= a.c.assigned_at,
        _activities.c.contact_id == _contacts.c.id, _contacts.c.company_id == a.c.company_id,
    )  # fmt: skip
    due = func.coalesce(a.c.remind_at, a.c.assigned_at + PICKUP_WITHIN)
    waiting = select(a.c.company_id, func.min(due).label("due")).where(a.c.status.in_(("pending", "sent")), a.c.assigned_at >= now - LEAD_WINDOW, ~touched).group_by(a.c.company_id).subquery()
    total, late = (await session.execute(select(func.count(), func.count().filter(waiting.c.due < now)).select_from(waiting))).one()
    return MyDayPickupCounts(waiting=total or 0, overdue=late or 0)
