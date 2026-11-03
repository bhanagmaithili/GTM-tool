"""An SDR's deal cycle draft, as the deal's AE sees it (spec 52): read-only, with one button, Acknowledged.

The SDR writes and sends the intro and its follow-ups (senders.SDR_SENDS) from their own mailbox, and the AE is copied. So the
AE reads it and says they've seen it; only the SDR, or an admin, approves, edits, skips or rewrites it. When the AE is the SDR,
or the deal has no SDR, the card is a normal one. Acknowledging takes it out of the AE's queue and keeps it in the history.
"""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import and_
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.dealcycle.models import DealDraftRecord
from gtm.modules.dealcycle.senders import SDR_SENDS
from gtm.modules.deals.models import DealRecord
from gtm.platform.auth import Actor
from gtm.platform.errors import Conflict, Forbidden, NotFound

NOT_YOURS = "Your SDR sends this, and you're copied. Acknowledge it instead."


def sdr_sends(row: Any, deal: Any) -> bool:
    """The SDR's own draft, on a deal whose AE is someone else. It goes from whoever the SDR is now (repoint.py), whoever it was written for."""
    return deal.sdr_id is not None and deal.assigned_to_id is not None and deal.assigned_to_id != deal.sdr_id and row.prompt_key in SDR_SENDS


def read_only_for(actor: Actor, row: Any, deal: Any) -> bool:
    """The deal's AE only reads the SDR's draft. Admins keep every action."""
    return not actor.is_admin and actor.user_id == deal.assigned_to_id and sdr_sends(row, deal)


def ae_only_reads(user_id: uuid.UUID) -> Any:
    """In SQL: the drafts this person, as the deal's AE, only reads."""
    d, deal = DealDraftRecord, DealRecord
    return and_(deal.assigned_to_id == user_id, deal.sdr_id.is_not(None), deal.sdr_id != user_id, d.prompt_key.in_(SDR_SENDS))


def refuse(actor: Actor, row: Any, deal: Any) -> None:
    if read_only_for(actor, row, deal):
        raise Forbidden(NOT_YOURS)


async def acknowledge(session: AsyncSession, actor: Actor, draft_id: uuid.UUID, now: datetime) -> DealDraftRecord:
    row = await session.get(DealDraftRecord, draft_id)
    deal = await session.get(DealRecord, row.deal_id) if row is not None else None
    if row is None or deal is None or deal.deleted_at is not None:
        raise NotFound("That draft isn't there any more.")
    if not read_only_for(actor, row, deal):
        raise Conflict("Only the deal's AE acknowledges the SDR's drafts.")
    if row.acknowledged_at is None:
        row.acknowledged_by_id, row.acknowledged_at = actor.user_id, now
        await session.commit()
    return row
