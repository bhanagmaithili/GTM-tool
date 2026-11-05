"""Each time Watchtower's reading of the rep's own screen confirmed a LinkedIn step (Rakesh, 5 Nov: the people own their daily limits now, and Annie
sees a count from the confirmations). Only who, which kind of step, how it was seen and when: never any text."""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.linkedin_send.models import LinkedInConfirmationRecord

_c = LinkedInConfirmationRecord
SOURCES = ("observed", "sweep", "verify", "monitor")


def add(session: AsyncSession, rep_id: uuid.UUID, contact_id: uuid.UUID, kind: str, source: str, at: datetime) -> None:
    session.add(_c(id=uuid.uuid4(), rep_user_id=rep_id, contact_id=contact_id, kind=kind, source=source, at=at))


async def counts(session: AsyncSession, now: datetime) -> dict[uuid.UUID, tuple[int, int]]:
    """Each rep's confirmations since the start of today (UTC) and in the last 7 days: (today, week)."""
    start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    rows = (await session.execute(
        select(_c.rep_user_id, func.count().filter(_c.at >= start), func.count()).where(_c.at >= now - timedelta(days=7)).group_by(_c.rep_user_id)
    )).all()  # fmt: skip
    return {rep: (today, week) for rep, today, week in rows}
