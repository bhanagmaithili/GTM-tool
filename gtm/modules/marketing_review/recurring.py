"""The Friday weekly review and the monthly cadence review as repeating Marketing tasks for each channel owner.

Made only when an admin presses "Start weekly reviews", never on deploy or at start-up. One open task per owner and rhythm: pressing it again makes nothing new, and
finishing one makes the next through the usual repeat (gtm/modules/tasks/flow.py, which keeps the task's key, so pressing again never doubles it). An owner whose channels are all parked or blocked, or who is no longer active, gets none. Each links to the review page.
"""
from __future__ import annotations

import calendar
import uuid
from datetime import date, datetime, time, timedelta

from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.marketing_plan.models import ChannelRecord
from gtm.modules.tasks.recurrence import STOPPED
from gtm.modules.marketing_review import service
from gtm.modules.tasks.repo import tasks
from gtm.platform.auth import Actor
from gtm.platform.identity import UserRecord
from gtm.platform.types import utc_now_naive

SOURCE = "marketing_review_recurring"
FRIDAY = 4
RHYTHMS = {
    "weekly": ("weekly", "Friday weekly channel review", "/marketing/review/weekly"),
    "monthly": ("monthly", "Monthly channel cadence review", "/marketing/review/monthly"),
}


class MarketingReviewStarted(BaseModel):
    made: int
    already_running: int
    owners: int
    skipped_no_owner: int


def next_friday(today: date) -> date:
    """This Friday, or today when it is one."""
    return today + timedelta(days=(FRIDAY - today.weekday()) % 7)


def last_friday(year: int, month: int) -> date:
    last = date(year, month, calendar.monthrange(year, month)[1])
    return last - timedelta(days=(last.weekday() - FRIDAY) % 7)


def monthly_due(today: date) -> date:
    """The last Friday of this month, or of next month once this one has passed."""
    due = last_friday(today.year, today.month)
    if due >= today:
        return due
    return last_friday(today.year + (today.month == 12), today.month % 12 + 1)


async def start(session: AsyncSession, actor: Actor, *, now: datetime | None = None) -> MarketingReviewStarted:
    """Make the weekly and monthly review task for every channel owner who has none open. Nothing is sent."""
    now = now or utc_now_naive()
    owners: dict[uuid.UUID, ChannelRecord] = {}
    orphans = 0
    for channel in (await session.scalars(select(ChannelRecord).where(ChannelRecord.state.not_in(STOPPED)).order_by(ChannelRecord.sort_order, ChannelRecord.name))).all():
        owner = await service._owner_of(session, channel)  # noqa: SLF001  (the review's own owner rule: the named person, else whoever holds the role)
        if owner is None:
            orphans += 1
        else:
            owners.setdefault(owner, channel)
    names = set((await session.scalars(select(UserRecord.id).where(UserRecord.id.in_(list(owners)), UserRecord.is_active.is_(True)))).all()) if owners else set()
    made = already = 0
    for owner in owners:
        if owner not in names:
            continue
        for key, (recurrence, title, link) in RHYTHMS.items():
            system_key = f"{SOURCE}:{key}:{owner}"
            open_now = await session.scalar(select(func.count()).select_from(tasks).where(tasks.c.system_key == system_key, tasks.c.status == "open"))
            if open_now:
                already += 1
                continue
            due_on = next_friday(now.date()) if key == "weekly" else monthly_due(now.date())
            task_id = uuid.uuid4()
            await session.execute(tasks.insert().values(
                id=task_id, entity_type="marketing", entity_id=task_id, task_type="manual", title=title, description=f"Run it from {link}: results against target, findings, what was posted, the backlog.", status="open",
                priority="medium", source=SOURCE, system_key=system_key, due_at=datetime.combine(due_on, time(12, 0)), assigned_to_id=owner, created_by_id=actor.user_id, recurrence=recurrence,
                action_payload={"item_type": SOURCE, "link": link}, created_at=now, updated_at=now, workspace="marketing",
            ))  # fmt: skip
            made += 1
    return MarketingReviewStarted(made=made, already_running=already, owners=len(names), skipped_no_owner=orphans)
