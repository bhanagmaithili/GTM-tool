"""Phone tokens already spoken for by runs that are out with Studio (11 Nov: six migration batches started at once on 52 tokens, each seeing '52 left', and took them to 1).

The count Studio reports lags what its running agents are spending, so a run starting beside others can't treat it as all its own. Each other batch in flight
holds back PHONES_PER_RUN tokens; a run is asked for phones only while what is above the floor covers those.
"""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.enrichment import providers
from gtm.modules.sourcing.models import StudioRunRecord
from gtm.modules.sourcing.vocabulary import ACTIVE_RUN_STATES

PHONES_PER_RUN = 5
_r = StudioRunRecord


async def phones_have_room(session: AsyncSession, run: StudioRunRecord, slot: str, now: datetime) -> bool:
    left = (await providers.phone_tokens(session, now)).value
    if left is None:
        return True
    others = await session.scalar(select(func.count()).select_from(_r).where(_r.job_slot == slot, _r.status.in_(ACTIVE_RUN_STATES), _r.id != run.id, _r.started_at.is_not(None))) or 0
    return left - (await providers.load_settings(session)).phone_token_floor > others * PHONES_PER_RUN
