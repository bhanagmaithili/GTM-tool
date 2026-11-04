"""Not a fit (spec 51.2 step 1 and 51.5): the account is parked with the reason, and its prospects are rejected with it.

Nothing is deleted. Each time is recorded with what its prospects were, so an admin's undo puts back exactly what it
changed: a prospect someone rejected for their own reason, before or after, stays rejected (Rakesh, 4 Nov).
"""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta
from typing import Any

from pydantic import BaseModel
from sqlalchemy import DateTime, ForeignKey, String, Text, select
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from gtm.modules.accounts.lifecycle import has_open_deal
from gtm.modules.accounts.models import AccountRecord, AccountStatusChange
from gtm.modules.prospects.models import ProspectRecord
from gtm.platform.db import Base

STATUS = "not_a_fit"
PROSPECT_REASON = "Account not a fit: {reason}"
SUPPRESS_DAYS = 180  # prospect_runs/vocabulary.py REJECT_SUPPRESS_DAYS


class NotAFitRecord(Base):
    __tablename__ = "account_not_a_fit"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    company_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("companies.id", ondelete="CASCADE"))
    reason: Mapped[str] = mapped_column(Text)
    prev_status: Mapped[str | None] = mapped_column(String)
    prev_reason: Mapped[str | None] = mapped_column(Text)
    prospects: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list)
    by_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(DateTime)
    undone_at: Mapped[datetime | None] = mapped_column(DateTime)
    undone_by_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))


class Skipped(BaseModel):
    company: str
    reason: str


class NotAFitResult(BaseModel):
    changed: int
    prospects_rejected: int
    skipped: list[Skipped] = []


def prospect_reason(reason: str) -> str:
    return PROSPECT_REASON.format(reason=reason)[:2000]


async def mark(session, account: AccountRecord, reason: str, by: uuid.UUID | None, now: datetime) -> int:
    """Parks the account and rejects every prospect of it that isn't rejected already. Returns how many it rejected."""
    if account.account_status == STATUS and await open_record(session, account.id) is not None:
        return 0
    why = prospect_reason(reason)
    people = (await session.scalars(select(ProspectRecord).where(ProspectRecord.company_id == account.id, ProspectRecord.prospect_status.is_distinct_from("rejected")).with_for_update())).all()
    was = [{"id": str(p.id), "status": p.prospect_status, "suppressed_until": p.prospect_suppressed_until.isoformat() if p.prospect_suppressed_until else None, "reason": p.rejected_reason} for p in people]
    for person in people:
        person.prospect_status, person.rejected_reason, person.prospect_suppressed_until, person.updated_at = "rejected", why, now.date() + timedelta(days=SUPPRESS_DAYS), now
    session.add(NotAFitRecord(id=uuid.uuid4(), company_id=account.id, reason=reason, prev_status=account.account_status, prev_reason=account.account_status_reason, prospects=was, by_id=by, created_at=now))
    session.add(AccountStatusChange(id=uuid.uuid4(), company_id=account.id, from_status=account.account_status, to_status=STATUS, changed_by_id=by, changed_at=now, reason=reason))
    account.account_status, account.account_status_reason, account.updated_at = STATUS, reason, now
    return len(people)


async def open_record(session, company_id: uuid.UUID) -> NotAFitRecord | None:
    return await session.scalar(select(NotAFitRecord).where(NotAFitRecord.company_id == company_id, NotAFitRecord.undone_at.is_(None)).order_by(NotAFitRecord.created_at.desc()).limit(1))


async def mark_many(session, company_ids: list[uuid.UUID], reason: str, by: uuid.UUID | None, now: datetime) -> NotAFitResult:
    """The bulk action. An account with a live deal is left alone and named: someone is working it."""
    result = NotAFitResult(changed=0, prospects_rejected=0)
    accounts = (await session.scalars(select(AccountRecord).where(AccountRecord.id.in_(list(dict.fromkeys(company_ids))), AccountRecord.deleted_at.is_(None)))).all()
    for account in accounts:
        if account.account_status == STATUS:
            result.skipped.append(Skipped(company=account.name, reason="It's already Not a fit."))
        elif await session.scalar(select(has_open_deal(account.id))):
            result.skipped.append(Skipped(company=account.name, reason="It has a live deal. Close the deal first if it really isn't a fit."))
        else:
            result.prospects_rejected += await mark(session, account, reason, by, now)
            result.changed += 1
    return result


async def undo(session, account: AccountRecord, by: uuid.UUID | None, now: datetime) -> int:
    """Puts back the account's status and the prospects this Not a fit rejected, if nobody has decided them since. Returns how many came back."""
    record = await open_record(session, account.id)
    if record is None:
        return 0
    why = prospect_reason(record.reason)
    restored = 0
    for was in record.prospects:
        person = await session.get(ProspectRecord, uuid.UUID(was["id"]), with_for_update=True)
        if person is None or person.prospect_status != "rejected" or person.rejected_reason != why:
            continue
        until = was.get("suppressed_until")
        person.prospect_status, person.rejected_reason, person.updated_at = was.get("status"), was.get("reason"), now
        person.prospect_suppressed_until = datetime.fromisoformat(until).date() if until else None
        restored += 1
    record.undone_at, record.undone_by_id = now, by
    session.add(AccountStatusChange(id=uuid.uuid4(), company_id=account.id, from_status=STATUS, to_status=record.prev_status, changed_by_id=by, changed_at=now, reason="Not a fit undone by an admin"))
    account.account_status, account.account_status_reason, account.updated_at = record.prev_status, record.prev_reason, now
    if account.icp_verdict == "Non-target":
        # It came from a verdict, so it needs a fresh one before it's prospected again.
        account.icp_check, account.icp_verdict = "needed", None
    return restored
