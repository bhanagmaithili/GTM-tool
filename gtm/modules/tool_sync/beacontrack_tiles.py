"""The numbers the A. Be found tiles read (tile keys beacontrack_*), written by the BeaconTrack sync beside its aeo_* family, as of the week's Sunday.

beacontrack_prompts_mentioned: answers that name Beacon over the last 28 days (the stored weekly aeo_<engine>_mentions); beacontrack_mention_rate_<engine> / _all: mentioned out of prompts checked, in percent.
A number someone typed for the same key and day wins and is left alone.
"""
from __future__ import annotations

from datetime import datetime, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.marketing_plan import aeo_metrics
from gtm.modules.marketing_plan.metric_models import MetricValueRecord

RATE_ENGINES = ("chatgpt", "perplexity", "gemini", "claude", "google_ai_overviews", "copilot")
WINDOW_DAYS = 28


async def write(session: AsyncSession, block: list[dict[str, Any]], sunday: datetime) -> int:
    """Returns how many tile numbers were written (typed ones left alone are not counted)."""
    await session.flush()
    mentions = await session.scalar(
        select(func.coalesce(func.sum(MetricValueRecord.value), 0)).where(
            MetricValueRecord.metric_key.startswith("aeo_", autoescape=True), MetricValueRecord.metric_key.endswith("_mentions"),
            MetricValueRecord.as_of > sunday - timedelta(days=WINDOW_DAYS), MetricValueRecord.as_of <= sunday,
        )
    )
    numbers: dict[str, tuple[Decimal, str]] = {"beacontrack_prompts_mentioned": (Decimal(mentions or 0), "count")}
    seen = mentioned = 0
    for entry in block:
        checked, hit = int(entry.get("prompts_checked") or 0), int(entry.get("mentioned") or 0)
        seen, mentioned = seen + checked, mentioned + hit
        slug = aeo_metrics.engine_slug(entry.get("engine"))
        if slug in RATE_ENGINES and checked:
            numbers[f"beacontrack_mention_rate_{slug}"] = (Decimal(hit) / checked * 100, "percent")
    if seen:
        numbers["beacontrack_mention_rate_all"] = (Decimal(mentioned) / seen * 100, "percent")
    written = 0
    for key, (value, unit) in numbers.items():
        if await session.scalar(select(MetricValueRecord.id).where(MetricValueRecord.metric_key == key, MetricValueRecord.as_of == sunday, MetricValueRecord.source.not_in(aeo_metrics.OWN_SOURCES)).limit(1)):
            continue
        await session.execute(delete(MetricValueRecord).where(MetricValueRecord.metric_key == key, MetricValueRecord.as_of == sunday, MetricValueRecord.source == aeo_metrics.BEACONTRACK_SOURCE))
        session.add(MetricValueRecord(metric_key=key, value=round(value, 4), unit=unit, as_of=sunday, source=aeo_metrics.BEACONTRACK_SOURCE))
        written += 1
    await session.flush()
    return written
