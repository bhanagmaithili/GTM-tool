"""Retry prospecting (spec 51.3): the account's AE or SDR, or an admin, runs the Prospecting Agent once more.

It's the backlog's Find contacts run, with everyone already at the account passed in (and the rejected kept out), so only
new people come back. What it finds waits for the rep who asked, whatever the role; it never goes back to Annie. It spends
MoltSets credits, so it's one retry per account per rep unless an admin allows another (Rakesh, 4 Nov), and the credit
budgets (31.10) stop it like any other run.
"""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta

from pydantic import BaseModel, Field
from sqlalchemy import DateTime, ForeignKey, Integer
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Mapped, mapped_column

from gtm.modules.accounts import icp_verdict
from gtm.modules.accounts.models import AccountRecord
from gtm.modules.accounts.vocabulary import INACTIVE_STATUSES, UNRESOLVED_DOMAIN_SUFFIX
from gtm.modules.migration import guards
from gtm.modules.migration.models import MigrationSettingsRecord
from gtm.modules.prospect_runs import queueing
from gtm.modules.prospect_runs.schemas import FindStarted
from gtm.platform.auth import Actor
from gtm.platform.db import Base
from gtm.platform.errors import Conflict, Forbidden, NotFound, Unprocessable
from gtm.platform.identity import UserRecord

# Each run spends MoltSets credits, and the people found a few hours ago haven't changed.
ASK_AGAIN_AFTER = timedelta(days=1)
RETRIES_PER_REP = 1


class RetryRecord(Base):
    __tablename__ = "prospect_retry"

    company_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("companies.id", ondelete="CASCADE"), primary_key=True)
    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    used: Mapped[int] = mapped_column(Integer, default=0)
    allowed: Mapped[int] = mapped_column(Integer, default=RETRIES_PER_REP)
    last_run_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    updated_at: Mapped[datetime] = mapped_column(DateTime)


class RetryState(BaseModel):
    may: bool = Field(description="Whether this person can run Retry prospecting on the account now.")
    used: int
    allowed: int
    reason: str | None = Field(None, description="Why not, when they can't.")


class AllowRetry(BaseModel):
    user_id: uuid.UUID


async def _account(session: AsyncSession, account_id: uuid.UUID) -> AccountRecord:
    company = await session.get(AccountRecord, account_id)
    if company is None or company.deleted_at is not None:
        raise NotFound("This account doesn't exist or was deleted.")
    return company


def _owns(actor: Actor, company: AccountRecord) -> bool:
    return actor.user_id in (company.assigned_to_id, company.sdr_id)


async def _record(session: AsyncSession, company_id: uuid.UUID, user_id: uuid.UUID) -> RetryRecord | None:
    return await session.get(RetryRecord, (company_id, user_id))


async def _why_not(session: AsyncSession, actor: Actor, company: AccountRecord, record: RetryRecord | None, now: datetime) -> str | None:
    if actor.impersonated_by or not (actor.is_admin or _owns(actor, company)):
        return "Retry prospecting is for the account's AE or SDR, and admins."
    if (company.domain or "").endswith(UNRESOLVED_DOMAIN_SUFFIX):
        return "This account has no real domain yet, so prospecting can't look for people there."
    if (company.account_status or "").lower() in INACTIVE_STATUSES:
        return "This account is parked, so it isn't being prospected."
    if await icp_verdict.is_gated(session, company.id):
        return "This account needs its ICP verdict before it's prospected. An admin or Annie can set it on the account."
    if not actor.is_admin and record is not None and record.used >= record.allowed:
        return "You've used your retry on this account. An admin can allow another."
    if company.prospected_at is not None and now - company.prospected_at < ASK_AGAIN_AFTER:
        return "Prospecting looked at this account in the last day. Check its people first, or try again tomorrow."
    return None


async def state(session: AsyncSession, actor: Actor, account_id: uuid.UUID, now: datetime) -> RetryState:
    company = await _account(session, account_id)
    record = await _record(session, company.id, actor.user_id)
    why = await _why_not(session, actor, company, record, now)
    return RetryState(may=why is None, used=record.used if record else 0, allowed=record.allowed if record else RETRIES_PER_REP, reason=why)


async def ask(session: AsyncSession, actor: Actor, account_id: uuid.UUID, now: datetime) -> FindStarted:
    company = await _account(session, account_id)
    record = await _record(session, company.id, actor.user_id)
    why = await _why_not(session, actor, company, record, now)
    if why is not None:
        raise Forbidden(why) if why.startswith("Retry prospecting is for") else Unprocessable(why) if why.startswith("This account has no real domain") else Conflict(why)
    budgets = await session.get(MigrationSettingsRecord, 1)
    if budgets is not None and (full := await guards.out_of_room(session, budgets, now)):
        raise Conflict(full)
    # The workspace's own prospecting slot (Partnerships 4a).
    section = await queueing.section_for(session, company.id)
    slot = await queueing.usable_slot(session, "new", section)
    if slot is None:
        raise Conflict("The prospecting slot is switched off or has no webhook. An admin can set it in Settings → Agents & Workflows.")
    run = await queueing.queue_run(session, slot, company.id, "new", now, section=section, started_by=actor.user_id, extra={"retry_by": str(actor.user_id)})
    if run is None:
        await session.commit()
        return FindStarted(queued=False, detail="Someone's already finding this account's contacts.")
    if record is None:
        record = RetryRecord(company_id=company.id, user_id=actor.user_id, used=0, allowed=RETRIES_PER_REP, updated_at=now)
        session.add(record)
    record.used, record.last_run_id, record.updated_at = record.used + 1, run.id, now
    await session.commit()
    return FindStarted(queued=True, detail="Looking for more people. What it finds waits for your review on the account in a few minutes.")


async def allow_more(session: AsyncSession, actor: Actor, account_id: uuid.UUID, user_id: uuid.UUID, now: datetime) -> RetryState:
    """An admin lets a rep retry once more on this account."""
    if actor.impersonated_by or not actor.is_admin:
        raise Forbidden("Allowing another retry is for admins.")
    company = await _account(session, account_id)
    if await session.get(UserRecord, user_id) is None:
        raise Unprocessable("That person isn't a teammate.")
    record = await _record(session, company.id, user_id)
    if record is None:
        record = RetryRecord(company_id=company.id, user_id=user_id, used=0, allowed=RETRIES_PER_REP, updated_at=now)
        session.add(record)
    record.allowed, record.updated_at = max(record.allowed, record.used) + 1, now
    await session.commit()
    return RetryState(may=record.used < record.allowed, used=record.used, allowed=record.allowed)
