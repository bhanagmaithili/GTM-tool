"""How many new people a rep can start today: what their inboxes can carry, after the follow-ups already due (spec 21.4)."""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.outreach import inbox_limits
from gtm.modules.outreach.models import OutreachInboxRecord
from gtm.modules.prospects.timezones import infer_timezone, location_of
from gtm.modules.sequences import timing
from gtm.modules.sequences.models import EnrollmentRecord, RunRecord, SequenceRecord
from gtm.modules.sequences.vocabulary import OPEN_RUN, outreach_settings

_e = EnrollmentRecord
_US = ("united states", "usa", "north america", "america")
_EUROPE = ("united kingdom", "uk", "europe", "emea", "eu", "ireland", "germany", "france", "netherlands", "spain")


def timezone_for(contact: Any, account: Any) -> str | None:
    """Their own, else where they are, else their phone, else their company's HQ, else New York for the US and London for the UK and EU (spec 22.3 and 40.9)."""
    if contact.timezone:
        return contact.timezone
    inferred = infer_timezone(phone=contact.phone, contact_location=location_of(contact), company_hq=account.headquarters if account else None, company_region=account.region if account else None, company_name=account.name if account else None)
    if inferred:
        return inferred
    region = f"{(account.region or '') if account else ''} {(account.headquarters or '') if account else ''}".lower()
    if any(word in region for word in _US):
        return "America/New_York"
    if any(word in region for word in _EUROPE):
        return "Europe/London"
    return None


async def daily_capacity(session: AsyncSession, rep_id: uuid.UUID, conf: dict[str, Any], now: datetime) -> int:
    """What their inboxes can send today: nothing while they're warming up or paused, so campaigns wait rather than half-start."""
    outreach = outreach_settings(conf)
    inboxes = (await session.scalars(select(OutreachInboxRecord).where(OutreachInboxRecord.user_id == rep_id))).all()
    return sum(inbox_limits.cap_today(inbox, outreach, now) for inbox in inboxes)


async def room_today(session: AsyncSession, rep_id: uuid.UUID, conf: dict[str, Any], now: datetime) -> int:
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
    room = await daily_capacity(session, rep_id, conf, now) - followups - started
    limit = outreach_settings(conf).get("new_per_day")
    if isinstance(limit, int):
        room = min(room, limit - started)
    return room
