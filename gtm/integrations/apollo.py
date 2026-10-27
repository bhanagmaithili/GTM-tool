"""Apollo.io REST client: organization search and organization enrichment.

Docs: https://docs.apollo.io/reference/organization-search and
https://docs.apollo.io/reference/organization-enrichment. Search costs one
credit per page, so callers dedupe and page deliberately.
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

    async def _send(self, method: str, path: str, params: list[tuple[str, str]]) -> dict[str, Any]:
        try:
            response = await self._client.request(method, path, params=params)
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
