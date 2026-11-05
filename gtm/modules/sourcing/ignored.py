"""Account Research's Ignored view: every ignored or set-aside account, across the motions, with who, when, why and when it comes
back, and Un-ignore to put one back in its queue for a fresh review (Annie's card, Rakesh: "with Un-ignore", P1 5 Nov).
"""
from __future__ import annotations

import uuid
from datetime import date, datetime, timedelta
from typing import Any, Literal

from sqlalchemy import case, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.sourcing.ignored_schemas import IgnoredCounts, IgnoredPage, IgnoredRow
from gtm.modules.sourcing.models import ReviewCommentRecord, SourcingAccountRecord
from gtm.modules.sourcing.review import Outcome, locked_rows, note_on
from gtm.modules.tasks.repo import tasks
from gtm.platform.identity import UserRecord
from gtm.platform.schemas import PersonRef

_a = SourcingAccountRecord
_c = ReviewCommentRecord
ComesBack = Literal["passed", "soon", "later", "never"]
# Every reason a row is ignored with: Account Research's own, an Agency account ignored as a low fit (migration/agency.py), one routed
# to Partnerships (partner_accounts/routing.py). Anything else, or none, counts as Other, so the counts always add up (Verify, 6 Nov).
IgnoredReason = Literal["not_a_fit", "review_later", "duplicate", "agency_low_fit", "routed_to_partnerships", "other"]
KNOWN_REASONS: tuple[str, ...] = ("not_a_fit", "review_later", "duplicate", "agency_low_fit", "routed_to_partnerships")
IgnoredSort = Literal["comes_back", "recent", "company"]
SOON = timedelta(days=30)
# The revisit task a set-aside or an Agency Revisit made for Annie (migration/agency.py): moot once it's back in the queue.
_REVISIT_KEY = "migration:revisit:{}"


def _where(section: str, today: date, *, motion: str | None = None, reason: str | None = None, comes_back: ComesBack | None = None, by: uuid.UUID | None = None, q: str | None = None) -> list[Any]:
    found: list[Any] = [_a.section == section, _a.status == "ignored", _a.is_test.is_(False)]
    if motion:
        found.append(_a.motion == motion)
    if reason == "other":
        found.append(_a.ignore_reason.is_(None) | _a.ignore_reason.not_in(KNOWN_REASONS))
    elif reason:
        found.append(_a.ignore_reason == reason)
    if comes_back == "passed":
        found.append(_a.review_after <= today)
    elif comes_back == "soon":
        found += [_a.review_after > today, _a.review_after <= today + SOON]
    elif comes_back == "later":
        found.append(_a.review_after > today + SOON)
    elif comes_back == "never":
        found.append(_a.review_after.is_(None))
    if by:
        found.append(_a.reviewed_by_id == by)
    if q and q.strip():
        like = f"%{q.strip().lower()}%"
        found.append(func.lower(_a.company_name).like(like) | func.lower(_a.domain).like(like))
    return found


_ORDER = {
    "comes_back": (_a.review_after.asc().nulls_last(), func.lower(_a.company_name), _a.id),
    "recent": (_a.reviewed_at.desc().nulls_last(), func.lower(_a.company_name), _a.id),
    "company": (func.lower(_a.company_name), _a.id),
}


def _reason_key() -> Any:
    return case((_a.ignore_reason.in_(KNOWN_REASONS), _a.ignore_reason), else_="other")


async def _counted(session: AsyncSession, key: Any, where: list[Any]) -> dict[str, int]:
    return {str(value or "other"): count for value, count in (await session.execute(select(key, func.count()).where(*where).group_by(key))).tuples().all()}


async def listed(
    session: AsyncSession, section: str, today: date, *, motion: str | None, reason: str | None, comes_back: ComesBack | None, by: uuid.UUID | None, q: str | None,
    sort: IgnoredSort, limit: int, offset: int,
) -> IgnoredPage:  # fmt: skip
    filters = {"motion": motion, "reason": reason, "comes_back": comes_back, "by": by, "q": q}
    where = _where(section, today, **filters)
    total = int(await session.scalar(select(func.count()).select_from(_a).where(*where)) or 0)
    rows = (await session.scalars(select(_a).where(*where).order_by(*_ORDER[sort]).limit(limit).offset(offset))).all()
    ids = [row.id for row in rows]
    # Each row's latest written note: why it was set aside, usually.
    latest = (
        select(_c.sourcing_account_id, _c.text, _c.author_id, _c.created_at)
        .where(_c.sourcing_account_id.in_(ids), _c.text.is_not(None))
        .distinct(_c.sourcing_account_id)
        .order_by(_c.sourcing_account_id, _c.created_at.desc())
    )  # fmt: skip
    notes = {row.sourcing_account_id: row for row in (await session.execute(latest)).all()} if ids else {}
    people = {who for row in rows for who in (row.reviewed_by_id,) if who} | {note.author_id for note in notes.values() if note.author_id}
    names = dict((await session.execute(select(UserRecord.id, UserRecord.name).where(UserRecord.id.in_(people)))).tuples().all()) if people else {}
    items = []
    for row in rows:
        note = notes.get(row.id)
        items.append(IgnoredRow(
            id=row.id, company_id=row.company_id, company_name=row.company_name, domain=row.domain, motion=row.motion, reason=row.ignore_reason if row.ignore_reason in KNOWN_REASONS else "other",
            ignored_by=PersonRef(id=row.reviewed_by_id, name=names.get(row.reviewed_by_id, "Someone")) if row.reviewed_by_id else None, ignored_at=row.reviewed_at or row.updated_at,
            review_after=row.review_after, note=note.text if note else None, note_by=names.get(note.author_id) if note and note.author_id else None,
        ))  # fmt: skip
    counts = IgnoredCounts(
        by_reason=await _counted(session, _reason_key(), _where(section, today, **{**filters, "reason": None})),
        by_motion=await _counted(session, _a.motion, _where(section, today, **{**filters, "motion": None})),
        all=int(await session.scalar(select(func.count()).select_from(_a).where(*_where(section, today))) or 0),
    )
    return IgnoredPage(items=items, total=total, limit=limit, offset=offset, counts=counts)


async def back_for_review(session: AsyncSession, row: SourcingAccountRecord, now: datetime) -> bool:
    """What happens to an account once it's un-ignored (Rakesh, 5 Nov): it's re-qualified on today's criteria first, and goes back to
    its motion's queue only if it qualifies (sourcing/returning.py). With no qualifier set up, it goes back as before. True when it's held."""
    from gtm.modules.sourcing import returning

    if await returning.came_back(session, row.company_id, returning.UNIGNORED, now, sourcing_account_id=row.id) is not None:
        # It waits ignored, with no date, until its verdict: set aside from nothing, and sent to nobody.
        row.review_after, row.updated_at = None, now
        return True
    row.status, row.ignore_reason, row.review_after, row.updated_at = "pending_review", None, None, now
    return False


async def unignore(session: AsyncSession, actor_id: uuid.UUID, allowed: set[str], ids: list[uuid.UUID], note: str | None, now: datetime) -> Outcome:
    """Back to its motion's Account Research queue for a fresh review. The account's thread says who and when; Annie's revisit task for it
    closes, as there's nothing left to revisit. No research is asked for: the reviewer can press Re-research."""
    outcome = Outcome()
    who = await session.scalar(select(UserRecord.name).where(UserRecord.id == actor_id)) or "Someone"
    for row in await locked_rows(session, allowed, ids):
        if row.status != "ignored":
            outcome.skipped.append({"company": row.company_name, "reason": f"Not ignored any more: {row.status.replace('_', ' ')}"})
            continue
        if row.ignore_reason == "routed_to_partnerships":
            outcome.skipped.append({"company": row.company_name, "reason": "It's with Partnerships: review it in Partner sourcing"})
            continue
        was = (row.ignore_reason or "other").replace("_", " ")
        said = f": {note.strip()}" if note and note.strip() else ""
        await session.execute(
            update(tasks).where(tasks.c.system_key == _REVISIT_KEY.format(row.id), tasks.c.status == "open").values(status="completed", completed_at=now, updated_at=now)
        )
        held = await back_for_review(session, row, now)
        where = "re-qualifying on today's criteria first; back for review if it qualifies" if held else "back for review"
        note_on(session, row, actor_id, f"Un-ignored by {who} on {now.date().isoformat()} (was {was}), {where}{said}", "note", now)
        outcome.changed += 1
    await session.commit()
    return outcome
