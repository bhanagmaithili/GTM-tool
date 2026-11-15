"""What the screens show about an address: the flag, any check under way, and what the last one found. In a few reads however many people."""
from __future__ import annotations

import uuid
from collections.abc import Iterable
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.intent.models import IntentSignalRecord
from gtm.modules.prospect_runs import domain_fit
from gtm.modules.prospect_runs import email_doubts as doubts
from gtm.modules.prospect_runs.email_schemas import EmailCheck
from gtm.modules.prospect_runs.vocabulary import FIX_SLOT, VERIFY_EMAIL
from gtm.modules.sourcing.models import StudioRunRecord
from gtm.modules.sourcing.vocabulary import ACTIVE_RUN_STATES

# A check takes seconds. If it's still going after this, something went wrong and the rep can try again.
GIVE_UP = timedelta(minutes=3)
_MOVES = ("job_change", "left_company", "champion_moved")
_r = StudioRunRecord


def _checks() -> Any:
    return select(_r).where(_r.job_slot == FIX_SLOT, _r.request["mode"].astext == VERIFY_EMAIL)


def running_too_long(run: StudioRunRecord, now: datetime) -> bool:
    return run.status in ACTIVE_RUN_STATES and now - run.queued_at >= GIVE_UP


async def last_runs(session: AsyncSession, contact_ids: Iterable[uuid.UUID]) -> dict[uuid.UUID, StudioRunRecord]:
    wanted = [str(contact_id) for contact_id in contact_ids]
    if not wanted:
        return {}
    rows = (await session.scalars(_checks().where(_r.request["contact_id"].astext.in_(wanted)).order_by(_r.queued_at))).all()
    return {uuid.UUID(run.request["contact_id"]): run for run in rows}


async def moved_at(session: AsyncSession, contact_ids: Iterable[uuid.UUID]) -> dict[uuid.UUID, datetime]:
    """When a job change last came in for each of these people."""
    wanted = list(contact_ids)
    if not wanted:
        return {}
    s = IntentSignalRecord
    return dict((await session.execute(select(s.contact_id, func.max(s.created_at)).where(s.contact_id.in_(wanted), s.type.in_(_MOVES)).group_by(s.contact_id))).tuples().all())


async def progress(session: AsyncSession, sequence_id: uuid.UUID, now: datetime) -> tuple[int, int]:
    """The last Validate flagged emails here: how many it started and how many are still to come back. Zeroes once it's done."""
    job = await session.scalar(_checks().with_only_columns(_r.request["flagged_job"].astext).where(_r.request["flagged_sequence"].astext == str(sequence_id)).order_by(_r.queued_at.desc()).limit(1))
    if not job:
        return 0, 0
    rows = (await session.scalars(_checks().where(_r.request["flagged_job"].astext == job))).all()
    going = sum(1 for run in rows if run.status in ACTIVE_RUN_STATES and not running_too_long(run, now))
    return (len(rows), going) if going else (0, 0)


def state_of(contact: Any, account: Any, *, run: StudioRunRecord | None, moved: datetime | None, now: datetime, fit: domain_fit.Known = domain_fit.EMPTY) -> EmailCheck:
    """One person's address as a card shows it. A run is about the address it started with; a person's new address starts clean.
    ``fit`` is what the AI domain check knows about the account (nothing while it's off)."""
    domain, aliases, company_id = (account.domain, account.additional_domains, account.id) if account is not None else (None, None, None)
    reasons = doubts.doubts_of(contact, domain, aliases, moved_at=moved, now=now, accepted=fit.aliases(company_id), ai_reasons=fit.reasons(company_id))
    saved = doubts.recent(contact, now)
    has_address = "@" in doubts.address_of(contact)
    this_address = run is not None and str((run.request or {}).get("email") or "").strip().lower() == doubts.address_of(contact)
    if this_address and run.status in ACTIVE_RUN_STATES and not running_too_long(run, now):
        return EmailCheck(doubts=reasons, state="checking")
    gave_up = this_address and (running_too_long(run, now) or (run.status in ("failed", "no_result", "failed_to_start", "cancelled") and (saved is None or saved.checked_at is None or saved.checked_at < run.queued_at)))
    if gave_up:
        return EmailCheck(doubts=reasons, state="failed", can_check=has_address)
    if saved is None:
        return EmailCheck(doubts=reasons, can_check=has_address)
    unsettled = saved.verdict in (doubts.MOVED, doubts.UNVERIFIED) and saved.decision is None and not doubts.is_bounced(contact)
    return EmailCheck(
        doubts=reasons, state=saved.verdict, checked_at=saved.checked_at, grade=saved.grade, suggested_email=saved.suggested_email if saved.decision is None else None, note=saved.note, decision=saved.decision, can_send_anyway=unsettled,
    )  # fmt: skip


async def for_people(session: AsyncSession, people: Iterable[tuple[Any, Any]], rep: uuid.UUID | None, now: datetime) -> dict[uuid.UUID, EmailCheck]:
    """Each person's address, given (contact, account) pairs."""
    pairs = {contact.id: (contact, account) for contact, account in people}
    if not pairs:
        return {}
    runs, moves = await last_runs(session, pairs), await moved_at(session, pairs)
    fit = await domain_fit.lookup(session, {account.id for _, account in pairs.values() if account is not None})
    return {key: state_of(contact, account, run=runs.get(key), moved=moves.get(key), now=now, fit=fit) for key, (contact, account) in pairs.items()}


async def for_person(session: AsyncSession, contact: Any, account: Any, now: datetime, rep: uuid.UUID | None = None) -> EmailCheck:
    return (await for_people(session, [(contact, account)], rep, now))[contact.id]
