"""Monthly review-site numbers (A6-3): Capterra, Gartner Peer Insights and G2 have no feed here, so a Marketing person types last month's count, rating and new reviews.

They land in the outside-tool metric store (mp_metric_value) with source 'manual' and as_of = the first of the month, under fixed keys review_<site>_<field>.
A manual number only fills a month that has no synced value (a Studio run or an import wrote it); a manual number can be edited, and the edit is journaled with who made it.
Nothing is sent. The monthly reminder task is in review_reminder.py.
"""
from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.marketing_plan import trail
from gtm.modules.marketing_plan.metric_models import MetricValueRecord
from gtm.modules.marketing_plan.models import ChannelRecord, MotionRecord
from gtm.platform.errors import Unprocessable
from gtm.platform.identity import UserRecord
from gtm.platform.types import utc_now_naive

MANUAL = "manual"
CHANNEL_PREFIX = "Review sites"  # the plan's channel (Be found): its owner is who is asked each month
SITES = {"g2": "G2", "capterra": "Capterra", "gartner": "Gartner Peer Insights"}
FIELDS = {"count": ("Review count", "reviews"), "rating": ("Average rating", "stars"), "new": ("New reviews this month", "reviews")}


def key_of(site: str, field: str) -> str:
    return f"review_{site}_{field}"


def month_start(month: str) -> datetime:
    try:
        parsed = datetime.strptime(month, "%Y-%m")
    except ValueError:
        raise Unprocessable("The month must look like 2026-11.") from None
    if parsed > utc_now_naive().replace(day=1, hour=0, minute=0, second=0, microsecond=0):
        raise Unprocessable("The month can't be in the future.")
    return parsed


def _next(start: datetime) -> datetime:
    return datetime(start.year + (start.month == 12), start.month % 12 + 1, 1)


class ReviewCell(BaseModel):
    site: str
    field: str
    label: str
    value: float | None
    source: str | None = Field(description="'manual', or the tool that synced it.")
    locked: bool = Field(description="True when a synced value fills the month: a manual number can't replace it.")
    entered_by: str | None = Field(description="Who typed it (manual numbers only).")


class ReviewSite(BaseModel):
    site: str
    name: str
    cells: list[ReviewCell]


class ReviewNumbers(BaseModel):
    month: str
    sites: list[ReviewSite]


class ReviewEntry(BaseModel):
    site: str
    field: str
    value: Decimal = Field(ge=0, max_digits=18, decimal_places=4)


class ReviewNumbersBody(BaseModel):
    month: str = Field(description="The month the numbers are true for, like 2026-11.")
    entries: list[ReviewEntry] = Field(min_length=1, max_length=len(SITES) * len(FIELDS))


class ReviewSaveResult(BaseModel):
    saved: int
    skipped_synced: list[str] = Field(description="Entries left alone because a synced value already fills that month, as 'site/field'.")
    numbers: ReviewNumbers


async def _rows(session: AsyncSession, start: datetime) -> dict[str, list[tuple[MetricValueRecord, str | None]]]:
    keys = [key_of(s, f) for s in SITES for f in FIELDS]
    found = (await session.execute(
        select(MetricValueRecord, UserRecord.name).outerjoin(UserRecord, UserRecord.id == MetricValueRecord.entered_by_id)
        .where(MetricValueRecord.metric_key.in_(keys), MetricValueRecord.as_of >= start, MetricValueRecord.as_of < _next(start)).order_by(MetricValueRecord.created_at.desc())
    )).all()  # fmt: skip
    out: dict[str, list[tuple[MetricValueRecord, str | None]]] = {}
    for row, name in found:
        out.setdefault(row.metric_key, []).append((row, name))
    return out


async def read(session: AsyncSession, month: str) -> ReviewNumbers:
    start = month_start(month)
    rows = await _rows(session, start)
    sites = []
    for site, name in SITES.items():
        cells = []
        for field, (label, _unit) in FIELDS.items():
            mine = rows.get(key_of(site, field), [])
            synced = next((r for r, _ in mine if r.source != MANUAL), None)
            shown, who = (synced, None) if synced else next(((r, n) for r, n in mine), (None, None))
            cells.append(ReviewCell(site=site, field=field, label=label, value=float(shown.value) if shown else None, source=shown.source if shown else None, locked=synced is not None, entered_by=who))
        sites.append(ReviewSite(site=site, name=name, cells=cells))
    return ReviewNumbers(month=start.strftime("%Y-%m"), sites=sites)


async def _channel(session: AsyncSession) -> ChannelRecord | None:
    return (await session.scalars(select(ChannelRecord).where(ChannelRecord.name.like(f"{CHANNEL_PREFIX}%")).order_by(ChannelRecord.sort_order).limit(1))).first()


async def save(session: AsyncSession, actor_id: uuid.UUID, body: ReviewNumbersBody) -> tuple[int, list[str]]:
    """Store each entry; the caller commits. A synced month is skipped and reported; an existing manual number is edited in place and journaled."""
    start = month_start(body.month)
    for e in body.entries:
        if e.site not in SITES or e.field not in FIELDS:
            raise Unprocessable("That isn't a review site or number we keep.")
        if e.field == "rating" and e.value > 5:
            raise Unprocessable("A rating is out of 5.")
        if e.field != "rating" and e.value != e.value.to_integral_value():
            raise Unprocessable("A review count is a whole number.")
    channel = await _channel(session)
    motion = await session.get(MotionRecord, channel.motion_id) if channel else None
    rows = await _rows(session, start)
    saved, skipped = 0, []
    for e in body.entries:
        key = key_of(e.site, e.field)
        mine = [r for r, _ in rows.get(key, [])]
        if any(r.source != MANUAL for r in mine):
            skipped.append(f"{e.site}/{e.field}")
            continue
        label, unit = FIELDS[e.field]
        text = None
        manual = next((r for r in mine), None)
        if manual is not None:
            if manual.value == e.value:
                continue
            text = f"Changed {SITES[e.site]} {label.lower()} for {start:%b %Y} from {float(manual.value):g} to {float(e.value):g} (typed in by hand)."
            manual.value, manual.entered_by_id = e.value, actor_id
        else:
            session.add(MetricValueRecord(metric_key=key, motion_id=motion.id if motion else None, channel_id=channel.id if channel else None, value=e.value, unit=unit, as_of=start, source=MANUAL, entered_by_id=actor_id))
            text = f"Entered {SITES[e.site]} {label.lower()} for {start:%b %Y}: {float(e.value):g} (typed in by hand)."
        saved += 1
        if motion is not None:
            async with session.begin_nested():  # the number is kept even if its log line can't be written
                trail.log(session, by=actor_id, motion_id=motion.id, kind="edit", text=text)
    return saved, skipped
