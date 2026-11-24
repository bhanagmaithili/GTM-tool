"""Crustdata on the tool connections engine: the admin sees the card, saves the key sealed, presses Test and reads the credits left and which endpoints the key may use. A MockTransport
stands in for Crustdata: the real service is never called, and Test makes only the two free account calls."""
from __future__ import annotations

from dataclasses import replace
from types import SimpleNamespace

import httpx
import pytest
from cryptography.fernet import Fernet

from gtm.integrations.crustdata import CrustdataClient
from gtm.modules.tool_sync import registry, service
from tests.gtm.test_gtm_marketing_control import _person, _plan

BASE = "/api/v2/marketing/tools"
KEY = "CRUST-SECRET-KEY-9f3a"


def _entry(path, status="enabled", rpm=15, credits=2):
    return {"path": path, "category": "x", "status": status, "effective_rate_limit_rpm": rpm, "fields": {"enabled": [], "disabled": []}, "base_credits": credits}


ENDPOINTS = {"api_version": "2025-11-01", "token_limit_rpm": None, "endpoints": [
    _entry("/company/enrich"), _entry("/company/search", credits=0.03, rpm=30), _entry("/person/enrich", credits=1, rpm=15), _entry("/person/search", credits=0.03, rpm=30),
    _entry("/person/identify", status="disabled"), _entry("/person/contact/enrich", status="disabled"), _entry("/web/fetch")]}
BALANCE = {"account": {"credits": 9406.5, "recurring_credits": 0, "recurring_credits_frequency": None, "recurring_credits_refresh_date": None}}


class Crustdata:
    def __init__(self, balance=BALANCE, endpoints=ENDPOINTS, status=200) -> None:
        self.seen: list[httpx.Request] = []
        self.balance, self.endpoints, self.status = balance, endpoints, status

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.seen.append(request)
        if self.status != 200:
            return httpx.Response(self.status, json={"error": {"type": "e", "message": f"no {KEY}"}})
        return httpx.Response(200, json=self.balance if request.url.path == "/account/credits" else self.endpoints)


@pytest.fixture
def sealed(monkeypatch):
    seal = SimpleNamespace(token_encryption_key=Fernet.generate_key().decode())
    monkeypatch.setattr(service, "get_settings", lambda: seal)
    monkeypatch.setattr("gtm.platform.secrets.get_settings", lambda: seal)


def _fake(monkeypatch, fake: Crustdata) -> None:
    monkeypatch.setitem(registry.SPECS, "crustdata", replace(registry.SPECS["crustdata"], make_client=lambda values: CrustdataClient(values["api_key"], transport=httpx.MockTransport(fake))))


async def _admin(db_session):
    ceo, h = await _person(db_session, "ceo")
    await _plan(db_session, ceo)
    return h


async def test_the_ceo_sees_the_card_off_and_not_ready_and_a_rep_does_not(api, db_session):
    h = await _admin(db_session)
    card = next(i for i in (await api.get(BASE, headers=h)).json()["items"] if i["tool"] == "crustdata")
    assert card["label"] == "Crustdata (company and people data)" and card["enabled"] is False and card["ready"] is False
    assert [(f["name"], f["secret"], f["saved"]) for f in card["fields"]] == [("api_key", True, False), ("display_name", False, False)]
    _, rep = await _person(db_session, "sales_rep")
    assert (await api.get(BASE, headers=rep)).status_code == 403
    assert (await api.post(f"{BASE}/crustdata/test", headers=rep)).status_code == 403


async def test_the_key_is_saved_sealed_never_returned_and_the_switch_needs_it(api, db_session, sealed):
    h = await _admin(db_session)
    assert (await api.put(f"{BASE}/crustdata/switch", json={"enabled": True}, headers=h)).status_code == 422  # no key yet
    saved = await api.put(f"{BASE}/crustdata/values", json={"values": {"api_key": f"  {KEY}  "}}, headers=h)
    assert saved.status_code == 200 and saved.json()["ready"] is True and saved.json()["enabled"] is False
    assert KEY not in saved.text and KEY not in (await api.get(BASE, headers=h)).text
    assert KEY not in (await service.row_of(db_session, "crustdata")).secrets
    assert service._secrets(await service.row_of(db_session, "crustdata")) == {"api_key": KEY}  # trimmed, and recoverable only through the engine


async def test_without_an_encryption_key_the_save_is_refused(api, db_session, monkeypatch):
    h = await _admin(db_session)
    monkeypatch.setattr(service, "get_settings", lambda: SimpleNamespace(token_encryption_key=""))
    assert (await api.put(f"{BASE}/crustdata/values", json={"values": {"api_key": KEY}}, headers=h)).status_code == 422


async def test_test_shows_the_credits_left_and_which_endpoints_the_key_may_use_and_spends_nothing(api, db_session, sealed, monkeypatch):
    h = await _admin(db_session)
    await api.put(f"{BASE}/crustdata/values", json={"values": {"api_key": KEY}}, headers=h)
    fake = Crustdata()
    _fake(monkeypatch, fake)
    tested = (await api.post(f"{BASE}/crustdata/test", headers=h)).json()
    assert tested["ok"] is True and KEY not in tested["message"]
    message = tested["message"]
    assert "9,406.5 credits left" in message
    assert "company data (2 credits a match, 15 calls a minute)" in message and "people search (0.03 credits a match, 30 calls a minute)" in message
    assert "Not allowed on this key: company match, person match, emails and phones." in message and "/web/fetch" not in message
    assert [(r.method, r.url.path) for r in fake.seen] == [("GET", "/account/credits"), ("GET", "/account/endpoints")]  # the two free calls, nothing looked up
    assert (await service.row_of(db_session, "crustdata")).enabled is False  # testing does not switch it on


@pytest.mark.parametrize(("status", "words"), [(401, "rejected the API key"), (403, "not allowed"), (402, "out of credits"), (500, "returned an error")])
async def test_test_says_plainly_what_crustdata_refused_and_never_echoes_the_key(api, db_session, sealed, monkeypatch, status, words):
    h = await _admin(db_session)
    await api.put(f"{BASE}/crustdata/values", json={"values": {"api_key": KEY}}, headers=h)
    _fake(monkeypatch, Crustdata(status=status))
    tested = (await api.post(f"{BASE}/crustdata/test", headers=h)).json()
    assert tested["ok"] is False and words in tested["message"] and KEY not in tested["message"] and "no CRUST" not in tested["message"]


async def test_a_key_with_no_access_to_any_needed_endpoint_says_so(api, db_session, sealed, monkeypatch):
    h = await _admin(db_session)
    await api.put(f"{BASE}/crustdata/values", json={"values": {"api_key": KEY}}, headers=h)
    _fake(monkeypatch, Crustdata(endpoints={"endpoints": []}, balance={"account": {}}))
    message = (await api.post(f"{BASE}/crustdata/test", headers=h)).json()["message"]
    assert "didn't say how many credits are left" in message and "none of the endpoints the CRM needs" in message


async def test_switched_on_the_daily_run_reads_nothing_and_writes_nothing(db_session, sealed, monkeypatch):
    from datetime import date

    fake = Crustdata()
    _fake(monkeypatch, fake)
    await service.save_values(db_session, "crustdata", {"api_key": KEY})
    await service.set_enabled(db_session, "crustdata", True)
    await service.scheduled(db_session, date(2026, 11, 25))
    assert fake.seen == []  # an empty fetch: not even a free call is made on a schedule
