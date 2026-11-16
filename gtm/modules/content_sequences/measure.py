"""S3 Measure, the read side: what a posted piece has earned so far, as a card. Pure read: nothing here writes, sends, posts or starts anything.

Per-piece numbers come from the asset metrics Marketing uploads (Search Console and LinkedIn per-page files, weekly entries), for the piece's asset, from the week it was posted.
The site totals (the Control panel's metric store) are shown beside them for context only: they are never presented as the piece's own number. A number nobody uploaded is
"No data yet", never a zero, and the card never says good or bad.
"""
from __future__ import annotations

import uuid
from collections import defaultdict
from datetime import date, datetime
from decimal import Decimal

from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.content.models import ContentPieceRecord as Piece
from gtm.modules.marketing_assets.metrics_models import AssetMetric
from gtm.modules.marketing_assets.metrics_parse import week_of
from gtm.modules.marketing_plan.metric_models import MetricValueRecord
from gtm.modules.marketing_plan.models import TileRecord
from gtm.platform.types import utc_now_naive

NO_DATA = "No data yet: upload this week's file on Assets."
LABELS = {"clicks": "Clicks", "impressions": "Impressions", "ctr": "Click-through rate", "position": "Average position", "reactions": "Reactions", "comments": "Comments", "shares": "Shares", "engagement_rate": "Engagement rate"}
SITE_LABELS = {
    "search_console_clicks": "Site clicks (Search Console)", "search_console_nonbrand_clicks": "Site non-brand clicks", "linkedin_company_impressions": "Company page impressions",
    "linkedin_founder_post_impressions": "Founder post impressions", "linkedin_inbound_messages": "Inbound messages from LinkedIn",
}  # fmt: skip
AVERAGED = ("ctr", "position", "engagement_rate")  # rates are averaged over the weeks, counts are added up
# family -> (source of the per-piece rows, the metrics shown, {metric: the site key it is compared with}, the site keys shown)
FAMILIES: dict[str, tuple[str, tuple[str, ...], dict[str, str], tuple[str, ...]]] = {
    "search": ("search_console", ("clicks", "impressions", "ctr", "position"), {"clicks": "search_console_clicks"}, ("search_console_clicks", "search_console_nonbrand_clicks")),
    "social": ("linkedin", ("impressions", "clicks", "reactions", "comments", "shares", "engagement_rate"), {"impressions": "linkedin_company_impressions"}, ("linkedin_company_impressions", "linkedin_inbound_messages")),
    "founder": ("linkedin", ("impressions", "clicks", "reactions", "comments", "shares", "engagement_rate"), {"impressions": "linkedin_founder_post_impressions"}, ("linkedin_founder_post_impressions", "linkedin_inbound_messages")),
}  # fmt: skip
KIND_FAMILY = {"article": "search", "page": "search", "comparison_page": "search", "case_study": "search", "post": "social", "newsletter": "social", "founder_post": "founder"}


class MeasureMetric(BaseModel):
    metric: str
    label: str
    value: Decimal | None = Field(None, description="Null = nothing uploaded for it. Never a zero standing in for missing data.")
    weeks: int = Field(0, description="How many uploaded weeks the value covers.")
    note: str | None = Field(None, description="'No data yet: ...' when there is no value.")


class MeasureSite(BaseModel):
    key: str
    label: str
    value: Decimal | None = None
    as_of: date | None = None
    source: str | None = None
    target: Decimal | None = Field(None, description="The Control panel tile's target for this number, when a tile with a target reads it; never invented.")
    piece_share: Decimal | None = Field(None, description="This piece's number as a percentage of the site total, where the two measure the same thing.")
    note: str | None = None


class MeasureCard(BaseModel):
    piece_id: uuid.UUID
    state: str = Field(description="not_posted | no_asset | not_measured | ready")
    message: str | None = None
    posted_at: datetime | None = None
    window_from: date | None = None
    window_to: date | None = None
    source: str | None = Field(None, description="Where the per-piece numbers come from.")
    metrics: list[MeasureMetric] = Field(default_factory=list)
    site: list[MeasureSite] = Field(default_factory=list)


def family_of(kind: str) -> str | None:
    return KIND_FAMILY.get(kind)


def _fold(metric: str, values: list[tuple[date, Decimal]]) -> Decimal:
    nums = [v for _, v in values]
    return (sum(nums) / len(nums)) if metric in AVERAGED else sum(nums)


async def _site(session: AsyncSession, keys: tuple[str, ...], mapped: dict[str, str], metrics: list[MeasureMetric]) -> list[MeasureSite]:
    """The newest stored site total per key, the matching tile's target, and (where the two measure the same thing) the piece's share of it."""
    by_key = {m.metric: m.value for m in metrics}
    out = []
    for key in keys:
        row = (await session.scalars(select(MetricValueRecord).where(MetricValueRecord.metric_key == key).order_by(MetricValueRecord.as_of.desc(), MetricValueRecord.created_at.desc()).limit(1))).first()
        target = await session.scalar(select(func.max(TileRecord.target)).where(TileRecord.source_ref == key, TileRecord.target.is_not(None)))
        mine = next((by_key.get(metric) for metric, site_key in mapped.items() if site_key == key), None)
        share = (mine * 100 / row.value).quantize(Decimal("0.1")) if row is not None and mine is not None and row.value > 0 else None
        out.append(MeasureSite(key=key, label=SITE_LABELS.get(key, key), value=row.value if row else None, as_of=row.as_of.date() if row else None, source=row.source if row else None, target=target, piece_share=share,
                               note=None if row else "No data yet: add this number in the Control panel."))  # fmt: skip
    return out


async def measure_card(session: AsyncSession, piece: Piece) -> MeasureCard:
    """The Measure card for one piece. Read only."""
    base = {"piece_id": piece.id, "posted_at": piece.posted_at}
    if piece.posted_at is None:
        return MeasureCard(state="not_posted", message="Measuring starts once it is posted.", **base)
    family = family_of(piece.kind)
    if family is None:
        return MeasureCard(state="not_measured", message="Numbers for this kind of piece are not uploaded to the CRM yet.", **base)
    if piece.asset_id is None:
        return MeasureCard(state="no_asset", message="This piece has no asset yet, so there is nothing to match numbers to. Mark it as posted with its address.", **base)
    source, wanted, mapped, site_keys = FAMILIES[family]
    start, today = week_of(piece.posted_at.date()), utc_now_naive().date()
    rows = (await session.scalars(select(AssetMetric).where(AssetMetric.asset_id == piece.asset_id, AssetMetric.author_id.is_(None), AssetMetric.source == source, AssetMetric.week_start >= start, AssetMetric.metric.in_(wanted)))).all()
    grouped: dict[str, list[tuple[date, Decimal]]] = defaultdict(list)
    for r in rows:
        grouped[r.metric].append((r.week_start, r.value))
    metrics = [
        MeasureMetric(metric=m, label=LABELS[m], value=_fold(m, grouped[m]), weeks=len(grouped[m])) if grouped.get(m) else MeasureMetric(metric=m, label=LABELS[m], note=NO_DATA)
        for m in wanted
    ]  # fmt: skip
    return MeasureCard(state="ready", window_from=start, window_to=today, source={"search_console": "Search Console upload", "linkedin": "LinkedIn upload"}[source], metrics=metrics, site=await _site(session, site_keys, mapped, metrics), **base)
