"""Who outreach may reach. Staging runs on a copy of production's contacts, so outside production only the addresses listed here can get an email."""
from __future__ import annotations

from gtm.platform.config import get_settings


def may_reach(address: str | None) -> bool:
    """In production, anyone. Elsewhere, an address in ``OUTREACH_NONPROD_RECIPIENTS``, or one at a domain listed there as ``@domain``."""
    settings = get_settings()
    if settings.is_production:
        return True
    cleaned = (address or "").strip().lower()
    listed = {item.strip().lower() for item in (settings.outreach_nonprod_recipients or "").split(",") if item.strip()}
    if not cleaned or not listed:
        return False
    return cleaned in listed or f"@{cleaned.rpartition('@')[2]}" in listed


BLOCKED_NOTE = "Not sent: outside production, only the addresses in OUTREACH_NONPROD_RECIPIENTS can be emailed."
