"""Marketing task approvals and the default approver: approve or send back a task that is waiting, and the one Setting that names who approves by default.

Only the named approver or an admin may approve or send back; the owner cannot approve their own task unless they are its approver. Nothing is sent.
"""
from __future__ import annotations

import uuid

from fastapi import APIRouter
from pydantic import BaseModel, Field
from sqlalchemy import select

from gtm.modules.sourcing.settings import load as load_settings
from gtm.modules.tasks import flow, repo
from gtm.modules.tasks.repo import tasks
from gtm.modules.tasks.schemas import TaskItem
from gtm.platform import workspace
from gtm.platform.auth import CurrentActor
from gtm.platform.db import DbSession
from gtm.platform.errors import Forbidden, Unprocessable
from gtm.platform.identity import UserRecord
from gtm.platform.schemas import PersonRef

router = APIRouter(prefix="/tasks/marketing", tags=["tasks"])
KEY = "marketing_default_approver"
FALLBACK_EMAIL = "raghav@beacon.li"  # until an admin chooses someone, Raghav approves by default (CRM Agent, 16 Nov)


class SendBack(BaseModel):
    note: str = Field(min_length=1, max_length=2000, description="What needs changing; the owner sees it as a comment.")


class ApprovalSettings(BaseModel):
    default_approver: PersonRef | None = Field(None, description="Who the Marketing task form offers as the approver. Null: nobody is offered.")
    chosen: bool = Field(description="True when an admin chose them; false when it is only the standing default.")


class ApprovalSettingsChange(BaseModel):
    default_approver_id: uuid.UUID | None = Field(None, description="An active teammate, or null to go back to the standing default.")


async def _settings(session: DbSession) -> ApprovalSettings:
    stored = (await load_settings(session)).event_sweeps or {}
    wanted = stored.get(KEY)
    query = select(UserRecord).where(UserRecord.is_active.is_(True))
    user = (await session.scalars(query.where(UserRecord.id == uuid.UUID(wanted)))).first() if wanted else None
    chosen = user is not None
    user = user or (await session.scalars(query.where(UserRecord.email.ilike(FALLBACK_EMAIL)))).first()
    return ApprovalSettings(default_approver=PersonRef(id=user.id, name=user.name) if user else None, chosen=chosen)


def _marketing_only(session: DbSession) -> None:
    if workspace.current(session) != workspace.MARKETING:
        raise Forbidden("Approvals are done in the Marketing workspace.")


@router.get("/settings", response_model=ApprovalSettings)
async def get_approval_settings(session: DbSession, actor: CurrentActor) -> ApprovalSettings:
    """Who the form offers as the approver."""
    return await _settings(session)


@router.put("/settings", response_model=ApprovalSettings)
async def put_approval_settings(body: ApprovalSettingsChange, session: DbSession, actor: CurrentActor) -> ApprovalSettings:
    """Admins choose the default approver."""
    if not actor.is_admin:
        raise Forbidden("Only an admin sets the default approver.")
    row = await load_settings(session)
    stored = dict(row.event_sweeps or {})
    if body.default_approver_id is None:
        stored.pop(KEY, None)
    else:
        if await session.scalar(select(UserRecord.id).where(UserRecord.id == body.default_approver_id, UserRecord.is_active.is_(True))) is None:
            raise Unprocessable("The default approver must be an active teammate.")
        stored[KEY] = str(body.default_approver_id)
    row.event_sweeps = stored
    await session.commit()
    return await _settings(session)


async def _item(session: DbSession, actor, task_id: uuid.UUID) -> TaskItem:
    row = (await session.execute(repo.base_query().where(tasks.c.id == task_id))).one()
    return (await repo.to_items(session, actor, [row]))[0]


@router.post("/{task_id}/approve", response_model=TaskItem)
async def approve_marketing_task(task_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> TaskItem:
    """Approve a task that is waiting: it is completed with your name and the time, and a repeating task makes its next one."""
    _marketing_only(session)
    await flow.approve(session, task_id, actor.user_id, actor.is_admin)
    return await _item(session, actor, task_id)


@router.post("/{task_id}/send-back", response_model=TaskItem)
async def send_marketing_task_back(task_id: uuid.UUID, body: SendBack, session: DbSession, actor: CurrentActor) -> TaskItem:
    """Send a waiting task back to its owner with what needs changing."""
    _marketing_only(session)
    await flow.send_back(session, task_id, actor.user_id, actor.is_admin, body.note)
    return await _item(session, actor, task_id)
