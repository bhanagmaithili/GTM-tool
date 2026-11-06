"""Suggested times for Send later (F2-a): inside the recipient's working hours, in their zone, skipping days the rep's inboxes are already full, with both clocks shown.

Only suggestions: the rep still picks, and the checks and daily limits run again when it's due. Nothing here writes anything.
"""
from __future__ import annotations

import uuid
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts.models import AccountRecord
from gtm.modules.outreach import actions, capacity
from gtm.modules.outreach.models import OutreachDraftRecord
from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.sequences import engine, timing
from gtm.modules.sequences.models import EnrollmentRecord, SequenceRecord
from gtm.platform.auth import Actor

_d, _e = OutreachDraftRecord, EnrollmentRecord
PICKS = (time(9, 0), time(14, 0))
HOW_MANY, LOOK_AHEAD_DAYS, SOONEST = 4, 21, timedelta(minutes=10)


class SuggestedTime(BaseModel):
    at: datetime
    their: str
    yours: str


class SendSlots(BaseModel):
    their_zone: str
    their_zone_is_a_guess: bool
    your_zone: str
    daily_limit: int
    slots: list[SuggestedTime]
    notes: list[str]


def _label(moment: datetime, zone: ZoneInfo) -> str:
    return moment.astimezone(zone).strftime("%a %d %b, %I:%M %p").replace(" 0", " ").lower().replace(", 0", ", ")


async def _scheduled_per_day(session: AsyncSession, rep_id: uuid.UUID, now: datetime, workspace_zone: ZoneInfo) -> dict[date, int]:
    """The emails already approved to go on each day, by the day on the workspace's clock, which is how the inbox limits count."""
    due = func.coalesce(_d.send_after, _d.scheduled_for)
    rows = (await session.scalars(
        select(due).join(_e, _e.id == _d.enrollment_id).where(_e.sender_id == rep_id, _d.channel.in_(("email", "reply_email")), _d.status.in_(("approved", "scheduled")), _d.sent_at.is_(None), due >= now - timedelta(days=1))
    )).all()  # fmt: skip
    counted: dict[date, int] = {}
    for moment in rows:
        day = moment.replace(tzinfo=UTC).astimezone(workspace_zone).date()
        counted[day] = counted.get(day, 0) + 1
    return counted


async def for_draft(session: AsyncSession, actor: Actor, draft_id: uuid.UUID, your_zone: str | None, now: datetime) -> SendSlots:
    draft, enrollment = await actions._draft(session, actor, draft_id)  # noqa: SLF001 - the same access rule as every action on a draft
    contact = await session.get(ProspectRecord, draft.contact_id)
    account = await session.get(AccountRecord, contact.company_id) if contact is not None and contact.company_id else None
    sequence = await session.get(SequenceRecord, enrollment.sequence_id)
    conf = await engine.settings(session)
    theirs = capacity.timezone_for(contact, account)
    workspace_zone = timing.zone(conf.get("workspace_timezone"))
    zone, yours = timing.zone(theirs, conf.get("workspace_timezone") or "UTC"), timing.zone(your_zone, conf.get("workspace_timezone") or "UTC")
    window = engine.window_of(conf, sequence, theirs)
    rep_id = enrollment.sender_id or actor.user_id
    limit = await capacity.daily_capacity(session, rep_id, conf, now)
    full = await _scheduled_per_day(session, rep_id, now, workspace_zone)
    notes: list[str] = []
    slots: list[SuggestedTime] = []
    if limit <= 0:
        notes.append("No inbox of yours can send yet, so there's nothing to suggest. Connect one, or wait for its warm-up.")
    aware_now = now.replace(tzinfo=UTC)
    today = aware_now.astimezone(zone).date()
    for ahead in range(LOOK_AHEAD_DAYS if limit > 0 else 0):
        day = today + timedelta(days=ahead)
        if day.weekday() not in window.days or day in window.holidays:
            continue
        for pick in PICKS:
            start = max(pick, window.start)
            if not window.start <= start < window.end:
                continue
            moment = datetime.combine(day, start, tzinfo=zone).astimezone(UTC)
            if moment < aware_now + SOONEST or len(slots) >= HOW_MANY:
                continue
            used = full.get(moment.astimezone(workspace_zone).date(), 0)
            if used >= limit:
                note = f"{_label(moment, zone).split(',')[0]} is full: {used} of {limit} already scheduled from your inboxes."
                if note not in notes:
                    notes.append(note)
                continue
            slots.append(SuggestedTime(at=moment, their=_label(moment, zone), yours=_label(moment, yours)))
    return SendSlots(their_zone=zone.key, their_zone_is_a_guess=theirs is None, your_zone=yours.key, daily_limit=max(limit, 0), slots=slots, notes=notes[:3])
