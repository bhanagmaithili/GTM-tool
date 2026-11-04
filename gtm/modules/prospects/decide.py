"""On the person themselves: answering "Waiting for review", asking for an email, and filling gaps in bulk."""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta

from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts.models import AccountRecord
from gtm.modules.migration import guards
from gtm.modules.migration.models import MigrationSettingsRecord
from gtm.modules.prospect_runs import batches, queueing
from gtm.modules.prospect_runs.schemas import FindStarted
from gtm.modules.prospect_runs.vocabulary import BUYING_ROLES, REJECT_SUPPRESS_DAYS
from gtm.modules.prospects import deciders
from gtm.modules.prospects.commands import mark_provenance
from gtm.modules.prospects.models import ProspectRecord
from gtm.platform.auth import Actor
from gtm.platform.audit import bind_actor
from gtm.platform.errors import Conflict, Forbidden, NotFound, Unprocessable

REVIEWING = deciders.REVIEWING
# Bulk lookups spend credits, so they go in small, deliberate batches, ten accounts to a run as the migration's do.
FIX_AT_ONCE = 50
ACCOUNTS_TO_A_RUN = 10
BULK_FIX = "needs_data"


class Reviewed(BaseModel):
    updated: int
    skipped: int


def _is_reviewer(actor: Actor) -> bool:
    return deciders.is_reviewer(actor)


def may_review(actor: Actor, contact: ProspectRecord, account: AccountRecord | None = None) -> bool:
    """Whoever decides them (prospects/deciders.py, spec 51.4), and anyone whose job is reviewing."""
    return deciders.may_review(actor, contact, account)


async def _contact(session: AsyncSession, prospect_id: uuid.UUID) -> ProspectRecord:
    contact = await session.get(ProspectRecord, prospect_id)
    if contact is None:
        raise NotFound("This prospect doesn't exist or was deleted.")
    return contact


async def review(
    session: AsyncSession, actor: Actor, prospect_id: uuid.UUID, decision: str, now: datetime, *, reason: str | None = None, buying_role: str | None = None
) -> FindStarted:
    contact = await _contact(session, prospect_id)
    account = await session.get(AccountRecord, contact.company_id) if contact.company_id else None
    if not may_review(actor, contact, account):
        raise Forbidden("Reviewing them is for the account's AE (its SDR when there's no AE), the rep whose retry found them, and reviewers.")
    if contact.do_not_contact:
        raise Conflict("This person asked not to be contacted, so they stay out.")
    if buying_role is not None and buying_role not in BUYING_ROLES:
        raise Unprocessable(f"The buying role is one of {', '.join(BUYING_ROLES)}.")
    await bind_actor(session, actor.user_id)
    contact.updated_at = now
    if buying_role is not None and buying_role != contact.buying_role:
        contact.buying_role = buying_role
        mark_provenance(contact, ["buying_role"], "manual", by=actor.user_id)
    if decision == "approve":
        contact.prospect_status, contact.prospect_suppressed_until, contact.rejected_reason = "ready", None, None
        await session.commit()
        return FindStarted(queued=False, detail="Approved. Campaigns can include them now.")
    contact.prospect_status, contact.prospect_suppressed_until = "rejected", now.date() + timedelta(days=REJECT_SUPPRESS_DAYS)
    contact.rejected_reason = " ".join((reason or "").split())[:2000] or None
    if decision == "reject" or contact.company_id is None:
        await session.commit()
        return FindStarted(queued=False, detail="Rejected. They get no campaign drafts.")
    section = await queueing.section_for(session, contact.company_id)
    slot = await queueing.usable_slot(session, "new", section)
    if slot is None:
        await session.commit()
        return FindStarted(queued=False, detail="Rejected, but the prospecting slot is off, so nobody's looking for a replacement.")
    company = await session.get(AccountRecord, contact.company_id)
    mode = "reverify" if company is not None and company.prospected_at else "new"
    run = await queueing.queue_run(session, slot, contact.company_id, mode, now, section=section, started_by=actor.user_id)
    await session.commit()
    return FindStarted(queued=run is not None, detail="Rejected. Looking for someone else at the account." if run else "Rejected. Someone's already finding this account's contacts.")


async def find_email(session: AsyncSession, actor: Actor, prospect_id: uuid.UUID, now: datetime) -> FindStarted:
    """Asks the Contact Fixer about this one person. Spends MoltSets credits, so only a person's click starts it."""
    if actor.impersonated_by or not (actor.is_admin or actor.role in ("ae", "sdr")):
        raise Forbidden("Finding an email is for AEs, SDRs and admins.")
    contact = await _contact(session, prospect_id)
    if contact.email:
        raise Conflict("They already have an email.")
    if contact.company_id is None:
        raise Conflict("They aren't on an account, so there's nowhere to look.")
    slot = await queueing.usable_slot(session, "fix_contact")
    if slot is None:
        raise Conflict("The Contact Fixer is switched off or has no webhook. An admin can set it in Settings → Agents & Workflows.")
    run = await queueing.queue_run(session, slot, contact.company_id, "fix_contact", now, section=await queueing.section_for(session, contact.company_id), contact_id=contact.id, started_by=actor.user_id)
    await session.commit()
    return FindStarted(queued=run is not None, detail="Looking for their email. It shows here in a few minutes." if run else "Someone's already looking for their email.")


async def review_many(session: AsyncSession, actor: Actor, prospect_ids: list[uuid.UUID], decision: str, now: datetime, *, reason: str | None = None) -> Reviewed:
    """The same answer for several people, by the same rule as one. Anyone it doesn't apply to is counted, not an error."""
    updated = skipped = 0
    for prospect_id in dict.fromkeys(prospect_ids):
        try:
            await review(session, actor, prospect_id, decision, now, reason=reason)
            updated += 1
        except (Forbidden, Conflict, NotFound):
            skipped += 1
    return Reviewed(updated=updated, skipped=skipped)


async def fix_contacts(session: AsyncSession, actor: Actor, prospect_ids: list[uuid.UUID], now: datetime) -> FindStarted:
    """Look up what's missing for these people, without phones. Only a reviewer's click starts it, as it spends MoltSets credits."""
    if not _is_reviewer(actor):
        raise Forbidden("Fixing contacts in bulk is for reviewers and admins.")
    slot = await queueing.usable_slot(session)
    if slot is None:
        raise Conflict("Prospecting is switched off or has no webhook. An admin can set it in Settings → Agents & Workflows.")
    state = await session.get(MigrationSettingsRecord, 1)
    budgets = guards.budgets_of(state) if state is not None else guards.DEFAULT_BUDGETS
    if state is not None and (full := await guards.out_of_room(session, state, now)):
        raise Conflict(full)
    people = (await session.scalars(select(ProspectRecord).where(ProspectRecord.id.in_(prospect_ids), ProspectRecord.do_not_contact.is_(False), ProspectRecord.company_id.is_not(None)))).all()
    wanted: dict[uuid.UUID, list[str]] = {}
    for person in people:
        if batches.lookups_without_phones(person):
            wanted.setdefault(person.company_id, []).append(str(person.id))
    if not wanted:
        return FindStarted(queued=False, detail="Nobody there is missing an email or LinkedIn that a lookup could find.")
    accounts = list(wanted)
    for start in range(0, len(accounts), ACCOUNTS_TO_A_RUN):
        chunk = accounts[start:start + ACCOUNTS_TO_A_RUN]
        batches.queue(session, slot, [(company_id, batches.ENRICH) for company_id in chunk], now, job=BULK_FIX, limits={"exa_per_account": budgets["exa_per_account"], "moltsets_records_per_account": budgets["moltsets_records_per_account_stop"]}, only_contacts=[person for company_id in chunk for person in wanted[company_id]], started_by=actor.user_id)
    await session.commit()
    looked_up = sum(len(ids) for ids in wanted.values())
    return FindStarted(queued=True, detail=f"Looking up {looked_up} {'person' if looked_up == 1 else 'people'} at {len(wanted)} {'account' if len(wanted) == 1 else 'accounts'}. No phone numbers.")
