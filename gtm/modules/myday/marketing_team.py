"""The Team tab's data (leaders only): each person's open / overdue / waiting counts, the approvals waiting ON each person, and the approvals that have waited more than two days.

Read only. "Overdue" is the Control panel's rule (``marketing_plan.overdue``): every open or waiting-for-approval task past due, never period-limited, no program filter.
An approval waiting on someone is a Review & send piece at ``in_review`` whose approver is that person (how ``review_load`` derives ``in_review_mine``) plus a task parked at
``needs_approval`` whose approver is that person (how Needs attention finds approver-pending tasks). A task has no "waiting since" column: its ``updated_at`` is when the wait began.
"""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.content import queues
from gtm.modules.content.models import ContentPieceRecord as Piece
from gtm.modules.marketing_plan.overdue import OPEN_STATUSES
from gtm.modules.myday.marketing_schemas import StaleApproval, TeamRow
from gtm.modules.tasks.repo import listed, tasks
from gtm.platform import workspace
from gtm.platform.identity import UserRecord
from gtm.platform.types import utc_now_naive

STALE_AFTER = timedelta(days=2)  # the old leader-only "Needs your attention" block's rule: approvals waiting more than two days


async def _waiting_on(session: AsyncSession) -> dict[uuid.UUID, int]:
    """Approvals waiting on each person: pieces in review plus tasks at needs_approval, by approver."""
    out: dict[uuid.UUID, int] = {}
    approvers = (await session.scalars(select(Piece.approver_id).where(Piece.status == "in_review", Piece.approver_id.is_not(None)).distinct())).all()
    pieces = [(who, await queues.to_approve_count(session, who)) for who in approvers]  # the one To approve function, test pieces left out
    parked = await session.execute(select(tasks.c.approver_id, func.count()).where(listed(), tasks.c.status == "needs_approval", tasks.c.approver_id.is_not(None)).group_by(tasks.c.approver_id))
    for who, n in [*pieces, *parked.all()]:
        out[who] = out.get(who, 0) + n
    return out


async def team_load(session: AsyncSession, now: datetime | None = None) -> list[TeamRow]:
    """Per person: open, overdue (open or waiting-for-approval, past due), own tasks at needs_approval and approvals waiting on them; most overdue first."""
    now = now or utc_now_naive()
    due = tasks.c.due_at
    rows = (await session.execute(select(
        tasks.c.assigned_to_id,
        func.count().filter(tasks.c.status == "open"),
        func.count().filter(tasks.c.status.in_(OPEN_STATUSES), due < now),
        func.count().filter(tasks.c.status == "needs_approval"),
    ).where(listed(), tasks.c.assigned_to_id.is_not(None), tasks.c.status.in_(OPEN_STATUSES)).group_by(tasks.c.assigned_to_id))).all()
    load = {r[0]: r[1:] for r in rows}
    waiting_on = await _waiting_on(session)
    people = (await session.execute(select(UserRecord.id, UserRecord.name, UserRecord.role, UserRecord.is_active))).all()
    out = [TeamRow(user_id=u.id, name=u.name, open=load.get(u.id, (0, 0, 0))[0], overdue=load.get(u.id, (0, 0, 0))[1], waiting_approval=load.get(u.id, (0, 0, 0))[2], approvals_waiting=waiting_on.get(u.id, 0))
           for u in people if u.id in load or u.id in waiting_on or (u.is_active and u.role in workspace.MARKETING_ROLES)]
    return sorted(out, key=lambda r: (-r.overdue, -r.open, r.name.lower()))


async def stale_approvals(session: AsyncSession, now: datetime | None = None) -> list[StaleApproval]:
    """Approvals waiting more than two days (pieces in review, tasks at needs_approval), longest-waiting first: the rows the removed 'Needs your attention' block showed."""
    now = now or utc_now_naive()
    cutoff = now - STALE_AFTER
    names = {u.id: u.name for u in (await session.execute(select(UserRecord.id, UserRecord.name))).all()}
    out: list[StaleApproval] = []
    for p in (await session.scalars(select(Piece).where(Piece.status == "in_review", Piece.updated_at < cutoff))).all():
        who = p.author_id or p.owner_id
        out.append(StaleApproval(key=f"piece:{p.id}", title=p.title, owner_id=who, owner_name=names.get(who), approver_id=p.approver_id, approver_name=names.get(p.approver_id),
                                 waiting_since=p.updated_at, open_as="piece", open_id=str(p.id)))
    for t in (await session.execute(select(tasks).where(listed(), tasks.c.status == "needs_approval", tasks.c.updated_at < cutoff))).all():
        out.append(StaleApproval(key=f"task:{t.id}", title=t.title, owner_id=t.assigned_to_id, owner_name=names.get(t.assigned_to_id), approver_id=t.approver_id,
                                 approver_name=names.get(t.approver_id), waiting_since=t.updated_at, open_as="task", open_id=str(t.id)))
    return sorted(out, key=lambda a: a.waiting_since)
