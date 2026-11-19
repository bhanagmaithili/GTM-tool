"""LinkedIn company page analytics, read only: followers, page statistics and share statistics for one organization.

Signs in with a pasted refresh token (gtm/integrations/oauth_refresh.py). Only GET requests are made to the REST API; the one POST is the token refresh. Secrets are never logged or returned.
Endpoint names and response fields follow LinkedIn's Community Management API documentation as I know it and are UNVERIFIED against a real token: Test connection is the first check.
"""

from __future__ import annotations

from datetime import date, datetime, time, timezone
from typing import Any

import httpx

from gtm.integrations import linkedin_version
from gtm.integrations.brevo import ToolError
from gtm.integrations.oauth_refresh import access_token

TOKEN_URL = "https://www.linkedin.com/oauth/v2/accessToken"
BASE = "https://api.linkedin.com/rest"
API_VERSION = linkedin_version.DEFAULT
_TIMEOUT = 30


def _ms(day: date, end: bool = False) -> int:
    moment = datetime.combine(day, time.max if end else time.min, tzinfo=timezone.utc)
    return int(moment.timestamp() * 1000)


class LinkedInPage:
    def __init__(
        self,
        client_id: str,
        client_secret: str,
        refresh_token: str,
        page_id: str,
        http: httpx.AsyncClient | None = None,
        *,
        version: str | None = None,
    ) -> None:
        self.version = linkedin_version.pick(version)
        self._creds = (client_id, client_secret, refresh_token)
        self._org = f"urn:li:organization:{page_id.strip()}"
        self._http, self._token = http, None
        self.scopes: list[str] = []  # what the token was granted; filled when it signs in

    async def _bearer(self) -> str:
        if self._token is None:
            client_id, client_secret, refresh_token = self._creds
            self._token = await access_token(
                TOKEN_URL,
                client_id=client_id,
                client_secret=client_secret,
                refresh_token=refresh_token,
                http=self._http,
                tool="LinkedIn",
                scopes=self.scopes,
            )
        return self._token

    async def _get(self, path: str, params: dict[str, Any]) -> dict[str, Any]:
        headers = {
            "Authorization": f"Bearer {await self._bearer()}",
            "LinkedIn-Version": self.version,
            "X-Restli-Protocol-Version": "2.0.0",
            "Accept": "application/json",
        }
        try:
            if self._http is not None:
                response = await self._http.get(BASE + path, params=params, headers=headers)
            else:
                async with httpx.AsyncClient(timeout=_TIMEOUT) as http:
                    response = await http.get(BASE + path, params=params, headers=headers)
        except httpx.HTTPError as error:
            raise ToolError("LinkedIn could not be reached.") from error
        if response.status_code == 426:
            raise ToolError(linkedin_version.retired(self.version))
        if response.status_code in (401, 403):
            raise ToolError(
                "LinkedIn refused the request. Check the app has Community Management API access, the refresh token is current, and the signer is an admin of the page.",
                access=True,
            )
        if response.status_code == 404:
            raise ToolError("LinkedIn has no page with that id. Check the page id.", access=True)
        if response.status_code != 200:
            raise ToolError(f"LinkedIn answered {response.status_code}.")
        return response.json()

    async def followers(self) -> int:
        """Total followers of the page."""
        data = await self._get(
            "/organizationalEntityFollowerStatistics", {"q": "organizationalEntity", "organizationalEntity": self._org}
        )
        total = 0
        for row in data.get("elements") or []:
            for group in ("followerCountsByAssociationType", "followerCountsByRegion"):
                counts = row.get(group) or []
                if counts:
                    total = max(
                        total,
                        sum(
                            int((c.get("followerCounts") or {}).get("organicFollowerCount") or 0)
                            + int((c.get("followerCounts") or {}).get("paidFollowerCount") or 0)
                            for c in counts
                        ),
                    )
        return total

    async def page_stats(self, day: date) -> dict[str, float]:
        """Unique visitors and page views for one day."""
        params = {
            "q": "organization",
            "organization": self._org,
            "timeIntervals": f"(timeRange:(start:{_ms(day)},end:{_ms(day, end=True)}),timeGranularityType:DAY)",
        }
        data = await self._get("/organizationPageStatistics", params)
        totals = {"unique_visitors": 0.0, "page_views": 0.0}
        for row in data.get("elements") or []:
            views = ((row.get("totalPageStatistics") or {}).get("views") or {}).get("allPageViews") or {}
            totals["page_views"] += float(views.get("pageViews") or 0)
            totals["unique_visitors"] += float(views.get("uniquePageViews") or 0)
        return totals

    async def share_stats(self, day: date) -> dict[str, float]:
        """Impressions, clicks, reactions and engagement rate (0 to 1) of the page's posts for one day."""
        params = {
            "q": "organizationalEntity",
            "organizationalEntity": self._org,
            "timeIntervals": f"(timeRange:(start:{_ms(day)},end:{_ms(day, end=True)}),timeGranularityType:DAY)",
        }
        data = await self._get("/organizationalEntityShareStatistics", params)
        out = {"impressions": 0.0, "clicks": 0.0, "reactions": 0.0, "engagement": 0.0}
        for row in data.get("elements") or []:
            stats = row.get("totalShareStatistics") or {}
            out["impressions"] += float(stats.get("impressionCount") or 0)
            out["clicks"] += float(stats.get("clickCount") or 0)
            out["reactions"] += float(stats.get("likeCount") or 0)
            out["engagement"] += float(stats.get("engagement") or 0)
        return out
