"""Sending as an alias (spec 49.4): Gmail is asked first whether the main mailbox may still send as it, as Gmail would otherwise send
from the main address instead. If it won't, the alias pauses, the email goes back to the rep with the reason, and the rep is told.
"""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.integrations.gmail import Gmail
from gtm.modules.dealcycle import tell
from gtm.modules.outreach import delivery, inbox_health
from gtm.modules.outreach.models import OutreachDraftRecord, OutreachInboxRecord

REFUSED = "Gmail doesn't accept this From address"
_d = OutreachDraftRecord


async def accepted(gmail: Gmail, token: str, address: str) -> bool:
    """Whether the main mailbox's sendAs list still has it, verified."""
    found = await gmail.send_as_list(token)
    return any(str(item.get("sendAsEmail") or "").lower() == address.lower() and item.get("verificationStatus", "accepted") == "accepted" for item in found)


async def refused(session: AsyncSession, inbox: OutreachInboxRecord, draft: OutreachDraftRecord, now: datetime) -> None:
    """The alias pauses, and nothing else of the rep's: the email is theirs to look at again in Review & send."""
    why = f"{REFUSED} ({inbox.email}). It's back for you to look at, and the alias is paused until it's fixed in Gmail and an admin resumes it."
    await inbox_health.pause(session, inbox, f"{REFUSED}.", now)
    draft.status, draft.approved_by, draft.approved_at, draft.scheduled_for, draft.claimed_at = "draft", None, None, None, None
    draft.outreach_inbox_id, draft.error, draft.updated_at = None, why, now
    delivery.mark(draft, delivery.NEEDS_YOU, "from_refused", why, now)
    # Nothing else waits on it: they're placed again on what can still send.
    await session.execute(update(_d).where(_d.outreach_inbox_id == inbox.id, _d.status == "scheduled", _d.claimed_at.is_(None), _d.id != draft.id).values(status="approved", outreach_inbox_id=None, scheduled_for=None, updated_at=now))
    await session.execute(update(_d).where(_d.chosen_inbox_id == inbox.id, _d.sent_at.is_(None)).values(chosen_inbox_id=None))
    await tell.bell(session, inbox.user_id, "outreach_from_refused", f"{REFUSED}: {inbox.email}", why, None, now, dedupe=f"alias-refused:{inbox.id}:{now:%Y-%m-%d}", url=f"/review-send?draft={draft.id}")
