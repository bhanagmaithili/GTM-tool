"""Partnerships' pipeline by close date: the open partner deals whose close date falls in a week, month or quarter (or any date),
by partner stage and by AE. The partner twin of Sales analytics' Forecast tab, cut from partner-workspace deals only and from
the partner stage list (``p_*`` stages and their groups), never the Sales stage ids. There is no MEDDPICC category here: a partner
deal isn't qualified that way, so the figure is the open value by stage."""
from __future__ import annotations

import uuid
from collections import defaultdict
from datetime import date
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.analytics.forecast import bounds, title
from gtm.modules.analytics.vocabulary import is_test_deal
from gtm.modules.deals import stages as deal_stages
from gtm.modules.deals.models import DealRecord
from gtm.platform import workspace
from gtm.platform.identity import UserRecord

Period = Literal["week", "month", "quarter", "all"]
NO_AE = "No AE"


class CloseDateDeal(BaseModel):
    id: uuid.UUID
    name: str
    owner_id: uuid.UUID | None
    owner: str
    stage: str
    stage_label: str
    value: float = Field(description="The deal's first-year ACV where it has one, else its value; 0 when it has neither yet.")
    close_date: date


class CloseDateRow(BaseModel):
    key: str
    label: str
    color: str | None = None
    deals: int
    value: float


class CloseDateOwnerRow(CloseDateRow):
    stages: list[CloseDateRow] = Field(description="This AE's total split by partner stage, in pipeline order.")


class PartnerCloseDate(BaseModel):
    period: Period
    offset: int
    label: str
    start: date | None
    end: date | None = Field(description="The period's last day.")
    total: CloseDateRow
    by_stage: list[CloseDateRow] = Field(description="Every open partner stage, in pipeline order, even when nothing closes in it.")
    by_owner: list[CloseDateOwnerRow]
    deals: list[CloseDateDeal] = Field(description="Open partner deals whose close date falls in the period, soonest first.")
    overdue: list[CloseDateDeal] = Field(description="Open partner deals whose close date has passed.")
    undated: int = Field(description="Open partner deals with no close date.")


def _money(value: Decimal | float | None) -> float:
    return round(float(value or 0), 2)


async def partner_close_date(session: AsyncSession, *, period: Period, offset: int, today: date) -> PartnerCloseDate:
    pipeline = await deal_stages.load_for(session, workspace.PARTNER)
    open_stages = [stage for stage in pipeline.stages if stage.group == "active"]
    known = {stage.id: stage for stage in open_stages}
    rows = (await session.execute(
        select(DealRecord, UserRecord.name).outerjoin(UserRecord, UserRecord.id == DealRecord.assigned_to_id)
        .where(DealRecord.workspace == workspace.PARTNER, DealRecord.deleted_at.is_(None), DealRecord.stage.in_(list(known)), DealRecord.pipeline_type == "deal")
        .execution_options(**workspace.ALL_WORKSPACES)
    )).all()  # fmt: skip
    span = bounds(period, offset, today)
    everyone = [(deal, name) for deal, name in rows if not is_test_deal(deal.name)]

    def line(deal: DealRecord, owner: str | None) -> CloseDateDeal:
        return CloseDateDeal(
            id=deal.id, name=deal.name, owner_id=deal.assigned_to_id, owner=owner or NO_AE, stage=deal.stage, stage_label=known[deal.stage].label,
            value=_money(deal.first_year_acv or deal.value), close_date=deal.close_date,
        )  # fmt: skip

    dated = [line(deal, name) for deal, name in everyone if deal.close_date]
    closing = sorted((d for d in dated if span is None or span[0] <= d.close_date < span[1]), key=lambda d: (d.close_date, -d.value, d.name))
    by_stage: dict[str, list[CloseDateDeal]] = defaultdict(list)
    by_owner: dict[str, list[CloseDateDeal]] = defaultdict(list)
    for deal in closing:
        by_stage[deal.stage].append(deal)
        by_owner[str(deal.owner_id or "")].append(deal)

    def row(key: str, label: str, items: list[CloseDateDeal], color: str | None = None) -> CloseDateRow:
        return CloseDateRow(key=key, label=label, color=color, deals=len(items), value=_money(sum(d.value for d in items)))

    order = [stage.id for stage in open_stages]
    owners = []
    for key, items in by_owner.items():
        split = [row(stage, known[stage].label, [d for d in items if d.stage == stage], known[stage].color) for stage in order if any(d.stage == stage for d in items)]
        owners.append(CloseDateOwnerRow(**row(key, items[0].owner, items).model_dump(), stages=split))
    return PartnerCloseDate(
        period=period, offset=offset, label=title(period, span), start=span[0] if span else None, end=date.fromordinal(span[1].toordinal() - 1) if span else None,
        total=row("total", "All", closing), by_stage=[row(stage.id, stage.label, by_stage.get(stage.id, []), stage.color) for stage in open_stages],
        by_owner=sorted(owners, key=lambda r: (-r.value, r.label)), deals=closing,
        overdue=sorted((d for d in dated if d.close_date < today), key=lambda d: d.close_date), undated=sum(1 for deal, _ in everyone if not deal.close_date),
    )  # fmt: skip
