"""Prospeo as the fourth place a person is looked up, after MoltSets, Apollo and Crustdata (the chain is gtm/modules/enrichment/prospeo_fill.py).

One call per person, for the MOBILE (the pack is for phone numbers, Rakesh 26 Nov 2026): by LinkedIn address when there is one, else by first and last name with the company's website. The email
that comes back with a mobile is free, so it is returned too. Only a VERIFIED email or mobile that came back revealed is used, and a value Prospeo masks (``eoghan.*****@``,
``+1 415-3**-****``) is never written. The answer carries no price, so ``spent`` is worked out from what was found, as the docs state it: 10 credits for a mobile found (the email comes with
it), else 1 for an email found alone, else nothing; a person Prospeo already enriched (``free_enrichment``) costs nothing.
"""
from __future__ import annotations

from typing import Any

from gtm.integrations.prospeo import ProspeoClient, ProspeoError
from gtm.modules.prospecting.sources import ProviderUnavailable
from gtm.modules.prospects.commands import PersonFacts

PRICE = {"email": 1.0, "mobile": 10.0}
_VERIFIED = "VERIFIED"


def _usable(block: Any, key: str) -> str | None:
    """A revealed, verified value, never a masked one."""
    if not isinstance(block, dict) or str(block.get("status") or "").upper() != _VERIFIED or not block.get("revealed"):
        return None
    value = str(block.get(key) or "").strip()
    return value if value and "*" not in value else None


def facts_from_prospeo(answer: dict[str, Any] | None) -> PersonFacts | None:
    """What an enrich-person answer gives: the person's verified email and mobile, their name, title and LinkedIn address. None when it holds no person."""
    person = (answer or {}).get("person")
    if not isinstance(person, dict):
        return None
    email = _usable(person.get("email"), "email")
    phone = _usable(person.get("mobile"), "mobile")
    return PersonFacts(
        first_name=person.get("first_name") or None, last_name=person.get("last_name") or None, title=person.get("current_job_title") or None,
        email=email, email_verified=bool(email), phone=phone, phone_type="mobile" if phone else None, linkedin_url=person.get("linkedin_url") or None, provider_id=person.get("person_id") or None,
    )  # fmt: skip


class ProspeoPeople:
    name = "prospeo"
    is_demo = False

    def __init__(self, client: ProspeoClient) -> None:
        self._client = client
        self.spent = 0.0
        self.out_of_credits = False

    async def enrich_person(self, *, first_name: str, last_name: str, domain: str | None, email: str | None, linkedin_url: str | None, want: frozenset[str]) -> PersonFacts | None:
        """What Prospeo knows of this person, asking for the mobile, or None. Raises ProviderUnavailable when Prospeo refused, ran out of credits or couldn't be reached."""
        try:
            answer = await self._client.enrich_person(linkedin_url=linkedin_url, first_name=first_name, last_name=last_name, company_website=domain, mobile=True)
        except ProspeoError as error:
            if error.code == "INVALID_DATAPOINTS":
                return None  # nothing to look this person up by (no LinkedIn address, or no name and website): not a failed call
            self.out_of_credits = error.out_of_credits
            raise ProviderUnavailable(str(error)) from None
        facts = facts_from_prospeo(answer)
        if facts is None:
            return None
        if not (answer or {}).get("free_enrichment"):
            self.spent += PRICE["mobile"] if facts.phone else PRICE["email"] if facts.email else 0.0
        return facts if (facts.email or facts.phone) else None
