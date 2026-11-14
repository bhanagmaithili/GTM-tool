"""What the rep did on LinkedIn outside the CRM, from their Watchtower's reads (Claude's 03:10 entry, 5 Nov): a connection request or a message sent
by hand, on a prospect, on the day LinkedIn's label gives, flagged approximate. A prospect only; no text; the same thing read twice adds nothing.

Skipped when the prospect already has a LinkedIn touch within a day of it (the CRM's own steps, once confirmed, are one), and for anything older than
14 days, so a conversation's whole history doesn't land on the timeline.
"""
from __future__ import annotations

import hashlib
import uuid
from datetime import date, datetime, time, timedelta

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.linkedin_send.models import LinkedInObservedKeyRecord, LinkedInSendRepRecord
from gtm.modules.outreach import linkedin_touch
from gtm.modules.prospects.models import ProspectRecord

_k = LinkedInObservedKeyRecord
HOW_FAR = timedelta(days=14)
MAX_TEXT = 2000
WORDS = {"connect": "Sent a LinkedIn connection request (read by Watchtower; the day is approximate)", "message": "Sent a LinkedIn message (read by Watchtower; the day is approximate)"}


def key_of(rep_id: uuid.UUID, contact_id: uuid.UUID, direction: str, label: str | None, text: str | None = None) -> str:
    """The text goes in as a hash and nowhere else."""
    return hashlib.sha256("|".join((str(rep_id), str(contact_id), direction, " ".join((label or "").lower().split()), " ".join((text or "").split()))).encode()).hexdigest()


async def first_time(session: AsyncSession, rep_id: uuid.UUID, contact_id: uuid.UUID, key: str, now: datetime) -> bool:
    """True the first time this key is seen for the rep; reading the same thing again is False."""
    added = await session.execute(insert(_k).values(id=uuid.uuid4(), rep_user_id=rep_id, contact_id=contact_id, key=key, created_at=now).on_conflict_do_nothing(index_elements=["rep_user_id", "key"]))
    return bool(added.rowcount)


async def _connect_on_file(session: AsyncSession, rep_id: uuid.UUID, contact_id: uuid.UUID, at: datetime) -> bool:
    """The rep's own connection request to this person in the 30 days before ``at``, however it got on file."""
    a = linkedin_touch._activities.c
    found = await session.scalar(select(a.id).where(
        a.contact_id == contact_id, a.created_by_id == rep_id, a.type == "linkedin", a.created_at >= at - timedelta(days=30), a.created_at < at + timedelta(days=2),
        (a.metadata["event"].astext == "linkedin_connect") | (a.metadata["linkedin_action"].astext == "sent"),
    ).limit(1))  # fmt: skip
    return found is not None


async def touch(session: AsyncSession, rep: LinkedInSendRepRecord, contact_id: uuid.UUID, kind: str, day: date | None, key: str, now: datetime, *, words: str | None = None) -> bool:
    """True when it added a touch. ``words``: the rep's own message, kept as the activity's text (a prospect's only, Rakesh 5 Nov)."""
    if day is None or day > now.date() or now - datetime.combine(day, time(12)) > HOW_FAR:
        return False
    if not await first_time(session, rep.user_id, contact_id, key, now):
        return False  # read before
    at = datetime.combine(day, time(12))
    near = await session.scalar(
        select(linkedin_touch._activities.c.id).where(
            linkedin_touch._activities.c.contact_id == contact_id, linkedin_touch._activities.c.type == "linkedin", linkedin_touch._activities.c.created_at >= at - timedelta(days=1), linkedin_touch._activities.c.created_at < at + timedelta(days=2),
        ).limit(1)
    )  # fmt: skip
    if near is not None:
        return False
    if kind == "connect" and await _connect_on_file(session, rep.user_id, contact_id, at):
        return False  # the rep already has this request on file (a step marked or ticked by hand, or logged): one invitation, one connect
    await linkedin_touch.log(session, contact_id, rep.user_id, (words or "").strip()[:MAX_TEXT] or WORDS[kind], {"event": "linkedin_connect" if kind == "connect" else "linkedin_message", "via": "watchtower", "marked": "backfilled", "backfilled": True, "approximate": True}, at)
    contact = await session.get(ProspectRecord, contact_id)
    if contact is not None:
        contact.linkedin_last_at = max(contact.linkedin_last_at, at) if contact.linkedin_last_at else at
        if kind == "connect" and (contact.linkedin_status or "none") == "none":
            contact.linkedin_status = "sent"
    rep.backfilled = (rep.backfilled or 0) + 1
    return True
