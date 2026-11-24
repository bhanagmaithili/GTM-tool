"""Crustdata as a company source: one call per account returns what the CRM fills (industry, employees, headquarters, description, funding stage, tech stack) and what it keeps as raw JSON.

``/company/enrich`` costs 2 credits a matched record (+2 for technographics, asked by default: the account page's tech stack); a domain Crustdata doesn't know is free. Up to 25 domains go in one request.
The raw JSON (LinkedIn company page, revenue range, headcount growth, funding total and last round, hiring openings) is kept on the account under enrichment_sources["crustdata"]; no column is added.
"""
from __future__ import annotations

import re
from typing import Any

from gtm.integrations.crustdata import CrustdataClient, CrustdataError
from gtm.modules.prospecting.sources import CompanyFacts, ProviderUnavailable, normalize_domain

FIELDS = ("basic_info", "headcount", "funding", "revenue", "hiring", "locations", "taxonomy", "social_profiles", "news")  # plus technographics (the account page's tech stack)
NEWS_KEPT = 5
PER_RECORD = 2.0  # the documented price of a matched record, used when a reply carries no X-Credits-Used
TECH_EXTRA = 2.0
_RANGE = re.compile(r"(\d[\d,]*)\s*-\s*(\d[\d,]*)")


def _dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def stage_text(round_type: str | None) -> str | None:
    """Crustdata's "series_c" as the CRM's "Series C" (the ICP score reads the words)."""
    text = (round_type or "").replace("_", " ").strip()
    return text.title() if text else None


def _employees(basic: dict[str, Any], headcount: dict[str, Any]) -> int | None:
    total = headcount.get("total")
    if isinstance(total, int | float) and not isinstance(total, bool) and total > 0:
        return int(total)
    found = _RANGE.search(str(basic.get("employee_count_range") or ""))
    return int(found.group(1).replace(",", "")) if found else None  # only a range known: its lower end, so a motion is never set on a guess upwards


def news_items(data: dict[str, Any]) -> list[dict[str, Any]]:
    """The newest few news items the answer carries, as {title, url, date}; the answer's own wording is read tolerantly (a list, or a dict holding one)."""
    block = data.get("news")
    items = block if isinstance(block, list) else next((v for v in block.values() if isinstance(v, list)), []) if isinstance(block, dict) else []
    out = []
    for item in items:
        if isinstance(item, dict) and (item.get("title") or item.get("headline")):
            out.append({"title": str(item.get("title") or item.get("headline"))[:200], "url": item.get("url") or item.get("link"), "date": str(item.get("published_at") or item.get("date") or item.get("published_date") or "")[:10] or None})
    return sorted(out, key=lambda n: n["date"] or "", reverse=True)[:NEWS_KEPT]


def facts_from_company(data: dict[str, Any]) -> CompanyFacts:
    basic, headcount, funding = _dict(data.get("basic_info")), _dict(data.get("headcount")), _dict(data.get("funding"))
    place, taxonomy, revenue = _dict(data.get("locations")), _dict(data.get("taxonomy")), _dict(_dict(data.get("revenue")).get("estimated"))
    hiring, social = _dict(data.get("hiring")), _dict(data.get("social_profiles"))
    network = social.get("professional_network")
    linkedin = network.get("url") if isinstance(network, dict) else network if isinstance(network, str) else None
    industries = basic.get("industries") if isinstance(basic.get("industries"), list) else []
    technologies = _dict(data.get("technographics")).get("top_technologies") or []
    raw = {
        "crustdata_company_id": data.get("crustdata_company_id"), "linkedin_url": linkedin, "website": basic.get("website"), "year_founded": basic.get("year_founded"),
        "employee_count_range": basic.get("employee_count_range"), "headcount_growth_percent": _dict(headcount.get("growth_percent")) or None,
        "revenue_estimate_usd": {"low": revenue.get("lower_bound_usd"), "high": revenue.get("upper_bound_usd")} if revenue else None,
        "funding": {k: funding.get(k) for k in ("total_investment_usd", "last_round_type", "last_fundraise_date", "last_round_amount_usd") if funding.get(k) is not None} or None,
        "hiring": {"openings_count": hiring.get("openings_count"), "openings_growth_percent": hiring.get("openings_growth_percent")} if hiring else None,
        "news": news_items(data) or None,
    }  # fmt: skip
    return CompanyFacts(
        industry=taxonomy.get("professional_network_industry") or (industries[0] if industries else None), employee_count=_employees(basic, headcount),
        headquarters=place.get("headquarters"), description=basic.get("description"), funding_stage=stage_text(funding.get("last_round_type")),
        technologies=tuple(t for t in technologies if isinstance(t, str) and t), raw={k: v for k, v in raw.items() if v not in (None, {}, [])},
    )  # fmt: skip


class CrustdataSource:
    name = "crustdata"
    is_demo = False

    def __init__(self, client: CrustdataClient, *, technographics: bool = True, fields: tuple[str, ...] = FIELDS) -> None:
        self._client = client
        self._fields = (*fields, "technographics") if technographics else fields
        self._price = PER_RECORD + (TECH_EXTRA if technographics else 0.0)
        self.spent = 0.0  # credits charged by this source's calls so far
        self.reported = True  # whether the last call's answer said what it charged (X-Credits-Used); when not, ``spent`` holds an estimate the caller replaces with the balance's change

    async def enrich_many(self, domains: list[str]) -> dict[str, CompanyFacts | None]:
        """Up to 25 domains in one request. A domain Crustdata doesn't match (or matches to a company on a different domain) maps to None and costs nothing."""
        wanted = list(dict.fromkeys(d for d in (normalize_domain(x) for x in domains) if d))
        if not wanted:
            return {}
        try:
            reply = await self._client.company_enrich(domains=wanted, fields=self._fields)
        except CrustdataError as error:
            raise ProviderUnavailable(str(error)) from None
        rows = [r for r in reply.data if isinstance(r, dict)] if isinstance(reply.data, list) else []
        found: dict[str, CompanyFacts | None] = {d: None for d in wanted}
        matched = 0
        for row in rows:
            asked = normalize_domain(str(row.get("matched_on") or ""))
            match = next((m for m in row.get("matches") or [] if isinstance(m, dict) and isinstance(m.get("company_data"), dict)), None)
            if match is not None and asked in found:
                found[asked] = facts_from_company(match["company_data"])
                matched += 1
        self.reported = reply.credits is not None
        self.spent += reply.credits if reply.credits is not None else matched * self._price
        return found

    async def search(self, criteria: Any) -> tuple[list[Any], int]:
        raise ProviderUnavailable("Crustdata isn't used to search for new companies here.")

    async def enrich(self, domain: str) -> CompanyFacts | None:
        return (await self.enrich_many([domain])).get(normalize_domain(domain))
