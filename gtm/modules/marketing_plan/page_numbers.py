"""The pages of one channel with their latest synced Search Console week (C1: the Pillar pages row). Read only; names start with PlanPage so they stay unique in the OpenAPI document."""

from __future__ import annotations

import uuid
from datetime import date

from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.marketing_assets.metrics_models import AssetMetric
from gtm.modules.marketing_plan import page_scope
from gtm.modules.marketing_plan.models import ChannelRecord
from gtm.platform.errors import NotFound

METRICS = ("nonbrand_clicks", "nonbrand_impressions", "clicks", "position")


class PlanPageRow(BaseModel):
    asset_id: uuid.UUID
    title: str
    url: str | None
    nonbrand_clicks: float | None = Field(
        description="Clicks from queries without the brand terms. 0 is a real zero; null means no synced number for the page that week."
    )
    nonbrand_impressions: float | None
    clicks: float | None = Field(description="All clicks, brand included.")
    position: float | None = Field(description="Average position over all queries.")
    ga4_sessions: float | None = Field(None, description="GA4 sessions that landed on the page in the latest GA4 week (ga4_week_start). null means no synced GA4 number for it.")
    ga4_key_events: float | None = Field(None, description="GA4 key events on the page in that week.")


class PlanPageNumbers(BaseModel):
    channel: str
    week_start: date | None = Field(description="The Monday of the latest synced week; null when none yet.")
    as_of: date | None = Field(description="That week's Sunday.")
    total_nonbrand_clicks: float | None
    pages: list[PlanPageRow]
    reason: str | None = Field(
        description="Why there is nothing to show, in words (no pages registered, or no sync yet)."
    )
    ga4_week_start: date | None = Field(None, description="The Monday of the latest synced GA4 week; null when none yet.")
    total_ga4_sessions: float | None = Field(None, description="GA4 sessions summed over the pages for that week; null (never 0) when no GA4 week is synced yet.")
    ga4_reason: str | None = Field(None, description="Why there are no GA4 numbers, in words.")


async def _search_console(session: AsyncSession, channel_name: str) -> PlanPageNumbers:
    assets = await page_scope.scoped_assets(session, "channel", channel_name) or []
    if not assets:
        return PlanPageNumbers(
            channel=channel_name,
            week_start=None,
            as_of=None,
            total_nonbrand_clicks=None,
            pages=[],
            reason=page_scope.REASON,
        )
    ids = [a.id for a in assets]
    week = await page_scope.latest_week(session, "nonbrand_clicks", ids)
    if week is None:
        pages = [
            PlanPageRow(
                asset_id=a.id,
                title=a.title,
                url=a.url,
                nonbrand_clicks=None,
                nonbrand_impressions=None,
                clicks=None,
                position=None,
            )
            for a in assets
        ]
        return PlanPageNumbers(
            channel=channel_name,
            week_start=None,
            as_of=None,
            total_nonbrand_clicks=None,
            pages=pages,
            reason=page_scope.REASON,
        )
    rows = (
        await session.execute(
            select(AssetMetric.asset_id, AssetMetric.metric, AssetMetric.value).where(
                AssetMetric.asset_id.in_(ids), AssetMetric.week_start == week, AssetMetric.metric.in_(METRICS)
            )
        )
    ).all()
    by_asset: dict[uuid.UUID, dict[str, float]] = {}
    for asset_id, metric, value in rows:
        by_asset.setdefault(asset_id, {})[metric] = float(value)
    pages = [
        PlanPageRow(asset_id=a.id, title=a.title, url=a.url, **{m: by_asset.get(a.id, {}).get(m) for m in METRICS})
        for a in sorted(assets, key=lambda a: -by_asset.get(a.id, {}).get("nonbrand_clicks", -1.0))
    ]
    total = sum(p.nonbrand_clicks or 0.0 for p in pages)
    return PlanPageNumbers(
        channel=channel_name,
        week_start=week,
        as_of=page_scope.sunday(week),
        total_nonbrand_clicks=total,
        pages=pages,
        reason=None,
    )


async def for_channel(session: AsyncSession, channel_name: str) -> PlanPageNumbers:
    """The channel's pages with the latest synced Search Console week and, beside it, the latest GA4 week (additive: nothing above is renamed)."""
    out = await _search_console(session, channel_name)
    if not out.pages:
        out.ga4_reason = page_scope.GA4_REASON
        return out
    ids = [p.asset_id for p in out.pages]
    week = await page_scope.latest_week(session, "sessions", ids, "ga4")
    if week is None:
        out.ga4_reason = page_scope.GA4_REASON
        return out
    rows = (await session.execute(select(AssetMetric.asset_id, AssetMetric.metric, AssetMetric.value).where(AssetMetric.asset_id.in_(ids), AssetMetric.week_start == week, AssetMetric.source == "ga4", AssetMetric.metric.in_(("sessions", "key_events"))))).all()
    by: dict[uuid.UUID, dict[str, float]] = {}
    for asset_id, metric, value in rows:
        by.setdefault(asset_id, {})[metric] = float(value)
    for p in out.pages:
        p.ga4_sessions, p.ga4_key_events = by.get(p.asset_id, {}).get("sessions"), by.get(p.asset_id, {}).get("key_events")
    out.ga4_week_start, out.total_ga4_sessions = week, sum(p.ga4_sessions or 0.0 for p in out.pages)
    return out


async def for_channel_id(session: AsyncSession, channel_id: uuid.UUID) -> PlanPageNumbers:
    channel = await session.get(ChannelRecord, channel_id)
    if channel is None:
        raise NotFound("That channel isn't in the plan.")
    return await for_channel(session, channel.name)
