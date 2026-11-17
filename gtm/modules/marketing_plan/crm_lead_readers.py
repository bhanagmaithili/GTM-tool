"""CRM record readers that count leads through a lead source's "Counted by" rule (part c): leads in the window, and ad cost per lead.

The tile names its source in source_ref as ``<reader>:<lead source id>`` (the editor has a source picker). A source with no rule, or a rule that is a record, has no count, so
the tile shows no value and says why. Test leads and Partnerships leads are never counted. Read-only.
"""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.marketing_ads.models import AdExportRecord
from gtm.modules.marketing_plan.conversion import Lead, _match, _sales_side, _utc
from gtm.modules.marketing_plan.models import SourceRecord, TileRecord
from gtm.modules.marketing_plan.sources import read_key as parse_key
from gtm.platform.types import utc_now_naive

Result = tuple[Decimal, str, datetime] | None
DEFAULT_WINDOW = 30


async def _leads(session: AsyncSession, tile: TileRecord, source: SourceRecord) -> int | None:
    rule = parse_key(source.attribution_key)
    if rule is None:
        return None
    since = utc_now_naive() - timedelta(days=tile.window_days or DEFAULT_WINDOW)
    return int(await session.scalar(select(func.count()).select_from(Lead).where(Lead.received_at >= _utc(since), _sales_side(), _match(rule))) or 0)


async def leads_by_source(session: AsyncSession, tile: TileRecord, source: SourceRecord) -> Result:
    n = await _leads(session, tile, source)
    if n is None:
        return None
    return Decimal(n), f"CRM: leads through {source.source}, last {tile.window_days or DEFAULT_WINDOW} days (rule {source.attribution_key})", utc_now_naive()


def _platform(source: SourceRecord) -> str | None:
    """The ads platform a lead source's rule names, if it names one: channel linkedin_ads:* is LinkedIn, utm_source reddit is Reddit. No platform, no cost per lead."""
    rule = parse_key(source.attribution_key) or []
    for field, values in rule:
        if field == "channel" and any(v.startswith("linkedin_ads") for v in values):
            return "linkedin"
        if field == "utm_source" and len(values) == 1 and values[0] in ("linkedin", "reddit"):
            return values[0]
    return None


async def ads_cost_per_lead(session: AsyncSession, tile: TileRecord, source: SourceRecord) -> Result:
    """Spend of the source's platform, from exports that lie wholly inside the window, over the leads the source's rule counts in the same window; one currency."""
    platform = _platform(source)
    n = await _leads(session, tile, source)
    window = tile.window_days or DEFAULT_WINDOW
    if platform is None or not n:
        return None  # the source names no ads platform, has no rule, or has no leads: a cost per lead cannot be worked out
    since = (utc_now_naive() - timedelta(days=window)).date()
    totals: dict[str, Decimal] = {}
    for by_currency in (await session.scalars(select(AdExportRecord.totals["by_currency"]).where(AdExportRecord.platform == platform, AdExportRecord.period_from >= since))).all():
        for currency, b in (by_currency or {}).items():
            totals[currency] = totals.get(currency, Decimal(0)) + Decimal(str(b.get("spend", 0)))
    if len(totals) != 1:
        return None  # no export inside the window, or several currencies: never summed across currencies
    (currency, spend), = totals.items()
    return spend / n, f"CRM: {platform} ads spend ({currency}) from exports inside the last {window} days, over {n} leads through {source.source}", utc_now_naive()


SOURCE_READERS = {
    "leads_by_source": ("A lead source: leads in the window (by its Counted by rule)", leads_by_source),
    "ads_cost_per_lead": ("A lead source: ads spend per lead (one currency)", ads_cost_per_lead),
}


def split(ref: str | None) -> tuple[str, uuid.UUID | None]:
    name, _, arg = (ref or "").partition(":")
    try:
        return name, uuid.UUID(arg) if arg else None
    except ValueError:
        return name, None


async def choices(session: AsyncSession) -> list[dict]:
    rows = (await session.scalars(select(SourceRecord).order_by(SourceRecord.sort_order, SourceRecord.source))).all()
    return [{"id": s.id, "name": s.source, "rule": s.attribution_key} for s in rows]
