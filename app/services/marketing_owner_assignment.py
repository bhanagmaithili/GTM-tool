"""Assign the MARKETING AE/SDR of a shared account.

A shared account (regular Account Sourcing account that also has marketing
prospects) has its own marketing owner pair, separate from its sourcing AE/SDR.
Assigning from Marketing Inbound writes that pair and moves only the account's
MARKETING prospects; sourcing owners and sourcing prospects are never touched.
"""
from __future__ import annotations

from datetime import datetime
from types import SimpleNamespace
from typing import Optional
from uuid import UUID

from app.models.company import Company
from app.models.contact import Contact
from app.repositories.contact import ContactRepository
from app.services.marketing_share import is_shared_account


def uses_marketing_pair(origin: Optional[str], company: Company) -> bool:
    """Should an assignment request from `origin` write the marketing pair?"""
    return origin == "marketing" and is_shared_account(company)


def current_marketing_owner_id(company: Company, *, is_sdr: bool) -> Optional[UUID]:
    return company.marketing_sdr_id if is_sdr else company.marketing_ae_id


def marketing_owner_label(company: Company, *, is_sdr: bool) -> Optional[str]:
    if is_sdr:
        return company.marketing_sdr_name or company.marketing_sdr_email
    return company.marketing_ae_name or company.marketing_ae_email


async def apply_marketing_owner(session, company: Company, user, *, is_sdr: bool, previous_id: Optional[UUID]):
    """Set/clear the marketing AE or SDR and cascade to marketing prospects.

    Same rule as the sourcing cascade: the account's owners are always its
    prospects' (Rakesh, 4 Nov), so every marketing prospect follows. Clearing the
    slot leaves them as they are. Returns an object with `.moved` and
    `.kept_divergent` lists; nobody is kept any more, so the second is empty.
    """
    if is_sdr:
        company.marketing_sdr_id = user.id if user else None
        company.marketing_sdr_name = user.name if user else None
        company.marketing_sdr_email = user.email if user else None
    else:
        company.marketing_ae_id = user.id if user else None
        company.marketing_ae_name = user.name if user else None
        company.marketing_ae_email = user.email if user else None

    moved: list[Contact] = []
    kept: list[Contact] = []
    contacts = (
        await session.execute(
            ContactRepository.unscoped_for_background_job("marketing owner cascade to marketing prospects").where(
                Contact.company_id == company.id, Contact.lead_origin == "marketing"
            )
        )
    ).scalars().all()
    for contact in contacts:
        slot_id = contact.sdr_id if is_sdr else contact.assigned_to_id
        if user is None or slot_id == user.id:
            continue
        if is_sdr:
            contact.sdr_id = user.id if user else None
            contact.sdr_name = user.name if user else None
        else:
            contact.assigned_to_id = user.id if user else None
            contact.assigned_rep_email = user.email if user else None
        contact.updated_at = datetime.utcnow()
        session.add(contact)
        moved.append(contact)
    company.updated_at = datetime.utcnow()
    session.add(company)
    return SimpleNamespace(moved=moved, kept_divergent=kept)
