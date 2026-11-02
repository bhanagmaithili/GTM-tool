"""What the screens show about an address: the flag, any check under way, and what the last one found. In a few reads however many people."""
from __future__ import annotations

import uuid
from collections.abc import Iterable
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.intent.models import IntentSignalRecord
from gtm.modules.prospect_runs import email_doubts as doubts
from gtm.modules.prospect_runs.email_schemas import EmailCheck
from gtm.modules.prospect_runs.vocabulary import FIX_SLOT, VERIFY_EMAIL
from gtm.modules.sequences.engine import settings as sequence_settings
from gtm.modules.sequences.timing import day_start, zone
from gtm.modules.sequences.vocabulary import outreach_settings
from gtm.modules.sourcing.models import StudioRunRecord
from gtm.modules.sourcing.vocabulary import ACTIVE_RUN_STATES

# A check takes seconds. If it's still going after this, something went wrong and the rep can try again.
GIVE_UP = timedelta(minutes=3)
_NOT_COUNTED = ("failed_to_start",)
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


async def checks_left(session: AsyncSession, person: uuid.UUID, now: datetime) -> int:
    conf = await sequence_settings(session)
    used = await session.scalar(select(func.count()).select_from(_checks().where(_r.started_by_id == person, _r.queued_at >= day_start(now, zone(conf.get("workspace_timezone"))), _r.status.not_in(_NOT_COUNTED)).subquery())) or 0
    return max(0, int(outreach_settings(conf)["email_checks_per_day"]) - used)


def state_of(contact: Any, account: Any, *, run: StudioRunRecord | None, moved: datetime | None, left: int | None, now: datetime) -> EmailCheck:
    """One person's address as a card shows it. A run is about the address it started with; a person's new address starts clean."""
    domain, aliases = (account.domain, account.additional_domains) if account is not None else (None, None)
    reasons = doubts.doubts_of(contact, domain, aliases, moved_at=moved, now=now)
    saved = doubts.recent(contact, now)
    has_address = "@" in doubts.address_of(contact)
    this_address = run is not None and str((run.request or {}).get("email") or "").strip().lower() == doubts.address_of(contact)
    if this_address and run.status in ACTIVE_RUN_STATES and not running_too_long(run, now):
        return EmailCheck(doubts=reasons, state="checking", checks_left=left)
    gave_up = this_address and (running_too_long(run, now) or (run.status in ("failed", "no_result", "failed_to_start", "cancelled") and (saved is None or saved.checked_at is None or saved.checked_at < run.queued_at)))
    if gave_up:
        return EmailCheck(doubts=reasons, state="failed", can_check=has_address, checks_left=left)
    if saved is None:
        return EmailCheck(doubts=reasons, can_check=has_address, checks_left=left)
    unsettled = saved.verdict in (doubts.MOVED, doubts.UNVERIFIED) and saved.decision is None and not doubts.is_bounced(contact)
    return EmailCheck(
        doubts=reasons, state=saved.verdict, checked_at=saved.checked_at, grade=saved.grade, suggested_email=saved.suggested_email if saved.decision is None else None, note=saved.note, decision=saved.decision, can_send_anyway=unsettled, checks_left=left,
    )  # fmt: skip


async def for_people(session: AsyncSession, people: Iterable[tuple[Any, Any]], rep: uuid.UUID | None, now: datetime) -> dict[uuid.UUID, EmailCheck]:
    """Each person's address, given (contact, account) pairs."""
    pairs = {contact.id: (contact, account) for contact, account in people}
    if not pairs:
        return {}
    runs, moves = await last_runs(session, pairs), await moved_at(session, pairs)
    left = await checks_left(session, rep, now) if rep else None
    return {key: state_of(contact, account, run=runs.get(key), moved=moves.get(key), left=left, now=now) for key, (contact, account) in pairs.items()}


async def for_person(session: AsyncSession, contact: Any, account: Any, now: datetime, rep: uuid.UUID | None = None) -> EmailCheck:
    return (await for_people(session, [(contact, account)], rep, now))[contact.id]
