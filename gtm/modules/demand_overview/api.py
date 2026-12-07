"""Demand gen Overview API: read-only for the Marketing workspace; the plan figures are a marketing admin's to change. Nothing here is sent, posted or changed in an ad platform."""
from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from fastapi import APIRouter, Query
from pydantic import BaseModel, Field

from gtm.modules.demand_overview import campaigns, service
from gtm.modules.lead_scoring import access
from gtm.modules.marketing_plan.access import MarketingAdmin
from gtm.platform.db import DbSession
from gtm.platform.errors import Unprocessable
from gtm.platform.types import utc_now_naive

router = APIRouter(prefix="/demand-overview", tags=["demand-overview"])


class Period(BaseModel):
    start: date
    end: date
    days: int


class Funnel(BaseModel):
    leads: int
    mqls: int
    sqls: int
    opportunities: int
    closed_won: int
    mql_accounts: int = Field(description="The accounts the MQL people belong to (shown beside them: 154 people, 57 accounts).")
    pipeline_usd: Decimal


class Targets(BaseModel):
    fiscal_year: str
    mqls: int
    pipeline_usd: int
    closed_won: int


class YearToDate(BaseModel):
    mqls: int
    pipeline_usd: Decimal
    closed_won: int
    since: date


class Member(BaseModel):
    channel: str
    count: int


class Slice(BaseModel):
    channel: str
    group: str
    count: int
    pct: float
    members: list[Member] = Field(default_factory=list, description="For Other: the small channels it holds.")


class Band(BaseModel):
    key: str
    label: str
    count: int


class ChannelRow(BaseModel):
    group: str
    channel: str
    leads: int
    mqls: int
    sqls: int
    opportunities: int
    closed_won: int
    pipeline_usd: Decimal
    won_usd: Decimal
    spend: Decimal | None = Field(None, description="US dollars; blank where the channel has no spend.")
    budget: Decimal | None = None
    cost_per_lead: Decimal | None = None
    cost_per_mql: Decimal | None = None
    cost_per_sql: Decimal | None = None


class Subtotal(BaseModel):
    leads: int
    mqls: int
    sqls: int
    opportunities: int
    closed_won: int
    pipeline_usd: Decimal
    won_usd: Decimal
    spend: Decimal | None = None
    cost_per_mql: Decimal | None = None


class Group(BaseModel):
    group: str
    rows: list[ChannelRow]
    subtotal: Subtotal


class Spend(BaseModel):
    total: Decimal | None
    cost_per_mql: Decimal | None = Field(description="Spend divided by the MQLs of the channels that have spend.")
    left_out_currencies: list[str]
    source: str
    as_of: datetime | None


class Handoff(BaseModel):
    lead_id: uuid.UUID
    name: str
    company: str | None
    channel: str | None
    band: str
    pushed: bool
    combined: int | None
    since: datetime | None
    assigned: bool


class Alert(BaseModel):
    key: str
    title: str
    count: int
    to: str


class Overview(BaseModel):
    period: Period
    funnel: Funnel
    targets: Targets
    fiscal_year: YearToDate
    split: dict[str, list[Slice]]
    bands: list[Band]
    groups: list[Group]
    spend: Spend
    handoff: list[Handoff]
    alerts: list[Alert]


class TargetsIn(BaseModel):
    fiscal_year: str = Field(pattern=r"^FY\d{2}-\d{2}$")
    mqls: int = Field(ge=0, le=1_000_000)
    pipeline_usd: int = Field(ge=0, le=10_000_000_000)
    closed_won: int = Field(ge=0, le=100_000)


@router.get("", response_model=Overview)
async def demand_overview(session: DbSession, _: access.MarketingReader, days: int = Query(30, description="7, 30 or 90"), band: Literal["hot", "ready_for_sdr"] | None = None) -> Overview:
    """The funnel, the MQL channel split, the bands, spend against budget and cost per MQL for the last 7, 30 or 90 days (India time). Reads only."""
    if days not in (7, 30, 90):
        raise Unprocessable("Pick 7, 30 or 90 days.")
    return Overview(**await service.build(session, utc_now_naive(), days, band))


@router.put("/targets", response_model=Targets)
async def put_targets(body: TargetsIn, session: DbSession, _: MarketingAdmin) -> Targets:
    """The plan figures the year is held against (marketing admins). The starting values are the FY26-27 plan of the Demand gen document."""
    out = await service.save_targets(session, body.model_dump())
    await session.commit()
    return Targets(**out)


class PlatformNumbers(BaseModel):
    impressions: int
    clicks: int
    spend: Decimal
    ctr: Decimal | None = Field(description="Clicks as a percentage of impressions.")
    cpc: Decimal | None = Field(description="Spend divided by clicks.")
    conversions: Decimal = Field(description="The platform's own count, in its own way and window.")
    conversion_rate: Decimal | None = Field(description="Platform conversions as a percentage of clicks.")
    cost_per_conversion: Decimal | None = None


class CrmNumbers(BaseModel):
    leads: int
    lead_rate: Decimal | None = Field(description="CRM leads as a percentage of clicks.")
    cost_per_lead: Decimal | None
    mqls: int
    cost_per_mql: Decimal | None
    sqls: int
    opportunities: int
    closed_won: int
    pipeline_usd: Decimal
    won_usd: Decimal


class AdOut(BaseModel):
    name: str
    platform: PlatformNumbers


class AdGroupOut(BaseModel):
    name: str | None
    platform: PlatformNumbers
    ads: list[AdOut]


class CampaignOut(BaseModel):
    channel: str
    campaign: str
    campaign_id: str | None
    platform: PlatformNumbers
    crm: CrmNumbers
    matched: bool = Field(description="Whether any CRM lead's utm_campaign matched this campaign's name or ID.")
    ad_groups: list[AdGroupOut]


class UnmatchedOut(BaseModel):
    channel: str
    utm_campaign: str | None
    has_export: bool
    leads: int
    mqls: int
    sqls: int
    opportunities: int
    closed_won: int
    pipeline_usd: Decimal


class CampaignTotals(BaseModel):
    platform: PlatformNumbers
    matched_leads: int
    unmatched_leads: int


class CampaignsOut(BaseModel):
    period: Period
    campaigns: list[CampaignOut]
    unmatched: list[UnmatchedOut]
    left_out_currencies: list[str]
    as_of: datetime | None
    totals: CampaignTotals


@router.get("/campaigns", response_model=CampaignsOut)
async def campaigns_and_spend(session: DbSession, _: access.MarketingReader, days: int = Query(30, description="7, 30 or 90")) -> CampaignsOut:
    """Each campaign (and its ad groups and ads) from the uploaded ad exports, with the CRM's leads, MQLs, SQLs and pipeline placed on it by utm_campaign. Reads only."""
    if days not in (7, 30, 90):
        raise Unprocessable("Pick 7, 30 or 90 days.")
    return CampaignsOut(**await campaigns.build(session, utc_now_naive(), days))
