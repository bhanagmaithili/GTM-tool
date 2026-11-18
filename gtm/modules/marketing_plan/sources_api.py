"""Section 4 endpoints: the lead sources with their counts and the funnel; add, change and remove a source. Marketing admins only."""
from __future__ import annotations

import uuid

from fastapi import APIRouter, Query, Response

from gtm.modules.marketing_plan import conversion, edit, period as period_mod, sources
from gtm.modules.marketing_plan.access import MarketingAdmin
from gtm.modules.marketing_plan.models import MotionRecord, SourceRecord
from gtm.modules.marketing_plan.schemas import Period
from gtm.modules.marketing_plan.sources import FIXED_VALUES
from gtm.modules.marketing_plan.vocabulary import KEY_FIELDS
from gtm.modules.marketing_plan.sources_schemas import PlanConversion, PlanSourceRow, SourceBody, SourceChange
from gtm.platform.db import DbSession
from gtm.platform.types import utc_now_naive

router = APIRouter(tags=["marketing control panel"])


def _row(s: SourceRecord, leads: int | None) -> PlanSourceRow:
    return PlanSourceRow(id=s.id, source=s.source, capture_method=s.capture_method, reaches_crm=s.reaches_crm, attribution_key=s.attribution_key, note=s.note, leads=leads,
                         counted_from=conversion.records_of(s))


async def _page(session, motion: MotionRecord, period: str) -> PlanConversion:
    start, end = period_mod.bounds(period, utc_now_naive().date())
    rows = await conversion.source_rows(session, motion)
    found = await conversion.counts(session, rows, start, end)
    return PlanConversion(rule_fields=list(KEY_FIELDS), rule_values={k: list(v) for k, v in FIXED_VALUES.items()}, period_label=period_mod.label(period, start, end), sources=[_row(s, found[s.id]) for s in rows],
                          funnel=await conversion.funnel(session, motion, rows, start, end), unmapped=sum(1 for s in rows if not s.attribution_key and conversion.records_of(s) is None))


@router.get("/motions/{key}/conversion", response_model=PlanConversion)
async def control_conversion(key: str, session: DbSession, actor: MarketingAdmin, period: Period = Query("week")) -> PlanConversion:
    """Where this motion's leads come from, how many arrived in the period, and the funnel behind them."""
    return await _page(session, await edit.motion_of(session, key), period)


@router.post("/motions/{key}/sources", response_model=PlanSourceRow, status_code=201)
async def control_add_source(key: str, body: SourceBody, session: DbSession, actor: MarketingAdmin) -> PlanSourceRow:
    motion = await edit.motion_of(session, key)
    row = await sources.add(session, motion, actor.user_id, body.model_dump())
    await session.commit()
    return _row(row, None)


@router.patch("/sources/{source_id}", response_model=PlanSourceRow)
async def control_change_source(source_id: uuid.UUID, body: SourceChange, session: DbSession, actor: MarketingAdmin) -> PlanSourceRow:
    """Change a lead source or map it to the lead fields. Only the fields sent change."""
    motion, row = await sources.one(session, source_id)
    await sources.change(session, motion, row, actor.user_id, body.model_dump(exclude_unset=True))
    await session.commit()
    return _row(row, None)


@router.delete("/sources/{source_id}", status_code=204)
async def control_remove_source(source_id: uuid.UUID, session: DbSession, actor: MarketingAdmin) -> Response:
    motion, row = await sources.one(session, source_id)
    await sources.remove(session, motion, row, actor.user_id)
    await session.commit()
    return Response(status_code=204)
