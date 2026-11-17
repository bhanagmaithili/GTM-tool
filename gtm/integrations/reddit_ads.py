"""Reddit Ads API, read only: the ad account's name and one day of spend, impressions and clicks.

Signs in with a pasted refresh token (gtm/integrations/oauth_refresh.py, HTTP Basic client id and secret, as Reddit requires). The only requests are GET (account) and the reporting query, which
Reddit takes as a POST body: that POST is a READ here, it creates and changes nothing. No campaign, ad group or ad is ever created or edited (campaign creation is X-2, a different plan).

Honest status: the endpoint paths and field names below are from Reddit's Ads API v3 documentation as I know it. They are UNVERIFIED against a real account (API access approval is pending),
so Test connection is where a wrong guess shows first, with a plain message. Reddit reports spend in micro-units (millionths of the account currency): ``spend_dollars`` divides by 1,000,000.
"""

from __future__ import annotations

from datetime import date
from typing import Any

import httpx

from gtm.integrations.brevo import ToolError
from gtm.integrations.oauth_refresh import access_token

TOKEN_URL = "https://www.reddit.com/api/v1/access_token"
BASE = "https://ads-api.reddit.com/api/v3"
USER_AGENT = "beacon-crm-reporting/1.0 (read-only ad reporting)"
_TIMEOUT = 30
MICROS = 1_000_000


class RedditAds:
    def __init__(
        self,
        client_id: str,
        client_secret: str,
        refresh_token: str,
        ad_account_id: str,
        http: httpx.AsyncClient | None = None,
    ) -> None:
        self._id, self._secret, self._refresh, self._account, self._http = (
            client_id,
            client_secret,
            refresh_token,
            ad_account_id.strip(),
            http,
        )
        self._token: str | None = None

    async def _bearer(self) -> str:
        if self._token is None:
            self._token = await access_token(
                TOKEN_URL,
                client_id=self._id,
                client_secret=self._secret,
                refresh_token=self._refresh,
                http=self._http,
                basic_auth=True,
                tool="Reddit Ads",
            )
        return self._token

    async def _send(self, method: str, path: str, body: dict[str, Any] | None = None) -> dict[str, Any]:
        headers = {
            "Authorization": f"Bearer {await self._bearer()}",
            "User-Agent": USER_AGENT,
            "Accept": "application/json",
        }
        try:
            if self._http is not None:
                response = await self._http.request(method, BASE + path, json=body, headers=headers)
            else:
                async with httpx.AsyncClient(timeout=_TIMEOUT) as http:
                    response = await http.request(method, BASE + path, json=body, headers=headers)
        except httpx.HTTPError as error:
            raise ToolError("Reddit Ads could not be reached.") from error
        if response.status_code in (401, 403):
            raise ToolError(
                "Reddit Ads refused the request. Check the ad account id and that the app has Ads API access.",
                access=True,
            )
        if response.status_code == 404:
            raise ToolError("Reddit Ads has no ad account with that id. Check the ad account id.", access=True)
        if response.status_code != 200:
            raise ToolError(f"Reddit Ads answered {response.status_code}.")
        return response.json()

    async def account(self) -> dict[str, Any]:
        """The ad account's attributes (name). GET only."""
        data = await self._send("GET", f"/ad_accounts/{self._account}")
        return data.get("data") or data

    async def day_report(self, day: date) -> dict[str, float]:
        """One day for the whole account: spend (in micro-units), impressions, clicks. The POST carries a report query and changes nothing."""
        body = {
            "data": {
                "starts_at": f"{day.isoformat()}T00:00:00Z",
                "ends_at": f"{day.isoformat()}T23:59:59Z",
                "fields": ["spend", "impressions", "clicks"],
                "time_zone_id": "UTC",
            }
        }
        data = await self._send("POST", f"/ad_accounts/{self._account}/reports", body)
        rows = (data.get("data") or {}).get("metrics") or []
        return {key: sum(float(r.get(key) or 0) for r in rows) for key in ("spend", "impressions", "clicks")}


def spend_dollars(micros: float) -> float:
    return micros / MICROS
