"""Crustdata REST client (B2B company and people data), API version 2025-11-01.

Docs index: https://static-assets.crustdata.com/llms.txt (append .md to any docs page). Every call sends ``Authorization: Bearer <key>``, ``x-api-version`` and JSON.
Each method returns a ``Reply``: the parsed JSON and the credits the call was charged (the ``X-Credits-Used`` response header, when present).

Rules this client keeps:
- The key lives only in the Authorization header. No error, message or return value ever holds it or the response body: a failure is a ``CrustdataError`` with a fixed
  friendly sentence and the status (``ToolError`` subclass, so the Settings card shows it as plain words).
- A 429 or 503 is retried a bounded number of times, waiting ``Retry-After`` (else ``x-ratelimit-reset``) capped at ``MAX_WAIT`` seconds. A 402 (no credits) and a 403
  (key not allowed on this endpoint) are final: retrying cannot help and a 402 must stop a batch.
- One identifier type per request and at most 25 identifiers (the API's own limit), checked before anything is sent.
The free account calls are ``balance`` (/account/credits) and ``account_endpoints`` (/account/endpoints).
"""
from __future__ import annotations

import asyncio
import random
import re
from collections.abc import Awaitable, Callable, Iterable, Sequence
from dataclasses import dataclass
from typing import Any

import httpx

from gtm.integrations.brevo import ToolError

BASE_URL = "https://api.crustdata.com"
API_VERSION = "2025-11-01"
MAX_BATCH = 25
MAX_RETRIES = 3  # tries after the first, only for 429 / 503 / a timeout
MAX_WAIT = 30.0  # seconds to honour one Retry-After at most
COMPANY_IDS = ("domains", "professional_network_profile_urls", "names", "crustdata_company_ids")

_FRIENDLY = {
    400: "Crustdata didn't accept that request.",
    401: "Crustdata rejected the API key.",
    402: "The Crustdata account is out of credits.",
    403: "This API key is not allowed to use that Crustdata endpoint.",
    404: "Crustdata doesn't know that endpoint.",
    422: "Crustdata didn't accept that request.",
    429: "Crustdata's rate limit was reached. Try again in a minute.",
}


class CrustdataError(ToolError):
    """A Crustdata call failed. ``status`` is the HTTP status (502 when it could not be reached); ``out_of_credits`` is a 402; ``access`` (from ToolError) a 401 or 403."""

    def __init__(self, status: int, message: str, denied_fields: tuple[str, ...] = ()) -> None:
        super().__init__(message, access=status in (401, 403))
        self.status = status
        self.out_of_credits = status == 402
        self.denied_fields = denied_fields  # field names Crustdata said the key may not receive (a 403 on a field, not on the endpoint); names only, never the body


@dataclass(frozen=True)
class Reply:
    data: Any
    credits: float | None = None  # what this call was charged, as Crustdata reported it; None when it said nothing
    status: int = 200


def _number(value: str | None) -> float | None:
    try:
        return float(value) if value not in (None, "") else None
    except ValueError:
        return None


def _wait(response: httpx.Response, attempt: int) -> float:
    given = _number(response.headers.get("retry-after")) or _number(response.headers.get("x-ratelimit-reset"))
    base = given if given is not None else float(2**attempt)
    return min(max(base, 0.0), MAX_WAIT) + random.uniform(0.0, 0.5)


_FIELD_NAME = re.compile(r"^[A-Za-z0-9_.]{1,80}$")


def _denied_fields(response: httpx.Response) -> tuple[str, ...]:
    """The field names a 403 says were refused (``error.metadata[].denied_fields``): only well-formed names are kept, so nothing else from the body can travel."""
    try:
        metadata = (response.json().get("error") or {}).get("metadata") or []
    except (ValueError, AttributeError):
        return ()
    names = [n for item in metadata if isinstance(item, dict) for n in (item.get("denied_fields") or []) if isinstance(n, str) and _FIELD_NAME.match(n)]
    return tuple(dict.fromkeys(names))


def _one_kind(values: Sequence[str], what: str) -> list[str]:
    cleaned = [v.strip() for v in values if v and v.strip()]
    if not cleaned:
        raise CrustdataError(422, f"No {what} to look up.")
    if len(cleaned) > MAX_BATCH:
        raise CrustdataError(422, f"Crustdata takes at most {MAX_BATCH} {what} in one request.")
    return cleaned


class CrustdataClient:
    def __init__(
        self,
        token: str,
        *,
        timeout: float = 20.0,
        transport: httpx.AsyncBaseTransport | None = None,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
        max_retries: int = MAX_RETRIES,
        throttle: Callable[[str], Awaitable[None]] | None = None,
        observe: Callable[[str, httpx.Headers], None] | None = None,
    ) -> None:
        self._headers = {"Authorization": f"Bearer {token}", "x-api-version": API_VERSION, "content-type": "application/json", "accept": "application/json"}
        self._timeout, self._transport, self._sleep, self._max_retries = timeout, transport, sleep, max_retries
        # A backfill running several tracks at once shares one client: ``throttle(path)`` waits for that endpoint's turn before each request, ``observe(path, headers)`` sees every answer's rate-limit headers.
        self._throttle, self._observe = throttle, observe

    async def _send(self, method: str, path: str, body: dict[str, Any] | None = None, params: dict[str, str] | None = None) -> Reply:
        attempt = 0
        async with httpx.AsyncClient(base_url=BASE_URL, headers=self._headers, timeout=self._timeout, transport=self._transport) as http:
            while True:
                if self._throttle is not None:
                    await self._throttle(path)
                try:
                    response = await http.request(method, path, json=body, params=params)
                except httpx.HTTPError:
                    if attempt < self._max_retries:
                        attempt += 1
                        await self._sleep(_wait_default(attempt))
                        continue
                    raise CrustdataError(502, "Couldn't reach Crustdata. Try again shortly.") from None
                if self._observe is not None:
                    self._observe(path, response.headers)
                if response.status_code in (429, 503) and attempt < self._max_retries:
                    attempt += 1
                    await self._sleep(_wait(response, attempt))
                    continue
                if response.status_code >= 400:
                    raise CrustdataError(response.status_code, _FRIENDLY.get(response.status_code, "Crustdata returned an error."), _denied_fields(response) if response.status_code == 403 else ())
                try:
                    data = response.json()
                except ValueError:
                    raise CrustdataError(502, "Crustdata gave an answer the CRM couldn't read.") from None
                return Reply(data=data, credits=_number(response.headers.get("x-credits-used")), status=response.status_code)

    # ---- free account calls --------------------------------------------------------------------------------------------------------------------------

    async def balance(self) -> Reply:
        """GET /account/credits: ``{"account": {"credits", "recurring_credits", ...}}``. Free."""
        return await self._send("GET", "/account/credits")

    async def account_endpoints(self, *, path: str | None = None, category: str | None = None, status: str | None = None) -> Reply:
        """GET /account/endpoints: which endpoints this key may call, their rate limits and prices. Free. Unfiltered it is about 90 KB."""
        params = {k: v for k, v in (("path", path), ("category", category), ("status", status)) if v}
        return await self._send("GET", "/account/endpoints", params=params or None)

    # ---- company -------------------------------------------------------------------------------------------------------------------------------------

    async def company_enrich(self, *, fields: Iterable[str] = ("basic_info",), exact_match: bool = True, **identifiers: Sequence[str]) -> Reply:
        """POST /company/enrich for up to 25 companies, by exactly one of domains / professional_network_profile_urls / names / crustdata_company_ids.
        2 credits a matched record (+2 technographics, +5 social posts); an unmatched one is free."""
        return await self._send("POST", "/company/enrich", {**self._company_ids(identifiers), "fields": list(fields), "exact_match": exact_match})

    async def company_identify(self, *, exact_match: bool = True, **identifiers: Sequence[str]) -> Reply:
        """POST /company/identify: resolve a name, domain, profile URL or id to a company (0.2 credits a match)."""
        return await self._send("POST", "/company/identify", {**self._company_ids(identifiers), "exact_match": exact_match})

    async def company_search(self, filters: dict[str, Any], *, fields: Iterable[str] | None = None, sorts: list[dict[str, Any]] | None = None, limit: int = 25, cursor: str | None = None) -> Reply:
        """POST /company/search: ``{"companies", "next_cursor", "total_count"}``; 0.03 credits a result; a cursor expires after 20 minutes."""
        body: dict[str, Any] = {"filters": filters, "limit": limit}
        for key, value in (("fields", list(fields) if fields else None), ("sorts", sorts), ("cursor", cursor)):
            if value:
                body[key] = value
        return await self._send("POST", "/company/search", body)

    @staticmethod
    def _company_ids(identifiers: dict[str, Sequence[str]]) -> dict[str, list[str]]:
        given = {k: v for k, v in identifiers.items() if v}
        unknown = set(given) - set(COMPANY_IDS)
        if unknown or len(given) != 1:
            raise CrustdataError(422, "Give Crustdata exactly one kind of company identifier per request.")
        (kind, values), = given.items()
        return {kind: _one_kind(values, "companies")}

    # ---- people --------------------------------------------------------------------------------------------------------------------------------------

    async def person_enrich(self, professional_network_profile_urls: Sequence[str], *, fields: Iterable[str] = ("basic_profile",)) -> Reply:
        """POST /person/enrich by profile URL, up to 25: ``[{"matched_on", "match_status", "matches": [{"person_data"}]}]``. 1 credit a match (+ extras per field)."""
        return await self._send("POST", "/person/enrich", {"professional_network_profile_urls": _one_kind(professional_network_profile_urls, "profile URLs"), "fields": list(fields)})

    async def person_identify(self, *, professional_network_profile_urls: Sequence[str] = (), emails: Sequence[str] = ()) -> Reply:
        """POST /person/identify: who a profile URL or an email belongs to, exactly one kind, up to 25. 1 credit a match."""
        if bool(professional_network_profile_urls) == bool(emails):
            raise CrustdataError(422, "Give Crustdata exactly one kind of person identifier per request.")
        key, values = ("professional_network_profile_urls", professional_network_profile_urls) if professional_network_profile_urls else ("emails", emails)
        return await self._send("POST", "/person/identify", {key: _one_kind(values, "identifiers")})

    async def person_search(self, filters: dict[str, Any], *, fields: Iterable[str] | None = None, sorts: list[dict[str, Any]] | None = None, limit: int = 25, cursor: str | None = None) -> Reply:
        """POST /person/search with the same filter shape as company search; 0.03 credits a result."""
        body: dict[str, Any] = {"filters": filters, "limit": limit}
        for key, value in (("fields", list(fields) if fields else None), ("sorts", sorts), ("cursor", cursor)):
            if value:
                body[key] = value
        return await self._send("POST", "/person/search", body)

    async def contact_enrich(self, *, professional_network_profile_urls: Sequence[str] = (), business_emails: Sequence[str] = (), fields: Iterable[str] = ("contact",), verified: bool = False) -> Reply:
        """POST /person/contact/enrich, up to 25, by profile URL or business email. Enterprise plans only: a self-serve key gets a 403 (shown as a plain sentence)."""
        if bool(professional_network_profile_urls) == bool(business_emails):
            raise CrustdataError(422, "Give Crustdata exactly one kind of person identifier per request.")
        key, values = ("professional_network_profile_urls", professional_network_profile_urls) if professional_network_profile_urls else ("business_emails", business_emails)
        body: dict[str, Any] = {key: _one_kind(values, "identifiers"), "fields": list(fields)}
        if verified:
            body["verified"] = True
        return await self._send("POST", "/person/contact/enrich", body)


def _wait_default(attempt: int) -> float:
    return min(float(2**attempt), MAX_WAIT) + random.uniform(0.0, 0.5)
