"""The "Needs your attention" card on the marketing head's My day: Marketing action items past their due date (every open one, filed under a motion or not), and approvals waiting more than two days.

Read-only. Marketing head and admins only (Finance is refused twice: by its allow-list, which this route is not on, and by the role check here).
An approval has no "waiting since" column of its own: a task is parked at Needs approval by an update, so its ``updated_at`` is when the wait began.
"""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta

from fastapi import APIRouter
from pydantic import BaseModel, Field
from sqlalchemy import and_, or_, select

from gtm.modules.marketing_plan.access import is_marketing_admin
from gtm.modules.marketing_plan.models import MotionRecord
from gtm.modules.marketing_plan.overdue import is_overdue, overdue_open_filter
from gtm.modules.tasks.repo import tasks
from gtm.platform import workspace
from gtm.platform.auth import CurrentActor
from gtm.platform.db import DbSession
from gtm.platform.errors import Forbidden
from gtm.platform.identity import LEADER_ROLES, UserRecord
from gtm.platform.schemas import PersonRef
from gtm.platform.types import UtcDatetime, utc_now_naive

router = APIRouter(prefix="/marketing/attention", tags=["marketing control panel"])
WAIT = timedelta(days=2)


class NeedsAttentionItem(BaseModel):
    task_id: uuid.UUID
    title: str
    reason: str = Field(description="overdue (an action item past its due date) or approval (waiting more than two days for its approver).")
    reason_label: str
    owner: PersonRef | None
    approver: PersonRef | None
    due_at: UtcDatetime | None
    waiting_since: UtcDatetime | None = Field(None, description="When an approval began waiting; null for an overdue item.")
    days: int = Field(description="Days overdue, or days waiting for approval.")
    motion_key: str | None = Field(None, description="The Control panel motion the item is filed under, when it has one.")
    motion_name: str | None = None


class NeedsAttention(BaseModel):
    count: int
    items: list[NeedsAttentionItem]
    control_panel: bool = Field(description="Whether the viewer can open the Control panel; when false the items link to the task only.")


def _days(since: datetime, now: datetime) -> int:
    return max(0, (now - since).days)


async def build(session: DbSession, actor: CurrentActor, now: datetime | None = None) -> NeedsAttention:
    now = now or utc_now_naive()
    rows = (await session.execute(select(tasks).where(
        tasks.c.workspace == workspace.MARKETING,
        or_(
            and_(*overdue_open_filter(now)),  # the one overdue rule (overdue.py): all open past due, any program or source
            (tasks.c.status == "needs_approval") & (tasks.c.updated_at < now - WAIT),
        )))).all()
    people = {u.id: PersonRef(id=u.id, name=u.name) for u in (await session.scalars(select(UserRecord))).all()}
    motions = {m.program_value or m.key: m for m in (await session.scalars(select(MotionRecord))).all()}
    items: list[tuple[datetime, NeedsAttentionItem]] = []
    for r in rows:
        motion = motions.get(r.program or "")
        late = is_overdue(r.status, r.due_at, now)  # the one rule: an overdue row is listed as overdue even when it is also waiting for approval, so the count equals the panel's overdue list
        waiting = r.status == "needs_approval" and not late
        since = r.updated_at if waiting else r.due_at
        items.append((since, NeedsAttentionItem(
            task_id=r.id, title=r.title, reason="approval" if waiting else "overdue", reason_label="Waiting for approval" if waiting else "Past its due date, waiting for approval" if r.status == "needs_approval" else "Past its due date",
            owner=people.get(r.assigned_to_id) if r.assigned_to_id else None, approver=people.get(r.approver_id) if r.approver_id else None, due_at=r.due_at,
            waiting_since=r.updated_at if r.status == "needs_approval" else None, days=_days(since, now), motion_key=motion.key if motion else None, motion_name=motion.name if motion else None)))
    items.sort(key=lambda pair: pair[0])  # longest-waiting first
    return NeedsAttention(count=len(items), items=[i for _, i in items], control_panel=is_marketing_admin(actor))


@router.get("", response_model=NeedsAttention)
async def marketing_attention(session: DbSession, actor: CurrentActor) -> NeedsAttention:
    """What needs the marketing head's attention: action items past their due date and approvals waiting more than two days."""
    if actor.role not in LEADER_ROLES:
        raise Forbidden("This card is for the marketing head and admins.")
    if workspace.current(session) != workspace.MARKETING:
        raise Forbidden("This card is in the Marketing workspace.")
    return await build(session, actor)
