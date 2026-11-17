"""LinkedIn ads spec: the fake-client fetch and test, and the real client on a mock transport (GET only apart from the sign-in, headers present, refusals named without a secret). Nothing reaches LinkedIn."""

from __future__ import annotations

from datetime import date

import httpx
import pytest

from gtm.integrations.brevo import ToolError
from gtm.integrations.linkedin_ads import LinkedInAds
from gtm.modules.tool_sync.linkedin_ads_spec import SPEC

DAY = date(2026, 11, 16)


class Fake:
    def __init__(self, currency: str = "USD") -> None:
        self.currency = currency

    async def account(self):
        return {"name": "Beacon Ads", "currency": self.currency}

    async def day_campaigns(self, day):
        assert day == DAY
        return [
            {"costInLocalCurrency": "120.50", "impressions": 10000, "clicks": 50},
            {"costInLocalCurrency": "79.50", "impressions": 5000, "clicks": 50},
        ]


async def test_the_spec_reads_one_day_and_never_mixes_currencies():
    assert SPEC.cadence == "daily" and [f.name for f in SPEC.fields if f.secret] == ["client_secret", "refresh_token"]
    assert await SPEC.test(Fake()) == "working: Beacon Ads"
    sites = {s.key: s for s in await SPEC.fetch(Fake(), DAY)}
    assert sites["linkedin_ads_spend"].value == 200 and sites["linkedin_ads_spend"].unit == "USD"
    assert sites["linkedin_ads_impressions"].value == 15000 and sites["linkedin_ads_clicks"].value == 100
    assert sites["linkedin_ads_ctr"].value == pytest.approx(100 / 15000 * 100) and sites["linkedin_ads_cpc"].value == 2
    assert {s.key for s in await SPEC.fetch(Fake("INR"), DAY)} == set(sites)
    inr = {s.key: s for s in await SPEC.fetch(Fake("INR"), DAY)}
    assert (
        inr["linkedin_ads_spend"].unit == "INR" and inr["linkedin_ads_cpc"].unit == "INR"
    )  # the currency code, one per run


async def test_a_day_with_no_clicks_has_zero_rates():
    class Quiet(Fake):
        async def day_campaigns(self, day):
            return []

    sites = {s.key: s.value for s in await SPEC.fetch(Quiet(), DAY)}
    assert sites["linkedin_ads_ctr"] == 0 and sites["linkedin_ads_cpc"] == 0 and sites["linkedin_ads_spend"] == 0


def _client(handler):
    return LinkedInAds(
        "CID", "SECRET-XYZ", "REFRESH-XYZ", "515605957", httpx.AsyncClient(transport=httpx.MockTransport(handler))
    )


async def test_the_real_client_only_reads_with_the_headers_linkedin_needs():
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if "oauth" in request.url.path:
            return httpx.Response(200, json={"access_token": "ACCESS-1", "expires_in": 3600})
        if request.url.path.endswith("/adAnalytics"):
            return httpx.Response(
                200, json={"elements": [{"costInLocalCurrency": "1.5", "impressions": 10, "clicks": 1}]}
            )
        return httpx.Response(200, json={"name": "Beacon Ads", "currency": "USD"})

    client = _client(handler)
    assert (await client.account())["name"] == "Beacon Ads"
    assert len(await client.day_campaigns(DAY)) == 1
    api = [r for r in seen if "oauth" not in r.url.path]
    assert {r.method for r in api} == {"GET"} and all(r.headers["authorization"] == "Bearer ACCESS-1" for r in api)
    assert all(r.headers["linkedin-version"] and r.headers["x-restli-protocol-version"] == "2.0.0" for r in api)
    analytics = next(r for r in api if r.url.path.endswith("/adAnalytics"))
    assert (
        "pivot=CAMPAIGN" in str(analytics.url)
        and "sponsoredAccount%3A515605957" in str(analytics.url)
        and "year:2026,month:11,day:16" in str(analytics.url)
    )
    assert [r.method for r in seen if "oauth" in r.url.path] == ["POST"]  # the sign-in is the only POST


@pytest.mark.parametrize(
    ("status", "words"),
    [(401, "refused the request"), (403, "refused the request"), (404, "no ad account with that id")],
)
async def test_refusals_are_named_and_never_repeat_a_secret(status, words):
    def handler(request: httpx.Request) -> httpx.Response:
        if "oauth" in request.url.path:
            return httpx.Response(200, json={"access_token": "ACCESS-1"})
        return httpx.Response(status)

    with pytest.raises(ToolError, match=words) as caught:
        await _client(handler).account()
    assert caught.value.access and all(s not in str(caught.value) for s in ("SECRET-XYZ", "REFRESH-XYZ", "ACCESS-1"))


async def test_a_refused_sign_in_says_to_save_a_fresh_refresh_token():
    with pytest.raises(ToolError, match="did not accept") as caught:
        await _client(lambda r: httpx.Response(400)).account()
    assert "SECRET-XYZ" not in str(caught.value) and "REFRESH-XYZ" not in str(caught.value)
