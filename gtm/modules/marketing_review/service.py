"""The channel review: for each channel owner, what their channels did in the window. Read-only: nothing is written by looking.

Results come from the Control panel's own tiles (``tile_values.apply``, no second metric store), findings from the audits already kept, posted pieces from Content,
and the two intelligence sections from ``intel`` (guarded until X-8 exists).
"""
from __future__ import annotations

import uuid
from collections import defaultdict
from datetime import date, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.content.models import ContentPieceRecord
from gtm.modules.marketing_plan import period as period_mod, roles, tile_values
from gtm.modules.marketing_plan.audit_models import FindingRecord
from gtm.modules.marketing_plan.models import ChannelRecord, MotionRecord, TileRecord
from gtm.modules.marketing_review import intel, sessions
from gtm.modules.marketing_review.schemas import ChannelReview, FindingLine, OwnerReview, PostedPiece, MarketingReviewAnswer, TileResult
from gtm.modules.tasks.repo import tasks
from gtm.platform.identity import UserRecord
from gtm.platform.schemas import PersonRef
from gtm.platform.types import utc_now_naive

PERIOD = {"weekly": "week", "monthly": "month"}
MOST_FINDINGS, MOST_POSTED = 5, 20


def window(tab: str, which: str, today: date) -> tuple[datetime, datetime]:
    """This or last week (Monday to Sunday), this or last month, as half-open naive-UTC bounds."""
    anchor = today
    if which == "last":
        anchor = today - timedelta(days=7) if tab == "weekly" else today.replace(day=1) - timedelta(days=1)
    return period_mod.bounds(PERIOD[tab], anchor)


def _tile(tile: TileRecord) -> TileResult:
    value = float(tile.value) if tile.value is not None else None
    target = float(tile.target) if tile.target is not None else None
    return TileResult(label=tile.label, value=value, target=target, as_of=tile.value_as_of, source=tile.value_source, percent=round(100 * value / target, 1) if value is not None and target else None)


async def _owner_of(session: AsyncSession, channel: ChannelRecord) -> uuid.UUID | None:
    return channel.owner_user_id or await roles.resolve(session, channel.owner_role)


async def build(session: AsyncSession, tab: str, which: str, *, now: datetime | None = None) -> MarketingReviewAnswer:
    now = now or utc_now_naive()
    start, end = window(tab, which, now.date())
    motions = {m.id: m for m in (await session.scalars(select(MotionRecord))).all()}
    channels = (await session.scalars(select(ChannelRecord).where(ChannelRecord.state != "parked").order_by(ChannelRecord.sort_order, ChannelRecord.name))).all()
    tiles = list((await session.scalars(select(TileRecord).order_by(TileRecord.sort_order))).all())
    await tile_values.apply(session, tiles)
    by_motion: dict[uuid.UUID, list[TileResult]] = defaultdict(list)
    for tile in tiles:
        by_motion[tile.motion_id].append(_tile(tile))
    open_findings = (await session.scalars(select(FindingRecord).where(FindingRecord.status == "open").order_by(FindingRecord.severity.desc(), FindingRecord.first_seen_at))).all()
    posted = (await session.scalars(select(ContentPieceRecord).where(ContentPieceRecord.status == "posted", ContentPieceRecord.posted_at >= start, ContentPieceRecord.posted_at < end).order_by(ContentPieceRecord.posted_at.desc()))).all()
    overdue = dict((await session.execute(select(tasks.c.channel, func.count()).where(tasks.c.workspace == "marketing", tasks.c.status == "open", tasks.c.due_at < now, tasks.c.channel.is_not(None)).group_by(tasks.c.channel))).all())
    people = {u.id: PersonRef(id=u.id, name=u.name) for u in (await session.scalars(select(UserRecord))).all()}

    grouped: dict[uuid.UUID | None, list[ChannelReview]] = defaultdict(list)
    for channel in channels:
        key = channel.name.strip().lower()
        owner = await _owner_of(session, channel)
        motion = motions.get(channel.motion_id)
        grouped[owner].append(ChannelReview(
            channel_id=channel.id, name=channel.name, motion=motion.name if motion else "", state=channel.state, result_so_far=channel.result_so_far, result_as_of=channel.result_as_of,
            tiles=by_motion.get(channel.motion_id, []),
            findings=[FindingLine(id=f.id, title=f.title, severity=f.severity, first_seen_at=f.first_seen_at, flagged=bool(f.flagged)) for f in open_findings if (f.channel or "").strip().lower() == key][:MOST_FINDINGS],
            posted=[PostedPiece(id=p.id, title=p.title, kind=p.kind, posted_at=p.posted_at, url=p.posted_url or p.live_url) for p in posted if (p.channel or "").strip().lower() == key][:MOST_POSTED],
            overdue_tasks=int(overdue.get(channel.name, 0)), backlog=await intel.backlog(session, channel.id, start, end), suggestions=await intel.suggestions(session, channel.id, start, end),
        ))
    owners = [OwnerReview(owner=people.get(owner) if owner else None, channels=rows) for owner, rows in grouped.items()]
    owners.sort(key=lambda o: (o.owner is None, (o.owner.name if o.owner else "").lower()))
    saved = await sessions.find(session, tab, start.date())
    return MarketingReviewAnswer(period=tab, window_start=start.date(), window_end=(end - timedelta(days=1)).date(), label=period_mod.label(PERIOD[tab], start, end), owners=owners,
                  session_id=saved.id if saved else None, notes=saved.notes if saved else "", items=await sessions.items_of(session, saved) if saved else [])
