"""YouTube spec (A8-3): the weekly numbers from a fake client, and the real client only reading. Nothing here reaches Google."""

from __future__ import annotations

from datetime import date

import httpx
import pytest

from gtm.integrations.brevo import ToolError
from gtm.integrations.youtube import YouTube
from gtm.modules.tool_sync.youtube_spec import SPEC, _fetch, _test

WEEK = date(2026, 11, 9)


class FakeYouTube:
    def __init__(self) -> None:
        self.asked: list[tuple[date, date]] = []

    async def channel(self):
        return {"title": "Beacon", "subscriberCount": "420", "viewCount": "9000"}

    async def week(self, start, end):
        self.asked.append((start, end))
        return {"views": 1200.0, "estimatedMinutesWatched": 3000.0, "subscribersGained": 15.0, "likes": 80.0}


async def test_the_fake_week_becomes_five_site_numbers_and_the_test_names_the_channel():
    fake = FakeYouTube()
    sites = {s.key: (s.value, s.unit) for s in await _fetch(fake, WEEK)}
    assert fake.asked == [(WEEK, date(2026, 11, 15))]  # Monday to Sunday
    assert sites == {
        "youtube_views": (1200.0, "count"),
        "youtube_watch_hours": (50.0, "hours"),  # 3000 minutes
        "youtube_subscribers_gained": (15.0, "count"),
        "youtube_likes": (80.0, "count"),
        "youtube_subscribers": (420.0, "count"),
    }
    assert await _test(fake) == "working: Beacon"
    assert (
        SPEC.cadence == "weekly"
        and SPEC.secret_names == ["client_secret", "refresh_token"]
        and [f.name for f in SPEC.fields if not f.secret] == ["client_id", "channel_id"]
    )


def _client(handler):
    return YouTube("cid", "SECRET-1", "REFRESH-1", "UC123", httpx.AsyncClient(transport=httpx.MockTransport(handler)))


async def test_the_real_client_only_reads_and_signs_in_with_the_refresh_token():
    seen: list[tuple[str, str]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append((request.method, request.url.host))
        if request.url.host == "oauth2.googleapis.com":
            return httpx.Response(200, json={"access_token": "ACCESS"})
        assert request.headers["authorization"] == "Bearer ACCESS"
        if request.url.host == "youtubeanalytics.googleapis.com":
            assert (
                request.url.params["ids"] == "channel==UC123"
                and request.url.params["metrics"] == "views,estimatedMinutesWatched,subscribersGained,likes"
            )
            return httpx.Response(
                200,
                json={
                    "columnHeaders": [
                        {"name": "views"},
                        {"name": "estimatedMinutesWatched"},
                        {"name": "subscribersGained"},
                        {"name": "likes"},
                    ],
                    "rows": [[10, 120, 2, 5]],
                },
            )
        return httpx.Response(
            200, json={"items": [{"snippet": {"title": "Beacon"}, "statistics": {"subscriberCount": "7"}}]}
        )

    client = _client(handler)
    assert (await client.channel())["title"] == "Beacon"
    assert await client.week(WEEK, date(2026, 11, 15)) == {
        "views": 10.0,
        "estimatedMinutesWatched": 120.0,
        "subscribersGained": 2.0,
        "likes": 5.0,
    }
    assert [m for m, host in seen if host != "oauth2.googleapis.com"] == ["GET", "GET"] and seen[0] == (
        "POST",
        "oauth2.googleapis.com",
    )  # only the sign-in posts


@pytest.mark.parametrize("code", [401, 403])
async def test_a_refused_request_names_the_fix_and_leaks_no_secret(code):
    def handler(request: httpx.Request) -> httpx.Response:
        return (
            httpx.Response(200, json={"access_token": "ACCESS"})
            if request.url.host == "oauth2.googleapis.com"
            else httpx.Response(code)
        )

    with pytest.raises(ToolError, match="refused the request") as caught:
        await _client(handler).channel()
    assert caught.value.access and not any(s in str(caught.value) for s in ("SECRET-1", "REFRESH-1", "ACCESS"))


async def test_a_bad_refresh_token_and_an_unknown_channel_are_named():
    def bad_token(request: httpx.Request) -> httpx.Response:
        return httpx.Response(400, json={"error": "invalid_grant"})

    with pytest.raises(ToolError, match="did not accept the saved client id") as caught:
        await _client(bad_token).channel()
    assert caught.value.access and "REFRESH-1" not in str(caught.value)
    assert "SAME OAuth client" in str(caught.value) and "Use your own OAuth credentials" in str(caught.value)  # the Google hint: the token must come from the saved client

    def no_channel(request: httpx.Request) -> httpx.Response:
        return (
            httpx.Response(200, json={"access_token": "A"})
            if request.url.host == "oauth2.googleapis.com"
            else httpx.Response(200, json={"items": []})
        )

    with pytest.raises(ToolError, match="no channel with that id"):
        await _client(no_channel).channel()


async def test_the_hint_is_only_for_google_and_never_shows_a_secret():
    from gtm.integrations import oauth_refresh

    def bad(request: httpx.Request) -> httpx.Response:
        return httpx.Response(401, json={"error": "invalid_client"})

    async with httpx.AsyncClient(transport=httpx.MockTransport(bad)) as http:
        with pytest.raises(ToolError) as other:
            await oauth_refresh.access_token("https://www.linkedin.com/oauth/v2/accessToken", client_id="id", client_secret="SECRET-1", refresh_token="REFRESH-1", http=http, tool="LinkedIn")
        with pytest.raises(ToolError) as google:
            await oauth_refresh.access_token("https://oauth2.googleapis.com/token", client_id="id", client_secret="SECRET-1", refresh_token="REFRESH-1", http=http, tool="Google (Ads)")
    assert "OAuth Playground" not in str(other.value) and "OAuth Playground" in str(google.value)
    assert not any(secret in str(e.value) for e in (other, google) for secret in ("SECRET-1", "REFRESH-1"))
