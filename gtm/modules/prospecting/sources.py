"""Where prospecting data comes from: Apollo in production, a labelled demo source elsewhere."""
from __future__ import annotations

import hashlib
import random
from dataclasses import dataclass, field
from typing import Any, Protocol

from gtm.integrations.apollo import ApolloClient, ApolloError
from gtm.platform.config import get_settings
from gtm.platform.errors import Problem


class ProviderUnavailable(Problem):
    status = 503
    title = "Prospecting isn't available"


@dataclass(frozen=True)
class CompanyCriteria:
    keywords: tuple[str, ...] = ()
    locations: tuple[str, ...] = ()
    employee_ranges: tuple[str, ...] = ()
    name: str | None = None
    page: int = 1
    per_page: int = 25


@dataclass(frozen=True)
class CompanyCandidate:
    name: str
    domain: str
    website: str | None = None
    linkedin_url: str | None = None
    founded_year: int | None = None
    source_id: str | None = None


@dataclass(frozen=True)
class CompanyFacts:
    industry: str | None = None
    employee_count: int | None = None
    headquarters: str | None = None
    description: str | None = None
    funding_stage: str | None = None
    technologies: tuple[str, ...] = ()
    raw: dict[str, Any] = field(default_factory=dict)


class CompanySource(Protocol):
    name: str
    is_demo: bool

    async def search(self, criteria: CompanyCriteria) -> tuple[list[CompanyCandidate], int]: ...

    async def enrich(self, domain: str) -> CompanyFacts | None: ...


def normalize_domain(value: str | None) -> str:
    """Lower-case host without scheme, "www." or path, as the legacy dedupe key does."""
    host = (value or "").strip().lower().replace("https://", "").replace("http://", "")
    host = host.removeprefix("www.")
    return host.split("/")[0].strip()


class ApolloSource:
    name = "apollo"
    is_demo = False

    def __init__(self, api_key: str) -> None:
        self._api_key = api_key

    async def search(self, criteria: CompanyCriteria) -> tuple[list[CompanyCandidate], int]:
        try:
            async with ApolloClient(self._api_key) as client:
                body = await client.search_organizations(
                    keywords=criteria.keywords,
                    locations=criteria.locations,
                    employee_ranges=criteria.employee_ranges,
                    name=criteria.name,
                    page=criteria.page,
                    per_page=criteria.per_page,
                )
        except ApolloError as exc:
            raise ProviderUnavailable(str(exc)) from exc
        candidates = []
        for org in body.get("organizations") or []:
            domain = normalize_domain(org.get("primary_domain") or org.get("website_url"))
            if not domain or not org.get("name"):
                continue
            candidates.append(
                CompanyCandidate(
                    name=org["name"],
                    domain=domain,
                    website=org.get("website_url"),
                    linkedin_url=org.get("linkedin_url"),
                    founded_year=org.get("founded_year"),
                    source_id=org.get("id"),
                )
            )
        total = int((body.get("pagination") or {}).get("total_entries") or len(candidates))
        return candidates, total

    async def enrich(self, domain: str) -> CompanyFacts | None:
        try:
            async with ApolloClient(self._api_key) as client:
                org = await client.enrich_organization(domain)
        except ApolloError as exc:
            raise ProviderUnavailable(str(exc)) from exc
        if not org:
            return None
        place = ", ".join(p for p in (org.get("city"), org.get("country")) if p) or None
        techs = org.get("technology_names") or [t.get("name") for t in org.get("current_technologies") or []]
        return CompanyFacts(
            industry=org.get("industry"),
            employee_count=org.get("estimated_num_employees"),
            headquarters=place,
            description=org.get("short_description"),
            funding_stage=org.get("latest_funding_stage"),
            technologies=tuple(t for t in techs if t),
            raw={k: org.get(k) for k in ("id", "website_url", "linkedin_url", "founded_year", "keywords") if org.get(k)},
        )


_DEMO_FIRST = ("Northwind", "Bluepeak", "Cedar", "Lumen", "Ironbridge", "Quantra", "Harbor", "Vertex", "Solace", "Kinetic")
_DEMO_SECOND = ("Payroll", "Health", "Claims", "Billing", "Logistics", "People", "Ledger", "Insure", "Cloud", "Field")
_DEMO_SUFFIX = ("Systems", "Labs", "Technologies", "Software", "Group", "Networks")
_DEMO_PLACES = ("Austin, United States", "London, United Kingdom", "Bengaluru, India", "Berlin, Germany", "Toronto, Canada")
_DEMO_TECH = ("Salesforce", "Workday", "SAP", "NetSuite", "Zendesk", "Okta", "Snowflake", "ServiceNow")


class DemoSource:
    """Invented companies on .example domains so prospecting can be tried without provider keys."""

    name = "demo"
    is_demo = True

    async def search(self, criteria: CompanyCriteria) -> tuple[list[CompanyCandidate], int]:
        seed = "|".join([*criteria.keywords, *criteria.locations, *criteria.employee_ranges, criteria.name or ""])
        rng = random.Random(hashlib.sha256(seed.encode()).hexdigest())
        total = 60
        start = (criteria.page - 1) * criteria.per_page
        candidates = []
        for index in range(start, min(start + criteria.per_page, total)):
            item = random.Random(f"{rng.random()}-{index}")
            name = f"{item.choice(_DEMO_FIRST)} {item.choice(_DEMO_SECOND)} {item.choice(_DEMO_SUFFIX)}"
            slug = name.lower().replace(" ", "") + str(index)
            candidates.append(
                CompanyCandidate(
                    name=name,
                    domain=f"{slug}.example",
                    website=f"https://{slug}.example",
                    founded_year=item.randint(1995, 2021),
                    source_id=f"demo-{slug}",
                )
            )
        return candidates, total

    async def enrich(self, domain: str) -> CompanyFacts | None:
        item = random.Random(domain)
        return CompanyFacts(
            industry=item.choice(("Computer Software", "Insurance", "Hospital & Health Care", "Financial Services")),
            employee_count=item.choice((45, 180, 420, 950, 2600, 7200)),
            headquarters=item.choice(_DEMO_PLACES),
            description="Demo company generated locally; no real provider data.",
            funding_stage=item.choice(("Series A", "Series C", "Private Equity", "Seed")),
            technologies=tuple(item.sample(_DEMO_TECH, k=3)),
            raw={"demo": True},
        )


def get_source() -> CompanySource:
    settings = get_settings()
    if settings.apollo_api_key:
        return ApolloSource(settings.apollo_api_key)
    if settings.is_production:
        raise ProviderUnavailable("Add an Apollo API key to use prospecting.")
    return DemoSource()
