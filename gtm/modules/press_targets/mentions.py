"""Monthly analyst and press mentions (B21-3), typed by hand until Studio or BeaconTrack scans for them.

The two counts land in the outside-tool metric store (mp_metric_value) with source 'manual', as_of the 1st of the month, under press_mentions_analyst_monthly and press_mentions_press_monthly.
A manual count only fills a month that has no synced value; it can be edited and the edit is journaled with who. Future months are refused.
The listed (outlet, URL) rows go to press_mentions. A row may be linked to a press target; the match on outlet (and author name when given) is only a suggestion, a person confirms the link.
Copied from marketing_plan/review_numbers.py (W7), not imported, because that branch is not ours to edit: month_start, _next and the save-in-place logic. Nothing is sent.
`monthly_mentions` is the reader for the Control panel; no tile is bound here.
"""
from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.marketing_plan import trail
from gtm.modules.marketing_plan.metric_models import MetricValueRecord
from gtm.modules.marketing_plan.models import ChannelRecord, MotionRecord
from gtm.modules.press_targets import service
from gtm.modules.press_targets.models import PressMentionRecord as Mention
from gtm.modules.press_targets.models import PressTargetRecord as Target
from gtm.platform.errors import NotFound, Unprocessable
from gtm.platform.identity import UserRecord
from gtm.platform.types import utc_now_naive

MANUAL = "manual"
KEYS = {"analyst": "press_mentions_analyst_monthly", "press": "press_mentions_press_monthly"}
LABELS = {"analyst": "analyst mentions", "press": "press mentions"}
MAX_LISTED = 10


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


class MentionRow(BaseModel):
    outlet: str = Field(min_length=1, max_length=200)
    url: str = Field(min_length=1, max_length=2000)
    author: str | None = Field(default=None, max_length=200, description="Optional; with the outlet it narrows the suggested target.")


class MentionsBody(BaseModel):
    month: str = Field(description="Like 2026-11. Not a future month.")
    analyst: int = Field(ge=0, le=100000)
    press: int = Field(ge=0, le=100000)
    note: str | None = Field(default=None, max_length=2000)
    mentions: list[MentionRow] = Field(default_factory=list, max_length=MAX_LISTED)


class MentionCount(BaseModel):
    kind: str
    label: str
    value: int | None
    source: str | None = Field(description="'manual', or the tool that synced it.")
    locked: bool = Field(description="True when a synced value fills the month: a typed count can't replace it.")
    entered_by: str | None


class TargetRef(BaseModel):
    id: uuid.UUID
    name: str
    outlet: str


class ListedMention(BaseModel):
    id: uuid.UUID
    month: str
    outlet: str
    url: str
    author: str | None
    target: TargetRef | None = Field(description="The target a person linked it to.")
    suggested: list[TargetRef] = Field(description="Live targets matching the outlet (and author); only a suggestion until someone links it.")


class MonthlyMentions(BaseModel):
    month: str
    counts: list[MentionCount]
    note: str | None
    listed: list[ListedMention]


class MentionsSaveResult(BaseModel):
    saved: int
    skipped_synced: list[str] = Field(description="'analyst' or 'press' when a synced value already fills that month.")
    listed_added: int
    listed_skipped: int = Field(description="Rows already listed for the month with the same link.")
    mentions: MonthlyMentions


def _ref(t: Target) -> TargetRef:
    return TargetRef(id=t.id, name=t.name, outlet=t.outlet)


async def _rows(session: AsyncSession, start: datetime) -> dict[str, list[tuple[MetricValueRecord, str | None]]]:
    found = (await session.execute(
        select(MetricValueRecord, UserRecord.name).outerjoin(UserRecord, UserRecord.id == MetricValueRecord.entered_by_id)
        .where(MetricValueRecord.metric_key.in_(list(KEYS.values())), MetricValueRecord.as_of >= start, MetricValueRecord.as_of < _next(start)).order_by(MetricValueRecord.created_at.desc())
    )).all()  # fmt: skip
    out: dict[str, list[tuple[MetricValueRecord, str | None]]] = {}
    for row, name in found:
        out.setdefault(row.metric_key, []).append((row, name))
    return out


async def suggest(session: AsyncSession, outlet: str, author: str | None) -> list[Target]:
    """Live targets at the same outlet; when an author is given, only the one with that name too. Never links anything."""
    query = select(Target).where(func.lower(Target.outlet) == outlet.lower(), Target.archived_at.is_(None))
    if service.tidy(author):
        query = query.where(func.lower(Target.name) == service.tidy(author).lower())
    return list((await session.scalars(query.order_by(Target.name).limit(5))).all())


async def _listed(session: AsyncSession, start: datetime) -> list[ListedMention]:
    rows = (await session.scalars(select(Mention).where(Mention.month == start.date()).order_by(Mention.created_at, Mention.outlet))).all()
    targets = {t.id: t for t in (await session.scalars(select(Target).where(Target.id.in_([r.target_id for r in rows if r.target_id])))).all()} if rows else {}
    out = []
    for r in rows:
        linked = targets.get(r.target_id)
        out.append(ListedMention(id=r.id, month=start.strftime("%Y-%m"), outlet=r.outlet, url=r.url, author=r.author, target=_ref(linked) if linked else None,
                                 suggested=[] if linked else [_ref(t) for t in await suggest(session, r.outlet, r.author)]))  # fmt: skip
    return out


async def monthly_mentions(session: AsyncSession, month: str) -> MonthlyMentions:
    """The reader for the Control panel: both counts for the month (synced value wins over a typed one), the note and the listed rows. Binds no tile."""
    start = month_start(month)
    rows = await _rows(session, start)
    counts, note = [], None
    for kind, key in KEYS.items():
        mine = rows.get(key, [])
        synced = next((r for r, _ in mine if r.source != MANUAL), None)
        shown, who = (synced, None) if synced else next(((r, n) for r, n in mine), (None, None))
        note = note or (shown.note if shown else None)
        counts.append(MentionCount(kind=kind, label=LABELS[kind].capitalize(), value=int(shown.value) if shown else None, source=shown.source if shown else None, locked=synced is not None, entered_by=who))
    return MonthlyMentions(month=start.strftime("%Y-%m"), counts=counts, note=note, listed=await _listed(session, start))


async def _channel(session: AsyncSession) -> ChannelRecord | None:
    return (await session.scalars(select(ChannelRecord).where(ChannelRecord.name.ilike("%press%")).order_by(ChannelRecord.sort_order).limit(1))).first()


def _clean_url(url: str) -> str:
    url = (url or "").strip()
    if not url.lower().startswith(("http://", "https://")) or " " in url:
        raise Unprocessable("A mention link must start with http:// or https://.")
    return url


async def save(session: AsyncSession, actor_id: uuid.UUID, body: MentionsBody) -> tuple[int, list[str], int, int]:
    """Store both counts and the listed rows; the caller commits. A synced month is skipped and reported; a typed count is edited in place and journaled; listed rows are only ever added."""
    start = month_start(body.month)
    rows_in = []
    for m in body.mentions:
        outlet, url = service.tidy(m.outlet), _clean_url(m.url)
        if not outlet:
            raise Unprocessable("Each listed mention needs an outlet.")
        rows_in.append((outlet, url, service.tidy(m.author)))
    channel = await _channel(session)
    motion = await session.get(MotionRecord, channel.motion_id) if channel else None
    existing = await _rows(session, start)
    note = service.tidy_notes(body.note)
    saved, skipped = 0, []
    for kind, value in (("analyst", body.analyst), ("press", body.press)):
        key, value = KEYS[kind], Decimal(value)
        mine = [r for r, _ in existing.get(key, [])]
        if any(r.source != MANUAL for r in mine):
            skipped.append(kind)
            continue
        manual = mine[0] if mine else None
        if manual is not None:
            if manual.value == value and manual.note == note:
                continue
            text = f"Changed {LABELS[kind]} for {start:%b %Y} from {float(manual.value):g} to {float(value):g} (typed in by hand)."
            manual.value, manual.note, manual.entered_by_id = value, note, actor_id
        else:
            session.add(MetricValueRecord(metric_key=key, motion_id=motion.id if motion else None, channel_id=channel.id if channel else None, value=value, unit="mentions", as_of=start, source=MANUAL, note=note, entered_by_id=actor_id))
            text = f"Entered {LABELS[kind]} for {start:%b %Y}: {float(value):g} (typed in by hand)."
        saved += 1
        if motion is not None:
            async with session.begin_nested():  # the number is kept even if its log line can't be written
                trail.log(session, by=actor_id, motion_id=motion.id, kind="edit", text=text)
    have = {u.lower() for u in (await session.scalars(select(Mention.url).where(Mention.month == start.date()))).all()}
    added = dup = 0
    for outlet, url, author in rows_in:
        if url.lower() in have:
            dup += 1
            continue
        have.add(url.lower())
        session.add(Mention(id=uuid.uuid4(), month=start.date(), outlet=outlet, url=url, author=author, created_by_id=actor_id, created_at=utc_now_naive()))
        added += 1
    await session.flush()
    return saved, skipped, added, dup


async def link(session: AsyncSession, actor_id: uuid.UUID, mention_id: uuid.UUID, target_id: uuid.UUID | None) -> Mention:
    """A person confirms (or clears) the link to a target; the target's history gets a line. The caller commits."""
    row = await session.get(Mention, mention_id)
    if row is None:
        raise NotFound("That mention doesn't exist.")
    if target_id is not None:
        target = await service.get(session, target_id)
        if row.target_id != target.id:
            row.target_id = target.id
            await service.note(session, target.id, "mention", actor_id, f"Mention in {row.month:%b %Y} linked: {row.outlet} {row.url}")
    else:
        row.target_id = None
    return row


async def for_target(session: AsyncSession, target_id: uuid.UUID) -> list[ListedMention]:
    """Mentions linked to one target, newest month first, for its detail and history."""
    rows = (await session.scalars(select(Mention).where(Mention.target_id == target_id).order_by(Mention.month.desc(), Mention.created_at.desc()))).all()
    target = await session.get(Target, target_id)
    return [ListedMention(id=r.id, month=r.month.strftime("%Y-%m"), outlet=r.outlet, url=r.url, author=r.author, target=_ref(target) if target else None, suggested=[]) for r in rows]



