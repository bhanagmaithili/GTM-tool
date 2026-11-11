"""Where people come from: Apollo in production, a labelled demo source elsewhere.

Apollo's people search is free but masks last names; revealing a person (full
name, work email, LinkedIn) costs a credit, so it only happens for the people a
rep chooses to add, or a prospect they choose to enrich.
"""
from __future__ import annotations

import random
from dataclasses import dataclass
from typing import Any, Protocol

from gtm.integrations.apollo import ApolloClient, ApolloError
from gtm.modules.prospecting.sources import ProviderUnavailable
from gtm.modules.prospects.commands import PersonFacts, phone_kind
from gtm.platform.config import get_settings

# Apollo's search accepts these seniorities, and returns them on people.
SENIORITIES = ("owner", "founder", "c_suite", "partner", "vp", "head", "director", "manager", "senior", "entry", "intern")


@dataclass(frozen=True)
class PeopleCriteria:
    domains: tuple[str, ...] = ()
    titles: tuple[str, ...] = ()
    seniorities: tuple[str, ...] = ()
    locations: tuple[str, ...] = ()
    keywords: str | None = None
    page: int = 1
    per_page: int = 25


@dataclass(frozen=True)
class PersonCandidate:
    source_id: str
    first_name: str
    last_name: str  # masked by Apollo until the person is revealed
    title: str | None = None
    organization: str | None = None
    has_email: bool = False
    has_phone: bool = False


class PeopleSource(Protocol):
    name: str
    is_demo: bool

    async def search_people(self, criteria: PeopleCriteria) -> tuple[list[PersonCandidate], int]: ...

    async def reveal(self, source_ids: list[str]) -> dict[str, PersonFacts]: ...

    async def enrich_person(
        self, *, first_name: str, last_name: str, domain: str | None, email: str | None, linkedin_url: str | None, phone_webhook_url: str | None = None
    ) -> PersonFacts | None: ...


def facts_from_apollo(person: dict[str, Any]) -> PersonFacts:
    contact = person.get("contact") if isinstance(person.get("contact"), dict) else {}
    phones = contact.get("phone_numbers") or person.get("phone_numbers") or []
    first = next((p for p in phones if isinstance(p, dict) and (p.get("sanitized_number") or p.get("raw_number"))), None)
    phone = (first.get("sanitized_number") or first.get("raw_number")) if first else None
    email = person.get("email")
    # Apollo shows a placeholder until an email is unlocked.
    if not email or "not_unlocked" in email or person.get("email_status") == "unavailable":
        email = None
    return PersonFacts(
        first_name=person.get("first_name"),
        last_name=person.get("last_name"),
        title=person.get("title"),
        seniority=person.get("seniority"),
        email=email,
        email_verified=person.get("email_status") == "verified",
        phone=phone,
        phone_type=phone_kind((first or {}).get("type_cd") or (first or {}).get("type")),
        linkedin_url=person.get("linkedin_url"),
        timezone=contact.get("time_zone") or person.get("time_zone"),
        provider_id=person.get("id"),
    )


class ApolloPeople:
    name = "apollo"
    is_demo = False

    def __init__(self, api_key: str) -> None:
        self._api_key = api_key

    async def search_people(self, criteria: PeopleCriteria) -> tuple[list[PersonCandidate], int]:
        try:
            async with ApolloClient(self._api_key) as client:
                body = await client.search_people(
                    domains=criteria.domains,
                    titles=criteria.titles,
                    seniorities=criteria.seniorities,
                    locations=criteria.locations,
                    keywords=criteria.keywords,
                    page=criteria.page,
                    per_page=criteria.per_page,
                )
        except ApolloError as exc:
            raise ProviderUnavailable(str(exc)) from exc
        people = []
        for person in body.get("people") or []:
            if not person.get("id") or not person.get("first_name"):
                continue
            organization = person.get("organization") if isinstance(person.get("organization"), dict) else {}
            people.append(
                PersonCandidate(
                    source_id=person["id"],
                    first_name=person["first_name"],
                    last_name=person.get("last_name") or person.get("last_name_obfuscated") or "",
                    title=person.get("title"),
                    organization=organization.get("name"),
                    has_email=bool(person.get("has_email")),
                    has_phone=str(person.get("has_direct_phone") or "").lower().startswith("yes"),
                )
            )
        return people, int(body.get("total_entries") or len(people))

    async def reveal(self, source_ids: list[str]) -> dict[str, PersonFacts]:
        revealed: dict[str, PersonFacts] = {}
        try:
            async with ApolloClient(self._api_key) as client:
                for start in range(0, len(source_ids), 10):
                    for match in await client.reveal_people(source_ids[start : start + 10]):
                        facts = facts_from_apollo(match)
                        if facts.provider_id:
                            revealed[facts.provider_id] = facts
        except ApolloError as exc:
            raise ProviderUnavailable(str(exc)) from exc
        return revealed

    async def enrich_person(
        self, *, first_name: str, last_name: str, domain: str | None, email: str | None, linkedin_url: str | None, phone_webhook_url: str | None = None
    ) -> PersonFacts | None:
        try:
            async with ApolloClient(self._api_key) as client:
                person = await client.match_person(
                    first_name=first_name, last_name=last_name, domain=domain, email=email, linkedin_url=linkedin_url, phone_webhook_url=phone_webhook_url
                )
        except ApolloError as exc:
            raise ProviderUnavailable(str(exc)) from exc
        return facts_from_apollo(person) if person else None


_FIRST = ("Ava", "Rohan", "Mia", "Daniel", "Priya", "Lucas", "Sara", "Kenji", "Elena", "Omar", "Grace", "Tomas")
_LAST = ("Patel", "Nguyen", "Fischer", "Okafor", "Lindqvist", "Moreau", "Sato", "Reyes", "Kaur", "Brennan")
_ROLES = (
    ("VP of Implementation", "vp"), ("Director of Professional Services", "director"), ("Head of Customer Success", "head"),
    ("Chief Operating Officer", "c_suite"), ("Implementation Manager", "manager"), ("Senior Solutions Consultant", "senior"),
    ("VP of Customer Success", "vp"), ("Director of Delivery", "director"),
)  # fmt: skip


def _demo_person(domain: str, index: int) -> tuple[str, PersonFacts]:
    item = random.Random(f"{domain}-{index}")
    first, last = item.choice(_FIRST), item.choice(_LAST)
    title, seniority = item.choice(_ROLES)
    source_id = f"demo:{domain}:{index}"
    return source_id, PersonFacts(
        first_name=first,
        last_name=last,
        title=title,
        seniority=seniority,
        email=f"{first.lower()}.{last.lower()}{index}@{domain}",
        email_verified=item.random() > 0.3,
        phone=f"+1 512 555 {item.randint(1000, 9999)}",
        provider_id=source_id,
    )


class DemoPeople:
    """Invented people at the searched domains so prospecting can be tried without provider keys."""

    name = "demo"
    is_demo = True

    async def search_people(self, criteria: PeopleCriteria) -> tuple[list[PersonCandidate], int]:
        everyone = [_demo_person(domain, index) for domain in criteria.domains or ("example.com",) for index in range(18)]
        titles = [t.lower() for t in criteria.titles]
        matches = [
            (source_id, facts)
            for source_id, facts in everyone
            if (not titles or any(t in (facts.title or "").lower() for t in titles))
            and (not criteria.seniorities or facts.seniority in criteria.seniorities)
        ]
        start = (criteria.page - 1) * criteria.per_page
        page = matches[start : start + criteria.per_page]
        return [
            PersonCandidate(
                source_id=source_id,
                first_name=facts.first_name or "",
                last_name=f"{(facts.last_name or 'X')[0]}***",
                title=facts.title,
                organization=(criteria.domains or ("example.com",))[0],
                has_email=True,
                has_phone=True,
            )
            for source_id, facts in page
        ], len(matches)

    async def reveal(self, source_ids: list[str]) -> dict[str, PersonFacts]:
        # Demo ids name their domain and position, so a person can be regenerated anywhere.
        revealed = {}
        for source_id in source_ids:
            _, domain, index = (source_id.split(":") + ["", ""])[:3]
            if source_id.startswith("demo:") and domain and index.isdigit():
                revealed[source_id] = _demo_person(domain, int(index))[1]
        return revealed

    async def enrich_person(
        self, *, first_name: str, last_name: str, domain: str | None, email: str | None, linkedin_url: str | None, phone_webhook_url: str | None = None
    ) -> PersonFacts | None:
        item = random.Random(f"{first_name}-{last_name}-{domain}")
        return PersonFacts(
            email=f"{first_name.lower()}.{last_name.lower()}@{domain}" if domain and first_name and last_name else None,
            email_verified=item.random() > 0.3,
            phone=f"+1 512 555 {item.randint(1000, 9999)}",
            seniority=item.choice(SENIORITIES[:8]),
        )


def get_people_source() -> PeopleSource:
    settings = get_settings()
    if settings.apollo_api_key:
        return ApolloPeople(settings.apollo_api_key)
    if settings.is_production:
        raise ProviderUnavailable("Add an Apollo API key to find people.")
    return DemoPeople()
