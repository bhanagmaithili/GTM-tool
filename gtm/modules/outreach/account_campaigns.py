"""Campaigns at accounts in one go. From the Accounts list: pause them all, or skip each one's current step. From an account,
its rep's own "Stop for this account", the one way a whole account's campaigns end (never Not a fit by itself).

Skip is the one-step skip (engine.skip), the same as skipping a step on Review & send, until Rakesh decides what Skip
should mean for an account (4 Nov). A campaign the rep may not change, or a step a worker is already sending, is left and
counted.
"""
from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts.models import AccountRecord
from gtm.modules.outreach import pauses
from gtm.modules.outreach.schemas import PauseBody
from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.sequences import engine
from gtm.modules.sequences.actions import enrollment_for
from gtm.modules.sequences.models import EnrollmentRecord, RunRecord, SequenceRecord
from gtm.modules.sequences.vocabulary import OPEN_ENROLLMENT
from gtm.platform.auth import Actor
from gtm.platform.errors import Forbidden, NotFound

SKIPPABLE = ("scheduled", "waiting", "attention", "queued")


class PauseAccountsBody(PauseBody):
    """Pause every running campaign at several accounts at once, with one reason and comment."""

    ids: list[uuid.UUID] = Field(min_length=1, max_length=200)


class SkipAccountsBody(BaseModel):
    ids: list[uuid.UUID] = Field(min_length=1, max_length=200)
    dry_run: bool = Field(default=False, description="Count the steps it would skip, changing nothing (for the confirmation).")


class AccountsCampaignsResult(BaseModel):
    """What a bulk action did across the picked accounts. ``skipped`` are the ones the rep may not change, or a step already sending."""

    done: int
    skipped: int
    accounts: int


async def _accounts(session: AsyncSession, ids: list[uuid.UUID]) -> list[uuid.UUID]:
    found = list((await session.scalars(select(AccountRecord.id).where(AccountRecord.id.in_(list(dict.fromkeys(ids))), AccountRecord.deleted_at.is_(None)))).all())
    if not found:
        raise NotFound("Those accounts aren't in the CRM.")
    return found


async def pause_accounts(session: AsyncSession, actor: Actor, body: PauseAccountsBody, now: datetime) -> AccountsCampaignsResult:
    accounts = await _accounts(session, body.ids)
    done = skipped = 0
    for company_id in accounts:
        result = await pauses.pause_at(session, actor, company_id, body, now)
        done, skipped = done + result.paused, skipped + result.skipped
    await session.commit()
    return AccountsCampaignsResult(done=done, skipped=skipped, accounts=len(accounts))


async def skip_accounts(session: AsyncSession, actor: Actor, body: SkipAccountsBody) -> AccountsCampaignsResult:
    """The current step of every running campaign at the accounts; the campaign moves on to its next step."""
    accounts = await _accounts(session, body.ids)
    runs = (await session.execute(
        select(RunRecord, EnrollmentRecord.id).join(EnrollmentRecord, EnrollmentRecord.id == RunRecord.enrollment_id).join(ProspectRecord, ProspectRecord.id == EnrollmentRecord.contact_id)
        .where(ProspectRecord.company_id.in_(accounts), EnrollmentRecord.status == "active", RunRecord.status.in_(SKIPPABLE), RunRecord.step_number >= EnrollmentRecord.current_step)
        .order_by(RunRecord.enrollment_id, RunRecord.step_number)
    )).all()  # fmt: skip
    done = skipped = 0
    allowed: dict[uuid.UUID, bool] = {}
    seen: set[uuid.UUID] = set()
    for run, enrollment_id in runs:
        if enrollment_id in seen:
            continue  # one step each: the current one
        seen.add(enrollment_id)
        if enrollment_id not in allowed:
            try:
                await enrollment_for(session, actor, enrollment_id)
                allowed[enrollment_id] = True
            except Forbidden:
                allowed[enrollment_id] = False
        if not allowed[enrollment_id] or run.claimed_at is not None:
            skipped += 1
            continue
        if not body.dry_run:
            await engine.skip(session, run)
        done += 1
    if body.dry_run:
        await session.rollback()
    else:
        await session.commit()
    return AccountsCampaignsResult(done=done, skipped=skipped, accounts=len(accounts))


STOP_REASON = "stopped_for_account"


class StopLine(BaseModel):
    enrollment_id: uuid.UUID
    person: str
    campaign: str
    step: int
    status: str
    yours: bool = Field(description="False: not yours to stop, so it stays.")


class StopPreview(BaseModel):
    """What "Stop for this account" would end, for the confirmation to list."""

    company: str
    lines: list[StopLine]


async def _open_here(session: AsyncSession, actor: Actor, company_id: uuid.UUID) -> tuple[AccountRecord, list[tuple[EnrollmentRecord, StopLine]]]:
    account = await session.get(AccountRecord, company_id)
    if account is None or account.deleted_at is not None:
        raise NotFound("That account isn't in the CRM.")
    rows = (await session.execute(
        select(EnrollmentRecord, ProspectRecord.first_name, ProspectRecord.last_name, SequenceRecord.name).join(ProspectRecord, ProspectRecord.id == EnrollmentRecord.contact_id)
        .join(SequenceRecord, SequenceRecord.id == EnrollmentRecord.sequence_id).where(ProspectRecord.company_id == company_id, EnrollmentRecord.status.in_(OPEN_ENROLLMENT))
        .order_by(ProspectRecord.first_name, SequenceRecord.name)
    )).all()  # fmt: skip
    found = []
    for enrollment, first, last, campaign in rows:
        try:
            await enrollment_for(session, actor, enrollment.id)
            yours = True
        except Forbidden:
            yours = False
        person = " ".join(part for part in (first, last) if part) or "Unnamed prospect"
        found.append((enrollment, StopLine(enrollment_id=enrollment.id, person=person, campaign=campaign, step=enrollment.current_step or 1, status=enrollment.status, yours=yours)))
    return account, found


async def stop_preview(session: AsyncSession, actor: Actor, company_id: uuid.UUID) -> StopPreview:
    account, found = await _open_here(session, actor, company_id)
    return StopPreview(company=account.name, lines=[line for _, line in found])


async def stop_account(session: AsyncSession, actor: Actor, company_id: uuid.UUID, now: datetime) -> AccountsCampaignsResult:
    """Ends every open campaign at the account the rep may change. The rest stay, and are counted."""
    _, found = await _open_here(session, actor, company_id)
    done = 0
    for enrollment, line in found:
        if line.yours:
            await engine.end(session, enrollment, STOP_REASON, now=now)
            done += 1
    await session.commit()
    return AccountsCampaignsResult(done=done, skipped=len(found) - done, accounts=1)
