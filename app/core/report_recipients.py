"""Scheduled-report recipients: address validation.

Validation runs in two places. Settings saves reject a malformed address up
front (422 naming it), and every send skips one that slipped in earlier. A
bad address used to fail its Gmail send on every 15-minute tick until the end
of the day, and because the retry slot was shared that re-sent whole reports
to everyone else too.
"""
from __future__ import annotations

from typing import Iterable

from email_validator import EmailNotValidError, validate_email


def is_valid_report_recipient(address: object) -> bool:
    """Syntax check only — no DNS, so it is cheap and works offline. A bare
    address is required: display names, a second "@", a missing dot in the
    domain all fail (Gmail rejects those with "Invalid To header")."""
    if not isinstance(address, str) or not address.strip():
        return False
    try:
        validate_email(address.strip(), check_deliverability=False)
    except EmailNotValidError:
        return False
    return True


def normalize_recipient_input(values: Iterable[object] | None) -> list[str] | None:
    """Clean a recipient list from a settings save: trim, lowercase, drop
    blanks and repeats. Raises ValueError naming every malformed address, so
    the save is rejected instead of the report failing on each send."""
    if values is None:
        return None
    cleaned: list[str] = []
    invalid: list[str] = []
    for value in values:
        address = str(value or "").strip()
        if not address:
            continue
        if not is_valid_report_recipient(address):
            invalid.append(address)
            continue
        if address.lower() not in cleaned:
            cleaned.append(address.lower())
    if invalid:
        raise ValueError(f"Invalid email address: {', '.join(invalid)}")
    return cleaned
