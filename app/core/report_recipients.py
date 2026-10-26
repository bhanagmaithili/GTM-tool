"""Scheduled-report recipients: address validation and the default lists.

Validation runs in two places. Settings saves reject a malformed address up
front (422 naming it), and every send skips one that slipped in earlier. A
bad address used to fail its Gmail send on every 15-minute tick until the end
of the day, and because the retry slot was shared that re-sent whole reports
to everyone else too.

The default lists are what a workspace with no saved settings block sends to.
They were literal lists of people's addresses in the report modules; they are
environment-configurable here, defaulting to exactly those addresses, so a
deploy changes nothing.
"""
from __future__ import annotations

from pathlib import Path
from typing import Iterable

from email_validator import EmailNotValidError, validate_email
from pydantic_settings import BaseSettings, SettingsConfigDict

# Same .env app/config.py reads.
_ENV_FILE = Path(__file__).resolve().parents[2] / ".env"


class ReportRecipientDefaults(BaseSettings):
    """Comma-separated address lists. Kept beside the reports rather than on
    app/config.py's Settings only so this change stays inside the reporting
    code; moving the three fields onto Settings later is a drop-in change."""

    model_config = SettingsConfigDict(env_file=_ENV_FILE, extra="ignore")

    WEEKLY_DIGEST_DEFAULT_RECIPIENTS: str = (
        "vaisakh@beacon.li,raghav@beacon.li,maithili@beacon.li,avinash@beacon.li,annie@beacon.li"
    )
    TEAM_ACTIVITY_REPORT_DEFAULT_RECIPIENTS: str = "maithili@beacon.li,sarthak@beacon.li"
    # Last-resort test recipient for the digest and team report outside
    # production, when neither SALES_REPORT_NONPROD_RECIPIENTS nor the report's
    # own settings name one. Non-production never sends to the lists above.
    REPORT_NONPROD_DEFAULT_RECIPIENTS: str = "sarthak@beacon.li"


report_recipient_defaults = ReportRecipientDefaults()


def parse_recipient_list(value: str | None) -> list[str]:
    seen: list[str] = []
    for part in str(value or "").split(","):
        address = part.strip().lower()
        if address and address not in seen:
            seen.append(address)
    return seen


def default_weekly_digest_recipients() -> list[str]:
    return parse_recipient_list(report_recipient_defaults.WEEKLY_DIGEST_DEFAULT_RECIPIENTS)


def default_team_activity_report_recipients() -> list[str]:
    return parse_recipient_list(report_recipient_defaults.TEAM_ACTIVITY_REPORT_DEFAULT_RECIPIENTS)


def default_nonprod_report_recipients() -> list[str]:
    return parse_recipient_list(report_recipient_defaults.REPORT_NONPROD_DEFAULT_RECIPIENTS)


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
