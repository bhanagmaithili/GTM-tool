"""Excluded companies (Rakesh, 17 Nov 2026): a standing Sales rule, with a reason, for a company Sales must not source, research, prospect or email.

Competitor (Rocketlane) and partner-led (Salesforce) are the first two. It is kept by domain, so it also covers a company that is not in the CRM yet, and it
is Sales-only: Partnerships never reads it. It is not Not a fit: nothing here uses the 180-day suppression or the Partners meaning, and a deal is never touched.
Existing people are rejected only by the Data tool (gtm/tools/exclude_companies.py), with their own reason, so removing an exclusion puts back exactly those.
Every consumer asks this module: ``company_clause`` (SQL), ``ids`` / ``domains`` (sets) and ``note_for_company`` (the words for a held step).
"""
from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Any

from sqlalchemy import DateTime, ForeignKey, String, Text, exists, func, select
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Mapped, mapped_column

from gtm.modules.accounts.models import AccountRecord
from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.sourcing.names import root_domain
from gtm.platform.db import Base
from gtm.platform.errors import Unprocessable

CODES = {"competitor": "Competitor", "partner_led": "Partner-led", "other": "Other"}
PERSON_REASON = "Excluded company: {code}"
PERSON_REASON_START = "Excluded company: "


class ExcludedRecord(Base):
    __tablename__ = "excluded_companies"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    domain: Mapped[str] = mapped_column(String)
    company_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("companies.id", ondelete="SET NULL"))
    name: Mapped[str] = mapped_column(String, default="")
    code: Mapped[str] = mapped_column(String)
    reason: Mapped[str | None] = mapped_column(Text)
    rejected: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list)
    created_by_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(DateTime)
    removed_by_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    removed_at: Mapped[datetime | None] = mapped_column(DateTime)


_x = ExcludedRecord


def live():
    return _x.removed_at.is_(None)


def company_clause(company_id_column: Any = AccountRecord.id, domain_column: Any = AccountRecord.domain) -> Any:
    """SQL: this company is excluded, by id or by its domain (so an account created later with the domain is covered)."""
    return exists().where(live(), (_x.company_id == company_id_column) | (func.lower(domain_column) == func.lower(_x.domain)))


def word(code: str) -> str:
    return CODES.get(code, code)


def note_text(code: str) -> str:
    return word(code).lower()


async def rows(session: AsyncSession) -> list[ExcludedRecord]:
    return list((await session.scalars(select(_x).where(live()).order_by(_x.created_at.desc()))).all())


async def domains(session: AsyncSession) -> set[str]:
    """Every excluded domain, for a consumer that works in domains (the watch list, the skip list)."""
    return {row.domain.lower() for row in await rows(session)}


async def ids(session: AsyncSession) -> set[uuid.UUID]:
    """The ids of the CRM accounts that are excluded, by id or by domain."""
    return set((await session.scalars(select(AccountRecord.id).where(company_clause()))).all())


async def code_of(session: AsyncSession, company_id: uuid.UUID) -> str | None:
    account = await session.get(AccountRecord, company_id)
    if account is None:
        return None
    return await session.scalar(select(_x.code).where(live(), (_x.company_id == company_id) | (func.lower(_x.domain) == (account.domain or "").lower())).limit(1))


async def add(session: AsyncSession, by: uuid.UUID | None, *, domain: str, code: str, reason: str | None, now: datetime, name: str | None = None) -> ExcludedRecord:
    """Exclude one company. A domain already excluded is refused in words. Nothing else is touched: no deal, no person."""
    if code not in CODES:
        raise Unprocessable(f"The reason must be one of: {', '.join(CODES)}.")
    host = root_domain(domain)
    if not host:
        raise Unprocessable("That is not a company domain.")
    if await session.scalar(select(_x.id).where(live(), func.lower(_x.domain) == host)):
        raise Unprocessable(f"{host} is already excluded.")
    account = await session.scalar(select(AccountRecord).where(AccountRecord.deleted_at.is_(None), func.lower(AccountRecord.domain) == host).limit(1))
    row = _x(id=uuid.uuid4(), domain=host, company_id=account.id if account else None, name=(account.name if account else None) or (name or "").strip() or host, code=code, reason=(reason or "").strip() or None, rejected=[], created_by_id=by, created_at=now)
    session.add(row)
    await session.flush()
    return row


async def people(session: AsyncSession, row: ExcludedRecord) -> list[ProspectRecord]:
    """The people at this company who are not rejected yet (the ones the Data tool would reject)."""
    if row.company_id is None:
        return []
    return list((await session.scalars(select(ProspectRecord).where(ProspectRecord.company_id == row.company_id, ProspectRecord.prospect_status.is_distinct_from("rejected")))).all())


async def reject_people(session: AsyncSession, row: ExcludedRecord, now: datetime) -> int:
    """Reject the people still open at this company, with their own reason and NO suppression date (not Not a fit's 180 days). Returns how many."""
    why = PERSON_REASON.format(code=row.code)
    found = list((await session.scalars(select(ProspectRecord).where(ProspectRecord.company_id == row.company_id, ProspectRecord.prospect_status.is_distinct_from("rejected")).with_for_update())).all()) if row.company_id else []
    was = [{"id": str(p.id), "status": p.prospect_status, "suppressed_until": p.prospect_suppressed_until.isoformat() if p.prospect_suppressed_until else None, "reason": p.rejected_reason} for p in found]
    for person in found:
        person.prospect_status, person.rejected_reason, person.prospect_suppressed_until, person.updated_at = "rejected", why, None, now
    row.rejected = [*(row.rejected or []), *was]
    return len(found)


async def remove(session: AsyncSession, row: ExcludedRecord, by: uuid.UUID | None, now: datetime) -> int:
    """Take the exclusion off. The people this exclusion rejected come back as they were, unless someone has decided them since. Returns how many."""
    restored = 0
    why = PERSON_REASON.format(code=row.code)
    for was in row.rejected or []:
        person = await session.get(ProspectRecord, uuid.UUID(was["id"]), with_for_update=True)
        if person is None or person.prospect_status != "rejected" or person.rejected_reason != why:
            continue
        until = was.get("suppressed_until")
        person.prospect_status, person.rejected_reason, person.updated_at = was.get("status"), was.get("reason"), now
        person.prospect_suppressed_until = date.fromisoformat(until) if until else None
        restored += 1
    row.removed_at, row.removed_by_id = now, by
    return restored
