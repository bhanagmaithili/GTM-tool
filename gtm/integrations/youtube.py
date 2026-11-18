"""YouTube channel numbers, read only: the YouTube Analytics API (weekly views, watch time, subscribers gained, likes) and the YouTube Data API (channel name, subscriber count).

Only GET requests, plus the refresh-token sign-in (gtm.integrations.oauth_refresh). Secrets are never logged or returned.

A service account cannot read YouTube Analytics, so the refresh token here is the channel owner's own Google login (scope yt-analytics.readonly, plus youtube.readonly for
the Data API); the CRM's existing Google OAuth client id and secret may be reused. Endpoint and field names follow Google's public documentation as known and are
UNVERIFIED against a real channel: Test connection is where a wrong guess shows up first.
"""

from __future__ import annotations

from datetime import date
from typing import Any

import httpx

from gtm.integrations.brevo import ToolError
from gtm.integrations.oauth_refresh import access_token

TOKEN_URL = "https://oauth2.googleapis.com/token"
ANALYTICS = "https://youtubeanalytics.googleapis.com/v2/reports"
DATA = "https://www.googleapis.com/youtube/v3/channels"
VIDEOS = "https://www.googleapis.com/youtube/v3/videos"
METRICS = ("views", "estimatedMinutesWatched", "subscribersGained", "likes")
_TIMEOUT = 30


class YouTube:
    def __init__(
        self,
        client_id: str,
        client_secret: str,
        refresh_token: str,
        channel_id: str,
        http: httpx.AsyncClient | None = None,
    ) -> None:
        self._id, self._secret, self._refresh, self._channel, self._http = (
            client_id,
            client_secret,
            refresh_token,
            channel_id.strip(),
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
                tool="Google (YouTube)",
            )
        return self._token

    async def _get(self, url: str, params: dict[str, Any]) -> dict[str, Any]:
        headers = {"Authorization": f"Bearer {await self._bearer()}", "Accept": "application/json"}
        try:
            if self._http is not None:
                response = await self._http.get(url, params=params, headers=headers)
            else:
                async with httpx.AsyncClient(timeout=_TIMEOUT) as http:
                    response = await http.get(url, params=params, headers=headers)
        except httpx.HTTPError as error:
            raise ToolError("YouTube could not be reached.") from error
        if response.status_code in (401, 403):
            raise ToolError(
                "YouTube refused the request. Sign in as the channel owner with the yt-analytics.readonly scope, check the channel id, and that the YouTube APIs are enabled.",
                access=True,
            )
        if response.status_code != 200:
            raise ToolError(f"YouTube answered {response.status_code}.")
        return response.json()

    async def channel(self) -> dict[str, Any]:
        """Name and public statistics (subscriberCount, viewCount) of the channel, from the Data API."""
        items = (await self._get(DATA, {"part": "snippet,statistics", "id": self._channel})).get("items") or []
        if not items:
            raise ToolError("YouTube has no channel with that id. Check the channel id.", access=True)
        return {"title": (items[0].get("snippet") or {}).get("title"), **(items[0].get("statistics") or {})}

    async def video(self, video_id: str) -> dict[str, Any] | None:
        """One video, read only (Data API videos.list): {channel_id, title, privacy, upload, published_at}, or None when YouTube has no such video (or it is private to someone else)."""
        items = (await self._get(VIDEOS, {"part": "snippet,status", "id": video_id})).get("items") or []
        if not items:
            return None
        snippet, status = items[0].get("snippet") or {}, items[0].get("status") or {}
        return {"channel_id": snippet.get("channelId"), "title": snippet.get("title"), "privacy": status.get("privacyStatus"), "upload": status.get("uploadStatus"), "published_at": snippet.get("publishedAt")}

    async def week(self, start: date, end: date) -> dict[str, float]:
        """The channel's totals between two days (inclusive) by metric name, from the Analytics API."""
        data = await self._get(
            ANALYTICS,
            {
                "ids": f"channel=={self._channel}",
                "startDate": start.isoformat(),
                "endDate": end.isoformat(),
                "metrics": ",".join(METRICS),
            },
        )
        names = [h.get("name") for h in data.get("columnHeaders") or []]
        row = (data.get("rows") or [[0] * len(names)])[0]
        return {name: float(value or 0) for name, value in zip(names, row, strict=False)}
