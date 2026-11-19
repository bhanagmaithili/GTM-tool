"""LinkedIn Advertising API, read only: the ad account's name and currency, and one day's campaign analytics. Only GET requests (plus the refresh-token sign-in).

HONEST STATUS: endpoint paths, query shapes (Rest.li syntax) and field names (costInLocalCurrency, impressions, clicks) are written from LinkedIn's documentation as known and are
UNVERIFIED against a real account. Advertising API access for the app is still to be approved by LinkedIn, so nothing here has ever reached LinkedIn. Test connection is the first check.
"""

from __future__ import annotations

from datetime import date
from typing import Any
from urllib.parse import quote

import httpx

from gtm.integrations import linkedin_version, oauth_refresh
from gtm.integrations.brevo import ToolError

TOKEN_URL = "https://www.linkedin.com/oauth/v2/accessToken"
BASE = "https://api.linkedin.com/rest"
VERSION = linkedin_version.DEFAULT  # LinkedIn-Version header; one shared default, and an admin can set another on the card
FIELDS = "costInLocalCurrency,impressions,clicks"
_TIMEOUT = 30


class LinkedInAds:
    def __init__(
        self,
        client_id: str,
        client_secret: str,
        refresh_token: str,
        ad_account_id: str,
        http: httpx.AsyncClient | None = None,
        *,
        version: str | None = None,
    ) -> None:
        self.version = linkedin_version.pick(version)
        self._id, self._secret, self._refresh, self._account, self._http = (
            client_id,
            client_secret,
            refresh_token,
            ad_account_id.strip(),
            http,
        )
        self._token: str | None = None
        self.scopes: list[str] = []  # what the token was granted; filled when it signs in

    async def _bearer(self) -> str:
        if self._token is None:
            self._token = await oauth_refresh.access_token(
                TOKEN_URL,
                client_id=self._id,
                client_secret=self._secret,
                refresh_token=self._refresh,
                http=self._http,
                tool="LinkedIn",
                scopes=self.scopes,
            )
        return self._token

    async def _get(self, url: str) -> dict[str, Any]:
        headers = {
            "Authorization": f"Bearer {await self._bearer()}",
            "LinkedIn-Version": self.version,
            "X-Restli-Protocol-Version": "2.0.0",
            "Accept": "application/json",
        }
        try:
            if self._http is not None:
                response = await self._http.get(url, headers=headers)
            else:
                async with httpx.AsyncClient(timeout=_TIMEOUT) as http:
                    response = await http.get(url, headers=headers)
        except httpx.HTTPError as error:
            raise ToolError("LinkedIn could not be reached.") from error
        if response.status_code == 426:
            raise ToolError(linkedin_version.retired(self.version))
        if response.status_code in (401, 403):
            raise ToolError(
                "LinkedIn refused the request. Check that the app has Advertising API access, that the refresh token has the r_ads_reporting scope, and that its user can see this ad account.",
                access=True,
            )
        if response.status_code == 404:
            raise ToolError("LinkedIn has no ad account with that id. Check the ad account id.", access=True)
        if response.status_code != 200:
            raise ToolError(f"LinkedIn answered {response.status_code}.")
        return response.json()

    async def account(self) -> dict[str, Any]:
        """The ad account: ``name`` and ``currency``."""
        return await self._get(f"{BASE}/adAccounts/{quote(self._account, safe='')}")

    async def day_campaigns(self, day: date) -> list[dict[str, Any]]:
        """One row per campaign for the day: costInLocalCurrency (a string, in the account's currency), impressions, clicks."""
        urn = quote(f"urn:li:sponsoredAccount:{self._account}", safe="")
        span = f"(year:{day.year},month:{day.month},day:{day.day})"
        url = (
            f"{BASE}/adAnalytics?q=analytics&pivot=CAMPAIGN&timeGranularity=ALL&dateRange=(start:{span},end:{span})"
            f"&accounts=List({urn})&fields={FIELDS}"
        )
        return (await self._get(url)).get("elements") or []
