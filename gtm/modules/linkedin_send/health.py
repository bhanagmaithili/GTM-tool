"""A warning LinkedIn showed a rep (CAPTCHA, warning, restricted, limit page): recorded for admins to see. Nothing pauses and nobody is told (Rakesh, 14 Nov: no pause for anyone, ever)."""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.linkedin_send import settings as send_settings
from gtm.modules.linkedin_send.models import LinkedInSendHealthRecord
from gtm.modules.linkedin_send.versions import number_of

SAME_REPORT = timedelta(seconds=10)


async def report(session: AsyncSession, rep_id: uuid.UUID, kind: str, detail: str | None, at: datetime, now: datetime, *, version: str | None = None) -> None:
    """Kept once, as information: type, detail and when. It stops nothing and sends no notice."""
    words = (detail or None) and detail[:2000]
    _h = LinkedInSendHealthRecord
    # Watchtower can send the same warning twice in a few seconds: it's kept once.
    if await session.scalar(select(_h.id).where(_h.rep_user_id == rep_id, _h.type == kind, _h.detail.is_not_distinct_from(words), _h.at >= at - SAME_REPORT, _h.at <= at + SAME_REPORT).limit(1)):
        return
    rep = await send_settings.rep_of(session, rep_id)
    rep.watchtower_seen_at = now
    if version and (number := number_of(version)):
        rep.watchtower_version = number[:16]
    session.add(_h(id=uuid.uuid4(), rep_user_id=rep_id, type=kind, detail=words, at=at))
    await session.flush()
