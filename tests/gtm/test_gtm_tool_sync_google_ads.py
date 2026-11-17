"""Google Ads spec: a fake client for the fetch and test, and the real client on a mock transport (only the token POST and googleAds:search, developer token sent, no secret leaks)."""

from __future__ import annotations

from datetime import date

import httpx
import pytest

from gtm.integrations.brevo import ToolError
from gtm.integrations.google_ads import GoogleAds, clean_customer_id
from gtm.modules.tool_sync.google_ads_spec import KEYS, SPEC

DAY = date(2026, 11, 16)


class Fake:
    async def campaigns(self):
        return {"enabled": 3, "paused": 2, "removed": 1}

    async def account(self):
        return {"descriptiveName": "Beacon Ads", "currencyCode": "USD"}

    async def day(self, day):
        assert day == DAY
        return {"cost": 123.45, "impressions": 2000, "clicks": 50, "currency": "USD"}


async def test_the_spec_tests_and_reads_one_day_in_the_account_currency():
    assert await SPEC.test(Fake()) == "working: Beacon Ads"
    sites = {s.key: s for s in await SPEC.fetch(Fake(), DAY)}
    assert (
        tuple(sites) == KEYS and sites["google_ads_spend"].value == 123.45 and sites["google_ads_spend"].unit == "USD"
    )
    assert sites["google_ads_ctr"].value == pytest.approx(2.5) and sites["google_ads_ctr"].unit == "percent"
    assert sites["google_ads_campaigns_enabled"].value == 3 and sites["google_ads_campaigns_paused"].value == 2
    assert SPEC.cadence == "daily" and SPEC.secret_names == ["developer_token", "client_secret", "refresh_token"]


async def test_no_impressions_is_a_zero_rate_not_an_error():
    class Quiet(Fake):
        async def day(self, day):
            return {"cost": 0.0, "impressions": 0, "clicks": 0, "currency": ""}

    sites = {s.key: s for s in await SPEC.fetch(Quiet(), DAY)}
    assert sites["google_ads_ctr"].value == 0.0 and sites["google_ads_spend"].unit is None


def test_customer_ids_lose_their_dashes():
    assert clean_customer_id("123-456-7890") == "1234567890"


def _client(handler, **extra):
    return GoogleAds(
        developer_token="DEVTOK-SECRET", client_id="cid", client_secret="CSECRET", refresh_token="RTOKEN",
        customer_id="123-456-7890", http=httpx.AsyncClient(transport=httpx.MockTransport(handler)), **extra,
    )  # fmt: skip


async def test_the_real_client_only_signs_in_and_searches():
    seen: list[tuple[str, str, dict]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append((request.method, str(request.url), dict(request.headers)))
        if "oauth2" in str(request.url):
            return httpx.Response(200, json={"access_token": "ACCESS"})
        query = request.content.decode()
        if "campaign.status" in query:
            return httpx.Response(200, json={"results": [{"campaign": {"status": s}} for s in ("ENABLED", "PAUSED", "PAUSED", "REMOVED", "UNKNOWN")]})
        if "descriptive_name" in query:
            return httpx.Response(
                200, json={"results": [{"customer": {"descriptiveName": "Beacon Ads", "currencyCode": "USD"}}]}
            )
        assert "segments.date = '2026-11-16'" in query and "SELECT" in query
        return httpx.Response(200, json={"results": [
            {"customer": {"currencyCode": "USD"}, "metrics": {"costMicros": "2500000", "impressions": "100", "clicks": "4"}},
            {"customer": {"currencyCode": "USD"}, "metrics": {"costMicros": "1000000", "impressions": "50", "clicks": "1"}},
        ]})  # fmt: skip

    client = _client(handler, login_customer_id="987-654-3210")
    assert (await client.account())["descriptiveName"] == "Beacon Ads"
    assert await client.day(DAY) == {"cost": 3.5, "impressions": 150, "clicks": 5, "currency": "USD"}
    assert await client.campaigns() == {"enabled": 1, "paused": 2, "removed": 1}
    assert {m for m, _, _ in seen} == {"POST"}
    assert all(
        "oauth2.googleapis.com/token" in u or u.endswith("/customers/1234567890/googleAds:search") for _, u, _ in seen
    )
    searches = [h for _, u, h in seen if "googleAds:search" in u]
    assert searches and all(
        h["developer-token"] == "DEVTOK-SECRET"
        and h["login-customer-id"] == "9876543210"
        and h["authorization"] == "Bearer ACCESS"
        for h in searches
    )
    assert not any("mutate" in u for _, u, _ in seen)  # nothing is ever created or changed


async def test_a_refusal_names_what_to_check_and_never_shows_a_secret():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"access_token": "A"}) if "oauth2" in str(request.url) else httpx.Response(403)

    with pytest.raises(ToolError, match="developer token is approved") as caught:
        await _client(handler).account()
    assert caught.value.access and not any(s in str(caught.value) for s in ("DEVTOK-SECRET", "CSECRET", "RTOKEN"))

    def bad_signin(request: httpx.Request) -> httpx.Response:
        return httpx.Response(400, json={"error": "invalid_grant"})

    with pytest.raises(ToolError, match="did not accept the saved") as signin:
        await _client(bad_signin).account()
    assert signin.value.access and "RTOKEN" not in str(signin.value)
