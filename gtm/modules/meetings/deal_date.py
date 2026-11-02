"""A deal's Date of meeting follows its calendar: the next meeting, or else the last one held.

Written when a meeting on the deal is booked, moved, cancelled or linked, one deal at a time, so nothing old is rewritten until
something really changes on it. A closed deal keeps the date it closed with. With no meeting left to go by, a date that was a
cancelled meeting's is cleared, so the deal shows as having no date, and a date someone typed stays.
"""
from __future__ import annotations

import uuid
from collections.abc import Iterable
from datetime import UTC, date, datetime
from zoneinfo import ZoneInfo

from sqlalchemy import Boolean, String, column, func, select, table, update
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.deals import stages as pipeline_settings
from gtm.modules.deals.models import DealRecord
from gtm.modules.engagement.rules import NOT_HELD
from gtm.modules.meetings.work import hidden_ids

_m = table("meetings", column("id", UUID(as_uuid=True)), column("deal_id", UUID(as_uuid=True)), column("scheduled_at"), column("time_zone", String), column("status", String), column("is_internal", Boolean))


def _day(at: datetime, time_zone: str | None) -> date:
    """The day on the meeting's own clock: a 6pm call in Los Angeles is the next morning in UTC."""
    try:
        return at.replace(tzinfo=UTC).astimezone(ZoneInfo(time_zone)).date() if time_zone else at.date()
    except (KeyError, ValueError):
        return at.date()


async def refresh(session: AsyncSession, deal_ids: Iterable[uuid.UUID | None], now: datetime) -> int:
    """``now`` is naive UTC, like ``scheduled_at``."""
    wanted = {deal_id for deal_id in deal_ids if deal_id}
    if not wanted:
        return 0
    closed = (await pipeline_settings.load(session)).closed_ids
    deals = (await session.execute(select(DealRecord.id, DealRecord.close_date_est).where(DealRecord.id.in_(wanted), DealRecord.deleted_at.is_(None), DealRecord.stage.not_in(closed)))).all()
    changed = 0
    for deal_id, current in deals:
        booked = (
            _m.c.deal_id == deal_id, _m.c.scheduled_at.is_not(None), func.coalesce(_m.c.is_internal, False).is_(False), _m.c.id.not_in(hidden_ids()),
            func.coalesce(_m.c.status, "scheduled").not_in(NOT_HELD),
        )  # fmt: skip
        row = (await session.execute(select(_m.c.scheduled_at, _m.c.time_zone).where(*booked, _m.c.scheduled_at >= now).order_by(_m.c.scheduled_at).limit(1))).first()
        row = row or (await session.execute(select(_m.c.scheduled_at, _m.c.time_zone).where(*booked, _m.c.scheduled_at < now).order_by(_m.c.scheduled_at.desc()).limit(1))).first()
        if row is not None:
            target = _day(row.scheduled_at, row.time_zone)
        else:
            off = (await session.execute(select(_m.c.scheduled_at, _m.c.time_zone).where(_m.c.deal_id == deal_id, _m.c.scheduled_at.is_not(None), _m.c.status.in_(NOT_HELD)))).all()
            target = None if any(_day(at, zone) == current for at, zone in off) else current
        if target == current:
            continue
        await session.execute(update(DealRecord).where(DealRecord.id == deal_id).values(close_date_est=target))
        changed += 1
    return changed
