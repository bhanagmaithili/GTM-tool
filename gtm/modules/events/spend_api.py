"""GET /events/spend: the event spend view (read only). Finance may call it (gtm.platform.finance_access) and gets totals only, never the event pages. Sends nothing."""
from __future__ import annotations

from fastapi import APIRouter, Query

from gtm.modules.events import spend
from gtm.modules.events.schemas import EventStatus
from gtm.modules.events.spend_schemas import EventSpend
from gtm.platform.auth import CurrentActor
from gtm.platform.db import DbSession

router = APIRouter()


@router.get("/spend", response_model=EventSpend)
async def event_spend(
    session: DbSession, actor: CurrentActor, year: int | None = Query(None, description="Only events of this edition year."), status: EventStatus | None = Query(None, description="Only events at this stage."),
) -> EventSpend:
    """Per event and per category, with one total per currency. No conversion; only approved requests count as approved spend; no payments."""
    spend.require_reader(actor)
    return await spend.build(session, year=year, status=status)
