"""Apollo.io REST client: organizations and people.

Docs: https://docs.apollo.io/reference/organization-search,
/organization-enrichment, /people-api-search, /people-enrichment and
/bulk-people-enrichment. Organization search costs a credit per page; people
search is free but returns only a first name and a masked last name, so
revealing someone (people/match, bulk_match) costs a credit each. Phone
numbers only arrive later by webhook: they are requested only when match_person is given a webhook address (gtm/modules/enrichment).
"""
from __future__ import annotations

from typing import Any

import httpx

BASE_URL = "https://api.apollo.io/api/v1"

_FRIENDLY = {
    401: "Apollo rejected the API key.",
    403: "This Apollo plan doesn't include this API.",
    422: "Apollo didn't accept these search filters.",
    429: "Apollo's rate limit was reached. Try again in a minute.",
}


class ApolloError(Exception):
    def __init__(self, status: int, message: str) -> None:
        super().__init__(message)
        self.status = status


class ApolloClient:
    def __init__(self, api_key: str, *, timeout: float = 20.0, transport: httpx.AsyncBaseTransport | None = None):
        self._client = httpx.AsyncClient(
            base_url=BASE_URL,
            headers={"x-api-key": api_key, "Content-Type": "application/json", "Cache-Control": "no-cache"},
            timeout=timeout,
            transport=transport,
        )

    async def __aenter__(self) -> ApolloClient:
        return self

    async def __aexit__(self, *_: object) -> None:
        await self._client.aclose()

    async def _send(
        self, method: str, path: str, params: list[tuple[str, str]], body: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        try:
            response = await self._client.request(method, path, params=params, json=body)
        except httpx.HTTPError as exc:
            raise ApolloError(502, "Couldn't reach Apollo. Try again shortly.") from exc
        if response.status_code >= 400:
            raise ApolloError(response.status_code, _FRIENDLY.get(response.status_code, "Apollo returned an error."))
        return response.json()

    async def search_organizations(
        self,
        *,
        keywords: tuple[str, ...] = (),
        locations: tuple[str, ...] = (),
        employee_ranges: tuple[str, ...] = (),
        name: str | None = None,
        page: int = 1,
        per_page: int = 25,
    ) -> dict[str, Any]:
        params: list[tuple[str, str]] = [("page", str(page)), ("per_page", str(per_page))]
        params += [("q_organization_keyword_tags[]", k) for k in keywords]
        params += [("organization_locations[]", loc) for loc in locations]
        params += [("organization_num_employees_ranges[]", r) for r in employee_ranges]
        if name:
            params.append(("q_organization_name", name))
        return await self._send("POST", "/mixed_companies/search", params)

    async def enrich_organization(self, domain: str) -> dict[str, Any] | None:
        body = await self._send("GET", "/organizations/enrich", [("domain", domain)])
        organization = body.get("organization")
        return organization if isinstance(organization, dict) else None

    async def search_people(
        self,
        *,
        domains: tuple[str, ...] = (),
        titles: tuple[str, ...] = (),
        seniorities: tuple[str, ...] = (),
        locations: tuple[str, ...] = (),
        keywords: str | None = None,
        page: int = 1,
        per_page: int = 25,
    ) -> dict[str, Any]:
        params: list[tuple[str, str]] = [("page", str(page)), ("per_page", str(per_page))]
        params += [("q_organization_domains_list[]", d) for d in domains]
        params += [("person_titles[]", t) for t in titles]
        params += [("person_seniorities[]", s) for s in seniorities]
        params += [("person_locations[]", loc) for loc in locations]
        if titles:
            params.append(("include_similar_titles", "true"))
        if keywords:
            params.append(("q_keywords", keywords))
        return await self._send("POST", "/mixed_people/api_search", params)

    async def reveal_people(self, person_ids: list[str]) -> list[dict[str, Any]]:
        """Full records for people found by search, up to 10 per call; misses are left out."""
        body = await self._send("POST", "/people/bulk_match", [], {"details": [{"id": pid} for pid in person_ids]})
        return [match for match in body.get("matches") or [] if isinstance(match, dict)]

    async def match_person(
        self,
        *,
        first_name: str,
        last_name: str,
        domain: str | None = None,
        email: str | None = None,
        linkedin_url: str | None = None,
        phone_webhook_url: str | None = None,
    ) -> dict[str, Any] | None:
        """The person, if Apollo knows them. With ``phone_webhook_url`` it also asks Apollo to look up their mobile number: that arrives later, by a POST to that address."""
        params = [("first_name", first_name), ("last_name", last_name)]
        params += [(key, value) for key, value in (("domain", domain), ("email", email), ("linkedin_url", linkedin_url)) if value]
        if phone_webhook_url:
            params += [("reveal_phone_number", "true"), ("webhook_url", phone_webhook_url)]
        body = await self._send("POST", "/people/match", params)
        person = body.get("person")
        return person if isinstance(person, dict) else None
