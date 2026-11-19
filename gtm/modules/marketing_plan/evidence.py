"""What the Standard's publish, status and measure points read for a channel: the pages that went to a tool, and the per-page numbers the Google sync wrote. Read-only.

Publish and status read two places a page can go through: the website Studio Publisher (the piece's own publish_state / publish_checked_at) and the tool publishes of a tool slot such as Framer
(content_tool_publishes, slot marketing.framer_publish). A tool table or slot that is not there is "nothing built", never an error. One pass for every channel.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta

from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.content import publish
from gtm.modules.content.models import ContentPieceRecord
from gtm.modules.google_sync.sync import SYNC_NOTE
from gtm.modules.marketing_assets.metrics_models import AssetMetric
from gtm.modules.marketing_assets.models import AssetRecord
from gtm.modules.content.tool_publish_framer_channels import FRAMER_SLOTS  # every Framer channel's slot, not one key
from gtm.modules.marketing_plan import gates
from gtm.platform.types import utc_now_naive

STAGED_CHECK_DAYS, LIVE_CHECK_DAYS, MEASURE_DAYS = 3, 30, 30  # the hourly job keeps a staged page's check fresh; a live page's last check is the one that found it live
GOOGLE_SOURCES = ("search_console", "ga4")


@dataclass
class Page:
    state: str  # none, ready, publishing, staged, edited, live, failed, removed
    checked_at: datetime | None
    url: str | None
    by_person: bool = False  # a person clicked (the tool slot's Post) or marked it live


@dataclass
class Evidence:
    pages: dict[tuple, list[Page]] = field(default_factory=dict)
    slot_on: bool = False


def plain(name: str | None) -> str:
    """A channel's name without a trailing count: 'Pillar pages (5)' and 'pillar pages' are one channel."""
    return re.sub(r"\s*\(\d+[^)]*\)\s*$", "", (name or "").strip()).lower()


async def pages(session: AsyncSession, key_of) -> Evidence:
    out = Evidence(slot_on=await publish.slot_on(session))
    for prog, name, state, checked, live_url, staging in (await session.execute(select(
            ContentPieceRecord.program, ContentPieceRecord.channel, ContentPieceRecord.publish_state, ContentPieceRecord.publish_checked_at,
            ContentPieceRecord.live_url, ContentPieceRecord.staging_url).where(ContentPieceRecord.kind.in_(publish.KINDS), ContentPieceRecord.publish_state != "none"))).all():
        out.pages.setdefault(key_of(prog, name), []).append(Page(state, checked, live_url or staging, by_person=state == "live"))
    if await gates._has(session, "content_tool_publishes") and await gates._has(session, "content_publish_slots"):
        out.slot_on = out.slot_on or bool(await session.scalar(text("SELECT bool_or(enabled) FROM content_publish_slots WHERE key = ANY(:ks)"), {"ks": list(FRAMER_SLOTS)}))
        for prog, name, state, checked, url, acted in (await session.execute(text(
                "SELECT p.program, p.channel, t.state, t.checked_at, t.url, t.acted_by_id FROM content_tool_publishes t JOIN content_pieces p ON p.id = t.piece_id "
                "WHERE t.slot = ANY(:ks) AND p.kind = ANY(:kinds) AND t.state <> 'none'"), {"ks": list(FRAMER_SLOTS), "kinds": list(publish.KINDS)})).all():
            out.pages.setdefault(key_of(prog, name), []).append(Page(state, checked, url, by_person=acted is not None or state == "live"))
    return out


async def measured(session: AsyncSession) -> dict[str, tuple[int, date, datetime | None]]:
    """Per plain channel name: how many assets have a number the Google sync wrote in the last 30 days, and the latest week. Only sync rows (note, no upload, no typist) count as synced."""
    since = utc_now_naive().date() - timedelta(days=MEASURE_DAYS)
    rows = (await session.execute(select(AssetRecord.channel, func.count(func.distinct(AssetMetric.asset_id)), func.max(AssetMetric.week_start), func.max(AssetMetric.created_at)).join(
        AssetRecord, AssetRecord.id == AssetMetric.asset_id).where(
        AssetMetric.source.in_(GOOGLE_SOURCES), AssetMetric.week_start >= since, AssetMetric.upload_id.is_(None), AssetMetric.created_by_id.is_(None),
        AssetMetric.note == SYNC_NOTE, AssetRecord.channel.is_not(None)).group_by(AssetRecord.channel))).all()
    out: dict[str, tuple[int, date, datetime | None]] = {}
    for channel, n, last, written in rows:  # (assets, latest week start, when the sync wrote the newest of them)
        have = out.get(plain(channel))
        out[plain(channel)] = (n + (have[0] if have else 0), max(last, have[1]) if have else last, max([w for w in (written, have[2] if have else None) if w], default=None))
    return out
