"""Where a LinkedIn step is in Watchtower 0.3.9's click-and-confirm flow, for the cards and the My day rows (Rakesh, 5 Nov: no waiting).

The rep opens LinkedIn from the step (waiting_for_linkedin at once), pastes and sends there, and Watchtower's report confirms it in the same
request: the step is sent, leaves every open queue, and says confirmed with the time. Nothing in between.
"""
from __future__ import annotations

import uuid
from collections.abc import Collection
from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.linkedin_send import versions
from gtm.modules.linkedin_send.models import LinkedInSendRepRecord

WAITING = "waiting_for_linkedin"
CONFIRMED = "confirmed"
_OVER = ("sent", "skipped", "discarded")


def state_of(draft: Any) -> tuple[str | None, datetime | None, datetime | None]:
    """(state, clicked at, confirmed at) from the step's own columns."""
    if getattr(draft, "linkedin_confirmed_at", None):
        return CONFIRMED, draft.linkedin_clicked_at, draft.linkedin_confirmed_at
    if getattr(draft, "linkedin_clicked_at", None) and draft.status not in _OVER:
        return WAITING, draft.linkedin_clicked_at, None
    return None, getattr(draft, "linkedin_clicked_at", None), None


async def running_reps(session: AsyncSession, rep_ids: Collection[uuid.UUID | None], now: datetime) -> set[uuid.UUID]:
    """Of these reps, the ones whose Watchtower is 0.3.9 or later and was heard from in the last 3 days."""
    wanted = {who for who in rep_ids if who}
    if not wanted:
        return set()
    rows = (await session.scalars(select(LinkedInSendRepRecord).where(LinkedInSendRepRecord.user_id.in_(wanted)))).all()
    return {row.user_id for row in rows if versions.running_read_only(row.watchtower_seen_at, row.watchtower_version or row.last_client, now)}
