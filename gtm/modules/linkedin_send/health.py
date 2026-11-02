"""A warning LinkedIn showed a rep (spec 36.4): their sending stops for 24 hours, and they and Annie hear about it."""
from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.linkedin_send import settings as send_settings
from gtm.modules.linkedin_send.models import LinkedInSendHealthRecord, LinkedInSendItemRecord
from gtm.modules.linkedin_send.vocabulary import APPROVED, PAUSE_FOR, PICKED
from gtm.modules.notifications import events as notification_events
from gtm.platform.identity import UserRecord

_q = LinkedInSendItemRecord
_REASONS = {
    "warning": "LinkedIn showed a warning.", "captcha": "LinkedIn asked for a CAPTCHA.", "restricted": "LinkedIn says the account is restricted.", "limit_page": "LinkedIn showed its weekly invitation limit.", "failures": "Too many sends failed in a row.",
}  # fmt: skip


async def report(session: AsyncSession, rep_id: uuid.UUID, kind: str, detail: str | None, at: datetime, now: datetime) -> None:
    rep = await send_settings.rep_of(session, rep_id)
    session.add(LinkedInSendHealthRecord(id=uuid.uuid4(), rep_user_id=rep_id, type=kind, detail=(detail or None) and detail[:2000], at=at))
    reason = _REASONS.get(kind, "LinkedIn showed a warning.")
    rep.paused_until, rep.pause_reason, rep.failures_in_row, rep.updated_at = now + PAUSE_FOR, reason, 0, now
    # What it held goes back on the queue, for when the pause ends.
    await session.execute(update(_q).where(_q.rep_user_id == rep_id, _q.status == PICKED).values(status=APPROVED, picked_at=None, updated_at=now))
    person = await session.get(UserRecord, rep_id)
    await notification_events.linkedin_paused(session, rep_id, person.name if person else "A rep", reason, rep.paused_until, now)
    await session.flush()


async def resume(session: AsyncSession, rep_id: uuid.UUID, now: datetime) -> None:
    rep = await send_settings.rep_of(session, rep_id)
    rep.paused_until, rep.pause_reason, rep.failures_in_row, rep.updated_at = None, None, 0, now
