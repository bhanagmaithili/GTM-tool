"""The route behind Partnerships' pipeline by close date (kept in its own file so the analytics router stays small)."""
from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Query

from gtm.modules.analytics.partner_close_date import Period, PartnerCloseDate, partner_close_date
from gtm.modules.analytics.window import analytics_settings, zone
from gtm.modules.deals.board import today_in
from gtm.platform.auth import CurrentActor
from gtm.platform.db import DbSession
from gtm.platform.errors import Forbidden

router = APIRouter(prefix="/analytics", tags=["analytics"])


@router.get("/partners/close-date", response_model=PartnerCloseDate)
async def get_analytics_partner_close_date(
    session: DbSession, actor: CurrentActor, period: Period = "month", offset: Annotated[int, Query(ge=-12, le=12, description="Periods from this one.")] = 0,
) -> PartnerCloseDate:  # fmt: skip
    """Open partner deals by their close date, by partner stage and by AE. Partner rows only, for anyone working in Partnerships."""
    if not actor.can("partner_workspace"):
        raise Forbidden("Partnerships isn't part of your role.")
    return await partner_close_date(session, period=period, offset=offset, today=today_in(zone(await analytics_settings(session)).key))
