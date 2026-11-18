"""Event invites, read side: how far the people invited to an event have got, and the personal-invite tasks the deal owners were given.

Reads only. Nothing is sent, made or changed here. A stage with no source says so (``count`` is null with a note) instead of showing 0: a zero would say "nobody", and here
the truth is "not read here yet".
"""
from __future__ import annotations

import uuid
from typing import Any

from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts.models import AccountRecord
from gtm.modules.events import accounts_invites as invites_of
from gtm.modules.events.accounts_match import user_names
from gtm.modules.events.during_models import EventGuestRecord
from gtm.modules.outreach.system_tasks import tasks as task_table
from gtm.modules.sequences.models import EnrollmentRecord
from gtm.platform import workspace
from gtm.platform.schemas import PersonRef

NOT_READ = "Not read here yet."


class FunnelStage(BaseModel):
    key: str
    label: str
    count: int | None = Field(None, description="Null when nothing here reads this stage yet; never 0 for 'unknown'.")
    note: str | None = None


class InviteTaskRow(BaseModel):
    account_id: uuid.UUID | None
    account_name: str
    owner: PersonRef | None
    status: str


class InviteFunnel(BaseModel):
    event_id: uuid.UUID
    stages: list[FunnelStage]
    personal_invites: list[InviteTaskRow]
    note: str = "Read only. Nothing is sent from this page."


async def _stages(session: AsyncSession, event_id: uuid.UUID) -> list[FunnelStage]:
    mine = (EnrollmentRecord.event_id == event_id) & workspace.mine(EnrollmentRecord.workspace, session)
    invited = await session.scalar(select(func.count(func.distinct(EnrollmentRecord.contact_id))).where(mine)) or 0
    replied = await session.scalar(select(func.count(func.distinct(EnrollmentRecord.contact_id))).where(mine, EnrollmentRecord.replied_at.is_not(None))) or 0
    guests = (await session.execute(select(func.count(), func.count().filter(EventGuestRecord.attended.is_(True))).where(EventGuestRecord.event_id == event_id, EventGuestRecord.workspace == workspace.current(session)))).one()
    return [
        FunnelStage(key="invited", label="Invited", count=invited, note="People put in a sequence from this event's page."),
        FunnelStage(key="responded", label="Replied", count=replied, note="Of those, people whose reply the sequence has recorded."),
        FunnelStage(key="registered", label="Registered", note=NOT_READ + " No registration list is connected."),
        FunnelStage(key="attended", label="Attended", count=guests[1] if guests[0] else None, note="Expected guests marked attended on the day." if guests[0] else NOT_READ + " No guests recorded."),
    ]


async def _invite_tasks(session: AsyncSession, event_id: uuid.UUID) -> list[InviteTaskRow]:
    like = f"{invites_of.KEY_PREFIX}:{event_id}:%"
    rows: list[Any] = (await session.execute(select(task_table.c.action_payload, task_table.c.assigned_to_id, task_table.c.status).where(task_table.c.system_key.like(like), workspace.mine(task_table.c.workspace, session)).order_by(task_table.c.created_at))).all()
    ids = {uuid.UUID(r.action_payload["account_id"]) for r in rows if r.action_payload and r.action_payload.get("account_id")}
    names = dict((await session.execute(select(AccountRecord.id, AccountRecord.name).where(AccountRecord.id.in_(ids)))).tuples().all()) if ids else {}
    people = await user_names(session, {r.assigned_to_id for r in rows})
    out = []
    for r in rows:
        account = uuid.UUID(r.action_payload["account_id"]) if r.action_payload and r.action_payload.get("account_id") else None
        owner = PersonRef(id=r.assigned_to_id, name=people.get(r.assigned_to_id, "Someone")) if r.assigned_to_id else None
        out.append(InviteTaskRow(account_id=account, account_name=names.get(account, "An account"), owner=owner, status=r.status))
    return out


async def read(session: AsyncSession, event_id: uuid.UUID) -> InviteFunnel:
    return InviteFunnel(event_id=event_id, stages=await _stages(session, event_id), personal_invites=await _invite_tasks(session, event_id))
