"""A warning LinkedIn showed a rep (spec 36.4): their sending stops for 24 hours, and they and Annie hear about it."""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.dealcycle import tell
from gtm.modules.linkedin_send import settings as send_settings
from gtm.modules.linkedin_send.models import LinkedInSendHealthRecord, LinkedInSendItemRecord
from gtm.modules.linkedin_send import versions
from gtm.modules.linkedin_send.versions import number_of
from gtm.modules.linkedin_send.vocabulary import APPROVED, PAUSE_FOR, PICKED
from gtm.modules.notifications import events as notification_events
from gtm.platform.identity import UserRecord

_q = LinkedInSendItemRecord
RESUMED_BELL = "linkedin_send_resumed"
SAME_REPORT = timedelta(seconds=10)
_REASONS = {
    "warning": "LinkedIn showed a warning.", "captcha": "LinkedIn asked for a CAPTCHA.", "restricted": "LinkedIn says the account is restricted.", "limit_page": "LinkedIn showed its weekly invitation limit.", "failures": "Too many sends failed in a row.",
}  # fmt: skip


async def report(session: AsyncSession, rep_id: uuid.UUID, kind: str, detail: str | None, at: datetime, now: datetime, *, version: str | None = None) -> None:
    """Only this rep is paused: each rep's pause is their own (paused_until on their row), and Annie hears about it."""
    words = (detail or None) and detail[:2000]
    _h = LinkedInSendHealthRecord
    # Watchtower can send the same warning twice in a few seconds: it's kept, and acted on, once.
    if await session.scalar(select(_h.id).where(_h.rep_user_id == rep_id, _h.type == kind, _h.detail.is_not_distinct_from(words), _h.at >= at - SAME_REPORT, _h.at <= at + SAME_REPORT).limit(1)):
        return
    rep = await send_settings.rep_of(session, rep_id)
    rep.watchtower_seen_at = now
    if version and (number := number_of(version)):
        rep.watchtower_version = number[:16]
    session.add(_h(id=uuid.uuid4(), rep_user_id=rep_id, type=kind, detail=words, at=at))
    # What Watchtower said, beside the plain reason, so Annie sees why on the overview.
    reason = _REASONS.get(kind, "LinkedIn showed a warning.") + (f" Watchtower: {' '.join(words.split())[:160]}." if words else "")
    if versions.reads_only(rep.watchtower_version or rep.last_client):
        # A Watchtower that only reads sends nothing, so there is nothing to pause: the warning is kept and Annie hears of it, and its checks keep being served.
        reason += " Not paused: this Watchtower only reads."
        rep.updated_at = now
        person = await session.get(UserRecord, rep_id)
        await notification_events.linkedin_paused(session, rep_id, person.name if person else "A rep", reason, now, now)
    else:
        rep.paused_until, rep.pause_reason, rep.failures_in_row, rep.updated_at = now + PAUSE_FOR, reason, 0, now
        # What it held goes back on the queue, for when the pause ends.
        await session.execute(update(_q).where(_q.rep_user_id == rep_id, _q.status == PICKED).values(status=APPROVED, picked_at=None, updated_at=now))
        person = await session.get(UserRecord, rep_id)
        await notification_events.linkedin_paused(session, rep_id, person.name if person else "A rep", reason, rep.paused_until, now)
    await session.flush()


async def resume(session: AsyncSession, rep_id: uuid.UUID, now: datetime, by: str | None = None) -> None:
    """End a pause early. With who ended it (``by``), the rep hears: a bell, and whatever the pause alert's own rule sends (Rakesh, 12 Nov)."""
    rep = await send_settings.rep_of(session, rep_id)
    was_paused = rep.paused_until is not None and rep.paused_until > now
    rep.paused_until, rep.pause_reason, rep.failures_in_row, rep.updated_at = None, None, 0, now
    if by and was_paused:
        person = await session.get(UserRecord, rep_id)
        await tell.bell(session, rep_id, RESUMED_BELL, f"Your LinkedIn sending is resumed, by {by}", "Watchtower sends your approved LinkedIn steps again.", None, now, dedupe=f"linkedin-resumed:{rep_id}:{now.isoformat()}")
        await notification_events.linkedin_resumed(session, rep_id, person.name if person else "A rep", by, now)
