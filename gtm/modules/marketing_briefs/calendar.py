"""The content calendar: briefs and planned assets on their due date, posted assets on the day they went live. Read-only; Marketing roles and admins."""
from __future__ import annotations

from datetime import date

from sqlalchemy import and_, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.marketing_assets.models import AssetRecord
from gtm.modules.marketing_assets.service import require_marketing
from gtm.modules.marketing_briefs.models import BriefRecord
from gtm.modules.marketing_briefs.schemas import MarketingCalendar, MarketingCalendarItem
from gtm.platform.auth import Actor
from gtm.platform.errors import Unprocessable

MAX_DAYS = 400


async def build(session: AsyncSession, actor: Actor, start: date, end: date) -> MarketingCalendar:
    require_marketing(actor)
    if end < start or (end - start).days > MAX_DAYS:
        raise Unprocessable("Ask for a window of at most 400 days, start before end.")
    posted = (await session.scalars(select(AssetRecord).where(AssetRecord.posted_at.is_not(None), AssetRecord.posted_at >= _at(start), AssetRecord.posted_at < _at(end, after=True)))).all()
    posted_ids = {a.id for a in (await session.scalars(select(AssetRecord).where(AssetRecord.posted_at.is_not(None)))).all()}
    briefs = (await session.execute(
        select(BriefRecord, AssetRecord).outerjoin(AssetRecord, AssetRecord.id == BriefRecord.asset_id)
        .where(and_(BriefRecord.due_on >= start, BriefRecord.due_on <= end, BriefRecord.status != "dropped")))).all()  # fmt: skip
    items = [
        MarketingCalendarItem(kind="posted_asset", on=a.posted_at.date(), title=a.title, program=a.program, channel=a.channel, status=a.status, owner_id=a.owner_id, asset_id=a.id, url=a.url)
        for a in posted
    ]
    for brief, asset in briefs:
        if brief.asset_id in posted_ids:
            continue  # shown once, as the posted asset
        items.append(MarketingCalendarItem(
            kind="planned_asset" if asset else "brief", on=brief.due_on, title=brief.title, program=brief.program, channel=brief.channel, status=brief.status,
            owner_id=brief.owner_id, brief_id=brief.id, asset_id=brief.asset_id, url=asset.url if asset else None,
        ))  # fmt: skip
    undated = len((await session.scalars(select(BriefRecord.id).where(BriefRecord.due_on.is_(None), BriefRecord.status.notin_(("dropped", "done"))))).all())
    items.sort(key=lambda i: (i.on, i.title))
    return MarketingCalendar(start=start, end=end, items=items, undated=undated)


def _at(day: date, after: bool = False):
    from datetime import UTC, datetime, timedelta

    return datetime(day.year, day.month, day.day, tzinfo=UTC) + (timedelta(days=1) if after else timedelta())
