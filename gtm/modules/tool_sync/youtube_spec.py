"""YouTube (A8-3): every Tuesday, last week's channel views, watch time, subscribers gained and likes, plus the subscriber total, into the metric store. Read only.

A service account cannot read YouTube Analytics, so the refresh token is the channel owner's own Google login (scope yt-analytics.readonly); the CRM's existing Google OAuth
client id and secret may be reused. Endpoint and field names are from Google's docs as known and unverified against a real channel; Test connection shows what Google says.
Views per video matched to assets by URL is a LATER step, not part of this sync.
"""

from __future__ import annotations

from datetime import date, timedelta

from gtm.integrations.brevo import ToolError
from gtm.integrations.youtube import YouTube
from gtm.modules.tool_sync.spec import Field, Site, ToolSpec

KEYS = ("youtube_views", "youtube_watch_hours", "youtube_subscribers_gained", "youtube_likes", "youtube_subscribers")


def _client(values: dict[str, str]) -> YouTube:
    return YouTube(values["client_id"], values["client_secret"], values["refresh_token"], values["channel_id"])


async def _test(client: YouTube) -> str:
    channel = await client.channel()
    return f"working: {channel.get('title') or 'channel found'}"


async def _fetch(client: YouTube, week: date) -> list[Site]:
    totals = await client.week(week, week + timedelta(days=6))
    channel = await client.channel()
    return [
        Site("youtube_views", totals.get("views", 0.0), "count"),
        Site("youtube_watch_hours", totals.get("estimatedMinutesWatched", 0.0) / 60, "hours"),
        Site("youtube_subscribers_gained", totals.get("subscribersGained", 0.0), "count"),
        Site("youtube_likes", totals.get("likes", 0.0), "count"),
        Site("youtube_subscribers", float(channel.get("subscriberCount") or 0), "count"),
    ]


SPEC = ToolSpec(
    tool="youtube",
    label="YouTube (channel)",
    about="Every Tuesday reads last week's channel views, watch time, subscribers gained and likes (read only) into the numbers behind the Video tiles. Nothing is uploaded or changed on YouTube.",
    fields=(
        Field("client_id", "Google OAuth client id"),
        Field("client_secret", "Google OAuth client secret", secret=True),
        Field("refresh_token", "Refresh token of the channel owner", secret=True),
        Field("channel_id", "YouTube channel id"),
    ),
    cadence="weekly",
    make_client=_client,
    test=_test,
    fetch=_fetch,
    csv_fallback="Type the numbers in Control panel > Edit tiles and numbers.",
    keys=KEYS,
)
__all__ = ["SPEC", "ToolError"]
