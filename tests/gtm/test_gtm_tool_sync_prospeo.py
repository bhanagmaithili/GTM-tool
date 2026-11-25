"""Prospeo on the tool connections engine: the admin sees the card, saves the key sealed, presses Test and reads the plan and the credits left. A MockTransport stands in for Prospeo: the real
service is never called, and Test makes only the one free account call."""
from __future__ import annotations

from dataclasses import replace
from datetime import date
from types import SimpleNamespace

import httpx
import pytest
from cryptography.fernet import Fernet

from gtm.integrations.prospeo import ProspeoClient
from gtm.modules.tool_sync import registry, service
from tests.gtm.test_gtm_marketing_control import _person, _plan

pytestmark = pytest.mark.asyncio
BASE = "/api/v2/marketing/tools"
KEY = "PROSPEO-SECRET-KEY-77ab"
ACCOUNT = {"error": False, "response": {"current_plan": "STARTER", "current_team_members": 1, "remaining_credits": 1899, "used_credits": 101, "next_quota_renewal_days": 25}}


class Prospeo:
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


def _fake(monkeypatch, fake: Prospeo) -> None:
    monkeypatch.setitem(registry.SPECS, "prospeo", replace(registry.SPECS["prospeo"], make_client=lambda values: ProspeoClient(values["api_key"], transport=httpx.MockTransport(fake))))


async def _admin(db_session):
    ceo, h = await _person(db_session, "ceo")
    await _plan(db_session, ceo)
    return h


async def test_the_ceo_sees_the_card_off_and_not_ready_and_a_rep_does_not(api, db_session):
    h = await _admin(db_session)
    card = next(i for i in (await api.get(BASE, headers=h)).json()["items"] if i["tool"] == "prospeo")
    assert card["label"] == "Prospeo (email and phone finder)" and card["enabled"] is False and card["ready"] is False
    assert [(f["name"], f["secret"], f["saved"]) for f in card["fields"]] == [("api_key", True, False), ("display_name", False, False)]
    _, rep = await _person(db_session, "sales_rep")
    assert (await api.get(BASE, headers=rep)).status_code == 403 and (await api.post(f"{BASE}/prospeo/test", headers=rep)).status_code == 403


async def test_the_key_is_saved_sealed_and_never_returned(api, db_session, sealed):
    h = await _admin(db_session)
    saved = await api.put(f"{BASE}/prospeo/values", json={"values": {"api_key": f"  {KEY}  "}}, headers=h)
    assert saved.status_code == 200 and saved.json()["ready"] is True and saved.json()["enabled"] is False
    assert KEY not in saved.text and KEY not in (await api.get(BASE, headers=h)).text and KEY not in (await service.row_of(db_session, "prospeo")).secrets
    assert service._secrets(await service.row_of(db_session, "prospeo")) == {"api_key": KEY}


async def test_test_shows_the_plan_and_the_credits_left_and_spends_nothing(api, db_session, sealed, monkeypatch):
    h = await _admin(db_session)
    await api.put(f"{BASE}/prospeo/values", json={"values": {"api_key": KEY}}, headers=h)
    fake = Prospeo()
    _fake(monkeypatch, fake)
    tested = (await api.post(f"{BASE}/prospeo/test", headers=h)).json()
    assert tested["ok"] is True and KEY not in tested["message"]
    assert "1,899 credits left on the Starter plan, renewing in 25 days" in tested["message"] and "An email costs 1 credit and a mobile 10" in tested["message"]
    assert [(r.method, r.url.path) for r in fake.seen] == [("GET", "/account-information")]  # the one free call, nothing looked up
    assert (await service.row_of(db_session, "prospeo")).enabled is False  # testing does not switch it on


@pytest.mark.parametrize(("body", "words"), [
    ({"error": True, "error_code": "INVALID_API_KEY"}, "rejected the API key"), ({"error": True, "error_code": "INTERNAL_ERROR"}, "Try again shortly"),
])  # fmt: skip
async def test_test_says_plainly_what_prospeo_refused_and_never_echoes_the_key(api, db_session, sealed, monkeypatch, body, words):
    h = await _admin(db_session)
    await api.put(f"{BASE}/prospeo/values", json={"values": {"api_key": KEY}}, headers=h)
    _fake(monkeypatch, Prospeo(body, status=400))
    tested = (await api.post(f"{BASE}/prospeo/test", headers=h)).json()
    assert tested["ok"] is False and words in tested["message"] and KEY not in tested["message"]


async def test_an_account_that_does_not_say_its_credits_is_said_so(api, db_session, sealed, monkeypatch):
    h = await _admin(db_session)
    await api.put(f"{BASE}/prospeo/values", json={"values": {"api_key": KEY}}, headers=h)
    _fake(monkeypatch, Prospeo({"error": False, "response": {}}))
    assert "didn't say how many credits are left" in (await api.post(f"{BASE}/prospeo/test", headers=h)).json()["message"]


async def test_switched_on_the_daily_run_reads_nothing_and_writes_nothing(db_session, sealed, monkeypatch):
    fake = Prospeo()
    _fake(monkeypatch, fake)
    await service.save_values(db_session, "prospeo", {"api_key": KEY})
    await service.set_enabled(db_session, "prospeo", True)
    await service.scheduled(db_session, date(2026, 11, 25))
    assert fake.seen == []  # an empty fetch: not even the free call is made on a schedule
