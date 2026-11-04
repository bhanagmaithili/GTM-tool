"""One draft or one document written by an agent, rather than a whole run (spec 33.11, 29.3)."""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.dealcycle.vocabulary import ACTIVE_RUN_STATES, SINGLE_SLOTS, slot_for
from gtm.modules.deals.models import DealRecord
from gtm.modules.sourcing.models import StudioJobSlotRecord, StudioRunRecord


async def ready(session: AsyncSession, deal_workspace: str | None = None) -> bool:
    slot = await session.get(StudioJobSlotRecord, slot_for(deal_workspace, single=True))
    return slot is not None and slot.ready


async def already_writing(session: AsyncSession, *, commitment_id: uuid.UUID) -> bool:
    return bool(await session.scalar(select(StudioRunRecord.id).where(StudioRunRecord.job_slot.in_(SINGLE_SLOTS), StudioRunRecord.status.in_(ACTIVE_RUN_STATES), StudioRunRecord.request["commitment_id"].astext == str(commitment_id)).limit(1)))


async def queue(session: AsyncSession, deal: DealRecord, prompt_key: str, now: datetime, *, instruction: str | None = None, extra: dict[str, Any] | None = None, started_by: uuid.UUID | None = None) -> StudioRunRecord | None:
    slot = await session.get(StudioJobSlotRecord, slot_for(deal.workspace, single=True))
    if slot is None or not slot.ready:
        return None
    run = StudioRunRecord(
        id=uuid.uuid4(), job_slot=slot.key, workflow_id=slot.studio_id, status="queued", is_test=False, started_by_id=started_by, queued_at=now, counts={}, skipped=[],
        request={"event": "single", "mode": "single", "deal_id": str(deal.id), "prompt_key": prompt_key, "needed": [prompt_key], **({"instruction": instruction} if instruction else {}), **(extra or {})},
    )  # fmt: skip
    session.add(run)
    await session.flush()
    return run
