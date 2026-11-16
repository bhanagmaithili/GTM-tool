"""Shared Marketing Inbound accounts.

An account is in Marketing Inbound when it is marketing-only (lead_origin ==
"marketing") OR shared: a regular Account Sourcing account that also has a
Marketing Inbound prospect (marketing_shared_at set). A shared account stays in
Account Sourcing with its sourcing AE/SDR and also appears in Marketing Inbound
with its own marketing AE/SDR (marketing_ae_* / marketing_sdr_*). For
marketing-only accounts the normal AE/SDR columns ARE the marketing owners.
"""
from __future__ import annotations

from datetime import datetime
from typing import Optional

from sqlalchemy import case, or_

from app.models.company import Company


def marketing_account_clause():
    """SQL: the account belongs in Marketing Inbound's Accounts view."""
    return or_(Company.lead_origin == "marketing", Company.marketing_shared_at.is_not(None))


def is_shared_account(company: Company) -> bool:
    return company.lead_origin != "marketing" and company.marketing_shared_at is not None


def marketing_ae_id_expr():
    """SQL: the AE shown/filtered in Marketing Inbound."""
    return case((Company.lead_origin == "marketing", Company.assigned_to_id), else_=Company.marketing_ae_id)


def marketing_sdr_id_expr():
    """SQL: the SDR shown/filtered in Marketing Inbound."""
    return case((Company.lead_origin == "marketing", Company.sdr_id), else_=Company.marketing_sdr_id)


def marketing_owner_ids(company: Company) -> tuple[Optional[object], Optional[object]]:
    """(AE id, SDR id) that count as the account's marketing owners."""
    if company.lead_origin == "marketing":
        return company.assigned_to_id, company.sdr_id
    return company.marketing_ae_id, company.marketing_sdr_id


def marketing_owner_names(company: Company) -> tuple[Optional[str], Optional[str]]:
    if company.lead_origin == "marketing":
        return (company.assigned_rep_name or company.assigned_rep), company.sdr_name
    return company.marketing_ae_name, company.marketing_sdr_name


ATTRIBUTION_KEYS = ("campaign", "asset", "utm_source", "utm_medium", "utm_campaign", "utm_content", "utm_term", "landing_page_url", "asset_id")


def clean_attribution(value: object) -> Optional[dict]:
    """A lead's campaign / asset / UTM fields as stored: only the known keys, as short text; None when nothing is left. Never raises."""
    if not isinstance(value, dict):
        return None
    found = {}
    for key in ATTRIBUTION_KEYS:
        text = " ".join(str(value.get(key) or "").split())[: 2000 if key == "landing_page_url" else 200]
        if text:
            found[key] = text
    return found or None


def carry_attribution(record: object, value: object) -> bool:
    """Give a company, contact or deal the lead's attribution when it has none: the first touch wins and is never overwritten."""
    incoming = clean_attribution(value)
    if incoming is None or getattr(record, "marketing_attribution", None):
        return False
    record.marketing_attribution = incoming  # type: ignore[attr-defined]
    return True


def mark_company_shared(company: Company, channel: Optional[str]) -> bool:
    """Flag a regular account as also being in Marketing Inbound. Returns True if newly shared."""
    if company.lead_origin == "marketing" or company.marketing_shared_at is not None:
        return False
    now = datetime.utcnow()
    company.marketing_shared_at = now
    company.marketing_added_at = company.marketing_added_at or now
    if channel and not company.marketing_channel:
        company.marketing_channel = channel
    return True
