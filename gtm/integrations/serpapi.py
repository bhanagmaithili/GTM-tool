"""SerpApi REST client, used for Google Trends. Docs: https://serpapi.com/google-trends-api

The key goes in the ``api_key`` query parameter, as SerpApi asks. It is never put in an error, a message or a return value: a failure is a ``SerpApiError`` with a fixed friendly sentence and the status (``ToolError`` subclass, so the Settings card shows plain words).
Every search counts against the account's monthly searches, and Google Trends needs one search for each ``data_type`` (interest over time, related queries). The account call (``account``) is free and does not count.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import httpx

from gtm.integrations.brevo import ToolError

BASE_URL = "https://serpapi.com"


class SerpApiError(ToolError):
    """A SerpApi call failed. ``status`` is the HTTP status (502 when it could not be reached)."""

    def __init__(self, status: int, message: str) -> None:
        super().__init__(message, access=status in (401, 403))
        self.status = status


@dataclass(frozen=True)
class Reply:
    data: Any
    status: int = 200


def _friendly(status: int, said: str) -> str:
    text = said.lower()
    if status in (401, 403) or "invalid api key" in text:
        return "SerpApi rejected the API key."
    if status == 429 or "run out of searches" in text or "out of searches" in text:
        return "The SerpApi account is out of searches for this month, or its rate limit was reached."
    if "hasn't returned any results" in text or "no results" in text:
        return "Google Trends has no data for that search."
    return "SerpApi returned an error."


class SerpApiClient:
    def __init__(self, key: str, *, timeout: float = 30.0, transport: httpx.AsyncBaseTransport | None = None) -> None:
        self._key, self._timeout, self._transport = key, timeout, transport

    async def _get(self, path: str, params: dict[str, Any]) -> Reply:
        async with httpx.AsyncClient(base_url=BASE_URL, timeout=self._timeout, transport=self._transport) as http:
            try:
                response = await http.get(path, params={**params, "api_key": self._key})
            except httpx.HTTPError:
                raise SerpApiError(502, "Couldn't reach SerpApi. Try again shortly.") from None
        try:
            data = response.json()
        except ValueError:
            raise SerpApiError(502, "SerpApi gave an answer the CRM couldn't read.") from None
        said = str(data.get("error") or "") if isinstance(data, dict) else ""
        if response.status_code >= 400 or said:
            raise SerpApiError(response.status_code if response.status_code >= 400 else 200, _friendly(response.status_code, said))
        return Reply(data=data, status=response.status_code)

    async def account(self) -> Reply:
        """GET /account.json: the plan and the searches left. Free."""
        return await self._get("/account.json", {})

    async def trends(self, query: str, data_type: str, *, date: str = "today 12-m", geo: str | None = None) -> Reply:
        """One Google Trends search (``data_type``: TIMESERIES or RELATED_QUERIES). Counts as one search on the account."""
        return await self._get("/search.json", {"engine": "google_trends", "q": query, "data_type": data_type, "date": date, "hl": "en", **({"geo": geo} if geo else {})})
