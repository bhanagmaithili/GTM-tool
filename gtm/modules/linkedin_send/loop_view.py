"""A LinkedIn card's ledger for the three-hop line: one grouped query for every LinkedIn step on a page."""
from __future__ import annotations

import uuid
from collections.abc import Iterable
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.linkedin_send.loop_schemas import LoopState
from gtm.modules.linkedin_send.models_loop import LinkedInExpectationRecord as _E
from gtm.modules.outreach.vocabulary import LINKEDIN_CHANNELS


async def for_drafts(session: AsyncSession, drafts: Iterable[Any]) -> dict[uuid.UUID, LoopState]:
    """The latest expectation of each LinkedIn step that has one. One query, and none when the page has no LinkedIn step."""
    ids = [draft.id for draft in drafts if draft.channel in LINKEDIN_CHANNELS]
    if not ids:
        return {}
    rows = (await session.execute(select(_E).where(_E.draft_id.in_(ids)).order_by(_E.created_at))).scalars().all()
    return {
        row.draft_id: LoopState(status=row.status, sent_at=row.sent_at, acked_at=row.acked_at, observed_at=row.observed_at, confirmed_at=row.confirmed_at, closed_at=row.closed_at, expires_at=row.expires_at)  # type: ignore[arg-type]
        for row in rows  # the latest of each step wins
    }
