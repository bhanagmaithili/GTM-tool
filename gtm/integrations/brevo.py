"""Brevo (email) read-only: campaign statistics and list sizes. Only GET requests; the api key is sent in the api-key header and never logged."""

from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Any

import httpx

BASE = "https://api.brevo.com/v3"
_TIMEOUT = 30
PAGE = 100


class ToolError(Exception):
    """A tool said no or could not be reached. ``access``: the key was refused or lacks permission."""

    def __init__(self, message: str, *, access: bool = False) -> None:
        super().__init__(message)
        self.access = access


class Brevo:
    def __init__(self, api_key: str, http: httpx.AsyncClient | None = None) -> None:
        self._key, self._http = api_key, http

    async def _get(self, path: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        headers = {"api-key": self._key, "accept": "application/json"}
        try:
            if self._http is not None:
                response = await self._http.get(BASE + path, params=params, headers=headers)
            else:
                async with httpx.AsyncClient(timeout=_TIMEOUT) as http:
                    response = await http.get(BASE + path, params=params, headers=headers)
        except httpx.HTTPError as error:
            raise ToolError("Brevo could not be reached.") from error
        if response.status_code in (401, 403):
            raise ToolError(
                "Brevo refused the key. Save a fresh read key from Brevo (SMTP & API > API keys).", access=True
            )
        if response.status_code != 200:
            raise ToolError(f"Brevo answered {response.status_code}.")
        return response.json()

    async def account(self) -> dict[str, Any]:
        return await self._get("/account")

    async def sent_campaigns(self, since: date) -> list[dict[str, Any]]:
        """Sent campaigns with their global statistics, newest first, back to ``since``."""
        out: list[dict[str, Any]] = []
        offset = 0
        while True:
            data = await self._get(
                "/emailCampaigns",
                {"status": "sent", "statistics": "globalStats", "limit": PAGE, "offset": offset, "sort": "desc"},
            )
            rows = data.get("campaigns") or []
            for row in rows:
                sent = _day(row.get("sentDate"))
                if sent and sent >= since:
                    out.append(row)
            oldest = _day(rows[-1].get("sentDate")) if rows else None
            offset += PAGE
            if len(rows) < PAGE or (oldest and oldest < since):
                return out

    async def subscribers(self) -> int:
        """All contacts on all lists (a contact on two lists counts twice; the list sizes are what Brevo reports)."""
        total, offset = 0, 0
        while True:
            data = await self._get("/contacts/lists", {"limit": 50, "offset": offset})
            rows = data.get("lists") or []
            total += sum(int(r.get("uniqueSubscribers") or 0) for r in rows)
            offset += 50
            if len(rows) < 50:
                return total

    async def lists(self) -> list[dict[str, Any]]:
        """Every contact list: id, name and the number of contacts Brevo reports (a read)."""
        out: list[dict[str, Any]] = []
        offset = 0
        while True:
            rows = (await self._get("/contacts/lists", {"limit": 50, "offset": offset})).get("lists") or []
            out += rows
            offset += 50
            if len(rows) < 50:
                return out

    async def senders(self) -> list[dict[str, Any]]:
        """The senders Brevo has configured: id, name, email, active (a read)."""
        return (await self._get("/senders")).get("senders") or []


def _day(value: str | None) -> date | None:
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00")).date() if value else None
    except ValueError:
        return None


def window_start(day: date, days: int = 30) -> date:
    return day - timedelta(days=days)
