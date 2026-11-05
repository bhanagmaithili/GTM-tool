"""Setting accounts aside by hand: marked do not target, or ignored until a date as Account Research does it, with the same task for Annie as an Agency account's Revisit."""
from __future__ import annotations

import uuid
from datetime import date, datetime

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts.models import AccountRecord
from gtm.modules.migration import agency, older_backlog
from gtm.modules.sourcing import review
from gtm.modules.sourcing.models import SourcingAccountRecord
from gtm.modules.sourcing.names import root_domain
from gtm.modules.sourcing.vocabulary import OPEN_STATUSES, SECTION_OF
from gtm.platform.errors import Unprocessable

_a = SourcingAccountRecord
# The queue a row goes in until a run finds it again, as Account Backlog's move from the old deal stage does it.
_MOTION = "M1"
_REVIEW_LATER = "review_later"
_CAN_SET_ASIDE = (*OPEN_STATUSES, agency.AGENCY_REVIEW)


async def _accounts(session: AsyncSession, company_ids: list[uuid.UUID]) -> list[AccountRecord]:
    return list((await session.scalars(select(AccountRecord).where(AccountRecord.id.in_(company_ids), AccountRecord.deleted_at.is_(None)).order_by(AccountRecord.name))).all())


async def do_not_target(session: AsyncSession, company_ids: list[uuid.UUID], now: datetime) -> list[str]:
    """Marks them, and says which it marked. Clearing the mark undoes it."""
    marked = []
    for company in await _accounts(session, company_ids):
        if company.disposition != "do_not_target":
            company.disposition, company.updated_at = "do_not_target", now
            marked.append(company.name)
    await session.flush()
    return marked


def _why_not(row: SourcingAccountRecord, *, underway: bool = False) -> str | None:
    if row.status in _CAN_SET_ASIDE or (row.status == "ignored" and row.ignore_reason == _REVIEW_LATER):
        return None
    # An older account Annie approved waits in the backlog while its prospecting runs; setting it aside stops that run.
    if underway and row.status in older_backlog.WAITING:
        return None
    if row.status == "ignored":
        return f"already ignored as {(row.ignore_reason or 'other').replace('_', ' ')}"
    return f"already {row.status.replace('_', ' ')}"


async def review_later(session: AsyncSession, actor_id: uuid.UUID, company_ids: list[uuid.UUID], on: date, now: datetime, note: str | None = None) -> tuple[list[str], list[str]]:
    """Which it set aside until that day, and why any weren't. An account nobody's researched gets a row in Account Research, so it comes back there like any other."""
    if on <= now.date():
        raise Unprocessable("The review date has to be in the future.")
    done, skipped = [], []
    section = SECTION_OF[_MOTION]
    for company in await _accounts(session, company_ids):
        domain = root_domain(company.domain) or (company.domain or "").strip().lower()
        if not domain:
            skipped.append(f"{company.name}: it has no domain")
            continue
        row = await session.scalar(select(_a).where(_a.section == section, _a.domain == domain, _a.is_test.is_(False)))
        reason = _why_not(row, underway=company.id in await older_backlog.underway_ids(session, [company.id])) if row is not None else None
        if reason:
            skipped.append(f"{company.name}: {reason}")
            continue
        if row is None:
            row = _a(section=section, motion=_MOTION, domain=domain, company_name=company.name, company_id=company.id, research={}, research_history=[], routing_notes=[], review_loop_state="none", created_at=now, updated_at=now)
            session.add(row)
        row.company_id = row.company_id or company.id
        row.status, row.ignore_reason, row.review_after = "ignored", _REVIEW_LATER, on
        row.reviewed_by_id, row.reviewed_at, row.updated_at = actor_id, now, now
        await session.flush()
        if note and note.strip():
            review.note_on(session, row, actor_id, note.strip(), "note", now)
        await agency.revisit_task(session, "company", company.id, company.name, row.id, on, now)
        done.append(company.name)
    await session.flush()
    return done, skipped


async def waiting_row(session: AsyncSession, company_id: uuid.UUID, today: date) -> SourcingAccountRecord | None:
    """What's holding this account until a later day, if anything is."""
    return await session.scalar(select(_a).where(_a.company_id == company_id, _a.status == "ignored", _a.review_after > today, _a.is_test.is_(False)).order_by(_a.review_after.desc()).limit(1))


async def bring_back(session: AsyncSession, company_id: uuid.UUID, now: datetime) -> None:
    """Its date comes today, so it's free again with what was said kept on the row, and Annie's task goes."""
    rows = (await session.scalars(select(_a).where(_a.company_id == company_id, _a.status == "ignored", _a.review_after > now.date(), _a.is_test.is_(False)))).all()
    for row in rows:
        row.review_after, row.updated_at = now.date(), now
        await session.execute(text("UPDATE tasks SET status = 'dismissed', updated_at = :now WHERE system_key = :key AND status = 'open'"), {"now": now, "key": f"migration:revisit:{row.id}"})
    await session.flush()
