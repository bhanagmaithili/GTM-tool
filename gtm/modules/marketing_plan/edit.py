"""The Control panel's writes: the verdict, the motion's lead and goal, channels, and action items. Each one leaves a trail row, and the significant ones a Review log line."""
from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.marketing_plan import items as items_mod, roles, trail
from gtm.modules.marketing_plan.models import ChannelRecord, MotionRecord
from gtm.modules.marketing_plan.vocabulary import STATE_LABELS, STATES, VERDICT_LABELS, WORKS_IN, group_of
from gtm.platform.errors import NotFound, Unprocessable
from gtm.platform.identity import UserRecord
from gtm.platform.types import utc_now_naive

NEEDS_REASON = frozenset({"parked", "blocked"})


async def motion_of(session: AsyncSession, key: str) -> MotionRecord:
    motion = await session.scalar(select(MotionRecord).where(MotionRecord.key == key))
    if motion is None:
        raise NotFound("That motion isn't in the plan.")
    return motion


async def name_of(session: AsyncSession, user_id: uuid.UUID | None) -> str | None:
    return None if user_id is None else await session.scalar(select(UserRecord.name).where(UserRecord.id == user_id))


async def require_users(session: AsyncSession, *ids: uuid.UUID | None) -> None:
    for user_id in {i for i in ids if i is not None}:
        if await session.scalar(select(UserRecord.id).where(UserRecord.id == user_id, UserRecord.is_active.is_(True))) is None:
            raise NotFound("That person isn't an active user.")


def _clean(value: Any) -> Any:
    return value.strip() or None if isinstance(value, str) else value


async def set_verdict(session: AsyncSession, motion: MotionRecord, actor_id: uuid.UUID, verdict: str, reason: str) -> None:
    reason = reason.strip()
    if not reason:
        raise Unprocessable("Say why: a verdict needs a reason.")
    old = VERDICT_LABELS.get(motion.verdict or "")
    trail.changes(session, by=actor_id, motion_id=motion.id, kind="motion", record_id=motion.id, action="edit",
                  diffs={"verdict": (old, VERDICT_LABELS[verdict]), "verdict_reason": (motion.verdict_reason, reason)})
    motion.verdict, motion.verdict_reason, motion.verdict_set_by_id, motion.verdict_set_at = verdict, reason, actor_id, utc_now_naive()
    trail.log(session, by=actor_id, motion_id=motion.id, kind="verdict", text=f"Verdict set to {VERDICT_LABELS[verdict]}. {reason}")


async def change_motion(session: AsyncSession, motion: MotionRecord, actor_id: uuid.UUID, sent: dict[str, Any]) -> None:
    if "lead_user_ids" in sent:
        await require_users(session, *(sent["lead_user_ids"] or []))
    diffs: dict[str, tuple[Any, Any]] = {}
    for field, value in sent.items():
        value = [str(v) for v in (value or [])] if field == "lead_user_ids" else _clean(value)
        diffs[field] = (getattr(motion, field), value)
        setattr(motion, field, value)
    trail.changes(session, by=actor_id, motion_id=motion.id, kind="motion", record_id=motion.id, action="edit", diffs=diffs)
    said = [f for f in ("goal", "purpose", "lead_user_ids", "lead_note") if f in sent and diffs[f][0] != diffs[f][1]]
    if said:
        labels = {"goal": "goal", "purpose": "purpose", "lead_user_ids": "motion lead", "lead_note": "motion lead"}
        trail.log(session, by=actor_id, motion_id=motion.id, kind="plan_change", text=f"{motion.name}: changed the {' and '.join(dict.fromkeys(labels[f] for f in said))}.")


def _check_channel(state: str | None, reason: str | None, works_in: str | None) -> None:
    if state is not None and state not in STATES:
        raise Unprocessable("That isn't a channel state.")
    if state in NEEDS_REASON and not (reason or "").strip():
        raise Unprocessable("Say why: a parked or blocked channel needs a reason.")
    if works_in and works_in not in WORKS_IN:
        raise Unprocessable("That isn't a place an owner works in.")


async def _points_ok(session: AsyncSession, motion: MotionRecord, target: str | None) -> None:
    if target and (target == motion.key or await session.scalar(select(MotionRecord.id).where(MotionRecord.key == target)) is None):
        raise Unprocessable("A channel can only point at another motion in the plan.")


async def add_channel(session: AsyncSession, motion: MotionRecord, actor_id: uuid.UUID, fields: dict[str, Any]) -> ChannelRecord:
    fields = {k: _clean(v) for k, v in fields.items()}
    _check_channel(fields["state"], fields.get("state_reason"), fields.get("works_in"))
    roles.check(fields.get("owner_role")), roles.check(fields.get("approver_role"))
    await _points_ok(session, motion, fields.get("points_to_motion"))
    await require_users(session, fields.get("owner_user_id"), fields.get("approver_user_id"))
    if await session.scalar(select(ChannelRecord.id).where(ChannelRecord.motion_id == motion.id, ChannelRecord.name == fields["name"])) is not None:
        raise Unprocessable("This motion already has a channel with that name.")
    top = await session.scalar(select(ChannelRecord.sort_order).where(ChannelRecord.motion_id == motion.id).order_by(ChannelRecord.sort_order.desc()).limit(1))
    channel = ChannelRecord(motion_id=motion.id, sort_order=(top or 0) + 1, **fields)
    session.add(channel)
    await session.flush()
    trail.created(session, by=actor_id, motion_id=motion.id, kind="channel", record_id=channel.id, name=channel.name)
    trail.log(session, by=actor_id, motion_id=motion.id, kind="plan_change", text=f"Added the channel {channel.name} to {motion.name}.")
    return channel


async def change_channel(session: AsyncSession, motion: MotionRecord, channel: ChannelRecord, actor_id: uuid.UUID, sent: dict[str, Any]) -> None:
    sent = {k: _clean(v) for k, v in sent.items()}
    if sent.get("name") is None and "name" in sent:
        raise Unprocessable("A channel needs a name.")
    _check_channel(None, None, sent.get("works_in"))
    roles.check(sent.get("owner_role")), roles.check(sent.get("approver_role"))
    await _points_ok(session, motion, sent.get("points_to_motion"))
    await require_users(session, sent.get("owner_user_id"), sent.get("approver_user_id"))
    if sent.get("name") and sent["name"] != channel.name and await session.scalar(select(ChannelRecord.id).where(ChannelRecord.motion_id == motion.id, ChannelRecord.name == sent["name"])) is not None:
        raise Unprocessable("This motion already has a channel with that name.")
    old_owner = (channel.owner_user_id, channel.owner_note)
    diffs: dict[str, tuple[Any, Any]] = {}
    for field, value in sent.items():
        diffs[field] = (getattr(channel, field), value)
        setattr(channel, field, value)
    reassigned = ("owner_user_id" in sent or "owner_note" in sent) and (channel.owner_user_id, channel.owner_note) != old_owner
    trail.changes(session, by=actor_id, motion_id=motion.id, kind="channel", record_id=channel.id, action="reassign" if reassigned else "edit", diffs=diffs)
    if sent.get("name") and diffs["name"][0] != sent["name"] and motion.program_value:
        await items_mod.rename_channel(session, motion.program_value, diffs["name"][0], sent["name"])
    if reassigned:
        who = await name_of(session, channel.owner_user_id) or channel.owner_note or "no one yet"
        trail.log(session, by=actor_id, motion_id=motion.id, kind="plan_change", text=f"Channel {channel.name} now belongs to {who}.")


async def set_channel_state(session: AsyncSession, motion: MotionRecord, channel: ChannelRecord, actor_id: uuid.UUID, state: str, reason: str | None) -> int:
    """Park, block, restart or move a channel. Returns how many open action items sit under it (flagged for the admin to cancel or keep when it stops)."""
    reason = _clean(reason)
    _check_channel(state, reason, None)
    was, now_group = group_of(channel.state), group_of(state)
    action = "park" if state in NEEDS_REASON and channel.state not in NEEDS_REASON else "restart" if channel.state in NEEDS_REASON and state not in NEEDS_REASON else "edit"
    trail.changes(session, by=actor_id, motion_id=motion.id, kind="channel", record_id=channel.id, action=action,
                  diffs={"state": (STATE_LABELS.get(channel.state), STATE_LABELS[state]), "state_reason": (channel.state_reason, reason if state in NEEDS_REASON else None)})
    channel.state, channel.state_reason = state, reason if state in NEEDS_REASON else None
    if action != "edit" or was != now_group:
        verb = {"park": "Parked" if state == "parked" else "Blocked", "restart": "Restarted", "edit": "Moved"}[action]
        trail.log(session, by=actor_id, motion_id=motion.id, kind="plan_change", text=f"{verb} the channel {channel.name}" + (f": {reason}." if reason and state in NEEDS_REASON else f" ({STATE_LABELS[state]})."))
    return await items_mod.open_under(session, motion.program_value or motion.key, channel.name) if state in NEEDS_REASON else 0


async def resume_after_restart(session: AsyncSession, motion: MotionRecord, channel: ChannelRecord, actor_id: uuid.UUID, was_stopped: bool) -> int:
    """After a restart the channel's recurring series start again; the Review log says how many items that made."""
    if not was_stopped or channel.state in NEEDS_REASON:
        return 0
    await session.flush()  # the channel's new state must be in the database before the park gate reads it
    made = await items_mod.resume_recurring(session, motion.program_value or motion.key, channel.name)
    if made:
        trail.log(session, by=actor_id, motion_id=motion.id, kind="plan_change", text=f"Channel {channel.name} restarted: {made} recurring {'item' if made == 1 else 'items'} made again.")
    return made
