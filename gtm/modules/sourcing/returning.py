"""Accounts that come back are re-qualified on today's criteria before anything is spent on them (Rakesh, 5 Nov).

An account comes back when it waits in Annie's Older accounts to review, when a backlog snooze ends, when someone un-ignores
it, or when its review date passes (a set-aside, a Not a fit window). Each return is a row here, and goes to the Sourcing 3
qualifier (sourcing/qualify.py), at most DAILY_CAP a day. What happens next follows the verdict:
- Target: it's qualified. An ignored account goes back to Account Research, and it gets an intent watch, cold and DND too.
- Needs review: back to Account Research for Annie to verify, with the verdict and reason; no intent watch until she approves.
- Non-target: only the verdict is recorded. It stays where it was, off the watchlist; Annie marks it Not a fit or ignores it.
While it's being checked, its prospecting waits (the ICP gate), and Older accounts' prospecting waits for the verdict.

Nothing happens without a configured qualifier slot: no return is recorded, nothing is gated, and the watchlist is as before.
"""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import DateTime, ForeignKey, String, Text, func, select
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Mapped, mapped_column

from gtm.modules.accounts import icp_verdict
from gtm.modules.accounts.models import AccountRecord
from gtm.modules.accounts.vocabulary import UNRESOLVED_DOMAIN_SUFFIX
from gtm.modules.sourcing.models import SourcingAccountRecord, StudioJobSlotRecord
from gtm.modules.sourcing.queue_schemas import ReturnTag
from gtm.platform.db import Base

SLOT = "sourcing.qualify"  # qualify.SLOT; that module reads this one
DAILY_CAP = 50
WATCH_DAYS = 30  # a qualified return stays on the hot schedule this long
OLDER, SNOOZE, UNIGNORED, REVIEW_DATE = "older_review", "snooze_woke", "unignored", "review_date_passed"
WAITING, QUEUED, CHECKING, DECIDED, FAILED = "waiting", "queued", "checking", "decided", "failed"
OPEN = (WAITING, QUEUED, CHECKING)
TARGET, NEEDS_REVIEW, NON_TARGET = "Target", "Needs review", icp_verdict.NON_TARGET
_REVIEW_DATE_REASONS = ("review_later", "not_a_fit")


class AccountReturnRecord(Base):
    __tablename__ = "account_returns"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    company_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("companies.id", ondelete="CASCADE"))
    why: Mapped[str] = mapped_column(String(24))
    sourcing_account_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    status: Mapped[str] = mapped_column(String(16), default=WAITING)
    verdict: Mapped[str | None] = mapped_column(String(16))
    reason: Mapped[str | None] = mapped_column(Text)
    returned_at: Mapped[datetime] = mapped_column(DateTime)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime)
    approved_by_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))


_r = AccountReturnRecord


async def slot_ready(session: AsyncSession) -> bool:
    slot = await session.get(StudioJobSlotRecord, SLOT)
    return slot is not None and slot.ready


async def came_back(session: AsyncSession, company_id: uuid.UUID | None, why: str, now: datetime, *, sourcing_account_id: uuid.UUID | None = None, require_slot: bool = True) -> AccountReturnRecord | None:
    """Records the return, once while one is open. None when there's no qualifier to send it to: nothing changes then. A tool that
    queues accounts for it ahead of the slot (send_to_older_review) records them anyway: nothing is sent or gated until it's set up."""
    if company_id is None or (require_slot and not await slot_ready(session)):
        return None
    found = await session.scalar(select(_r).where(_r.company_id == company_id, _r.status.in_(OPEN)).limit(1))
    if found is not None:
        return found
    row = _r(id=uuid.uuid4(), company_id=company_id, why=why, sourcing_account_id=sourcing_account_id, status=WAITING, returned_at=now)
    session.add(row)
    return row


async def scan(session: AsyncSession, now: datetime) -> int:
    """The returns nobody clicks: older accounts waiting for Annie that were never re-qualified, and review dates that passed."""
    if not await slot_ready(session):
        return 0
    from gtm.modules.migration import eligibility
    from gtm.modules.migration.models import MigrationAccountPlanRecord as _p

    added = 0
    older = (await session.scalars(
        select(_p.company_id).where(_p.status.in_(eligibility.OLDER_WAITING), _p.company_id.not_in(select(_r.company_id).where(_r.why == OLDER)))
    )).all()  # fmt: skip
    for company_id in older:
        added += await came_back(session, company_id, OLDER, now) is not None
    s = SourcingAccountRecord
    since = select(_r.id).where(_r.sourcing_account_id == s.id, _r.returned_at >= s.review_after).exists()
    passed = (await session.execute(
        select(s.id, s.company_id).where(s.status == "ignored", s.ignore_reason.in_(_REVIEW_DATE_REASONS), s.review_after <= now.date(), s.company_id.is_not(None), s.is_test.is_(False), ~since)
    )).all()  # fmt: skip
    for row in passed:
        added += await came_back(session, row.company_id, REVIEW_DATE, now, sourcing_account_id=row.id) is not None
    await session.commit()
    return added


async def send_due(session: AsyncSession, now: datetime, *, cap: int = DAILY_CAP) -> int:
    """Up to the day's cap, oldest first, into the qualifier's queue. Each is gated (its prospecting waits) until its verdict."""
    if not await slot_ready(session):
        return 0
    day = datetime(now.year, now.month, now.day)
    room = cap - (await session.scalar(select(func.count()).select_from(_r).where(_r.sent_at >= day)) or 0)
    if room <= 0:
        return 0
    rows = (await session.scalars(select(_r).where(_r.status == WAITING).order_by(_r.returned_at, _r.id).limit(room).with_for_update(skip_locked=True))).all()
    for row in rows:
        account = await session.get(AccountRecord, row.company_id)
        if account is None or account.deleted_at is not None or (account.domain or "").endswith(UNRESOLVED_DOMAIN_SUFFIX):
            row.status, row.decided_at, row.reason = FAILED, now, "No account or no domain to check"
            continue
        account.icp_check, account.updated_at = icp_verdict.NEEDED, now
        row.status, row.sent_at = QUEUED, now
    await session.commit()
    return len(rows)


def queued_ids() -> Any:
    """Accounts sent to the qualifier and not decided yet."""
    return select(_r.company_id).where(_r.status.in_((QUEUED, CHECKING)))


async def being_checked(session: AsyncSession, company_ids: list[uuid.UUID]) -> None:
    rows = (await session.scalars(select(_r).where(_r.company_id.in_(company_ids), _r.status == QUEUED))).all() if company_ids else []
    for row in rows:
        row.status = CHECKING


async def _open(session: AsyncSession, company_id: uuid.UUID) -> AccountReturnRecord | None:
    return await session.scalar(select(_r).where(_r.company_id == company_id, _r.status.in_((QUEUED, CHECKING))).order_by(_r.returned_at.desc()).limit(1))


async def is_returning(session: AsyncSession, company_id: uuid.UUID) -> bool:
    return await _open(session, company_id) is not None


def _note(row: SourcingAccountRecord, text: str, now: datetime) -> None:
    row.routing_notes = [*(row.routing_notes or []), {"reason": text, "at": now.isoformat(), "routed_from": "requalify"}]


async def _row_of(session: AsyncSession, ret: AccountReturnRecord) -> SourcingAccountRecord | None:
    return await session.get(SourcingAccountRecord, ret.sourcing_account_id) if ret.sourcing_account_id else None


async def decided(session: AsyncSession, company_id: uuid.UUID, verdict: str, reason: str | None, now: datetime) -> None:
    """The qualifier (or a person, by hand) gave its verdict: record it, and move an ignored account back only if it qualified."""
    ret = await _open(session, company_id)
    if ret is None:
        return
    ret.status, ret.verdict, ret.reason, ret.decided_at = DECIDED, verdict, reason, now
    if verdict == TARGET:
        ret.approved_at = now
    row = await _row_of(session, ret)
    if row is None or row.status != "ignored":
        return
    if verdict in (TARGET, NEEDS_REVIEW):
        row.status, row.ignore_reason, row.review_after, row.updated_at = "pending_review", None, None, now
        _note(row, f"Re-qualified on today's criteria: {verdict}{f' ({reason})' if reason else ''}. Back for review.", now)
    else:
        _note(row, f"Re-qualified on today's criteria: Non-target{f' ({reason})' if reason else ''}. Left ignored.", now)


async def failed(session: AsyncSession, company_id: uuid.UUID, now: datetime) -> None:
    """No verdict came back. An account someone un-ignored goes back for review as before; anything else stays where it is."""
    ret = await _open(session, company_id)
    if ret is None:
        return
    ret.status, ret.decided_at = FAILED, now
    row = await _row_of(session, ret)
    if row is not None and ret.why == UNIGNORED and row.status == "ignored":
        row.status, row.ignore_reason, row.review_after, row.updated_at = "pending_review", None, None, now
        _note(row, "Re-qualifying didn't come back: back for review by hand.", now)


async def annie_approved(session: AsyncSession, company_ids: list[uuid.UUID], actor_id: uuid.UUID | None, now: datetime) -> None:
    """A Needs review return Annie has now approved: it's qualified, and gets its intent watch."""
    rows = (await session.scalars(
        select(_r).where(_r.company_id.in_(company_ids), _r.status == DECIDED, _r.verdict == NEEDS_REVIEW, _r.approved_at.is_(None))
    )).all() if company_ids else []  # fmt: skip
    for row in rows:
        row.approved_at, row.approved_by_id = now, actor_id


def _latest() -> Any:
    return select(_r).distinct(_r.company_id).order_by(_r.company_id, _r.returned_at.desc()).subquery()


def unwatched_ids() -> Any:
    """Accounts the watchlist leaves off (deals aside): being re-qualified, Non-target, or Needs review Annie hasn't approved."""
    latest = _latest()
    return select(latest.c.company_id).where(
        (latest.c.status.in_((QUEUED, CHECKING)))
        | ((latest.c.status == DECIDED) & (latest.c.verdict == NON_TARGET))
        | ((latest.c.status == DECIDED) & (latest.c.verdict == NEEDS_REVIEW) & latest.c.approved_at.is_(None))
    )


def watched(now: datetime) -> Any:
    """Qualified returns from the last WATCH_DAYS, with when they qualified: watched even when cold or DND."""
    latest = _latest()
    return select(latest.c.company_id, latest.c.approved_at).where(latest.c.status == DECIDED, latest.c.approved_at.is_not(None), latest.c.approved_at >= now - timedelta(days=WATCH_DAYS))


async def tags(session: AsyncSession, company_ids: list[uuid.UUID]) -> dict[uuid.UUID, ReturnTag]:
    """Each account's latest return, for the lists' tag."""
    if not company_ids:
        return {}
    latest = _latest()
    rows = (await session.execute(select(latest).where(latest.c.company_id.in_(company_ids)))).all()
    return {row.company_id: ReturnTag(status=row.status, verdict=row.verdict, reason=row.reason, why=row.why, approved=row.approved_at is not None) for row in rows if row.status != WAITING}
