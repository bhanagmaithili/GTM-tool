"""Setting accounts aside by hand: marked do not target, or ignored until a date as Account Research does it, with the same task for Annie as an Agency account's Revisit."""
from __future__ import annotations

import uuid
from datetime import date, datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts.models import AccountRecord
from gtm.modules.migration import agency
from gtm.modules.sourcing.models import SourcingAccountRecord
from gtm.modules.sourcing.names import root_domain
from gtm.modules.sourcing.vocabulary import OPEN_STATUSES, SECTION_OF
from gtm.platform.errors import Unprocessable

_a = SourcingAccountRecord
# The queue a row goes in until a run finds it again, as Account Backlog's move from the old deal stage does it.
_MOTION = "M1"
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


async def review_later(session: AsyncSession, actor_id: uuid.UUID, company_ids: list[uuid.UUID], on: date, now: datetime) -> tuple[list[str], list[str]]:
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
        if row is not None and row.status not in _CAN_SET_ASIDE:
            skipped.append(f"{company.name}: already {row.status.replace('_', ' ')}")
            continue
        if row is None:
            row = _a(section=section, motion=_MOTION, domain=domain, company_name=company.name, company_id=company.id, research={}, research_history=[], routing_notes=[], review_loop_state="none", created_at=now, updated_at=now)
            session.add(row)
        row.company_id = row.company_id or company.id
        row.status, row.ignore_reason, row.review_after = "ignored", "review_later", on
        row.reviewed_by_id, row.reviewed_at, row.updated_at = actor_id, now, now
        await session.flush()
        await agency.revisit_task(session, "company", company.id, company.name, row.id, on, now)
        done.append(company.name)
    return done, skipped
