"""Data health for inbound leads (Demand gen mocks, "Data health"): of the leads that came in lately, how many carry the click ID and UTMs their channel should have. Read-only.

Only a paid channel is expected to send a click ID and UTMs, so every other channel shows "not applicable" instead of a miss. Test leads and sets-aside are left out; Marketing side only.
"""
from __future__ import annotations

from collections import defaultdict
from datetime import UTC, datetime, timedelta

from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.intake import channel
from gtm.modules.intake.attribution import CLICK_IDS
from gtm.modules.intake.models import InboundLeadRecord as Lead

DAYS = 7
NOT_PLACED = "Not placed"
UTMS = ("utm_source", "utm_medium", "utm_campaign")


class ChannelHealth(BaseModel):
    channel: str
    group: str
    leads: int
    without_click_id: int | None  # None = this channel does not send one
    without_utms: int | None  # None = this channel does not send them


class FixItem(BaseModel):
    title: str
    detail: str


class DataHealth(BaseModel):
    days: int
    since: datetime
    total: int
    channels: list[ChannelHealth]
    to_fix: list[FixItem]


def _paid(group: str) -> bool:
    return group == "Paid"


async def report(session: AsyncSession, *, now: datetime | None = None) -> DataHealth:
    since = (now or datetime.now(UTC)) - timedelta(days=DAYS)
    rows = (await session.execute(select(Lead.attribution, Lead.side).where(Lead.is_test.is_(False), Lead.status != "test", Lead.received_at >= since))).all()
    tally: dict[tuple[str, str], list[int]] = defaultdict(lambda: [0, 0, 0])  # leads, no click ID, no UTMs
    total = 0
    for attribution, side in rows:
        if side == "partnership":
            continue
        a = attribution or {}
        total += 1
        placed = {k: a[k] for k in channel.KEYS if a.get(k)} or channel.place(a)  # a lead from before placement existed is placed now, by the same rules
        key = (placed.get("touch_channel") or NOT_PLACED, placed.get("touch_group") or "")
        counts = tally[key]
        counts[0] += 1
        counts[1] += not any(a.get(k) for k in CLICK_IDS)
        counts[2] += not any(a.get(k) for k in UTMS)
    channels = [
        ChannelHealth(channel=name, group=group, leads=n, without_click_id=no_id if _paid(group) else None, without_utms=no_utm if _paid(group) else None)
        for (name, group), (n, no_id, no_utm) in sorted(tally.items(), key=lambda item: (not _paid(item[0][1]), -item[1][0], item[0][0]))
    ]
    fix: list[FixItem] = []
    for row in channels:
        if row.without_click_id:
            fix.append(FixItem(title=f"No click ID on {row.without_click_id} {row.channel} leads this week", detail="They cannot be sent back to the ad platform without one. Likely cause: the landing page drops the click ID on a redirect, or the form does not send it."))
        if row.without_utms:
            fix.append(FixItem(title=f"No UTMs on {row.without_utms} {row.channel} leads this week", detail="Their campaign cannot be named in reports. Check the ad's link carries utm_source, utm_medium and utm_campaign."))
    unplaced = next((r.leads for r in channels if r.channel == NOT_PLACED), 0)
    if unplaced:
        fix.append(FixItem(title=f"{unplaced} leads have no channel", detail="Nothing says where they came from (imports, hand-added leads, or a form that sent no source)."))
    return DataHealth(days=DAYS, since=since, total=total, channels=channels, to_fix=fix)
