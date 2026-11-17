"""LinkedIn company page spec: a fake client for fetch and test, and the real client against a mock transport (only GET plus the token POST, headers present, refusals named without secrets)."""

from __future__ import annotations

from datetime import date

import httpx
import pytest

from gtm.integrations.brevo import ToolError
from gtm.integrations.linkedin_page import LinkedInPage
from gtm.modules.tool_sync.linkedin_page_spec import KEYS, SPEC

DAY = date(2026, 11, 16)


class Fake:
    async def followers(self):
        return 1200

    async def page_stats(self, day):
        assert day == DAY
        return {"unique_visitors": 80.0, "page_views": 150.0}

    async def share_stats(self, day):
        return {"impressions": 5000.0, "clicks": 120.0, "reactions": 60.0, "engagement": 0.036}


async def test_fetch_gives_every_published_key_and_the_rate_as_a_percent():
    sites = {s.key: s for s in await SPEC.fetch(Fake(), DAY)}
    assert (
        tuple(sites) == KEYS
        and sites["linkedin_company_followers"].value == 1200
        and sites["linkedin_company_unique_visitors"].value == 80
    )
    assert (
        sites["linkedin_company_engagement_rate"].value == pytest.approx(3.6)
        and sites["linkedin_company_engagement_rate"].unit == "percent"
    )
    assert await SPEC.test(Fake()) == "working: 1200 followers"
    assert [f.name for f in SPEC.fields if f.secret] == ["client_secret", "refresh_token"] and SPEC.cadence == "daily"


def _transport(seen):
    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(
            (
                request.method,
                request.url.path,
                request.headers.get("authorization", ""),
                request.headers.get("linkedin-version"),
                request.headers.get("x-restli-protocol-version"),
            )
        )
        if "accessToken" in request.url.path:
            return httpx.Response(200, json={"access_token": "AT-1", "expires_in": 3600})
        if request.url.path.endswith("organizationalEntityFollowerStatistics"):
            return httpx.Response(
                200,
                json={
                    "elements": [
                        {
                            "followerCountsByAssociationType": [
                                {"followerCounts": {"organicFollowerCount": 100, "paidFollowerCount": 5}}
                            ]
                        }
                    ]
                },
            )
        if request.url.path.endswith("organizationPageStatistics"):
            return httpx.Response(
                200,
                json={
                    "elements": [
                        {"totalPageStatistics": {"views": {"allPageViews": {"pageViews": 9, "uniquePageViews": 4}}}}
                    ]
                },
            )
        return httpx.Response(
            200,
            json={
                "elements": [
                    {
                        "totalShareStatistics": {
                            "impressionCount": 10,
                            "clickCount": 2,
                            "likeCount": 1,
                            "engagement": 0.3,
                        }
                    }
                ]
            },
        )

    return httpx.MockTransport(handler)


async def test_the_real_client_only_reads_and_sends_the_versions():
    seen: list = []
    client = LinkedInPage("cid", "SECRET-CS", "SECRET-RT", "91181359", httpx.AsyncClient(transport=_transport(seen)))
    assert await client.followers() == 105
    assert await client.page_stats(DAY) == {"unique_visitors": 4.0, "page_views": 9.0}
    assert (await client.share_stats(DAY))["impressions"] == 10
    methods = [(m, p.endswith("accessToken")) for m, p, *_ in seen]
    assert (
        all(m == "GET" or token for m, token in methods) and sum(1 for _, t in methods if t) == 1
    )  # one token POST, reused
    api = [s for s in seen if not s[1].endswith("accessToken")]
    assert all(s[2] == "Bearer AT-1" and s[3] and s[4] == "2.0.0" for s in api)


@pytest.mark.parametrize("status", [401, 403])
async def test_a_refusal_is_named_without_any_secret(status):
    def handler(request: httpx.Request) -> httpx.Response:
        return (
            httpx.Response(200, json={"access_token": "AT-1"})
            if "accessToken" in request.url.path
            else httpx.Response(status)
        )

    client = LinkedInPage(
        "cid", "SECRET-CS", "SECRET-RT", "91181359", httpx.AsyncClient(transport=httpx.MockTransport(handler))
    )
    with pytest.raises(ToolError, match="Community Management API") as caught:
        await client.followers()
    assert caught.value.access and "SECRET" not in str(caught.value) and "AT-1" not in str(caught.value)


async def test_a_bad_refresh_token_says_so_without_the_token():
    client = LinkedInPage(
        "cid",
        "SECRET-CS",
        "SECRET-RT",
        "91181359",
        httpx.AsyncClient(transport=httpx.MockTransport(lambda r: httpx.Response(400))),
    )
    with pytest.raises(ToolError, match="fresh refresh token") as caught:
        await client.followers()
    assert caught.value.access and "SECRET" not in str(caught.value)
