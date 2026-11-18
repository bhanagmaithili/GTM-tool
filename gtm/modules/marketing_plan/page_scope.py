"""Which marketing assets a Control panel number is about: all of them, one channel's, or one asset (C1: the Pillar pages).

A tile's source_ref reads ``metric`` (every asset, as before) or ``metric@channel:Pillar pages`` / ``metric@asset:<asset key>``. A channel matches by its name WITHOUT a trailing count
("Pillar pages (5)" and "Pillar pages" are the same channel), lower case. Read only.
"""

from __future__ import annotations

import re
import uuid
from datetime import date, timedelta

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.marketing_assets.metrics_models import AssetMetric
from gtm.modules.marketing_assets.models import AssetRecord

REASON = "No Search Console numbers for these pages yet: register the pages as assets (Marketing > Assets) and the Google sync fills them every Tuesday."
GA4_REASON = "No GA4 numbers for these pages yet: register the pages as assets (Marketing > Assets) and the Google sync fills them every Tuesday."
GA4_METRICS = {"ga4_sessions": "sessions", "ga4_key_events": "key_events"}  # a tile's key -> the metric name the Google sync stores per page under source ga4


def channel_key(name: str | None) -> str:
    return re.sub(r"\s*\(\d+\)\s*$", "", (name or "").strip()).strip().lower()


def split_ref(ref: str | None) -> tuple[str, str | None, str | None]:
    """'nonbrand_clicks@channel:Pillar pages' is ('nonbrand_clicks', 'channel', 'Pillar pages'); a plain metric has no scope."""
    metric, _, scope = (ref or "").partition("@")
    kind, _, value = scope.partition(":")
    return metric.strip(), (kind.strip().lower() or None), (value.strip() or None)


async def scoped_assets(session: AsyncSession, kind: str | None, value: str | None) -> list[AssetRecord] | None:
    """The assets in scope, or None for no scope (every asset). An unknown scope kind is an empty list."""
    if kind is None:
        return None
    rows = (await session.scalars(select(AssetRecord))).all()
    if kind == "channel":
        wanted = channel_key(value)
        return [a for a in rows if wanted and channel_key(a.channel) == wanted]
    if kind == "asset":
        return [a for a in rows if value and a.asset_key == value]
    return []


async def latest_week(
    session: AsyncSession, metric: str, asset_ids: list[uuid.UUID], source: str | None = None
) -> date | None:
    """The newest Monday that has this metric for any of these assets."""
    query = select(func.max(AssetMetric.week_start)).where(
        AssetMetric.metric == metric, AssetMetric.asset_id.in_(asset_ids)
    )
    if source:
        query = query.where(AssetMetric.source == source)
    return await session.scalar(query)


def sunday(week_start: date) -> date:
    return week_start + timedelta(days=6)
