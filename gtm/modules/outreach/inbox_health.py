"""An inbox pausing itself (spec 22.4): over the line on bounces, or told to stop by Gmail. Only an admin starts it again."""
from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.dealcycle import tell
from gtm.modules.notifications import events
from gtm.modules.outreach.models import OutreachDraftRecord, OutreachInboxRecord
from gtm.modules.outreach.vocabulary import HEALTH_MIN_SENDS, HEALTH_WINDOW_DAYS, INBOX_ACTIVE, INBOX_PAUSED
from gtm.platform.identity import UserRecord

_d = OutreachDraftRecord
RESUMED_BELL = "outreach_inbox_resumed"


async def pause(session: AsyncSession, inbox: OutreachInboxRecord, reason: str, now: datetime) -> None:
    if inbox.status == INBOX_PAUSED:
        return
    inbox.status, inbox.paused_reason, inbox.updated_at = INBOX_PAUSED, reason, now
    rep = await session.get(UserRecord, inbox.user_id)
    await events.inbox_paused(session, inbox.id, inbox.email, reason, inbox.user_id, rep.name if rep else "", now)


async def resumed(session: AsyncSession, inbox: OutreachInboxRecord, by: str, now: datetime) -> None:
    """Its owner hears that it sends again, and who resumed it: a bell, and whatever the pause alert's own rule sends (Rakesh, 12 Nov)."""
    await tell.bell(session, inbox.user_id, RESUMED_BELL, f"Your inbox {inbox.email} is resumed, by {by}", "It can send campaign email again. What happened before the pause doesn't count against it.", None, now, dedupe=f"inbox-resumed:{inbox.id}:{now.isoformat()}", url="/settings/inboxes")
    rep = await session.get(UserRecord, inbox.user_id)
    await events.inbox_resumed(session, inbox.id, inbox.email, by, inbox.user_id, rep.name if rep else "", now)


async def refresh(session: AsyncSession, inbox: OutreachInboxRecord, outreach: dict[str, Any], now: datetime) -> None:
    """Counts the week since it last started clean, and pauses it if that's over the line with enough sends to mean something."""
    since = now - timedelta(days=HEALTH_WINDOW_DAYS)
    if inbox.health_from and inbox.health_from > since:
        since = inbox.health_from
    sent = await session.scalar(select(func.count()).select_from(_d).where(_d.outreach_inbox_id == inbox.id, _d.sent_at >= since)) or 0
    bounced = await session.scalar(select(func.count()).select_from(_d).where(_d.outreach_inbox_id == inbox.id, _d.bounced_at >= since)) or 0
    inbox.sent_7d, inbox.bounces_7d = sent, bounced
    line = float(outreach["bounce_pause_rate"])
    # Too few sends say nothing about an inbox: one bounce in a handful isn't a rate. How many is Settings > Outreach's to say.
    enough = int(outreach.get("bounce_min_sends") or HEALTH_MIN_SENDS)
    if inbox.status == INBOX_ACTIVE and sent >= enough and bounced / sent > line:
        await pause(session, inbox, f"{bounced} bounces in {sent} sends this week, over the {line:.0%} line.", now)
