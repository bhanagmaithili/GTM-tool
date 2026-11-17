"""Zoom Webinars, read only: which webinars there are, who registered and who attended. Server-to-server OAuth (account id, client id, client secret); only GET requests besides the token request.

The secrets are sent to Zoom's token endpoint with basic auth and never logged. Endpoint shapes follow Zoom's API documentation as I know it; Test connection is how a wrong guess shows up first, with a plain message and no change anywhere.
Needed scopes on the Server-to-Server app: webinar:read:admin and report:read:admin (attendees come from the webinar report).
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

import httpx

from gtm.integrations.brevo import ToolError

TOKEN_URL = "https://zoom.us/oauth/token"
BASE = "https://api.zoom.us/v2"
_TIMEOUT = 30
PAGE = 300
MAX_PAGES = 20  # 6,000 people on one webinar; this only stops a runaway loop


class Zoom:
    def __init__(self, account_id: str, client_id: str, client_secret: str, http: httpx.AsyncClient | None = None) -> None:
        self._account, self._id, self._secret, self._http = account_id.strip(), client_id.strip(), client_secret.strip(), http
        self._token: str | None = None
        self._people: dict[tuple[str, str], list[dict[str, Any]]] = {}

    async def _send(self, method: str, url: str, **kwargs: Any) -> httpx.Response:
        try:
            if self._http is not None:
                return await self._http.request(method, url, **kwargs)
            async with httpx.AsyncClient(timeout=_TIMEOUT) as http:
                return await http.request(method, url, **kwargs)
        except httpx.HTTPError as error:
            raise ToolError("Zoom could not be reached.") from error

    async def _bearer(self) -> str:
        if self._token:
            return self._token
        response = await self._send("POST", TOKEN_URL, params={"grant_type": "account_credentials", "account_id": self._account}, auth=(self._id, self._secret))
        if response.status_code in (400, 401):
            raise ToolError("Zoom refused the account id, client id or client secret. Check the Server-to-Server OAuth app and that it is activated.", access=True)
        if response.status_code != 200:
            raise ToolError(f"Zoom answered {response.status_code} to the sign-in.")
        self._token = str(response.json().get("access_token") or "")
        if not self._token:
            raise ToolError("Zoom did not give a sign-in token.", access=True)
        return self._token

    async def _get(self, path: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        response = await self._send("GET", BASE + path, params=params, headers={"Authorization": f"Bearer {await self._bearer()}", "Accept": "application/json"})
        if response.status_code in (401, 403):
            raise ToolError("Zoom refused that request. The app is missing a scope (webinar:read:admin, report:read:admin) or the account has no webinar licence.", access=True)
        if response.status_code == 404:
            return {}
        if response.status_code != 200:
            raise ToolError(f"Zoom answered {response.status_code}.")
        return response.json()

    async def whoami(self) -> str:
        """A small read that proves the keys work: the account's own user."""
        data = await self._get("/users/me")
        return str(data.get("email") or data.get("account_id") or "account found")

    async def _pages(self, path: str, key: str, params: dict[str, Any]) -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = []
        token = ""
        for _ in range(MAX_PAGES):
            data = await self._get(path, {**params, "page_size": PAGE, **({"next_page_token": token} if token else {})})
            rows += data.get(key) or []
            token = str(data.get("next_page_token") or "")
            if not token:
                break
        return rows

    async def webinars(self, start: date, end: date) -> list[dict[str, Any]]:
        """Scheduled webinars (ahead) and past ones in the window, one row each: id, topic, start_time."""
        found: dict[str, dict[str, Any]] = {}
        for row in await self._pages("/users/me/webinars", "webinars", {}):
            found[str(row.get("id"))] = row
        for row in await self._pages("/metrics/webinars", "webinars", {"type": "past", "from": start.isoformat(), "to": end.isoformat()}):
            found.setdefault(str(row.get("id")), row)
        return [r for r in found.values() if (d := day_of(r.get("start_time"))) is not None and start <= d <= end]

    async def registrants(self, webinar_id: str) -> list[dict[str, Any]]:
        key = ("registrants", webinar_id)
        if key not in self._people:
            self._people[key] = await self._pages(f"/webinars/{webinar_id}/registrants", "registrants", {"status": "approved"})
        return self._people[key]

    async def attendees(self, webinar_id: str) -> list[dict[str, Any]]:
        """Who joined (the webinar report); empty before it has happened."""
        key = ("attendees", webinar_id)
        if key not in self._people:
            self._people[key] = await self._pages(f"/report/webinars/{webinar_id}/participants", "participants", {})
        return self._people[key]


def day_of(value: Any) -> date | None:
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00")).date() if value else None
    except ValueError:
        return None
