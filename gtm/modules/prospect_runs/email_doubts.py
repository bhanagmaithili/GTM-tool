"""Does this address look wrong? (spec 38.1) Worked out from what's on file, so it costs nothing.

Status "unknown" or no grade is never a reason on its own: most of those addresses are fine. What a check found is kept
on the person, against the exact address it was about, so a new address starts clean.
"""
from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from gtm.platform.account_check import host, real_domains, same_company
from gtm.platform.domains import is_personal_mail, is_test_prospect

CHECK_KEY = "email_check"
PROSPECTING_KEY = "prospecting"
CHECK_LASTS = timedelta(days=90)  # the same address isn't checked again for this long, unless it bounces
VERIFIED, DIFFERENT, MOVED, UNVERIFIED = "verified", "different_email", "moved", "unverified"
KEPT_OLD, SEND_ANYWAY = "kept_old", "send_anyway"

_SHARED = frozenset({"info", "sales", "support", "hello", "admin", "hr", "careers"})
_WEAK_GRADES = frozenset({"C", "D", "F"})
_RISKY_STATUSES = frozenset({"catch_all", "catch-all", "catchall", "risky"})
_ELSEWHERE = "elsewhere"
_BOUNCED = "bounced"
# Where a name and an address could have been paired up by hand, or by a guess. MoltSets returns them together.
_FROM_A_LIST = frozenset({"personal_email_sync", "gmail_sync", "rep_sheet", "prospect_csv_upload", "upload"})
_NAME_PARTS = re.compile(r"[\s\-'.]+")


@dataclass(frozen=True)
class SavedCheck:
    """What the last check said about the address on file."""

    email: str
    verdict: str
    checked_at: datetime | None
    grade: str | None
    suggested_email: str | None
    note: str | None
    decision: str | None
    status_then: str | None


def _data(contact: Any) -> dict[str, Any]:
    data = getattr(contact, "enrichment_data", None)
    return data if isinstance(data, dict) else {}


def _when(value: object) -> datetime | None:
    try:
        return datetime.fromisoformat(str(value).removesuffix("Z")) if value else None
    except ValueError:
        return None


def address_of(contact: Any) -> str:
    return (contact.email or "").strip().lower()


def saved_check(contact: Any) -> SavedCheck | None:
    """The last check, if it was about the address they have now."""
    block = _data(contact).get(CHECK_KEY)
    if not isinstance(block, dict) or not block.get("verdict") or str(block.get("email") or "").strip().lower() != address_of(contact):
        return None
    return SavedCheck(
        email=str(block["email"]), verdict=str(block["verdict"]), checked_at=_when(block.get("checked_at")), grade=block.get("grade"), suggested_email=block.get("suggested_email"), note=block.get("note"), decision=block.get("decision"), status_then=block.get("status_then"),
    )  # fmt: skip


def is_bounced(contact: Any) -> bool:
    return _BOUNCED in {(value or "").lower() for value in (contact.email_status, getattr(contact, "sequence_status", None), getattr(contact, "instantly_status", None))}


def settled(contact: Any) -> bool:
    """A check confirmed this address, or a rep chose to send to it anyway."""
    check = saved_check(contact)
    return check is not None and (check.verdict == VERIFIED or check.decision == SEND_ANYWAY)


def recent(contact: Any, now: datetime) -> SavedCheck | None:
    """The check to go by, so the same address isn't looked up again: under 90 days old, and it hasn't bounced since."""
    check = saved_check(contact)
    if check is None or check.checked_at is None or now - check.checked_at >= CHECK_LASTS:
        return None
    return None if is_bounced(contact) and check.status_then != _BOUNCED else check


def _plain(value: object) -> str:
    return re.sub(r"[^a-z]", "", unicodedata.normalize("NFKD", str(value or "")).encode("ascii", "ignore").decode().lower())


def looks_like_their_name(local: str, first: str | None, last: str | None) -> bool:
    """Any trace of them before the @: a name, the start of one (alex for Alexander), or their initials. Names it can't read get the benefit of the doubt."""
    names = [found for found in (_plain(part) for part in _NAME_PARTS.split(f"{first or ''} {last or ''}")) if found]
    letters = _plain(local)
    if not names:
        return True
    return any(name[:3] in letters for name in names) or letters in {names[0][0] + names[-1][0], names[-1][0] + names[0][0]}


def _came_from_a_list(contact: Any) -> bool:
    if (contact.email_source or "").lower() == "moltsets":
        return False
    return _data(contact).get("source") in _FROM_A_LIST or "rep_sheet" in (getattr(contact, "source", None), contact.email_source)


def _left(contact: Any, moved_at: datetime | None, check: SavedCheck | None) -> str | None:
    prospecting = _data(contact).get(PROSPECTING_KEY)
    if contact.email_status == _ELSEWHERE or (isinstance(prospecting, dict) and prospecting.get("left_company_suspected") is True):
        return "They may have left: prospecting found this address at another company."
    if check is not None and check.verdict == MOVED:
        return "A check says they've moved."
    found = max((when for when in (getattr(contact, "prospected_at", None), _when(((_data(contact).get("_provenance") or {}).get("email") or {}).get("at")), check.checked_at if check else None) if when), default=None)
    return "A job change came in after this email was found." if moved_at and (found is None or moved_at > found) else None


def elsewhere(address: object, domain: object, aliases: object, accepted: Iterable[str] = ()) -> str | None:
    """The word-for-word check: the address's domain when it isn't one of the account's, nor one accepted for it (prospect_runs/domain_fit.py).
    None when it passes, when it's a test prospect, or when the account has no real domain to judge by."""
    text = str(address or "").strip().lower()
    owned = real_domains(domain, aliases)
    if "@" not in text or not owned or is_test_prospect(text):
        return None
    found = host(text)
    return None if same_company(found, {*owned, *accepted}) else found


def doubts_of(contact: Any, domain: object, aliases: object, *, moved_at: datetime | None = None, now: datetime, accepted: Iterable[str] = (), ai_reasons: Mapping[str, str] | None = None) -> list[str]:
    """Why this address looks wrong, in a rep's words. Empty means nothing does, and the card shows no flag. ``accepted`` are the domains the
    AI check accepted for this account, and ``ai_reasons`` what it said about the ones it didn't; both are empty while that check is off."""
    address = address_of(contact)
    if "@" not in address:
        return []
    bounced = is_bounced(contact)
    reasons = ["It bounced before."] if bounced else []
    check = recent(contact, now)
    if check is not None and (check.verdict == VERIFIED or check.decision == SEND_ANYWAY):
        return reasons
    local = address.split("@", 1)[0]
    testing = is_test_prospect(address)
    if left := _left(contact, moved_at, check):
        reasons.append(left)
    if is_personal_mail(address):
        reasons.append("It's a personal mailbox.")
    elif found := elsewhere(address, domain, aliases, accepted):
        said = (ai_reasons or {}).get(found)
        reasons.append(f"It's on {found}, which isn't {str(domain).strip().lower()}." + (f" AI check: {said}" if said else ""))
    if local in _SHARED:
        reasons.append("It's a shared address, not a person's.")
    if contact.email_grade in _WEAK_GRADES:
        reasons.append(f"It's graded {contact.email_grade}.")
    elif (contact.email_status or "").lower() in _RISKY_STATUSES:
        reasons.append("It's a catch-all or risky address.")
    if not testing and _came_from_a_list(contact) and not looks_like_their_name(local, contact.first_name, contact.last_name):
        reasons.append("It doesn't look like their name.")
    return reasons
