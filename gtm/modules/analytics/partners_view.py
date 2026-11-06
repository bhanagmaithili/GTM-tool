"""Partnerships analytics (spec 46.9): partners sourced and approved, first meetings, partners at each stage, pilots, signed, enabled, and the pipeline and
revenue partners brought in. It reads the partner workspace's rows and the sales deals a partner sourced, whichever workspace the page is opened from."""
from __future__ import annotations

from datetime import datetime, timedelta
from decimal import Decimal

from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts.models import AccountRecord
from gtm.modules.deals import stages as deal_stages
from gtm.modules.deals.models import DealRecord, StageHistoryRecord
from gtm.modules.plan import partner_target
from gtm.modules.sourcing.models import SourcingAccountRecord
from gtm.modules.sourcing.vocabulary import AGENCY_REVIEW, OPEN_STATUSES
from gtm.platform import workspace

MILESTONES = (
    ("first_meeting", "First meeting done", "p_first_meeting_done"),
    ("pilot_live", "Pilot live", "p_pilot_live"),
    ("signed", "Signed", "p_signed"),
    ("enabled", "Enabled", "p_enabled"),
    ("active", "Active", "p_active"),
)
_NOT_APPROVED = (*OPEN_STATUSES, AGENCY_REVIEW, "ignored")


class StageCount(BaseModel):
    stage: str
    label: str
    group: str
    deals: int
    value: float


class Milestone(BaseModel):
    key: str
    label: str
    reached: int = Field(description="Partner deals that reached it in the window.")
    now: int = Field(description="Partner deals at it today.")


class SourcedByPartner(BaseModel):
    partner: str
    sourced: int = 0
    influenced: int = 0
    co_sell: int = 0
    open_value: float = 0.0
    won_value: float = 0.0


class RoleTotals(BaseModel):
    role: str
    open_deals: int
    open_value: float
    won_deals: int
    won_value: float


class TargetProgress(BaseModel):
    target_arr: float
    target_deals: int
    period_start: str
    period_end: str
    attained_arr: float
    attained_deals: int
    pace_arr: float = Field(description="Where straight-line pace puts the team today.")


class PartnersAnswer(BaseModel):
    window_days: int
    sourced: int = Field(description="Partner accounts the research found in the window.")
    approved: int = Field(description="Of the accounts reviewed in the window, the ones approved.")
    stages: list[StageCount]
    milestones: list[Milestone]
    sales_deals_by_role: list[RoleTotals] = Field(description="Sales deals a partner sourced, influenced or co-sold, split by role.")
    by_partner: list[SourcedByPartner]
    target: TargetProgress


async def partners_view(session: AsyncSession, window_days: int, today: datetime) -> PartnersAnswer:
    since = today - timedelta(days=window_days)
    everywhere = workspace.ALL_WORKSPACES
    sourced = int(await session.scalar(select(func.count()).select_from(SourcingAccountRecord).where(SourcingAccountRecord.section == "partner", SourcingAccountRecord.is_test.is_(False), SourcingAccountRecord.created_at >= since)) or 0)
    approved = int(await session.scalar(
        select(func.count()).select_from(SourcingAccountRecord).where(SourcingAccountRecord.section == "partner", SourcingAccountRecord.is_test.is_(False), SourcingAccountRecord.reviewed_at >= since, SourcingAccountRecord.status.not_in(_NOT_APPROVED))
    ) or 0)  # fmt: skip

    pipeline = await deal_stages.load_for(session, workspace.PARTNER)
    rows = (await session.execute(
        select(DealRecord.stage, func.count(), func.coalesce(func.sum(func.coalesce(DealRecord.first_year_acv, DealRecord.value)), 0)).where(DealRecord.workspace == workspace.PARTNER, DealRecord.deleted_at.is_(None)).group_by(DealRecord.stage).execution_options(**everywhere)
    )).all()  # fmt: skip
    counted = {stage: (deals, Decimal(value)) for stage, deals, value in rows}
    stage_rows = [StageCount(stage=stage.id, label=stage.label, group=stage.group, deals=counted.get(stage.id, (0, Decimal(0)))[0], value=counted.get(stage.id, (0, Decimal(0)))[1]) for stage in pipeline.stages]
    # A partner deal sitting at a stage the partner pipeline doesn't have (one moved over from Sales, say) is shown rather than left out of the count.
    known = {stage.id for stage in pipeline.stages}
    stage_rows += [StageCount(stage=stage, label=stage.replace("_", " "), group="other", deals=deals, value=value) for stage, (deals, value) in sorted(counted.items()) if stage not in known]

    reached = dict((await session.execute(
        select(StageHistoryRecord.to_stage, func.count(func.distinct(StageHistoryRecord.deal_id))).join(DealRecord, DealRecord.id == StageHistoryRecord.deal_id)
        .where(DealRecord.workspace == workspace.PARTNER, StageHistoryRecord.changed_at >= since, StageHistoryRecord.to_stage.in_([stage for _, _, stage in MILESTONES])).group_by(StageHistoryRecord.to_stage).execution_options(**everywhere)
    )).tuples().all())  # fmt: skip
    milestones = [Milestone(key=key, label=label, reached=int(reached.get(stage, 0)), now=counted.get(stage, (0, 0))[0]) for key, label, stage in MILESTONES]

    sales = await deal_stages.load_for(session, workspace.SALES)
    closed = sales.closed_ids
    deals = (await session.execute(
        select(DealRecord, AccountRecord.name).join(AccountRecord, AccountRecord.id == DealRecord.source_partner_company_id)
        .where(DealRecord.workspace == workspace.SALES, DealRecord.deleted_at.is_(None), DealRecord.source_partner_company_id.is_not(None)).execution_options(**everywhere)
    )).all()  # fmt: skip
    roles: dict[str, RoleTotals] = {role: RoleTotals(role=role, open_deals=0, open_value=0.0, won_deals=0, won_value=0.0) for role in ("sourced", "influenced", "co_sell")}
    partners: dict[str, SourcedByPartner] = {}
    for deal, partner in deals:
        role = deal.partner_role if deal.partner_role in roles else "sourced"
        value = float(partner_target.arr_of(deal))
        entry = partners.setdefault(partner, SourcedByPartner(partner=partner))
        setattr(entry, role, getattr(entry, role) + 1)
        if deal.stage == partner_target.SALES_WON:
            roles[role].won_deals += 1
            roles[role].won_value += value
            entry.won_value += value
        elif deal.stage not in closed:
            roles[role].open_deals += 1
            roles[role].open_value += value
            entry.open_value += value

    items = await partner_target.credited(session)
    attained = sum((item.arr for item in items), Decimal(0))
    target = TargetProgress(
        target_arr=partner_target.TARGET_ARR, target_deals=partner_target.TARGET_DEALS, period_start=partner_target.PERIOD_START.isoformat(), period_end=partner_target.PERIOD_END.isoformat(),
        attained_arr=attained, attained_deals=len(items), pace_arr=(partner_target.TARGET_ARR * Decimal(str(round(partner_target.elapsed(today.date()), 4)))).quantize(Decimal("1")),
    )  # fmt: skip
    return PartnersAnswer(
        window_days=window_days, sourced=sourced, approved=approved, stages=stage_rows, milestones=milestones, sales_deals_by_role=list(roles.values()),
        by_partner=sorted(partners.values(), key=lambda entry: (-(entry.won_value + entry.open_value), entry.partner))[:15], target=target,
    )  # fmt: skip
