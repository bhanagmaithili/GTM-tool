"""Deal ↔ account ↔ prospect stakeholder linker.

89% of open deals had no linked contact, starving MEDDPICC + client engagement.
This reconciles a deal's stakeholders from data the deal ALREADY owns — zero
external cost, deal-scoped:

  1) the deal company's existing CRM contacts not yet linked,
  2) external attendees on the deal's meetings (create the contact + link it),
  3) external human participants on the deal's emails (create + link).

Contact creation is email-deduped and quality-filtered (internal domains, free
mail providers, and no-reply/automation noise are skipped), so it won't mint
junk. Idempotent: re-running only links/creates what's missing.
"""
from __future__ import annotations

import logging
import re
from uuid import UUID

from sqlalchemy import func, or_, update
from sqlmodel import select

from app.repositories.visibility import unscoped_for_background_job
from app.models.activity import Activity
from app.models.company import Company
from app.models.contact import Contact
from app.models.deal import Deal, DealContact
from app.models.meeting import Meeting
from app.repositories.deal import _is_noise_email_from
from app.services.internal_domains import get_internal_domains
from gtm.modules.deals.stakeholders import add_stakeholder
from gtm.modules.prospects.models import ProspectRecord
from gtm.platform import account_check
from gtm.platform.domains import is_internal_address

logger = logging.getLogger(__name__)

# Personal mailboxes can't be reliably attributed to a company account.
FREE_EMAIL_PROVIDERS = {
    "gmail.com", "googlemail.com", "yahoo.com", "yahoo.co.in", "outlook.com",
    "hotmail.com", "live.com", "icloud.com", "aol.com", "proton.me", "protonmail.com",
    "rediffmail.com", "ymail.com", "msn.com",
}

# Per-deal cap on newly-minted stakeholders, so one chatty thread can't flood a deal.
_MAX_NEW_PER_DEAL = 12
# Where these people came from, so they can be told apart from anyone prospecting or a rep added.
DEAL_PARTICIPANT = "deal_participant"


def _clean_email(addr: str | None) -> str:
    return (addr or "").strip().lower()


def _split_addrs(value: str | None) -> list[str]:
    if not value:
        return []
    return [p for p in re.split(r"[,;]", value) if p.strip()]


def _candidate_ok(email: str, internal_domains: set[str]) -> bool:
    """A real external company stakeholder — not us, not a personal inbox, not noise."""
    if not email or "@" not in email:
        return False
    domain = email.rsplit("@", 1)[1]
    if is_internal_address(email, internal_domains) or domain in FREE_EMAIL_PROVIDERS:
        return False
    if _is_noise_email_from(email):
        return False
    return True


def _name_from(name: str, email: str) -> tuple[str, str]:
    """Best-effort (first, last). `contacts.last_name` is NOT NULL, so last is
    always a string ("" when there's only one token)."""
    parts = (name or "").split()
    if parts:
        return parts[0], " ".join(parts[1:])
    # Derive from the email local part, splitting on . / _ (e.g. raghav.shastri).
    bits = [b for b in re.split(r"[._]+", email.split("@", 1)[0]) if b]
    if len(bits) >= 2:
        return bits[0].title(), " ".join(b.title() for b in bits[1:])
    return (bits[0].title() if bits else "Contact"), ""


async def reconcile_deal_stakeholders(
    session,
    deal: Deal,
    *,
    create_from_signals: bool = True,
    internal_domains: set[str] | None = None,
) -> dict:
    """Attach stakeholders to a deal from its own account + meetings + emails.

    Returns {"linked": n, "created": n}. No-ops on a deal with no company_id
    (can't anchor a contact to an account).

    `internal_domains` lets batch callers (the nightly health task) fetch the
    workspace's internal-domain set once instead of once per deal; when None
    it is fetched here exactly as before.
    """
    if not deal.company_id:
        return {"linked": 0, "created": 0}

    existing_links: set[UUID] = {
        row[0]
        for row in (
            await session.execute(select(DealContact.contact_id).where(DealContact.deal_id == deal.id))
        ).all()
    }
    linked = 0
    created = 0

    account = (await account_check.load(session, [deal.id]))[deal.id]

    async def _link(contact_id: UUID) -> None:
        nonlocal linked
        if contact_id in existing_links:
            return
        if await add_stakeholder(session, deal.id, contact_id, role="auto_linked", account=account):
            existing_links.add(contact_id)
            linked += 1

    def _sync_stakeholder_count() -> None:
        # Keep the denormalized counter true to the links we just made, in the
        # SAME session — this writer previously skipped it, which is one of the
        # three paths that drifted stakeholder_count on 151/689 prod deals.
        if deal.stakeholder_count != len(existing_links):
            deal.stakeholder_count = len(existing_links)
            session.add(deal)

    # 1) The account's existing contacts — link any not already on the deal.
    # Only id + email are used downstream, so don't load full Contact rows.
    by_email: dict[str, UUID] = {}
    company_contacts = (
        await session.execute(
            select(Contact.id, Contact.email).where(Contact.company_id == deal.company_id)
        )
    ).all()
    for contact_id, contact_email in company_contacts:
        if contact_email:
            by_email[contact_email.strip().lower()] = contact_id
        await _link(contact_id)

    if not create_from_signals:
        _sync_stakeholder_count()
        return {"linked": linked, "created": created}

    # Only mint a stakeholder when their email domain MATCHES the deal's account
    # domain — meeting/email threads include third parties (advisors, partners,
    # other vendors) we must NOT attribute to this company. Skip entirely when
    # the account has no real domain (placeholder ".unknown"); those deals get
    # stakeholders via domain backfill + paid enrichment instead.
    company = await session.get(Company, deal.company_id)
    company_domain = (getattr(company, "domain", "") or "").strip().lower()
    if not company_domain or company_domain.endswith(".unknown"):
        _sync_stakeholder_count()
        return {"linked": linked, "created": created}

    if internal_domains is None:
        internal_domains = await get_internal_domains(session)

    def _is_company_stakeholder(email: str) -> bool:
        return _candidate_ok(email, internal_domains) and email.rsplit("@", 1)[1] == company_domain

    # Gather stakeholder emails from the deal's own meetings + emails (domain-matched).
    candidates: dict[str, dict] = {}  # email -> {name, title}
    meeting_rows = (
        await session.execute(select(Meeting.deal_id, Meeting.attendees).where(or_(Meeting.deal_id == deal.id, Meeting.company_id == deal.company_id)))
    ).all()
    # The calendar has their real name, on any of the account's meetings. Email rows only hold the address.
    known: dict[str, dict] = {}
    for meeting_deal, attendees in meeting_rows:
        for attendee in attendees if isinstance(attendees, list) else []:
            if not isinstance(attendee, dict):
                continue
            email = _clean_email(attendee.get("email"))
            if not _is_company_stakeholder(email):
                continue
            seen = known.setdefault(email, {"name": "", "title": ""})
            seen["name"] = seen["name"] or (attendee.get("name") or "").strip()
            seen["title"] = seen["title"] or (attendee.get("title") or "").strip()
            if meeting_deal == deal.id:
                candidates[email] = seen

    email_acts = (
        await session.execute(
            select(Activity.email_from, Activity.email_to).where(
                Activity.deal_id == deal.id, func.lower(Activity.type) == "email"
            )
        )
    ).all()
    for email_from, email_to in email_acts:
        for raw in [email_from, *(_split_addrs(email_to))]:
            email = _clean_email(raw)
            if _is_company_stakeholder(email):
                candidates.setdefault(email, known.get(email) or {"name": "", "title": ""})

    for email, meta in candidates.items():
        if created >= _MAX_NEW_PER_DEAL:
            break
        if email in by_email:
            await _link(by_email[email])
            continue
        existing = (
            await session.execute(unscoped_for_background_job(Contact, "deal linker system work").where(func.lower(Contact.email) == email))
        ).scalars().first()
        if existing:
            by_email[email] = existing.id
            await _link(existing.id)
            continue
        first, last = _name_from(meta["name"], email)
        contact = Contact(
            first_name=first or "Contact",
            last_name=last,  # NOT NULL column — "" is valid, None is not
            email=email,
            title=meta["title"] or None,
            company_id=deal.company_id,
            # They belong to whoever works the account, so they show up on someone's list.
            assigned_to_id=getattr(company, "assigned_to_id", None),
            sdr_id=getattr(company, "sdr_id", None),
        )
        session.add(contact)
        await session.flush()
        await session.execute(update(ProspectRecord).where(ProspectRecord.id == contact.id).values(source=DEAL_PARTICIPANT))
        by_email[email] = contact.id
        await _link(contact.id)
        created += 1

    _sync_stakeholder_count()
    return {"linked": linked, "created": created}
