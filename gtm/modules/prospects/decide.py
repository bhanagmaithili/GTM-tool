"""On the person themselves: answering "Waiting for review", and asking for an email that's missing."""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts.models import AccountRecord
from gtm.modules.prospect_runs import queueing
from gtm.modules.prospect_runs.schemas import FindStarted
from gtm.modules.prospect_runs.vocabulary import REJECT_SUPPRESS_DAYS
from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.sourcing.models import SourcingAccountRecord
from gtm.platform.auth import Actor
from gtm.platform.audit import bind_actor
from gtm.platform.errors import Conflict, Forbidden, NotFound

REVIEWING = ("review_sales_sourcing", "review_partner_sourcing")


def may_review(actor: Actor, contact: ProspectRecord) -> bool:
    """Whoever prospected them: their SDR, or their AE when there's no SDR. And anyone whose job is reviewing."""
    if actor.impersonated_by:
        return False
    if actor.is_admin or any(actor.can(capability) for capability in REVIEWING):
        return True
    return actor.user_id == (contact.sdr_id or contact.assigned_to_id)


async def _contact(session: AsyncSession, prospect_id: uuid.UUID) -> ProspectRecord:
    contact = await session.get(ProspectRecord, prospect_id)
    if contact is None:
        raise NotFound("This prospect doesn't exist or was deleted.")
    return contact


async def _section(session: AsyncSession, company_id: uuid.UUID) -> str:
    found = await session.scalar(select(SourcingAccountRecord.section).where(SourcingAccountRecord.company_id == company_id, SourcingAccountRecord.is_test.is_(False)).limit(1))
    return found or "sales"


async def review(session: AsyncSession, actor: Actor, prospect_id: uuid.UUID, decision: str, now: datetime) -> FindStarted:
    contact = await _contact(session, prospect_id)
    if not may_review(actor, contact):
        raise Forbidden("Reviewing them is for their SDR, or their AE when there's no SDR, and for reviewers.")
    if contact.do_not_contact:
        raise Conflict("This person asked not to be contacted, so they stay out.")
    await bind_actor(session, actor.user_id)
    contact.updated_at = now
    if decision == "approve":
        contact.prospect_status, contact.prospect_suppressed_until = "ready", None
        await session.commit()
        return FindStarted(queued=False, detail="Approved. Campaigns can include them now.")
    contact.prospect_status, contact.prospect_suppressed_until = "rejected", now.date() + timedelta(days=REJECT_SUPPRESS_DAYS)
    if decision == "reject" or contact.company_id is None:
        await session.commit()
        return FindStarted(queued=False, detail="Rejected. They get no campaign drafts.")
    slot = await queueing.usable_slot(session)
    if slot is None:
        await session.commit()
        return FindStarted(queued=False, detail="Rejected, but the prospecting slot is off, so nobody's looking for a replacement.")
    company = await session.get(AccountRecord, contact.company_id)
    mode = "reverify" if company is not None and company.prospected_at else "new"
    run = await queueing.queue_run(session, slot, contact.company_id, mode, now, section=await _section(session, contact.company_id), started_by=actor.user_id)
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
    run = await queueing.queue_run(session, slot, contact.company_id, "fix_contact", now, section=await _section(session, contact.company_id), contact_id=contact.id, started_by=actor.user_id)
    await session.commit()
    return FindStarted(queued=run is not None, detail="Looking for their email. It shows here in a few minutes." if run else "Someone's already looking for their email.")
