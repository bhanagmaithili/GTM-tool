"""Referrals by listing (A10-4): leads and website sessions per directory listing. Read-only; the Control panel reads ``read`` (or GET /marketing/directories/referrals).

Leads: inbound leads whose utm_source is the directory source and whose utm_content is the listing's asset key (the tracked link's own values). Sessions: the asset metric 'sessions' of the
listing's asset in the same weeks (from the metric store). Nothing is written.
"""
from __future__ import annotations

from datetime import UTC, date, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.directories.models import DirectoryListingRecord as Listing
from gtm.modules.directories.schemas import DirectoryReferral, DirectoryReferrals
from gtm.modules.intake.models import InboundLeadRecord as Lead
from gtm.modules.marketing_assets.metrics_models import AssetMetric
from gtm.modules.marketing_assets.models import AssetRecord
from gtm.platform.types import utc_now_naive

SOURCE, MEDIUM, CAMPAIGN = "directory", "listing", "partner-directories"  # the utm values every listing's tracked link carries
SESSIONS = "sessions"


async def read(session: AsyncSession, days: int = 30, today: date | None = None) -> DirectoryReferrals:
    until = today or utc_now_naive().date()
    since = until - timedelta(days=days)
    start, end = datetime.combine(since, datetime.min.time(), UTC), datetime.combine(until + timedelta(days=1), datetime.min.time(), UTC)
    content = Lead.attribution["utm_content"].astext
    lead_rows = (await session.execute(
        select(content, func.count()).where(Lead.received_at >= start, Lead.received_at < end, Lead.attribution["utm_source"].astext == SOURCE).group_by(content))).all()  # fmt: skip
    leads = {(c or ""): n for c, n in lead_rows}
    rows = (await session.execute(
        select(Listing, AssetRecord).outerjoin(AssetRecord, AssetRecord.id == Listing.asset_id).where(Listing.archived.is_(False)).order_by(Listing.name))).all()  # fmt: skip
    sessions = {a: v for a, v in (await session.execute(
        select(AssetMetric.asset_id, func.sum(AssetMetric.value)).where(AssetMetric.metric == SESSIONS, AssetMetric.week_start >= since - timedelta(days=6), AssetMetric.week_start <= until)
        .group_by(AssetMetric.asset_id))).all()}  # fmt: skip
    items, known = [], set()
    for listing, asset in rows:
        key = asset.utm_content or asset.asset_key if asset else None
        known.add(key)
        items.append(DirectoryReferral(listing_id=listing.id, name=listing.name, status=listing.status, utm_content=key, leads=leads.get(key or "", 0),
                                       sessions=int(sessions[asset.id]) if asset and asset.id in sessions else None))  # fmt: skip
    other = sum(n for c, n in leads.items() if c not in known)
    return DirectoryReferrals(since=since, until=until, items=items, total_leads=sum(i.leads for i in items), total_sessions=sum(i.sessions or 0 for i in items), other_leads=other)
