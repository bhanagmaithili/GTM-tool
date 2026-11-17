"""The Control panel's read endpoints. Marketing admins only (``MarketingAdmin``); nothing here writes."""
from __future__ import annotations

from fastapi import APIRouter, Query

from gtm.modules.marketing_plan import service, unassigned
from gtm.modules.marketing_plan.page_numbers_api import router as page_numbers_router
from gtm.modules.marketing_plan.access import MarketingAdmin
from gtm.modules.marketing_plan.audits_api import router as audits_router
from gtm.modules.marketing_plan.edit_api import router as edit_router
from gtm.modules.marketing_plan.guide_api import router as guide_router
from gtm.modules.marketing_plan.report_api import router as report_router
from gtm.modules.marketing_plan.sources_api import router as sources_router
from gtm.modules.marketing_plan.experiments_api import router as experiments_router
from gtm.modules.marketing_plan.metrics_api import router as metrics_router
from gtm.modules.marketing_plan.import_api import router as import_router
from gtm.modules.marketing_plan.review_numbers_api import router as review_numbers_router
from gtm.modules.marketing_plan.target_api import router as target_router
from gtm.modules.marketing_plan.schemas import PlanMotionPage, PlanOverview, PlanUnassigned, Period
from gtm.platform.db import DbSession
from gtm.platform.errors import NotFound

router = APIRouter(prefix="/marketing/control", tags=["marketing control panel"])
router.include_router(edit_router)
router.include_router(sources_router)
router.include_router(report_router)
router.include_router(guide_router)
router.include_router(experiments_router)
router.include_router(metrics_router)
router.include_router(audits_router)
router.include_router(import_router)
router.include_router(review_numbers_router)
router.include_router(target_router)
router.include_router(page_numbers_router)


@router.get("/overview", response_model=PlanOverview)
async def control_overview(session: DbSession, actor: MarketingAdmin, period: Period = Query("week", description="The period the counts follow.")) -> PlanOverview:
    """Where each motion stands, what needs approval or is overdue, every channel and the load by owner."""
    return await service.overview(session, period)


@router.get("/unassigned", response_model=list[PlanUnassigned])
async def control_unassigned(session: DbSession, actor: MarketingAdmin) -> list[PlanUnassigned]:
    """Items and channels whose owner or approver is a role nobody has been chosen for yet: the admin queue."""
    return await unassigned.queue(session)


@router.get("/motions/{key}", response_model=PlanMotionPage)
async def control_motion(key: str, session: DbSession, actor: MarketingAdmin, period: Period = Query("week")) -> PlanMotionPage:
    """One motion: its header, results tiles, channels and action items."""
    page = await service.motion_page(session, key, period)
    if page is None:
        raise NotFound("That motion isn't in the plan.")
    return page
