"""The ad exports people upload, read as one set of rows for a period. The same campaign and days uploaded twice (overlapping exports) count once: the newest upload wins. A row that covers a range of days (a LinkedIn export row is a whole period) is spread
evenly over those days, and only the days inside the period count, so a 30-day row is never charged to one day. Spend is US dollars only; another currency is left out and named, and a currency is never added to another."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.marketing_ads.models import AdExportRecord

SPEND_CHANNEL = {"linkedin": "LinkedIn Ads", "reddit": "Reddit Ads"}


@dataclass
class AdRow:
    platform: str
    channel: str
    campaign: str
    campaign_id: str | None
    ad_group: str | None
    ad: str | None
    spend: Decimal
    impressions: Decimal
    clicks: Decimal
    conversions: Decimal


async def ad_rows(session: AsyncSession, start: date, end: date) -> tuple[list[AdRow], list[str], Any]:
    """(rows inside the period, currencies left out, when the newest upload was made)."""
    newest = None
    latest: dict[tuple, tuple[AdExportRecord, dict[str, Any]]] = {}
    for export in (await session.scalars(select(AdExportRecord).order_by(AdExportRecord.created_at))).all():
        newest = max(newest, export.created_at) if newest else export.created_at
        if export.platform not in SPEND_CHANNEL:
            continue
        for row in export.rows or []:
            if not row.get("date") or not row.get("campaign"):
                continue
            key = (export.platform, row.get("campaign_id") or row["campaign"], row.get("ad_group"), row.get("ad"), row["date"], row.get("date_end"))
            latest[key] = (export, row)  # a later upload of the same days replaces the earlier one
    out: list[AdRow] = []
    skipped: set[str] = set()
    for export, row in latest.values():
        first = date.fromisoformat(row["date"])
        last = date.fromisoformat(row["date_end"]) if row.get("date_end") else first
        last = max(first, last)
        days = (last - first).days + 1
        inside = (min(last, end) - max(first, start)).days + 1
        if inside <= 0:
            continue
        if row.get("currency") != "USD":
            skipped.add(str(row.get("currency") or "unknown"))
            continue
        share = Decimal(inside) / Decimal(days)
        out.append(AdRow(
            platform=export.platform, channel=SPEND_CHANNEL[export.platform], campaign=str(row["campaign"]), campaign_id=str(row["campaign_id"]) if row.get("campaign_id") else None, ad_group=row.get("ad_group"), ad=row.get("ad"),
            spend=Decimal(str(row.get("spend") or 0)) * share, impressions=Decimal(str(row.get("impressions") or 0)) * share, clicks=Decimal(str(row.get("clicks") or 0)) * share, conversions=Decimal(str(row.get("conversions") or 0)) * share,
        ))  # fmt: skip
    return out, sorted(skipped), newest


def month_keys(start: date, days: int) -> set[str]:
    return {(start + timedelta(days=i)).strftime("%Y-%m") for i in range(days)}
