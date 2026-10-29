"""LinkedIn lead sheet -> Marketing Inbound prospect.

One call per sheet row (First Name, Last Name, Email, Company, AI Summary, Date).
Every row is an MQL: it becomes a Marketing Inbound prospect on the LinkedIn Ads
channel, unassigned and without a deal. Existing people are never overwritten.

Outcomes: "created" | "duplicate" | "failed" (failures are kept in
``unprocessed_leads`` with the reason, and the sheet row is marked failed).
"""
from __future__ import annotations

import html
import logging
import re
from datetime import datetime
from types import SimpleNamespace
from typing import Any, Optional

from fastapi import BackgroundTasks, HTTPException
from sqlalchemy import func, select

from app.config import settings
from app.models.company import Company
from app.models.contact import Contact, ContactCreate
from app.models.sourcing_batch import SourcingBatch
from app.models.unprocessed_lead import UnprocessedLead
from app.models.user import User

logger = logging.getLogger(__name__)

ACTOR_NAME = "LinkedIn sheet automation"
_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def clean_row(raw: dict[str, Any]) -> dict[str, str]:
    def pick(*keys: str) -> str:
        for key in keys:
            value = raw.get(key)
            if value is not None and str(value).strip():
                return str(value).strip()
        return ""

    return {
        "first_name": pick("first_name", "First Name"),
        "last_name": pick("last_name", "Last Name"),
        "email": pick("email", "Email").lower(),
        "company": pick("company", "Company"),
        "ai_summary": pick("ai_summary", "AI Summary"),
        "date": pick("date", "Date"),
    }


def validate_row(row: dict[str, str]) -> Optional[str]:
    missing = [
        label
        for label, key in (("first name", "first_name"), ("last name", "last_name"), ("email", "email"), ("company", "company"))
        if not row[key]
    ]
    if missing:
        return "Missing " + ", ".join(missing)
    if not _EMAIL_RE.match(row["email"]):
        return f"Email looks invalid: {row['email']}"
    return None


def note_text(row: dict[str, str]) -> str:
    parts = ["LinkedIn lead (MQL)" + (f" dated {row['date']}" if row["date"] else "")]
    if row["ai_summary"]:
        parts.append(f"AI Summary: {row['ai_summary']}")
    return "\n".join(parts)


async def _record_failure(session, raw: dict[str, Any], reason: str) -> None:
    # "_email" is the cleaned address, so a resent row finds its earlier failure.
    session.add(UnprocessedLead(reason=reason, payload={**raw, "_email": clean_row(raw)["email"]}))
    await session.commit()


async def _resolve_earlier_failures(session, email: str) -> None:
    rows = (
        await session.execute(
            select(UnprocessedLead).where(
                UnprocessedLead.resolved_at.is_(None),
                func.lower(UnprocessedLead.payload["_email"].astext) == email,
            )
        )
    ).scalars().all()
    for lead in rows:
        lead.resolved_at = datetime.utcnow()
        session.add(lead)
    if rows:
        await session.commit()


async def process_lead(session, raw: dict[str, Any]) -> dict[str, Any]:
    from app.api.v1.endpoints.contacts import create_contact
    from app.repositories.company import CompanyRepository
    from app.repositories.contact import FREE_EMAIL_PROVIDERS, ContactRepository
    from app.services.contact_audit import set_audit_actor
    from app.services.marketing_share import mark_company_shared

    row = clean_row(raw)
    problem = validate_row(row)
    if problem:
        await _record_failure(session, raw, problem)
        return {"status": "failed", "reason": problem}

    actor = (
        await session.execute(
            select(User).where(func.lower(User.email) == settings.LINKEDIN_LEADS_ACTOR_EMAIL.strip().lower())
        )
    ).scalars().first()
    if actor is None:
        reason = "The automation user is not set up in the CRM"
        await _record_failure(session, raw, reason)
        return {"status": "failed", "reason": reason}
    set_audit_actor(SimpleNamespace(id=actor.id, name=ACTOR_NAME), "linkedin sheet automation")

    existing = (await session.execute(ContactRepository.email_uniqueness_conflict(row["email"]))).scalar_one_or_none()
    if existing:
        contact = await session.get(Contact, existing) if not isinstance(existing, Contact) else existing
        if contact is not None and contact.lead_origin != "marketing":
            # Already a regular prospect: add the marketing mark, leave owners alone.
            contact.lead_origin = "marketing"
            contact.marketing_added_at = contact.marketing_added_at or datetime.utcnow()
            contact.marketing_channel = contact.marketing_channel or settings.LINKEDIN_LEADS_CHANNEL
            session.add(contact)
            await session.commit()
        await _resolve_earlier_failures(session, row["email"])
        return {"status": "duplicate", "contact_id": str(contact.id) if contact else None}

    repo = CompanyRepository(session)
    email_domain = row["email"].rsplit("@", 1)[-1]
    business_domain = "" if email_domain in FREE_EMAIL_PROVIDERS else email_domain
    company = await repo.get_by_name(row["company"])
    if company is None and business_domain:
        company = await repo.get_by_domain(business_domain)
    shared = False
    if company is None and not business_domain:
        reason = f"New company '{row['company']}' with a personal email ({email_domain}): add the account in the CRM first, then resend"
        await _record_failure(session, raw, reason)
        return {"status": "failed", "reason": reason}
    if company is None:
        # The database refuses accounts without a sourcing batch, so each new
        # account gets its own one-row batch, like a manual account entry.
        batch = SourcingBatch(
            filename=f"LinkedIn sheet: {row['company']}",
            status="completed",
            total_rows=1,
            processed_rows=1,
            created_companies=1,
            created_by_id=actor.id,
            created_by_name=ACTOR_NAME,
            created_by_email=actor.email,
            meta={"origin": "marketing", "upload_mode": "linkedin_sheet"},
        )
        session.add(batch)
        await session.flush()
        company = Company(
            sourcing_batch_id=batch.id,
            name=row["company"],
            domain=business_domain,
            lead_origin="marketing",
            marketing_channel=settings.LINKEDIN_LEADS_CHANNEL,
            marketing_added_at=datetime.utcnow(),
            created_by_id=actor.id,
            created_by_name=ACTOR_NAME,
        )
        session.add(company)
        await session.commit()
        await session.refresh(company)
    elif company.lead_origin != "marketing":
        shared = True

    payload = ContactCreate(
        first_name=row["first_name"],
        last_name=row["last_name"],
        email=row["email"],
        company_id=company.id,
        marketing_channel=settings.LINKEDIN_LEADS_CHANNEL,
        additional_notes=note_text(row),
    )
    try:
        created = await create_contact(
            payload=payload,
            session=session,
            _user=actor,
            background_tasks=BackgroundTasks(),
            origin="marketing",
            skip_notify=True,
        )
    except HTTPException as exc:
        await session.rollback()
        reason = str(exc.detail)
        await _record_failure(session, raw, reason)
        return {"status": "failed", "reason": reason}

    contact_id = getattr(created, "id", None)
    if shared:
        fresh = await session.get(Company, company.id)
        if fresh is not None and mark_company_shared(fresh, settings.LINKEDIN_LEADS_CHANNEL):
            session.add(fresh)
            await session.commit()
    await _resolve_earlier_failures(session, row["email"])
    return {
        "status": "created",
        "contact_id": str(contact_id) if contact_id else None,
        "company": company.name,
        "name": f"{row['first_name']} {row['last_name']}".strip(),
        "email": row["email"],
        "ai_summary": row["ai_summary"],
        "date": row["date"],
    }


def recipients() -> list[str]:
    return [e.strip() for e in settings.LINKEDIN_LEADS_EMAIL_TO.split(",") if e.strip()]


def build_lead_email(result: dict[str, Any]) -> tuple[str, str, str]:
    name = result.get("name") or result.get("email") or "New lead"
    company = result.get("company") or ""
    subject = f"New LinkedIn MQL: {name}" + (f" ({company})" if company else "")
    link = f"{settings.FRONTEND_URL.rstrip('/')}/prospects/{result['contact_id']}" if result.get("contact_id") else ""
    lines = [("Name", name), ("Company", company), ("Email", result.get("email")), ("Lead date", result.get("date")), ("AI Summary", result.get("ai_summary"))]
    lines = [(k, v) for k, v in lines if v]
    plain = "A new MQL came in from the LinkedIn lead sheet.\n\n" + "\n".join(f"{k}: {v}" for k, v in lines)
    rows = "".join(
        f'<tr><td style="padding:4px 12px 4px 0;color:#55657a;vertical-align:top;">{html.escape(k)}</td>'
        f'<td style="padding:4px 0;">{html.escape(str(v))}</td></tr>'
        for k, v in lines
    )
    body = (
        '<p style="font-family:-apple-system,sans-serif;font-size:14px;">A new MQL came in from the LinkedIn lead sheet.</p>'
        f'<table style="font-family:-apple-system,sans-serif;font-size:14px;border-collapse:collapse;">{rows}</table>'
    )
    if link:
        plain += f"\n\nOpen in CRM: {link}"
        body += f'<p style="font-family:-apple-system,sans-serif;font-size:14px;"><a href="{html.escape(link)}">Open in CRM</a></p>'
    return subject, plain, body


async def send_lead_email(result: dict[str, Any]) -> None:
    """Fire-and-forget: never raises into the request."""
    try:
        from app.services.account_assignment_notify import _dedupe_emails, _send_to_recipients

        to = _dedupe_emails(recipients())
        if not to:
            return
        subject, plain, body = build_lead_email(result)
        await _send_to_recipients(subject, plain, body, to, log_ref="linkedin-lead")
    except Exception:
        logger.exception("linkedin lead email failed")
