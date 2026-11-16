"""Who outreach may reach. Staging runs on a copy of production's contacts, so outside production only the addresses listed here can get an email."""
from __future__ import annotations

from gtm.platform.config import get_settings


TEST_LEAD_ORIGIN = "marketing_test"  # a prospect made from a test lead (an internal address playing a lead): it runs the whole flow and is never sent to
TEST_LEAD_NOTE = "Not sent: this is a test lead, and nothing for a test lead ever goes outside."


def is_test_lead(contact: object) -> bool:
    return getattr(contact, "lead_origin", None) == TEST_LEAD_ORIGIN


def may_reach(address: str | None, contact: object = None) -> bool:
    """In production, anyone. Elsewhere, an address in ``OUTREACH_NONPROD_RECIPIENTS``, or one at a domain listed there as ``@domain``.
    Whatever the environment or switches, never a test lead's person (pass the prospect to have it checked)."""
    if is_test_lead(contact):
        return False
    settings = get_settings()
    if settings.is_production:
        return True
    cleaned = (address or "").strip().lower()
    listed = {item.strip().lower() for item in (settings.outreach_nonprod_recipients or "").split(",") if item.strip()}
    if not cleaned or not listed:
        return False
    return cleaned in listed or f"@{cleaned.rpartition('@')[2]}" in listed


BLOCKED_NOTE = "Not sent: outside production, only the addresses in OUTREACH_NONPROD_RECIPIENTS can be emailed."
