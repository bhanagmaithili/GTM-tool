"""Per-motion reports and the Friday summary: marketing admins only; read on the page, nothing is sent."""
from __future__ import annotations

from fastapi import APIRouter, Query

from gtm.modules.marketing_plan import edit, report
from gtm.modules.marketing_plan.access import MarketingAdmin
from gtm.modules.marketing_plan.report_schemas import FridaySummary, MotionSummary, ReportChange, ReportConfig
from gtm.modules.marketing_plan.schemas import Period
from gtm.platform.db import DbSession

router = APIRouter()


@router.get("/motions/{key}/report", response_model=ReportConfig)
async def control_report_config(key: str, session: DbSession, actor: MarketingAdmin) -> ReportConfig:
    """What this motion's report holds and who it is for."""
    return await report.config(session, await edit.motion_of(session, key))


@router.put("/motions/{key}/report", response_model=ReportConfig)
async def control_change_report(key: str, body: ReportChange, session: DbSession, actor: MarketingAdmin) -> ReportConfig:
    """Choose the parts of the report and its recipients. Recorded in the trail and the Review log. Nothing is sent."""
    out = await report.change(session, await edit.motion_of(session, key), actor.user_id, body)
    await session.commit()
    return out


@router.get("/motions/{key}/report/preview", response_model=MotionSummary)
async def control_report_preview(key: str, session: DbSession, actor: MarketingAdmin, period: Period = Query("week")) -> MotionSummary:
    """The report as it reads now for the period."""
    return (await report.summary(session, period, (await edit.motion_of(session, key)).key)).motions[0]


@router.get("/friday-summary", response_model=FridaySummary)
async def control_friday_summary(session: DbSession, actor: MarketingAdmin, period: Period = Query("week")) -> FridaySummary:
    """Raghav's Friday review: for each motion, done, due and overdue by owner, what waits for approval, what is more than 7 days late, and the verdict status."""
    return await report.summary(session, period)
