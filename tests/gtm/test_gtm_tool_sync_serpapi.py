"""SerpApi (Google Trends) on the tool connections engine: the admin sees the card, saves the key sealed, presses Test and reads the plan and the searches left. A MockTransport stands in for SerpApi: the real
service is never called, and Test makes only the one free account call (and the key is never echoed back)."""
from __future__ import annotations

from dataclasses import replace
from types import SimpleNamespace

import httpx
import pytest
from cryptography.fernet import Fernet

from gtm.integrations.serpapi import SerpApiClient
from gtm.modules.tool_sync import registry, service
from tests.gtm.test_gtm_marketing_control import _person, _plan

pytestmark = pytest.mark.asyncio
BASE = "/api/v2/marketing/tools"
KEY = "SERPAPI-SECRET-KEY-91cd"
ACCOUNT = {"plan_name": "Free Plan", "searches_per_month": 250, "total_searches_left": 212, "this_month_usage": 38}


class SerpApi:
    def __init__(self, body=ACCOUNT, status=200) -> None:
        self.seen: list[httpx.Request] = []
        self.body, self.status = body, status

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.seen.append(request)
        return httpx.Response(self.status, json=self.body)


@pytest.fixture
def sealed(monkeypatch):
    seal = SimpleNamespace(token_encryption_key=Fernet.generate_key().decode())
    monkeypatch.setattr(service, "get_settings", lambda: seal)
    monkeypatch.setattr("gtm.platform.secrets.get_settings", lambda: seal)


def _fake(monkeypatch, fake: SerpApi) -> None:
    monkeypatch.setitem(registry.SPECS, "serpapi", replace(registry.SPECS["serpapi"], make_client=lambda values: SerpApiClient(values["api_key"], transport=httpx.MockTransport(fake))))


async def _admin(db_session):
    ceo, h = await _person(db_session, "ceo")
    await _plan(db_session, ceo)
    return h


async def test_the_ceo_sees_the_card_off_and_not_ready_and_a_rep_does_not(api, db_session):
    h = await _admin(db_session)
    card = next(i for i in (await api.get(BASE, headers=h)).json()["items"] if i["tool"] == "serpapi")
    assert card["label"] == "SerpApi (Google Trends)" and card["enabled"] is False and card["ready"] is False
    assert [(f["name"], f["secret"], f["saved"]) for f in card["fields"]] == [("api_key", True, False), ("display_name", False, False)]
    _, rep = await _person(db_session, "sales_rep")
    assert (await api.get(BASE, headers=rep)).status_code == 403 and (await api.post(f"{BASE}/serpapi/test", headers=rep)).status_code == 403


async def test_the_key_is_saved_sealed_and_never_returned(api, db_session, sealed):
    h = await _admin(db_session)
    saved = await api.put(f"{BASE}/serpapi/values", json={"values": {"api_key": f"  {KEY}  "}}, headers=h)
    assert saved.status_code == 200 and saved.json()["ready"] is True and saved.json()["enabled"] is False
    assert KEY not in saved.text and KEY not in (await api.get(BASE, headers=h)).text and KEY not in (await service.row_of(db_session, "serpapi")).secrets
    assert service._secrets(await service.row_of(db_session, "serpapi")) == {"api_key": KEY}


async def test_test_shows_the_plan_and_the_searches_left_and_spends_nothing(api, db_session, sealed, monkeypatch):
    h = await _admin(db_session)
    await api.put(f"{BASE}/serpapi/values", json={"values": {"api_key": KEY}}, headers=h)
    fake = SerpApi()
    _fake(monkeypatch, fake)
    tested = (await api.post(f"{BASE}/serpapi/test", headers=h)).json()
    assert tested["ok"] is True and KEY not in tested["message"]
    assert "212 searches left on the Free Plan plan (250 a month)" in tested["message"]
    assert [(r.method, r.url.path) for r in fake.seen] == [("GET", "/account.json")]  # the one free call, no search made
    assert (await service.row_of(db_session, "serpapi")).enabled is False  # testing does not switch it on


@pytest.mark.parametrize(("status", "body", "words"), [
    (401, {"error": "Invalid API key. Your API key should be here: https://serpapi.com/manage-api-key"}, "rejected the API key"),
    (429, {"error": "Your account has run out of searches."}, "out of searches"),
])  # fmt: skip
async def test_test_says_plainly_what_serpapi_refused_and_never_echoes_the_key(api, db_session, sealed, monkeypatch, status, body, words):
    h = await _admin(db_session)
    await api.put(f"{BASE}/serpapi/values", json={"values": {"api_key": KEY}}, headers=h)
    _fake(monkeypatch, SerpApi(body, status=status))
    tested = (await api.post(f"{BASE}/serpapi/test", headers=h)).json()
    assert tested["ok"] is False and words in tested["message"] and KEY not in tested["message"]


async def test_the_key_goes_in_the_query_and_a_search_asks_for_google_trends():
    fake = SerpApi({"search_metadata": {"status": "Success"}})
    await SerpApiClient(KEY, transport=httpx.MockTransport(fake)).trends("saas implementation", "RELATED_QUERIES")
    params = dict(fake.seen[0].url.params)
    assert params["engine"] == "google_trends" and params["data_type"] == "RELATED_QUERIES" and params["q"] == "saas implementation" and params["api_key"] == KEY
