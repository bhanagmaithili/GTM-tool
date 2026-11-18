"""X-8 P5: an optional approval step for the Marketing agent's suggestions. OFF by default: the channel's owner alone accepts, as before.

When an admin turns it on, accepting an AGENT suggestion does not accept it: it waits for the step's approver (a named person, or a role such as Product, resolved to whoever holds it), who approves
(it becomes Accepted) or declines it with a reason (Rejected). An idea a person added never takes the step: it is the owner's own decision. If the step's role has nobody behind it, a task with no owner
shows on the Control panel's "Needs a person" queue (or goes to a Marketing head, else an admin). No names are in code. Nothing here sends or posts.
"""
from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.marketing_backlog import service
from gtm.modules.marketing_backlog.models import BacklogItemRecord as Item
from gtm.modules.marketing_backlog.schemas import AcceptStep, BacklogItem
from gtm.modules.marketing_plan import roles as plan_roles
from gtm.modules.marketing_plan.models import ChannelRecord, MotionRecord
from gtm.modules.sourcing.settings import load as load_settings
from gtm.modules.tasks.repo import tasks
from gtm.platform import workspace
from gtm.platform.auth import Actor
from gtm.platform.errors import Conflict, Forbidden, Unprocessable
from gtm.platform.identity import ADMIN_ROLES, UserRecord
from gtm.platform.schemas import PersonRef

KEY = "marketing_backlog_accept"  # in the Marketing settings blob (no migration): {"on": bool, "approver_id": str | None, "role": str | None}
ROLES = ("product", "client_step", "named_answerer")  # the roles whose holders an admin names in Settings, Approval settings
TASK_SOURCE = "backlog_accept"


def task_key(item_id: uuid.UUID) -> str:
    return f"backlog_accept:{item_id}"


async def stored(session: AsyncSession) -> dict:
    return dict(((await load_settings(session)).event_sweeps or {}).get(KEY) or {})


async def view(session: AsyncSession) -> AcceptStep:
    raw = await stored(session)
    person = await session.get(UserRecord, uuid.UUID(raw["approver_id"])) if raw.get("approver_id") else None
    return AcceptStep(on=bool(raw.get("on")), approver=PersonRef(id=person.id, name=person.name) if person else None, role=raw.get("role"), role_label=plan_roles.label(raw.get("role")))


async def save(session: AsyncSession, *, on: bool, approver_id: uuid.UUID | None, role: str | None) -> AcceptStep:
    if approver_id and role:
        raise Unprocessable("Name a person or a role, not both.")
    if role and role not in ROLES:
        raise Unprocessable("That isn't a role with someone behind it: pick Product, Client step or Named answerer.")
    if on and not (approver_id or role):
        raise Unprocessable("Name who approves before switching the step on.")
    if approver_id and await session.scalar(select(UserRecord.id).where(UserRecord.id == approver_id, UserRecord.is_active.is_(True))) is None:
        raise Unprocessable("That person isn't an active teammate.")
    settings = await load_settings(session)
    settings.event_sweeps = {**(settings.event_sweeps or {}), KEY: {"on": on, "approver_id": str(approver_id) if approver_id else None, "role": role}}
    await session.flush()
    return await view(session)


async def approver_of(session: AsyncSession) -> uuid.UUID | None:
    """The person whose step it is now: the one named, or whoever holds the role. None while nobody can be named."""
    raw = await stored(session)
    if raw.get("approver_id"):
        return uuid.UUID(raw["approver_id"])
    return await plan_roles.resolve(session, raw.get("role")) if raw.get("role") else None


async def needs_approval(session: AsyncSession, item: Item) -> bool:
    return item.source == "agent" and bool((await stored(session)).get("on"))


async def _fallback(session: AsyncSession) -> uuid.UUID | None:
    for roles in (("marketing_head",), tuple(ADMIN_ROLES)):
        found = await session.scalar(select(UserRecord.id).where(UserRecord.is_active.is_(True), UserRecord.role.in_(roles)).order_by(UserRecord.id).limit(1))
        if found:
            return found
    return None


async def _task(session: AsyncSession, item: Item, channel: ChannelRecord, approver: uuid.UUID | None, now: datetime) -> None:
    """The task that puts the approval in front of someone: the approver's, or (nobody behind the role) one with no owner for the Needs a person queue, else a Marketing head's."""
    key = task_key(item.id)
    if await session.scalar(select(tasks.c.id).where(tasks.c.system_key == key)) is not None:
        return
    motion = await session.get(MotionRecord, channel.motion_id)
    program = (motion.program_value or motion.key) if motion else None
    who, payload = approver, None
    if who is None:
        if program:
            payload = {"program": program, "channel": channel.name, "owner_role": "to_assign", "source": TASK_SOURCE}
        else:
            who = await _fallback(session)
    task_id = uuid.uuid4()
    await session.execute(tasks.insert().values(
        id=task_id, entity_type="marketing", entity_id=task_id, task_type="manual", title=f"Approve a backlog idea: {item.title}"[:500],
        description=f"The agent suggested this for {channel.name} and the channel's owner accepted it. Approve it in Backlog to make it the next theme, or decline it with a reason." + ("" if approver else "\n\nNobody holds the approver's role yet: an admin names someone in Settings, Approval settings."),
        status="open", priority="medium", source=TASK_SOURCE, system_key=key, assigned_to_id=who, program=program, channel=channel.name, created_at=now, updated_at=now, action_payload=payload, workspace=workspace.MARKETING))  # fmt: skip


async def _close_task(session: AsyncSession, item: Item, now: datetime) -> None:
    await session.execute(update(tasks).where(tasks.c.system_key == task_key(item.id), tasks.c.status == "open").values(status="dismissed", completed_at=now, updated_at=now))


async def request(session: AsyncSession, actor: Actor, item: Item, now: datetime) -> Item:
    """The owner 'accepts' an agent suggestion while the step is on: it waits for the approver instead."""
    channel = await service.channel_of(session, item.channel_id)
    await service.require_manage(session, actor, channel)
    if item.status != "suggested" or item.awaiting_approval:
        raise Conflict("Only a Suggested idea that isn't already waiting can be sent for approval.")
    item.awaiting_approval, item.updated_at = True, now
    service.log(session, item, actor.user_id, "approval_asked", "Accepted by the owner; waiting for the approval step.", now)
    from gtm.modules.marketing_backlog import todo  # imported here: todo imports this module

    if not await todo.switch_on(session):  # with the grouped to-do on, ONE "Approve N accepted ideas" item per channel stands for these; off, nothing changes
        await _task(session, item, channel, await approver_of(session), now)
    await service.refresh_todo(session, item.channel_id, now)
    return item


async def _need_approver(session: AsyncSession, actor: Actor, item: Item) -> None:
    if not item.awaiting_approval or item.status != "suggested":
        raise Conflict("That idea isn't waiting for approval.")
    if not (actor.is_admin or actor.user_id == await approver_of(session)):
        raise Forbidden("Only the person whose step this is, or an admin, approves it.")


async def approve(session: AsyncSession, actor: Actor, item: Item, now: datetime) -> Item:
    await _need_approver(session, actor, item)
    item.status, item.awaiting_approval, item.accepted_by_id, item.accepted_at, item.updated_at = "accepted", False, actor.user_id, now, now
    service.log(session, item, actor.user_id, "approved", None, now)
    await _close_task(session, item, now)
    await service.refresh_todo(session, item.channel_id, now)
    return item


async def decline(session: AsyncSession, actor: Actor, item: Item, reason: str, now: datetime) -> Item:
    await _need_approver(session, actor, item)
    item.status, item.awaiting_approval, item.reject_reason, item.updated_at = "rejected", False, reason.strip(), now
    service.log(session, item, actor.user_id, "declined", reason.strip(), now)
    await _close_task(session, item, now)
    await service.refresh_todo(session, item.channel_id, now)
    return item


async def mark(session: AsyncSession, actor: Actor, views: list[BacklogItem]) -> None:
    """Set ``can_approve`` on the items the signed-in person may approve now."""
    if not any(v.awaiting_approval for v in views):
        return
    approver = await approver_of(session)
    for v in views:
        v.can_approve = v.awaiting_approval and (actor.is_admin or actor.user_id == approver)
