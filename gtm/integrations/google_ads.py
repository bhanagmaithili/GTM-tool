"""Google Ads, read only: one day's spend, impressions and clicks for one account.

Only ``googleAds:search`` is called. A GAQL ``SELECT`` through that endpoint is a READ: it cannot create, change or pause anything. The sign-in is the pasted refresh token
(gtm/integrations/oauth_refresh.py). Secrets are never logged or put in an error message.

HONEST STATUS: the endpoint version (v17), the field names and the header names follow Google's public documentation as I know it and are UNVERIFIED against a real account.
The developer token is pending Google's approval: until Basic access is granted it only works on test accounts, so Test connection is the first real check.
Creating campaigns (paused) is X-2 and is NOT here.
"""

from __future__ import annotations

from datetime import date
from typing import Any

import httpx

from gtm.integrations import oauth_refresh
from gtm.integrations.brevo import ToolError

TOKEN_URL = "https://oauth2.googleapis.com/token"
API = "https://googleads.googleapis.com/v17"
_TIMEOUT = 30


def clean_customer_id(value: str) -> str:
    """Digits only: Google Ads shows 123-456-7890, the API wants 1234567890."""
    return "".join(ch for ch in str(value) if ch.isdigit())


class GoogleAds:
    def __init__(
        self,
        *,
        developer_token: str,
        client_id: str,
        client_secret: str,
        refresh_token: str,
        customer_id: str,
        login_customer_id: str | None = None,
        http: httpx.AsyncClient | None = None,
    ) -> None:
        self._dev, self._cid, self._secret, self._refresh = developer_token, client_id, client_secret, refresh_token
        self._customer = clean_customer_id(customer_id)
        self._login = clean_customer_id(login_customer_id or "") or None
        self._http, self._token = http, None

    async def _search(self, query: str) -> list[dict[str, Any]]:
        if self._token is None:
            self._token = await oauth_refresh.access_token(
                TOKEN_URL,
                client_id=self._cid,
                client_secret=self._secret,
                refresh_token=self._refresh,
                http=self._http,
                tool="Google",
            )
        headers = {
            "Authorization": f"Bearer {self._token}",
            "developer-token": self._dev,
            "Content-Type": "application/json",
        }
        if self._login:
            headers["login-customer-id"] = self._login
        url = f"{API}/customers/{self._customer}/googleAds:search"
        rows: list[dict[str, Any]] = []
        page_token: str | None = None
        while True:
            body: dict[str, Any] = {"query": query}
            if page_token:
                body["pageToken"] = page_token
            try:
                if self._http is not None:
                    response = await self._http.post(url, json=body, headers=headers)
                else:
                    async with httpx.AsyncClient(timeout=_TIMEOUT) as http:
                        response = await http.post(url, json=body, headers=headers)
            except httpx.HTTPError as error:
                raise ToolError("Google Ads could not be reached.") from error
            if response.status_code in (401, 403):
                raise ToolError(
                    "Google Ads refused the request. Check the developer token is approved, the customer id is right, and the Google login can see that account.",
                    access=True,
                )
            if response.status_code != 200:
                raise ToolError(f"Google Ads answered {response.status_code}.")
            data = response.json()
            rows += data.get("results") or []
            page_token = data.get("nextPageToken")
            if not page_token:
                return rows

    async def account(self) -> dict[str, Any]:
        """The customer's descriptive name and currency (a read; one row)."""
        rows = await self._search("SELECT customer.descriptive_name, customer.currency_code FROM customer LIMIT 1")
        return (rows[0].get("customer") or {}) if rows else {}

    async def day(self, day: date) -> dict[str, Any]:
        """One day's totals over every campaign: ``cost`` (account currency, not micros), ``impressions``, ``clicks``, ``currency``."""
        iso = day.isoformat()
        rows = await self._search(
            "SELECT customer.currency_code, metrics.cost_micros, metrics.impressions, metrics.clicks FROM customer "
            f"WHERE segments.date = '{iso}'"
        )
        micros = sum(int((r.get("metrics") or {}).get("costMicros") or 0) for r in rows)
        impressions = sum(int((r.get("metrics") or {}).get("impressions") or 0) for r in rows)
        clicks = sum(int((r.get("metrics") or {}).get("clicks") or 0) for r in rows)
        currency = next(
            (
                str((r.get("customer") or {}).get("currencyCode"))
                for r in rows
                if (r.get("customer") or {}).get("currencyCode")
            ),
            "",
        )
        return {"cost": micros / 1_000_000, "impressions": impressions, "clicks": clicks, "currency": currency}

    async def campaigns(self) -> dict[str, int]:
        """How many campaigns are enabled, paused and removed right now (a read of campaign.status; no names, no changes)."""
        rows = await self._search("SELECT campaign.status FROM campaign")
        counts = {"enabled": 0, "paused": 0, "removed": 0}
        for row in rows:
            status = str((row.get("campaign") or {}).get("status") or "").lower()
            if status in counts:
                counts[status] += 1
        return counts
