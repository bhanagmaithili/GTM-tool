"""How many new people a rep can start today: what their inboxes can carry, after the follow-ups already due (spec 21.4)."""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import and_, func, not_, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.me import work_zone
from gtm.modules.outreach import inbox_limits
from gtm.modules.outreach.models import OutreachInboxRecord
from gtm.modules.prospects.timezones import their_zone
from gtm.modules.sequences import timing
from gtm.modules.sequences.models import EnrollmentRecord, RunRecord, SequenceRecord
from gtm.modules.sequences.vocabulary import OPEN_RUN, outreach_settings

_e = EnrollmentRecord
# A follow-up draft the rep hasn't approved holds room on the day it's due and for this many workspace days after. Past that
# it stops holding back new people: it stays in Overdue on Review & send, and still goes out when the rep approves it.
ROOM_DAYS = 3
UNAPPROVED = "waiting"  # a send that failed ("attention", under Needs you) keeps holding room, like one approved and on its way


def timezone_for(contact: Any, account: Any) -> str | None:
    """The zone a campaign works to for this person (spec 22.3 and 40.9): the same rule the screens use."""
    return their_zone(contact, account)


async def daily_capacity(session: AsyncSession, rep_id: uuid.UUID, conf: dict[str, Any], now: datetime) -> int:
    """What their inboxes can send today: nothing while they're warming up or paused, so campaigns wait rather than half-start."""
    outreach = outreach_settings(conf)
    inboxes = (await session.scalars(select(OutreachInboxRecord).where(OutreachInboxRecord.user_id == rep_id))).all()
    alone = sum(inbox_limits.cap_today(inbox, outreach, now) for inbox in inboxes if inbox_limits.mailbox_of(inbox) is None)
    # Aliases of one mailbox carry no more together than the per-main-mailbox limit (spec 49.4), on top of what an outreach inbox they hang off sends itself.
    shared: dict[Any, list[OutreachInboxRecord]] = {}
    for inbox in inboxes:
        if (mailbox := inbox_limits.mailbox_of(inbox)) is not None:
            shared.setdefault(mailbox, []).append(inbox)
    return alone + sum(min(sum(inbox_limits.cap_today(inbox, outreach, now) for inbox in group), inbox_limits.shared_cap(group[0], inboxes, outreach, now)) for group in shared.values())


async def room_today(session: AsyncSession, rep_id: uuid.UUID, conf: dict[str, Any], now: datetime) -> int:
    per_day, followups, started, limit, _lapsed = await day_numbers(session, rep_id, conf, now)
    room = per_day - followups - started
    return min(room, limit - started) if isinstance(limit, int) else room


def day_bounds(conf: dict[str, Any], now: datetime, rep_zone: str | None = None) -> tuple[datetime, datetime]:
    """Where the day starts and ends: the rep's work zone when they have set one, else the workspace's."""
    start = timing.day_start(now, timing.zone(rep_zone, conf.get("workspace_timezone") or "UTC"))
    return start, start + timedelta(days=1)


def followups_due(start: datetime) -> tuple[Any, ...]:
    """On step runs joined to their enrollment and sequence: the email follow-ups still open and due by the end of the day that starts at ``start``."""
    return (_e.status == "active", SequenceRecord.reviewed.is_(True), RunRecord.kind == "email", RunRecord.status.in_(OPEN_RUN), RunRecord.due_at < start + timedelta(days=1), _e.enrolled_at < start)


def lapsed(start: datetime) -> Any:
    """Of those, the drafts left unapproved for more than ROOM_DAYS workspace days: they no longer hold room. One approved and on its way, or one whose send failed, always does."""
    return and_(RunRecord.status == UNAPPROVED, RunRecord.due_at < start - timedelta(days=ROOM_DAYS))


async def day_numbers(session: AsyncSession, rep_id: uuid.UUID, conf: dict[str, Any], now: datetime) -> tuple[int, int, int, Any, int]:
    """What room_today is made of: what the inboxes can send today, follow-ups due that hold room, people started today, the new-people limit if one is set,
    and the overdue follow-ups that no longer hold room. Read as it's counted: no step is changed, skipped or ended."""
    start, _end = day_bounds(conf, now, await work_zone.of_rep(session, rep_id))
    followups, no_longer = (await session.execute(
        select(func.count().filter(not_(lapsed(start))), func.count().filter(lapsed(start))).select_from(RunRecord).join(_e, _e.id == RunRecord.enrollment_id).join(SequenceRecord, SequenceRecord.id == _e.sequence_id)
        .where(_e.sender_id == rep_id, *followups_due(start))
    )).one()  # fmt: skip
    started = await session.scalar(
        select(func.count()).select_from(_e).join(SequenceRecord, SequenceRecord.id == _e.sequence_id).where(_e.sender_id == rep_id, _e.status == "active", SequenceRecord.reviewed.is_(True), _e.enrolled_at >= start)
    ) or 0  # fmt: skip
    return await daily_capacity(session, rep_id, conf, now), followups, started, outreach_settings(conf).get("new_per_day"), no_longer
