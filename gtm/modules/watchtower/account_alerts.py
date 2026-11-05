"""Sales Navigator's account-level alerts: "Aareon Group posted a new photo", "Cornerstone OnDemand is preparing for growth", "Suggested
account: …". They come with the company where the person goes (and in the headline), a /sales/company/ address and no company, so
they used to match nothing (Rakesh, 5 Nov). Read as what they are: the company is the account, nobody is the person.
"""
from __future__ import annotations

import re

from gtm.modules.watchtower.schemas import IncomingSignal

_SUGGESTED = re.compile(r"^\s*suggested account\s*:\s*", re.IGNORECASE)
# The headline's verb, after the company: "X posted …", "X is preparing for growth", "X shared …".
_VERB = re.compile(r"\s+(?:is|are|was|has|have|posted|shared|announced|added|hired|raised|launched|reposted|celebrates|celebrated)\b", re.IGNORECASE)


def is_account_alert(salesnav_type: str | None, person: str | None, company: str | None, company_url: str | None) -> bool:
    if (salesnav_type or "").upper().startswith("ACCOUNT_"):
        return True
    if _SUGGESTED.match(person or ""):
        return True
    return not (company or "").strip() and "/sales/company/" in (company_url or "")


def company_named(person: str | None, headline: str | None) -> str | None:
    """The company an account alert is about: its person field without "Suggested account:", else the headline up to its verb."""
    named = _SUGGESTED.sub("", person or "").strip()
    if named:
        return named
    headline = _SUGGESTED.sub("", headline or "").strip()
    found = _VERB.search(headline)
    return headline[: found.start()].strip(" ,.") or None if found else None


def as_account_alert(signal: IncomingSignal) -> IncomingSignal:
    """An account-level alert with its company where it belongs and no person; any other signal as it came."""
    if not is_account_alert(signal.salesnav_type, signal.person, signal.company, signal.company_url):
        return signal
    company = (signal.company or "").strip() or company_named(signal.person, signal.headline)
    return signal.model_copy(update={"company": company, "person": None, "person_url": None})
