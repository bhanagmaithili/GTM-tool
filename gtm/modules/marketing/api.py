from __future__ import annotations

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query

from gtm.modules.marketing import service
from gtm.modules.marketing.schemas import AttributionBy, MarketingAccount, MarketingAttribution, MarketingDeal, MarketingSummary, Step
from gtm.modules.marketing.vocabulary import PIPELINE_STAGES
from gtm.platform.auth import CurrentActor
from gtm.platform.db import DbSession
from gtm.platform.errors import Unprocessable
from gtm.platform.workspace import reads_sales_view

# Marketing reads Sales (W1): whatever workspace the page is in, these read the Sales rows, and nothing here writes.
router = APIRouter(prefix="/marketing", tags=["marketing"], dependencies=[Depends(reads_sales_view)])

Days = Annotated[int, Query(ge=0, le=3650, description="Leads added (or stages reached) in the last N days; 0 means all time.")]


@router.get("/summary", response_model=MarketingSummary)
async def get_marketing_summary(session: DbSession, _actor: CurrentActor, days: Days = 30) -> MarketingSummary:
    """The cohort funnel, hand-off, speed to first touch, channels and the pipeline marketing sourced."""
    return await service.summary(session, days)


@router.get("/attribution", response_model=MarketingAttribution)
async def get_marketing_attribution(
    session: DbSession, _actor: CurrentActor, days: Days = 30, by: Annotated[AttributionBy, Query(description="Which UTM field, or the asset, to group by.")] = "source"
) -> MarketingAttribution:
    """The cohort funnel by where leads came from (utm_source, utm_medium, utm_campaign or utm_content) or by the marketing asset they came through; leads without it read Not tracked."""
    return await service.attribution(session, days, by)


@router.get("/accounts", response_model=list[MarketingAccount])
async def list_marketing_accounts(
    session: DbSession,
    _actor: CurrentActor,
    days: Days = 30,
    reached: Step | None = None,
    missing: Annotated[Literal["touched", "demo_scheduled"] | None, Query(description="Still missing this step: the pickup and demo queues, oldest first.")] = None,
    channel: Annotated[str | None, Query(description='A stored channel value; "" for unspecified.')] = None,
    pickup: Annotated[Literal["unassigned"] | None, Query(description="Only leads with no SDR and no owner, oldest first (the list behind the daily unassigned notice).")] = None,
) -> list[MarketingAccount]:
    return await service.accounts(session, days, reached=reached, missing=missing, channel=channel, pickup=pickup)


@router.get("/deals", response_model=list[MarketingDeal])
async def list_marketing_deals(session: DbSession, _actor: CurrentActor, milestone: str, days: Days = 30) -> list[MarketingDeal]:
    """The marketing deals behind one pipeline tile."""
    if milestone not in {key for key, _ in PIPELINE_STAGES}:
        raise Unprocessable("Unknown stage.")
    return await service.pipeline_deals(session, days, milestone)
