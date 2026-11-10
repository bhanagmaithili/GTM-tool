"""What the prospecting workflow is told (spec 20.3)."""
from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.integrations.studio import StudioError
from gtm.modules.enrichment import providers
from gtm.modules.accounts.models import AccountRecord
from gtm.modules.prospect_runs import email_check
from gtm.modules.prospect_runs.vocabulary import ACCOUNT_MODES, MIN_READY, TARGET_COUNT, VERIFY_EMAIL
from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.sequences.rules import EMAIL_ELSEWHERE, contact_stop
from gtm.modules.sourcing.models import SourcingAccountRecord, StudioRunRecord

_a = SourcingAccountRecord
DO_NOT_REACH = frozenset({"do_not_contact", "unsubscribed"})


def is_suppressed(contact: Any, today: date) -> bool:
    """Do not contact, or rejected and still inside its 180 days."""
    if contact.do_not_contact or contact_stop(contact) in DO_NOT_REACH:
        return True
    return contact.prospect_status == "rejected" and contact.prospect_suppressed_until is not None and contact.prospect_suppressed_until >= today


async def latest_research(session: AsyncSession, company_id: uuid.UUID) -> SourcingAccountRecord | None:
    return await session.scalar(select(_a).where(_a.company_id == company_id, _a.is_test.is_(False)).order_by(_a.updated_at.desc().nulls_last(), _a.created_at.desc()).limit(1))


async def build(session: AsyncSession, run: StudioRunRecord, now: datetime) -> dict[str, Any]:
    request = run.request or {}
    if request.get("mode") == VERIFY_EMAIL:
        return await email_check.payload(session, run, now)
    company = await session.get(AccountRecord, uuid.UUID(str(request.get("company_id"))))
    if company is None or company.deleted_at is not None:
        raise StudioError("That company was deleted before prospecting started.")
    serve = await providers.availability(session, now)
    found = await account_payload(session, company, request.get("mode"), request.get("contact_id"), now, serve=serve)
    run.counts = {**(run.counts or {}), "moltsets_unavailable": sorted(field for field, ok in serve.items() if not ok)}
    if request.get("mode") in ACCOUNT_MODES and "accounts" not in found:
        # The workflow works through its accounts list, as in a batch. Without one it found no account, did nothing and said failed (3 Nov on).
        found["accounts"] = [dict(found)]
    return found


async def account_payload(session: AsyncSession, company: AccountRecord, mode: str | None, contact_id: str | None, now: datetime, serve: dict[str, bool] | None = None) -> dict[str, Any]:
    serve = serve if serve is not None else await providers.availability(session, now)
    row = await latest_research(session, company.id)
    research = row.research if row is not None and isinstance(row.research, dict) else {}
    contacts = (await session.scalars(select(ProspectRecord).where(ProspectRecord.company_id == company.id).order_by(ProspectRecord.created_at))).all()
    today = now.date()
    suppressed = [contact for contact in contacts if is_suppressed(contact, today)]
    found = {
        "mode": mode,
        "company_id": str(company.id),
        "company_name": company.name,
        "domain": company.domain,
        "linkedin_company_url": research.get("linkedin_company_url") or research.get("linkedin_url"),
        "bucket": research.get("bucket"),
        "motion": row.motion if row is not None else None,
        "lead_package": row.lead_package if row is not None else None,
        "personas": research.get("personas") if isinstance(research.get("personas"), list) else [],
        "existing_contacts": [
            {"contact_id": str(contact.id), "name": contact.name, "title": contact.title, "email": contact.email, "email_status": "other_company" if contact.email_status == EMAIL_ELSEWHERE else contact.email_status, "phone": contact.phone, "linkedin_url": contact.linkedin_url, "buying_role": contact.buying_role, "prospect_status": contact.prospect_status}
            for contact in contacts if contact not in suppressed
        ],
        "suppressed_linkedin_urls": [contact.linkedin_url for contact in suppressed if contact.linkedin_url],
        "suppressed_emails": [contact.email for contact in suppressed if contact.email],
        "target_count": TARGET_COUNT,
        "min_count": MIN_READY,
        "contact_id": contact_id,
        # MoltSets is asked for a phone while it has tokens above the floor. At or below it the agent is told to leave phones out, so a shortage can't fail the run, and Apollo fills them.
        "skip_phone_lookup": not serve["phone"],
    }  # fmt: skip
    if mode == "reverify":
        # With contacts listed, Prospecting 1 skips the search and only fills in what's missing (spec 29.1).
        found["accounts"] = [{"company_id": found["company_id"], "company_name": found["company_name"], "domain": found["domain"], "contacts": found["existing_contacts"]}]
    return found
