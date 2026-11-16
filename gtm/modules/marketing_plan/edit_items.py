"""Action items from the Control panel: add one under a motion, or reassign and re-date one. Items are Marketing tasks, so owners find them in their own My day and Tasks."""
from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.marketing_plan import edit, items as items_mod, trail
from gtm.modules.marketing_plan.models import MotionRecord
from gtm.platform.errors import NotFound, Unprocessable


async def _channel_ok(session: AsyncSession, motion: MotionRecord, channel: str | None) -> None:
    from sqlalchemy import select

    from gtm.modules.marketing_plan.models import ChannelRecord

    if channel and await session.scalar(select(ChannelRecord.id).where(ChannelRecord.motion_id == motion.id, ChannelRecord.name == channel)) is None:
        raise Unprocessable("That channel isn't one of this motion's.")


async def add_item(session: AsyncSession, motion: MotionRecord, actor_id: uuid.UUID, body: Any) -> uuid.UUID:
    if not await items_mod.writable(session):
        raise Unprocessable("Marketing tasks do not carry a program yet, so the plan cannot file action items.")
    title = body.title.strip()
    if not title:
        raise Unprocessable("An action item needs a title.")
    await edit.require_users(session, body.owner_id, body.approver_id)
    await _channel_ok(session, motion, body.channel)
    task_id = await items_mod.create(
        session, program=motion.program_value or motion.key, by=actor_id, title=title, channel=body.channel, owner_id=body.owner_id, approver_id=body.approver_id,
        due_at=body.due_at, done_when=(body.done_when or "").strip() or None, recurrence=body.recurrence, item_type=body.item_type)
    trail.created(session, by=actor_id, motion_id=motion.id, kind="item", record_id=task_id, name=title)
    who = await edit.name_of(session, body.owner_id or actor_id)
    trail.log(session, by=actor_id, motion_id=motion.id, kind="plan_change", text=f"Added the action item \"{title}\" under {motion.name}, owned by {who}.")
    return task_id


async def change_item(session: AsyncSession, motion: MotionRecord, task_id: uuid.UUID, actor_id: uuid.UUID, sent: dict[str, Any]) -> None:
    now = await items_mod.current(session, task_id)
    if now is None or now["program"] != (motion.program_value or motion.key):
        raise NotFound("That action item isn't in this motion.")
    if "title" in sent and not (sent["title"] or "").strip():
        raise Unprocessable("An action item needs a title.")
    if "owner_id" in sent and sent["owner_id"] is None:
        raise Unprocessable("An action item needs an owner.")
    sent = {k: (v.strip() or None if isinstance(v, str) else v) for k, v in sent.items()}
    await edit.require_users(session, sent.get("owner_id"), sent.get("approver_id"))
    await _channel_ok(session, motion, sent.get("channel"))
    diffs = {k: (now[k], v) for k, v in sent.items()}
    owner_changed = "owner_id" in sent and sent["owner_id"] != now["owner_id"]
    due_changed = "due_at" in sent and (sent["due_at"].replace(tzinfo=None) if sent["due_at"] else None) != now["due_at"]
    if "owner_id" in diffs:
        diffs["owner_id"] = (await edit.name_of(session, now["owner_id"]), await edit.name_of(session, sent["owner_id"]))
    await items_mod.change(session, task_id, sent)
    trail.changes(session, by=actor_id, motion_id=motion.id, kind="item", record_id=task_id, action="reassign" if owner_changed else "redate" if due_changed else "edit", diffs=diffs)
    if owner_changed:
        trail.log(session, by=actor_id, motion_id=motion.id, kind="plan_change", text=f"Reassigned \"{now['title']}\" to {diffs['owner_id'][1]}.")
