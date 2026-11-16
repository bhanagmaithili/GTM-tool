"""Motion A gap list: upload a Search Console Queries or Pages CSV, read the gaps, turn a gap into a brief. Marketing roles and admins only. Nothing sends."""
from __future__ import annotations

import uuid
from datetime import date, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.marketing_assets.service import require_marketing
from gtm.modules.marketing_briefs.models import BriefRecord
from gtm.modules.marketing_briefs.schemas import MarketingBrief, MarketingBriefWrite
from gtm.modules.marketing_briefs.service import create as create_brief
from gtm.modules.marketing_gaps import rules
from gtm.modules.marketing_gaps.models import SearchRowRecord, SearchUploadRecord
from gtm.modules.marketing_gaps.schemas import MarketingGapBriefWrite, MarketingGapList, MarketingGapRow, MarketingSearchUpload
from gtm.platform.auth import Actor
from gtm.platform.errors import Conflict, NotFound, Unprocessable
from gtm.platform.identity import UserRecord

MAX_BYTES = 5 * 1024 * 1024
PROGRAM = "Motion A"


async def upload(session: AsyncSession, actor: Actor, *, data: bytes, file_name: str, as_of: date | None, preview: bool) -> MarketingSearchUpload:
    require_marketing(actor)
    if len(data) > MAX_BYTES:
        raise Unprocessable("This file is over 5 MB.")
    try:
        parsed = rules.parse(data)
    except rules.SearchParseError as error:
        raise Unprocessable(str(error)) from error
    day = as_of or date.today()
    if day > date.today():
        raise Unprocessable("The export cannot end in the future.")
    gaps = sum(1 for r in parsed.rows if not rules.is_branded(parsed.kind, r.text) and rules.is_gap(r.impressions, r.position, r.ctr))
    out = MarketingSearchUpload(id=None, kind=parsed.kind, file_name=file_name, as_of=day, rows_total=parsed.rows_total, rows_stored=len(parsed.rows), gaps=gaps, bad=parsed.bad, preview=preview)  # type: ignore[arg-type]
    if preview:
        return out
    row = SearchUploadRecord(id=uuid.uuid4(), kind=parsed.kind, file_name=file_name[:300], as_of=day, rows_total=parsed.rows_total, rows_stored=len(parsed.rows), bad=parsed.bad[:200], uploaded_by=actor.user_id)
    session.add(row)
    await session.flush()
    seen: set[str] = set()
    for r in parsed.rows:
        key = r.text.lower()
        if key in seen:
            continue
        seen.add(key)
        session.add(SearchRowRecord(id=uuid.uuid4(), upload_id=row.id, kind=parsed.kind, text=r.text[:2000], clicks=r.clicks, impressions=r.impressions, ctr=r.ctr, position=r.position))
    await session.commit()
    await session.refresh(row)
    out.id, out.created_at = row.id, row.created_at
    return out


async def _latest(session: AsyncSession, kind: str) -> SearchUploadRecord | None:
    return await session.scalar(select(SearchUploadRecord).where(SearchUploadRecord.kind == kind).order_by(SearchUploadRecord.as_of.desc(), SearchUploadRecord.created_at.desc()).limit(1))


async def listing(session: AsyncSession, actor: Actor, kind: str | None = None, channel: str | None = None, reason: str | None = None) -> MarketingGapList:
    require_marketing(actor)
    uploads = {k: await _latest(session, k) for k in ("query", "page")}
    items: list[MarketingGapRow] = []
    made = {b.source_ref: b.id for b in (await session.scalars(select(BriefRecord).where(BriefRecord.source == "gap_list", BriefRecord.status != "dropped"))).all() if b.source_ref}
    for k, up in uploads.items():
        if up is None or (kind and kind != k):
            continue
        for r in (await session.scalars(select(SearchRowRecord).where(SearchRowRecord.upload_id == up.id))).all():
            if rules.is_branded(k, r.text):
                continue
            why = rules.is_gap(r.impressions, r.position, r.ctr)
            ch = rules.channel_of(k, r.text)
            if why is None or (channel and channel != ch) or (reason and reason != why):
                continue
            items.append(MarketingGapRow(kind=k, text=r.text, impressions=r.impressions, clicks=r.clicks, ctr=float(r.ctr), position=float(r.position), reason=why, channel=ch, owner=rules.OWNER, brief_id=made.get(r.text[:300])))  # type: ignore[arg-type]
    items.sort(key=lambda i: (-i.impressions, i.position))
    newest = max((u.as_of for u in uploads.values() if u), default=None)
    return MarketingGapList(items=items, as_of=newest, stale_days=(date.today() - newest).days if newest else None, has_queries=uploads["query"] is not None, has_pages=uploads["page"] is not None)


async def _owner(session: AsyncSession, actor: Actor) -> uuid.UUID | None:
    """Vinay if there is an active person with that first name, else the person pressing the button."""
    found = await session.scalar(select(UserRecord.id).where(UserRecord.is_active.is_(True), UserRecord.name.ilike(f"{rules.OWNER}%")).limit(1))
    return found or actor.user_id


async def make_brief(session: AsyncSession, actor: Actor, body: MarketingGapBriefWrite) -> MarketingBrief:
    require_marketing(actor)
    up = await _latest(session, body.kind)
    row = None
    if up:
        row = await session.scalar(select(SearchRowRecord).where(SearchRowRecord.upload_id == up.id, SearchRowRecord.text == body.text))
    if row is None or rules.is_branded(body.kind, row.text) or not rules.is_gap(row.impressions, row.position, row.ctr):
        raise NotFound("That row is not on the gap list.")
    ref = row.text[:300]
    if await session.scalar(select(BriefRecord.id).where(BriefRecord.source == "gap_list", BriefRecord.source_ref == ref, BriefRecord.status != "dropped")):
        raise Conflict("A brief already exists for this row.")
    ch = rules.channel_of(body.kind, row.text)
    what = "query" if body.kind == "query" else "page"
    goal = f"Improve the {what} '{row.text}': {row.impressions} impressions, average position {float(row.position):.1f}, CTR {float(row.ctr) * 100:.1f}% (Search Console, 28 days to {up.as_of if up else ''})."
    return await create_brief(session, actor, MarketingBriefWrite(
        title=f"Improve {ch} for {row.text}"[:300], program=PROGRAM, channel=ch, goal=goal, owner_id=await _owner(session, actor),
        due_on=date.today() + timedelta(days=14), status="idea", source="gap_list", source_ref=ref,
    ))  # fmt: skip
