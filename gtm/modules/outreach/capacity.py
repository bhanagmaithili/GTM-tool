"""How many new people a rep can start today: what their inboxes can carry, after the follow-ups already due (spec 21.4)."""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.outreach import inbox_limits
from gtm.modules.outreach.models import OutreachInboxRecord
from gtm.modules.prospects.timezones import their_zone
from gtm.modules.sequences import timing
from gtm.modules.sequences.models import EnrollmentRecord, RunRecord, SequenceRecord
from gtm.modules.sequences.vocabulary import OPEN_RUN, outreach_settings

_e = EnrollmentRecord


def timezone_for(contact: Any, account: Any) -> str | None:
    """The zone a campaign works to for this person (spec 22.3 and 40.9): the same rule the screens use."""
    return their_zone(contact, account)


async def daily_capacity(session: AsyncSession, rep_id: uuid.UUID, conf: dict[str, Any], now: datetime) -> int:
    """What their inboxes can send today: nothing while they're warming up or paused, so campaigns wait rather than half-start."""
    outreach = outreach_settings(conf)
    inboxes = (await session.scalars(select(OutreachInboxRecord).where(OutreachInboxRecord.user_id == rep_id))).all()
    alone = sum(inbox_limits.cap_today(inbox, outreach, now) for inbox in inboxes if inbox_limits.mailbox_of(inbox) is None)
    # Aliases of one main mailbox carry no more together than its daily limit (spec 49.4).
    shared: dict[Any, int] = {}
    for inbox in inboxes:
        if (mailbox := inbox_limits.mailbox_of(inbox)) is not None:
            shared[mailbox] = shared.get(mailbox, 0) + inbox_limits.cap_today(inbox, outreach, now)
    return alone + sum(min(total, int(outreach["alias_mailbox_cap"])) for total in shared.values())


async def room_today(session: AsyncSession, rep_id: uuid.UUID, conf: dict[str, Any], now: datetime) -> int:
    per_day, followups, started, limit = await day_numbers(session, rep_id, conf, now)
    room = per_day - followups - started
    return min(room, limit - started) if isinstance(limit, int) else room


async def day_numbers(session: AsyncSession, rep_id: uuid.UUID, conf: dict[str, Any], now: datetime) -> tuple[int, int, int, Any]:
    """What room_today is made of: what the inboxes can send today, follow-ups due, people started today, and the new-people limit if one is set."""
    tz = timing.zone(conf.get("workspace_timezone"))
    start = timing.day_start(now, tz)
    end = start + timedelta(days=1)
    followups = await session.scalar(
        select(func.count()).select_from(RunRecord).join(_e, _e.id == RunRecord.enrollment_id).join(SequenceRecord, SequenceRecord.id == _e.sequence_id)
        .where(_e.sender_id == rep_id, _e.status == "active", SequenceRecord.reviewed.is_(True), RunRecord.kind == "email", RunRecord.status.in_(OPEN_RUN), RunRecord.due_at < end, _e.enrolled_at < start)
    ) or 0  # fmt: skip
    started = await session.scalar(
        select(func.count()).select_from(_e).join(SequenceRecord, SequenceRecord.id == _e.sequence_id).where(_e.sender_id == rep_id, _e.status == "active", SequenceRecord.reviewed.is_(True), _e.enrolled_at >= start)
    ) or 0  # fmt: skip
    return await daily_capacity(session, rep_id, conf, now), followups, started, outreach_settings(conf).get("new_per_day")
