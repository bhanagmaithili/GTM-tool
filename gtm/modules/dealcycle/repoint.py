"""A waiting deal cycle draft goes from whoever sends it now, never whoever did when it was written.

3 Nov 2026: Leadoo's intro was written when Dyuthith was the SDR. Sandeep became its SDR as well as its AE, and the draft
still offered to go from Dyuthith's mailbox. The sender is senders.sender_for(deal, key) at every look, approve and send,
and when the deal's AE or SDR changes its waiting drafts follow at once: the thread is the new sender's (a Gmail thread
belongs to one mailbox), the sign-off check runs again on what's shown and sent, and the draft says the sender changed.
A draft a rep edited keeps its words. With nobody in the seat, nothing can go.
"""
from __future__ import annotations

import uuid
from collections.abc import Iterable
from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.dealcycle import copies
from gtm.modules.dealcycle.models import DealDraftRecord
from gtm.modules.dealcycle.senders import SDR_SENDS, sender_for
from gtm.modules.dealcycle.vocabulary import OPEN_DRAFTS
from gtm.modules.deals.models import DealRecord
from gtm.platform.errors import Unprocessable
from gtm.platform.identity import UserRecord

NOBODY = "This deal has no AE or SDR now, so there's nobody to send it from. Give it one, then approve this again."


def changed_note(old: str, new: str, seat: str | None = None) -> str:
    """Rakesh, 3 Nov 2026: no rewrite by itself; say so, and point at Regenerate. ``seat`` is kept for the callers."""
    first = new.split(" ")[0] if new and new != "nobody" else new
    return f"The sender changed from {old} to {new} after this draft was written. Click Regenerate to rewrite it in {first}'s voice."


async def _names(session: AsyncSession, ids: set[Any]) -> dict[Any, str]:
    ids.discard(None)
    return dict((await session.execute(select(UserRecord.id, UserRecord.name).where(UserRecord.id.in_(list(ids))))).tuples().all()) if ids else {}


async def repoint(session: AsyncSession, row: DealDraftRecord, deal: Any, now: datetime) -> bool:
    """Makes the draft go from its sender now. True when that changed it."""
    from gtm.modules.dealcycle.intake import _thread_of  # intake imports what this is imported by

    want = sender_for(deal, row.prompt_key)
    if row.sender_id == want:
        return False
    names = await _names(session, {row.sender_id, want})
    old = names.get(row.sender_id, "someone who's left") if row.sender_id else "nobody"
    row.sender_id = want
    row.cc_emails = await copies.for_deal(session, deal, row.prompt_key, want, row.cc_emails)
    row.thread_id, row.in_reply_to = await _thread_of(session, deal.id, want)
    note = changed_note(old, names.get(want, "nobody"), "SDR" if row.prompt_key in SDR_SENDS else "AE")
    row.flags = list(dict.fromkeys([*(row.flags or []), note]))
    row.updated_at = now
    return True


def must_have_sender(row: DealDraftRecord) -> None:
    if row.sender_id is None:
        raise Unprocessable(NOBODY)


async def for_deals(session: AsyncSession, deal_ids: Iterable[uuid.UUID], now: datetime) -> int:
    """The deals' AE or SDR just changed: their waiting drafts follow it. Read afresh, as the change may have been a bulk UPDATE."""
    ids = list({deal_id for deal_id in deal_ids if deal_id})
    if not ids:
        return 0
    await session.flush()
    rows = (await session.execute(select(DealDraftRecord, DealRecord).join(DealRecord, DealRecord.id == DealDraftRecord.deal_id).where(DealDraftRecord.deal_id.in_(ids), DealDraftRecord.status.in_(OPEN_DRAFTS)).execution_options(populate_existing=True))).all()
    return sum([await repoint(session, row, deal, now) for row, deal in rows])
