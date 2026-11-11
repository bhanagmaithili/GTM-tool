"""How many new people a rep can start today: what their inboxes can carry, after the follow-ups already due (spec 21.4)."""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import and_, func, or_, select, text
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


async def lock_rep(session: AsyncSession, rep_id: uuid.UUID) -> None:
    """Whoever starts people for this rep waits for any other doing it until that one commits, so each sees the other's starts (11 Nov: the minute's release and the
    Monday drafts both started people for a rep in the same second, neither seeing the other's). Held until the transaction ends; always one rep at a time, in no order."""
    await session.execute(text("SELECT pg_advisory_xact_lock(hashtext(:key))"), {"key": f"campaign-starts:{rep_id}"})


async def room_today(session: AsyncSession, rep_id: uuid.UUID, conf: dict[str, Any], now: datetime) -> int:
    tz = timing.zone(conf.get("workspace_timezone"))
    start = timing.day_start(now, tz)
    end = start + timedelta(days=1)
    # Follow-ups due today, and the ones already sent today: a sent follow-up keeps its place in today's count, or each send would open a place for a new person
    # (11 Nov: Will started 36 against a cap of 25, 14 of them as that morning's follow-ups went out).
    due = and_(_e.status == "active", RunRecord.status.in_(OPEN_RUN), RunRecord.due_at < end)
    sent = and_(RunRecord.status == "done", RunRecord.done_at >= start, RunRecord.done_at < end)
    followups = await session.scalar(
        select(func.count()).select_from(RunRecord).join(_e, _e.id == RunRecord.enrollment_id).join(SequenceRecord, SequenceRecord.id == _e.sequence_id)
        .where(_e.sender_id == rep_id, SequenceRecord.reviewed.is_(True), RunRecord.kind == "email", or_(due, sent), _e.enrolled_at < start)
    ) or 0  # fmt: skip
    # Everyone who started today keeps their place in today's count, whatever has become of them since (a one-step campaign finishes once its email is out, and a
    # reply or a stop ends one): otherwise each finish would hand its place to someone else the same day. Someone with nothing to send (no usable email, no step
    # that applied) never used any room, so doesn't count.
    gave_work = select(RunRecord.id).where(RunRecord.enrollment_id == _e.id, RunRecord.status != "skipped").exists()
    started = await session.scalar(
        select(func.count()).select_from(_e).join(SequenceRecord, SequenceRecord.id == _e.sequence_id)
        .where(_e.sender_id == rep_id, _e.status != "queued", SequenceRecord.reviewed.is_(True), _e.enrolled_at >= start, gave_work)
    ) or 0  # fmt: skip
    room = await daily_capacity(session, rep_id, conf, now) - followups - started
    limit = outreach_settings(conf).get("new_per_day")
    if isinstance(limit, int):
        room = min(room, limit - started)
    return room
