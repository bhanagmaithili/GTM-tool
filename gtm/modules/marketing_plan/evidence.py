"""What the Standard's publish, status and measure points read for a channel: the pages that went to a tool, and the per-page numbers the Google sync wrote. Read-only.

Publish and status read two places a page can go through: the website Studio Publisher (the piece's own publish_state / publish_checked_at) and the tool publishes of a tool slot such as Framer
(content_tool_publishes, slot marketing.framer_publish). A tool table or slot that is not there is "nothing built", never an error. One pass for every channel.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta

from sqlalchemy import func, or_, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.content import publish, queues
from gtm.modules.content.models import ContentPieceRecord
from gtm.modules.google_sync.sync import SYNC_NOTE
from gtm.modules.marketing_assets.metrics_models import AssetMetric
from gtm.modules.marketing_assets.models import AssetRecord
from gtm.modules.content.tool_publish_framer_channels import FRAMER_SLOTS  # every Framer channel's slot, not one key
from gtm.modules.marketing_plan import gates
from gtm.platform.types import utc_now_naive

STAGED_CHECK_DAYS, LIVE_CHECK_DAYS, MEASURE_DAYS = 3, 30, 30  # the hourly job keeps a staged page's check fresh; a live page's last check is the one that found it live
GOOGLE_SOURCES = ("search_console", "ga4")
PUBLISH_LOOKBACK_DAYS = 400  # a live page nobody has touched or checked for longer no longer says anything about this period; every row that is not live is always read


@dataclass
class Page:
    state: str  # none, ready, publishing, staged, edited, live, failed, removed
    checked_at: datetime | None
    url: str | None
    by_person: bool = False  # a person clicked (the tool slot's Post) or marked it live
    slot: str | None = None  # the publish slot that holds it (None: the Studio Publisher's own piece columns)
    kind: str | None = None


@dataclass
class Evidence:
    pages: dict[tuple, list[Page]] = field(default_factory=dict)
    slot_on: bool = False  # the Studio Publisher or a Framer slot is on (what the grid's tool line says for pages)
    slots_on: dict[str, bool] = field(default_factory=dict)  # every publish slot the CRM keeps a row for: on or off
    studio_on: bool = False


def plain(name: str | None) -> str:
    """A channel's name without a trailing count: 'Pillar pages (5)' and 'pillar pages' are one channel."""
    return re.sub(r"\s*\(\d+[^)]*\)\s*$", "", (name or "").strip()).lower()


async def pages(session: AsyncSession, key_of) -> Evidence:
    """Every piece that went through a publish path: the Studio Publisher's columns on the piece, and the tool-publish rows of EVERY slot the CRM has (Framer, Brevo, LinkedIn, Gmail draft, YouTube)."""
    cutoff = utc_now_naive() - timedelta(days=PUBLISH_LOOKBACK_DAYS)
    out = Evidence(studio_on=await publish.slot_on(session))
    out.slot_on = out.studio_on
    for prog, name, kind, state, checked, live_url, staging in (await session.execute(select(
            ContentPieceRecord.program, ContentPieceRecord.channel, ContentPieceRecord.kind, ContentPieceRecord.publish_state, ContentPieceRecord.publish_checked_at,
            ContentPieceRecord.live_url, ContentPieceRecord.staging_url).where(ContentPieceRecord.kind.in_(publish.KINDS), ContentPieceRecord.publish_state != "none", queues.not_test(),
            or_(ContentPieceRecord.publish_state != "live", ContentPieceRecord.updated_at >= cutoff, ContentPieceRecord.publish_checked_at >= cutoff)))).all():
        out.pages.setdefault(key_of(prog, name), []).append(Page(state, checked, live_url or staging, by_person=state == "live", kind=kind))
    if await gates._has(session, "content_publish_slots"):
        out.slots_on = {k: bool(on) for k, on in (await session.execute(text("SELECT key, enabled FROM content_publish_slots"))).all()}
        out.slot_on = out.slot_on or any(out.slots_on.get(k) for k in FRAMER_SLOTS)
    if await gates._has(session, "content_tool_publishes"):
        for prog, name, kind, slot, state, checked, url, acted in (await session.execute(text(
                "SELECT p.program, p.channel, p.kind, t.slot, t.state, t.checked_at, t.url, t.acted_by_id FROM content_tool_publishes t JOIN content_pieces p ON p.id = t.piece_id WHERE t.state <> 'none' AND coalesce(p.title, '') !~ :test "
                "AND (t.state <> 'live' OR t.updated_at >= :cutoff OR t.checked_at >= :cutoff OR t.live_at >= :cutoff)"), {"cutoff": cutoff, "test": queues.TEST_TITLE})).all():
            out.pages.setdefault(key_of(prog, name), []).append(Page(state, checked, url, by_person=acted is not None or state == "live", slot=slot, kind=kind))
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
