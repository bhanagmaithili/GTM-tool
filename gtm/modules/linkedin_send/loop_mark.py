"""The one small hook the confirm paths call: this step is confirmed, so its live expectation (if it has one) is too. One UPDATE, no read first."""
from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.linkedin_send.models_loop import LIVE, LinkedInExpectationRecord as _E


async def confirmed(session: AsyncSession, draft_id: uuid.UUID, at: datetime) -> None:
    await session.execute(update(_E).where(_E.draft_id == draft_id, _E.status.in_(LIVE)).values(status="confirmed", confirmed_at=at))
