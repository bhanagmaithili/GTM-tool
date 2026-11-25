"""Prospeo REST client (work email and mobile finder). Docs: https://prospeo.io/api-docs

Every call sends ``X-KEY: <key>``. Prospeo answers an error with HTTP 400 and ``{"error": true, "error_code": "<CODE>"}``, so the code is read before anything else. Rules this client keeps:
- The key lives only in the ``X-KEY`` header. No error, message or return value ever holds it or the response body: a failure is a ``ProspeoError`` with a fixed friendly sentence, the
  status and Prospeo's own error code (``ToolError`` subclass, so the Settings card shows it as plain words).
- ``NO_MATCH`` is not a failure: ``enrich_person`` returns None, and Prospeo does not charge for it.
- A 429 is retried a bounded number of times, waiting for the minute limit to reset (capped at ``MAX_WAIT`` seconds). ``INSUFFICIENT_CREDITS`` and ``INVALID_API_KEY`` are final.
The free account call is ``account`` (GET /account-information).
Credits as the docs state them: 1 for an email found, 10 for a mobile found (the email comes with it), nothing for no match, and a person enriched in the last 90 days again is free
(``free_enrichment`` on the answer). The answer itself carries no price, so the caller works the credits out from what was found.
"""
from __future__ import annotations

import asyncio
import random
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any

import httpx

from gtm.integrations.brevo import ToolError

BASE_URL = "https://api.prospeo.io"
MAX_RETRIES = 3  # tries after the first, only for a 429 or a timeout
MAX_WAIT = 30.0  # seconds to honour one rate-limit reset at most

_FRIENDLY = {
    "INVALID_API_KEY": "Prospeo rejected the API key.",
    "INSUFFICIENT_CREDITS": "The Prospeo account is out of credits.",
    "INVALID_DATAPOINTS": "Prospeo didn't have enough about that person to look them up.",
    "INVALID_REQUEST": "Prospeo didn't accept that request.",
    "INTERNAL_ERROR": "Prospeo had a problem. Try again shortly.",
}


class ProspeoError(ToolError):
    """A Prospeo call failed. ``status`` is the HTTP status (502 when it could not be reached), ``code`` Prospeo's own ``error_code`` when it gave one."""

    def __init__(self, status: int, message: str, code: str | None = None) -> None:
        super().__init__(message, access=code == "INVALID_API_KEY" or status in (401, 403))
        self.status, self.code = status, code
        self.out_of_credits = code == "INSUFFICIENT_CREDITS"


@dataclass(frozen=True)
class Reply:
    data: Any
    status: int = 200


def _number(value: str | None) -> float | None:
    try:
        return float(value) if value not in (None, "") else None
    except ValueError:
        return None


def _wait(response: httpx.Response, attempt: int) -> float:
    given = _number(response.headers.get("x-minute-reset-seconds")) or _number(response.headers.get("retry-after"))
    base = given if given is not None else float(2**attempt)
    return min(max(base, 0.0), MAX_WAIT) + random.uniform(0.0, 0.5)


class ProspeoClient:
    def __init__(
        self,
        key: str,
        *,
        timeout: float = 25.0,
        transport: httpx.AsyncBaseTransport | None = None,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
        max_retries: int = MAX_RETRIES,
    ) -> None:
        self._headers = {"X-KEY": key, "Content-Type": "application/json", "Accept": "application/json"}
        self._timeout, self._transport, self._sleep, self._max_retries = timeout, transport, sleep, max_retries

    async def _send(self, method: str, path: str, body: dict[str, Any] | None = None) -> Reply:
        attempt = 0
        async with httpx.AsyncClient(base_url=BASE_URL, headers=self._headers, timeout=self._timeout, transport=self._transport) as http:
            while True:
                try:
                    response = await http.request(method, path, json=body)
                except httpx.HTTPError:
                    if attempt < self._max_retries:
                        attempt += 1
                        await self._sleep(float(2**attempt))
                        continue
                    raise ProspeoError(502, "Couldn't reach Prospeo. Try again shortly.") from None
                if response.status_code == 429 and attempt < self._max_retries:
                    attempt += 1
                    await self._sleep(_wait(response, attempt))
                    continue
                if response.status_code == 429:
                    raise ProspeoError(429, "Prospeo's rate limit was reached. Try again in a minute.")
                try:
                    data = response.json()
                except ValueError:
                    raise ProspeoError(502, "Prospeo gave an answer the CRM couldn't read.") from None
                if isinstance(data, dict) and data.get("error"):
                    code = str(data.get("error_code") or "")[:40] or None
                    raise ProspeoError(response.status_code, _FRIENDLY.get(code or "", "Prospeo returned an error."), code)
                if response.status_code >= 400:
                    raise ProspeoError(response.status_code, "Prospeo returned an error.")
                return Reply(data=data, status=response.status_code)

    async def account(self) -> Reply:
        """GET /account-information: ``{"response": {"current_plan", "remaining_credits", "used_credits", ...}}``. Free."""
        return await self._send("GET", "/account-information")

    async def enrich_person(
        self,
        *,
        linkedin_url: str | None = None,
        first_name: str | None = None,
        last_name: str | None = None,
        company_website: str | None = None,
        mobile: bool = False,
        only_verified_email: bool = True,
        only_verified_mobile: bool = True,
    ) -> dict[str, Any] | None:
        """POST /enrich-person: what Prospeo has on one person, or None when it has no match (not charged). A LinkedIn address matches on its own; else the first and last name with the company's website.
        ``mobile`` asks for the mobile as well (10 credits when found, the email comes with it); without it only the email is asked for (1 credit)."""
        data: dict[str, str] = {}
        if linkedin_url and linkedin_url.strip():
            data["linkedin_url"] = linkedin_url.strip()
        elif first_name and last_name and company_website:
            data.update(first_name=first_name.strip(), last_name=last_name.strip(), company_website=company_website.strip())
        else:
            raise ProspeoError(422, "Prospeo needs a LinkedIn address, or a first and last name with the company's website.", "INVALID_DATAPOINTS")
        body: dict[str, Any] = {"only_verified_email": only_verified_email, "enrich_mobile": mobile, "only_verified_mobile": only_verified_mobile and mobile, "data": data}
        try:
            reply = await self._send("POST", "/enrich-person", body)
        except ProspeoError as error:
            if error.code == "NO_MATCH":
                return None
            raise
        return reply.data if isinstance(reply.data, dict) else None
