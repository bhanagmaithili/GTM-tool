"""ads: the ad numbers the CRM holds, ``ads`` [{platform, campaign, spend, impressions, clicks, ctr, leads, period_from, period_to, currency}], one row per platform, campaign and currency, from the ad exports uploaded in the last 35 days.

There is no live ad card: "connected" means a CSV export was uploaded in the last 35 days. None: skipped with a plain reason. Spend is a decimal string, never summed across currencies. ``leads`` is the export's conversions/leads column.
"""
from __future__ import annotations

from datetime import timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.marketing_ads.models import AdExportRecord
from gtm.platform.types import utc_now_naive

DAYS = 35
CAP = 200


async def inputs(session: AsyncSession, subject: dict | None, event: dict | None) -> tuple[dict[str, Any], str | None]:
    since = utc_now_naive() - timedelta(days=DAYS)
    exports = [e for e in await session.scalars(select(AdExportRecord).order_by(AdExportRecord.created_at.desc())) if e.created_at.replace(tzinfo=None) >= since]
    groups: dict[tuple, dict[str, Any]] = {}
    for export in exports:
        for row in export.rows or []:
            key = (export.platform, row.get("campaign") or "", row.get("currency") or "unknown")
            g = groups.setdefault(key, {"spend": Decimal(0), "impressions": 0, "clicks": 0, "leads": 0, "from": None, "to": None})
            g["spend"] += Decimal(str(row.get("spend") or 0))
            for field, source in (("impressions", "impressions"), ("clicks", "clicks"), ("leads", "conversions")):
                g[field] += float(row.get(source) or 0)
            for edge, name, pick in (("from", "date", min), ("to", "date_end", max)):
                day = row.get(name) or row.get("date")
                if day:
                    g[edge] = pick(g[edge], day) if g[edge] else day
    if not groups:
        return {}, "No data yet: no ad export uploaded in the last 35 days (ad card not connected)."
    out = []
    for (platform, campaign, currency), g in list(groups.items())[:CAP]:
        impressions, clicks = int(g["impressions"]), int(g["clicks"])
        out.append({"platform": platform, "campaign": campaign, "spend": format(g["spend"], "f"), "impressions": impressions, "clicks": clicks, "ctr": round(clicks / impressions, 4) if impressions else 0.0,
                    "leads": int(g["leads"]), "period_from": g["from"], "period_to": g["to"], "currency": currency})
    return {"ads": out}, None
