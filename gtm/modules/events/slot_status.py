"""Which of the nine event agents are set up, read-only, so a screen can disable its button with the reason. Nothing here writes slot configuration."""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.events import accounts_fit, checklist_run, during_agents, fit_research, logistics_goodies, passes_suggest, results_review
from gtm.modules.events.slot_schemas import SlotStatus
from gtm.modules.sourcing.models import StudioJobSlotRecord

SLOTS = (checklist_run.SLOT, during_agents.BRIEF_PACK, during_agents.DEBRIEF, accounts_fit.FIT_SLOT, logistics_goodies.SLOT, accounts_fit.RANK_SLOT, passes_suggest.SLOT, results_review.SLOT, fit_research.SLOT)
NOT_SET_UP = "Agent not set up"


async def statuses(session: AsyncSession) -> list[SlotStatus]:
    """One row per slot. A slot is ready when it is on and has an agent ID; otherwise the reason says so."""
    rows = {r.key: r for r in (await session.scalars(select(StudioJobSlotRecord).where(StudioJobSlotRecord.key.in_(SLOTS)))).all()}
    return [SlotStatus(slot=key, ready=bool(rows.get(key) and rows[key].ready), reason=None if rows.get(key) and rows[key].ready else NOT_SET_UP) for key in SLOTS]
