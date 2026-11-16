"""An event account with an active deal is not enrolled in a sequence: the deal's owner gets a personal-invite task instead.

Only while the event tasks switch (event settings, off by default) is on; with it off, nothing here changes and those accounts' people are judged by the usual
enrol checks. One task per event and account, found by its own key, so a second Start makes nothing new (and a task the owner already closed is not remade).
Making or finishing the task changes nothing else on the deal, the account or the event. The task is made in the owner's workspace. Sends nothing.
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.events import checklist, config
from gtm.modules.events import accounts_vocab as v
from gtm.modules.events.models import EventRecord
from gtm.modules.outreach.system_tasks import tasks as task_table

KEY_PREFIX = "event_invite"


@dataclass
class Invite:
    account_id: uuid.UUID
    account_name: str
    owner_id: uuid.UUID
    owner_name: str
    deal_name: str | None = None


def task_key(event_id: uuid.UUID, account_id: uuid.UUID) -> str:
    return f"{KEY_PREFIX}:{event_id}:{account_id}"


def title_of(event: EventRecord, account_name: str) -> str:
    return f"{event.name}: personally invite {account_name}"[:500]


async def invites_among(session: AsyncSession, accounts: list[Any]) -> list[Invite]:
    """Which of these event accounts get a personal-invite task: an open deal with an owner, and the tasks switch on. Reads only."""
    if not accounts or not (await config.get(session))["tasks_enabled"]:
        return []
    return [
        Invite(i.account_id, i.name, i.deal_owner.id, i.deal_owner.name) for i in accounts if i.account_id and i.crm_group == v.ACTIVE_DEAL and i.deal_owner is not None
    ]


async def already_made(session: AsyncSession, event_id: uuid.UUID, invites: list[Invite]) -> set[uuid.UUID]:
    """The accounts that already have an invite task for this event (open or closed)."""
    if not invites:
        return set()
    keys = {task_key(event_id, i.account_id): i.account_id for i in invites}
    found = (await session.scalars(select(task_table.c.system_key).where(task_table.c.system_key.in_(list(keys))))).all()
    return {keys[k] for k in found}


async def make(session: AsyncSession, event: EventRecord, invites: list[Invite], now: datetime) -> list[Invite]:
    """Make the missing tasks (one per account) and return the invites that got a new one. The caller commits."""
    have = await already_made(session, event.id, invites)
    made: list[Invite] = []
    for i in invites:
        if i.account_id in have:
            continue
        await session.execute(task_table.insert().values(
            id=uuid.uuid4(), entity_type="event", entity_id=event.id, task_type="manual", title=title_of(event, i.account_name), source=checklist.TASK_SOURCE, status="open", priority="medium",
            description=f"{i.account_name} has an open deal, so they are not put in the event sequence. Invite them to {event.name} yourself.",
            recommended_action=None, action_payload={"event_id": str(event.id), "account_id": str(i.account_id), "invite": True}, system_key=task_key(event.id, i.account_id),
            due_at=await checklist.due_at_for(session, i.owner_id, event.date_start) if event.date_start else now, assigned_to_id=i.owner_id, created_at=now, updated_at=now,
            workspace=await checklist.task_workspace(session, i.owner_id, event.workspace),
        ))  # fmt: skip
        made.append(i)
    return made
