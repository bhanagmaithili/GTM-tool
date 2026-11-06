"""The Partnerships team target (spec 46.9, Rakesh's answer e, 3 Nov): the playbook's $1.18M new ARR from 32 deals, Nov 2026 to Jul 2027, one number for the team.

What counts toward it: closed-won sales deals a partner sourced or co-sold (``partner_role`` sourced or co_sell; influenced is shown, not counted), plus partner
deals at Signed or later with a value. ARR is the deal's first-year ACV, else its value. No per-person split until Rakesh says how to track it.
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts.models import AccountRecord
from gtm.modules.deals.models import DealRecord, StageHistoryRecord
from gtm.platform import workspace

TARGET_ARR = Decimal("1180000")
TARGET_DEALS = 32
PERIOD_START = date(2026, 11, 1)
PERIOD_END = date(2027, 7, 31)
SALES_WON = "closed_won"
SIGNED_OR_LATER = ("p_signed", "p_enabled", "p_active")
COUNTED_ROLES = ("sourced", "co_sell")


@dataclass(frozen=True)
class Credited:
    deal_id: uuid.UUID
    name: str
    kind: str  # sourced | co_sell | partner_deal
    partner: str | None
    stage: str
    arr: Decimal
    on: date | None


def arr_of(deal: DealRecord) -> Decimal:
    return Decimal(deal.first_year_acv or deal.value or 0)


def elapsed(today: date) -> float:
    """How far through the period today is, 0 to 1: the straight-line pace."""
    total = (PERIOD_END - PERIOD_START).days + 1
    return min(max((today - PERIOD_START).days + 1, 0) / total, 1.0)


async def credited(session: AsyncSession, start: date = PERIOD_START, end: date = PERIOD_END) -> list[Credited]:
    """Every deal that counts toward the target, with the day it counts from, inside [start, end]."""
    everywhere = workspace.ALL_WORKSPACES
    names: dict[uuid.UUID, str] = {}
    out: list[Credited] = []
    won = (await session.scalars(
        select(DealRecord).where(DealRecord.workspace == workspace.SALES, DealRecord.stage == SALES_WON, DealRecord.deleted_at.is_(None), DealRecord.source_partner_company_id.is_not(None), DealRecord.partner_role.in_(COUNTED_ROLES))
        .execution_options(**everywhere)
    )).all()  # fmt: skip
    signed = (await session.scalars(
        select(DealRecord).where(DealRecord.workspace == workspace.PARTNER, DealRecord.stage.in_(SIGNED_OR_LATER), DealRecord.deleted_at.is_(None)).execution_options(**everywhere)
    )).all()  # fmt: skip
    reached = dict((await session.execute(
        select(StageHistoryRecord.deal_id, func.min(StageHistoryRecord.changed_at)).where(StageHistoryRecord.deal_id.in_([deal.id for deal in signed]), StageHistoryRecord.to_stage.in_(SIGNED_OR_LATER)).group_by(StageHistoryRecord.deal_id)
    )).tuples().all()) if signed else {}  # fmt: skip
    partner_ids = {deal.source_partner_company_id for deal in won if deal.source_partner_company_id}
    if partner_ids:
        names = dict((await session.execute(select(AccountRecord.id, AccountRecord.name).where(AccountRecord.id.in_(partner_ids)))).tuples().all())
    for deal in won:
        day = deal.close_date or (deal.stage_entered_at.date() if deal.stage_entered_at else None)
        if day is not None and start <= day <= end:
            out.append(Credited(deal.id, deal.name, deal.partner_role or "sourced", names.get(deal.source_partner_company_id), deal.stage, arr_of(deal), day))
    for deal in signed:
        if arr_of(deal) <= 0:
            continue  # a signed partner deal counts once it has a value
        when: datetime | None = reached.get(deal.id) or deal.stage_entered_at
        day = when.date() if when else None
        if day is not None and start <= day <= end:
            out.append(Credited(deal.id, deal.name, "partner_deal", None, deal.stage, arr_of(deal), day))
    return sorted(out, key=lambda item: (item.on or start, item.name))
