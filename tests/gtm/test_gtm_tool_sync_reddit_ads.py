"""Reddit Ads spec (B17-1): the numbers a day gives, the account test, and the real client on a mock transport: Basic auth for the token, nothing written, refusals named without a secret."""

from __future__ import annotations

from datetime import date

import httpx
import pytest

from gtm.integrations.brevo import ToolError
from gtm.integrations.reddit_ads import RedditAds
from gtm.modules.tool_sync.reddit_ads_spec import SPEC

DAY = date(2026, 11, 16)


class Fake:
    async def account(self):
        return {"name": "Beacon Ads"}

    async def day_report(self, day):
        assert day == DAY
        return {"spend": 12_500_000.0, "impressions": 2000.0, "clicks": 30.0}  # 12.50 in the account currency


async def test_the_fake_client_gives_spend_converted_and_a_percent_ctr():
    sites = {s.key: s for s in await SPEC.fetch(Fake(), DAY)}
    assert sites["reddit_ads_spend"].value == 12.5 and sites["reddit_ads_spend"].unit == "currency"
    assert sites["reddit_ads_impressions"].value == 2000 and sites["reddit_ads_clicks"].value == 30
    assert sites["reddit_ads_ctr"].value == pytest.approx(1.5) and sites["reddit_ads_ctr"].unit == "percent"
    assert await SPEC.test(Fake()) == "working: Beacon Ads"
    assert [f.name for f in SPEC.fields if f.secret] == ["client_secret", "refresh_token"] and SPEC.cadence == "daily"


async def test_a_day_with_no_impressions_has_a_zero_ctr_not_an_error():
    class Quiet(Fake):
        async def day_report(self, day):
            return {"spend": 0.0, "impressions": 0.0, "clicks": 0.0}

    assert {s.key: s.value for s in await SPEC.fetch(Quiet(), DAY)}["reddit_ads_ctr"] == 0.0


def _client(handler):
    return RedditAds("CID", "CSECRET", "RTOKEN", "a2_123", httpx.AsyncClient(transport=httpx.MockTransport(handler)))


async def test_the_real_client_signs_in_with_basic_auth_and_only_reads():
    seen: list[tuple[str, str, str]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append((request.method, request.url.path, request.headers.get("authorization", "")))
        if "access_token" in request.url.path:
            return httpx.Response(200, json={"access_token": "AT-1", "expires_in": 3600})
        if request.url.path.endswith("/reports"):
            return httpx.Response(
                200,
                json={
                    "data": {
                        "metrics": [
                            {"spend": 1_000_000, "impressions": 10, "clicks": 1},
                            {"spend": 2_000_000, "impressions": 30, "clicks": 2},
                        ]
                    }
                },
            )
        return httpx.Response(200, json={"data": {"name": "Beacon Ads"}})

    client = _client(handler)
    assert (await client.account())["name"] == "Beacon Ads"
    assert await client.day_report(DAY) == {"spend": 3_000_000.0, "impressions": 40.0, "clicks": 3.0}
    token_call = seen[0]
    assert token_call[0] == "POST" and token_call[2].startswith("Basic ")  # the client id and secret went as Basic auth
    assert {a for _, _, a in seen[1:]} == {"Bearer AT-1"}
    writes = [(m, p) for m, p, _ in seen[1:] if m not in ("GET",) and not p.endswith("/reports")]
    assert writes == []  # the only non-GET call is the report query
    assert all("campaign" not in p and "/ads" not in p for _, p, _ in seen)


@pytest.mark.parametrize("code", [401, 403, 404])
async def test_a_refusal_is_named_without_any_secret(code):
    def handler(request: httpx.Request) -> httpx.Response:
        if "access_token" in request.url.path:
            return httpx.Response(200, json={"access_token": "AT-1"})
        return httpx.Response(code)

    with pytest.raises(ToolError) as caught:
        await _client(handler).account()
    message = str(caught.value)
    assert (
        caught.value.access
        and "Reddit Ads" in message
        and not any(s in message for s in ("CID", "CSECRET", "RTOKEN", "AT-1"))
    )


async def test_a_refused_sign_in_asks_for_a_fresh_refresh_token():
    with pytest.raises(ToolError, match="refresh token") as caught:
        await _client(lambda r: httpx.Response(400)).account()
    assert caught.value.access and "RTOKEN" not in str(caught.value)


async def test_the_unit_is_the_account_currency_when_reddit_names_it_else_the_plain_word():
    from gtm.modules.tool_sync.reddit_ads_spec import SPEC

    class Client:
        def __init__(self, account):
            self._account = account

        async def day_report(self, day):
            return {"spend": 2_000_000.0, "impressions": 100.0, "clicks": 2.0}

        async def account(self):
            return self._account

    from datetime import date

    eur = {s.key: s for s in await SPEC.fetch(Client({"name": "A", "currency": "eur"}), date(2026, 11, 16))}
    plain = {s.key: s for s in await SPEC.fetch(Client({"name": "A"}), date(2026, 11, 16))}
    assert eur["reddit_ads_spend"].unit == "EUR" and plain["reddit_ads_spend"].unit == "currency"
