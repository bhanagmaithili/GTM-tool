"""A channel's Target output (X-9): how many pieces it should produce per week, fortnight or month (any number), or just once.

One setting per channel, in one place. It shows on the channel's row and on its content sequences; the daily runner takes the sequences' period from it (branch 2).
Empty means not set: everything then works as it did. The old free-text Rhythm stays as a note. Nothing here sends or posts anything.
"""
from __future__ import annotations

import uuid
from typing import Literal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.marketing_plan import program_match, trail
from gtm.modules.marketing_plan.models import ChannelRecord, MotionRecord
from gtm.modules.marketing_plan.vocabulary import CAPABILITY
from gtm.platform.auth import Actor
from gtm.platform.errors import Forbidden, Unprocessable

TargetPer = Literal["week", "fortnight", "month", "quarter", "year", "once"]
PERIOD_DAYS = {"week": 7, "fortnight": 14, "month": 30, "quarter": 91, "year": 365}
MAX_COUNT = 31


def label(count: int | None, per: str | None) -> str | None:
    """'1 per fortnight', '3 per week', 'Once'; None while not set."""
    if per == "once":
        return "Once"
    if not count or per not in PERIOD_DAYS:
        return None
    return f"{count} per {per}"


def days_between(count: int | None, per: str | None) -> int | None:
    """Days between two runs for a target (at least 1): 3 per week is every 2 days, 1 per fortnight every 14, once and not set have none."""
    if not count or per not in PERIOD_DAYS:
        return None
    return max(1, round(PERIOD_DAYS[per] / count))


def check(count: int | None, per: str | None) -> None:
    if per is None and count is None:
        return
    if per == "once":
        if count not in (None, 1):
            raise Unprocessable("A once target has no number.")
        return
    if per not in PERIOD_DAYS or count is None:
        raise Unprocessable("Say how many, and per week, per fortnight, per month, per quarter or per year.")
    if not 1 <= count <= min(MAX_COUNT, PERIOD_DAYS[per]):
        raise Unprocessable(f"A target is between 1 and {min(MAX_COUNT, PERIOD_DAYS[per])} per {per} (at most one a day).")


def may_set(actor: Actor, channel: ChannelRecord) -> bool:
    """The channel's owner, Raghav (marketing head), admins and marketing admins."""
    return actor.is_admin or actor.role in ("ceo", "marketing_head") or actor.user_id == channel.owner_user_id or CAPABILITY in actor.capabilities


def require(actor: Actor, channel: ChannelRecord) -> None:
    if not may_set(actor, channel):
        raise Forbidden("Only the channel's owner, Raghav or an admin can set a target.")


async def set_target(session: AsyncSession, motion: MotionRecord, channel: ChannelRecord, actor_id: uuid.UUID, count: int | None, per: str | None) -> None:
    if per in (None, ""):
        count, per = None, None
    if per == "once":
        count = 1
    check(count, per)
    before = (channel.target_count, channel.target_per)
    channel.target_count, channel.target_per = count, per
    if before != (count, per):
        trail.changes(session, by=actor_id, motion_id=motion.id, kind="channel", record_id=channel.id, action="edit",
                      diffs={"target_output": (label(*before), label(count, per))})


async def of_channel(session: AsyncSession, program: str | None, channel_name: str | None) -> ChannelRecord | None:
    """The channel a sequence works for: its name in the motion whose program the sequence has. The program may be the motion's key, its label or 'A Be found' (program_match); the name ignores case, spacing and a trailing '(5)'."""
    if not program or not channel_name:
        return None
    canon = await program_match.canon(session)
    rows = (await session.execute(select(ChannelRecord, MotionRecord).join(MotionRecord, MotionRecord.id == ChannelRecord.motion_id).order_by(MotionRecord.sort_order, ChannelRecord.sort_order))).all()
    mine = [c for c, m in rows if canon(m.program_value or m.key) == canon(program)]
    for loose in (False, True):
        found = [c for c in mine if program_match.channel_key(c.name, loose=loose) == program_match.channel_key(channel_name, loose=loose)]
        if found:
            return found[0]
    return None
