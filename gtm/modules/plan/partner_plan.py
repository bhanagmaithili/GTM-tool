"""Plan for Partnerships (spec 46.9): the team target and how far the team is, with the deals behind the number. No per-person split until Rakesh says how."""
from __future__ import annotations

from datetime import date
from decimal import Decimal

from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.plan import partner_target


class CreditedDeal(BaseModel):
    deal_id: str
    name: str
    kind: str = Field(description="sourced or co_sell: a sales deal a partner brought in, closed won. partner_deal: a partner deal at Signed or later with a value.")
    partner: str | None
    stage: str
    arr: float
    on: date | None = Field(description="The day it closed won, or reached Signed.")


class PartnerPlan(BaseModel):
    target_arr: float
    target_deals: int
    period_start: date
    period_end: date
    attained_arr: float
    attained_deals: int
    pct_arr: float = Field(description="Attained ARR over the target, 0 to 1 and beyond.")
    pace_arr: float = Field(description="Where straight-line pace puts the team today.")
    on_pace: bool
    deals: list[CreditedDeal]
    how_we_count: str


HOW = (
    "Counts closed-won sales deals a partner sourced or co-sold, plus partner deals at Signed or later with a value. Influenced deals are shown in Analytics "
    "but don't count. ARR is first-year ACV, else the deal's value. One team number: no per-person target yet."
)


async def partner_plan(session: AsyncSession, today: date) -> PartnerPlan:
    items = await partner_target.credited(session)
    attained = sum((item.arr for item in items), Decimal(0))
    pace = (partner_target.TARGET_ARR * Decimal(str(round(partner_target.elapsed(today), 4)))).quantize(Decimal("1"))
    return PartnerPlan(
        target_arr=partner_target.TARGET_ARR, target_deals=partner_target.TARGET_DEALS, period_start=partner_target.PERIOD_START, period_end=partner_target.PERIOD_END,
        attained_arr=attained, attained_deals=len(items), pct_arr=float(attained / partner_target.TARGET_ARR), pace_arr=pace, on_pace=attained >= pace,
        deals=[CreditedDeal(deal_id=str(item.deal_id), name=item.name, kind=item.kind, partner=item.partner, stage=item.stage, arr=item.arr, on=item.on) for item in items], how_we_count=HOW,
    )  # fmt: skip
