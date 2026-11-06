"""A deal-cycle reply scheduled for later is held, not sent, when the person it's to has written back since it was approved (F2-b): what they said may change what should go.

The rep is told on the card (it goes back to a draft with the reason) and with a task. Nothing is deleted or sent. Opt-outs are already refused at send time.
"""
from __future__ import annotations

import logging
from datetime import datetime

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.dealcycle.models import DealDraftRecord
from gtm.modules.dealcycle.vocabulary import APPROVED, DRAFT
from gtm.modules.outreach import system_tasks

log = logging.getLogger(__name__)
ACTION = "scheduled_held"
_REPLIED = text("SELECT 1 FROM activities WHERE type = 'email' AND lower(email_from) = ANY(:emails) AND created_at > :since LIMIT 1")


async def hold_replied(session: AsyncSession, now: datetime) -> int:
    """Back to a draft, with the reason, for each scheduled reply whose recipient has written since approval. Never raises."""
    try:
        async with session.begin_nested():
            return await _hold(session, now)
    except Exception:  # noqa: BLE001 - holding is a safety, and an error in it must not stop the worker sending the rest
        log.exception("deal cycle scheduled-send hold failed")
        return 0


async def _hold(session: AsyncSession, now: datetime) -> int:
    held = 0
    rows = (await session.scalars(select(DealDraftRecord).where(DealDraftRecord.status == APPROVED, DealDraftRecord.send_after.is_not(None)))).all()
    for row in rows:
        emails = [email.lower() for email in row.to_emails or []]
        if not emails or row.approved_at is None or not (await session.execute(_REPLIED, {"emails": emails, "since": row.approved_at})).first():
            continue
        row.status, row.approved_by_id, row.approved_at, row.send_after, row.updated_at = DRAFT, None, None, None, now
        row.error = "Held: they wrote back after you scheduled this, so it was taken back to a draft. Read what they said, then approve it again or change it."
        if row.sender_id:
            await system_tasks.add(
                session, action=ACTION, title="Your scheduled email was held: they wrote back", description=row.error, entity_type="deal", entity_id=row.deal_id, assigned_to=row.sender_id, payload={"draft_id": str(row.id)}, system_key=f"scheduled_held:deal:{row.id}:{now.isoformat()}", now=now,
            )  # fmt: skip
        held += 1
    return held
