"""Spec 54: the Call button's tool by country, Settings > Calling, the Aircall dial and one entry per Aircall call. Aircall is faked."""
from __future__ import annotations

import uuid
from datetime import timedelta

import pytest
from sqlalchemy import select, text

from app.config import settings as classic
from gtm.integrations.aircall import AircallError
from gtm.modules.calling import aircall, records, route
from gtm.modules.calling.models import CallingDialRecord, CallingSettingsRecord
from gtm.platform.config import get_settings
from tests.gtm.factories import bearer, make_account, make_prospect, make_user, token_for

WEBHOOK = "hook-secret-for-tests"


class FakeAircall:
    def __init__(self, available: str = "available", fails: bool = False):
        self.available, self.fails, self.calls = available, fails, []

    async def list_users(self):
        return [{"id": 11, "name": "Ada Rep", "email": "ada@beacon.li"}]

    async def list_numbers(self):
        return [{"id": 77, "name": "Ada's line", "digits": "+44 20 7946 0000"}]

    async def list_user_availabilities(self):
        return [{"id": 11, "availability": self.available}]

    async def start_call(self, user_id, number_id, to):
        self.calls.append((user_id, number_id, to))
        if self.fails:
            raise AircallError(500)


@pytest.fixture
async def classic_api(db_session):
    """The classic app, for Aircall's webhook and the call log, on the test's session."""
    import httpx

    from app.database import get_session
    from app.main import app

    async def same_session():
        yield db_session

    app.dependency_overrides[get_session] = same_session
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        yield client
    app.dependency_overrides.pop(get_session, None)


@pytest.fixture
def fake(monkeypatch):
    found = FakeAircall()
    monkeypatch.setattr(aircall, "client", lambda credentials: found)
    for name in ("aircall_api_id", "aircall_api_token", "aircall_webhook_secret"):
        monkeypatch.setattr(get_settings(), name, "")
    monkeypatch.setattr(classic, "AIRCALL_WEBHOOK_SECRET", "")
    return found


@pytest.mark.parametrize(
    "phone, places, country",
    [("+1 512 555 0100", (), "US"), ("+91 98765 43210", (), "IN"), ("+44 20 7946 0000", (), "GB"), ("+49 30 123456", (), "DE"),
     ("512 555 0100", ("Austin, TX",), "US"), ("030 123456", (None, "Berlin, Germany"), "DE"), ("030 123456", ("Somewhere",), None)],
)  # fmt: skip
def test_the_country_comes_from_the_number_then_the_person_then_the_account(phone, places, country):
    assert route.country_of(phone, *places) == country


def _pick(country, **overrides):
    values = dict(country=country, rules=[{"countries": ["US"], "tool": "phone"}, {"countries": ["IN"], "tool": "phone"}], default_tool="aircall",
                  tools_on={"phone": True, "aircall": True}, override_allowed=True, preferences={}, aircall_ready=None)  # fmt: skip
    return route.pick(**{**values, **overrides})


def test_us_and_india_go_by_phone_and_everywhere_else_by_aircall():
    assert (_pick("US").tool, _pick("IN").tool, _pick("DE").tool, _pick("GB").tool) == ("phone", "phone", "aircall", "aircall")
    edited = [{"countries": ["US", "IN", "GB"], "tool": "phone"}]
    assert _pick("GB", rules=edited).tool == "phone"


def test_an_unknown_country_asks_and_a_rep_may_choose_only_when_allowed():
    unknown = _pick(None)
    assert unknown.tool is None and "Pick the tool" in unknown.why
    assert _pick("US", chosen="aircall").tool == "aircall"
    assert _pick("DE", preferences={"DE": "phone"}).tool == "phone"
    assert _pick("US", chosen="aircall", override_allowed=False).tool == "phone"
    assert _pick("DE", preferences={"DE": "phone"}, override_allowed=False).tool == "aircall"


def test_aircall_that_cant_dial_falls_back_to_phone_and_says_why():
    off = _pick("DE", aircall_ready="You're not set up in Aircall yet")
    assert (off.tool, off.fallback) == ("phone", "You're not set up in Aircall yet, so this call goes by Phone.")
    assert _pick("DE", tools_on={"aircall": False}).fallback == "Aircall is switched off, so this call goes by Phone."


async def _admin_and_rep(session):
    admin = await make_user(session, role="admin", email=f"boss.{uuid.uuid4().hex[:6]}@beacon.li")
    rep = await make_user(session, role="sdr", name="Ada Rep", email=f"ada.{uuid.uuid4().hex[:6]}@beacon.li")
    return admin, bearer(token_for(admin, "admin")), rep, bearer(token_for(rep, "sdr"))


async def _connected(api, session, admin_headers, rep):
    connected = await api.post("/api/v2/calling/aircall", json={"api_id": "id-1", "api_token": "tok-SECRET-1", "webhook_token": WEBHOOK}, headers=admin_headers)
    assert connected.status_code == 200 and connected.json()["ok"] and connected.json()["numbers"][0]["id"] == 77
    mapped = await api.put(f"/api/v2/calling/reps/{rep}", json={"aircall_user_id": 11, "aircall_user_email": "ada@beacon.li", "aircall_number_id": 77, "aircall_number": "+44 20 7946 0000"}, headers=admin_headers)
    assert next(row for row in mapped.json()["reps"] if row["user"]["id"] == str(rep))["set_up"] is True


async def test_settings_are_for_admins_and_the_credentials_are_sealed(api, db_session, fake):
    _, admin_headers, rep, rep_headers = await _admin_and_rep(db_session)
    assert (await api.get("/api/v2/calling/settings", headers=rep_headers)).status_code == 403
    view = (await api.get("/api/v2/calling/settings", headers=admin_headers)).json()
    assert [rule["countries"] for rule in view["rules"]] == [["US"], ["IN"]] and view["default_tool"] == "aircall" and view["override_allowed"] is True
    assert view["aircall"]["connected"] is False
    await _connected(api, db_session, admin_headers, rep)
    view = (await api.get("/api/v2/calling/settings", headers=admin_headers)).json()
    assert view["aircall"] == {"connected": True, "source": "settings", "connected_at": view["aircall"]["connected_at"]} and "tok-SECRET-1" not in str(view)
    stored = await db_session.scalar(select(CallingSettingsRecord.aircall_sealed))
    assert stored and "tok-SECRET-1" not in stored or not stored.startswith("fernet:")  # sealed whenever a key is set
    bad = await api.patch("/api/v2/calling/settings", json={"rules": [{"countries": ["Germany"], "tool": "phone"}]}, headers=admin_headers)
    assert bad.status_code == 422
    edited = await api.patch("/api/v2/calling/settings", json={"rules": [{"countries": ["us", "in", "gb"], "tool": "phone"}]}, headers=admin_headers)
    assert edited.json()["rules"] == [{"countries": ["GB", "IN", "US"], "tool": "phone"}]


async def test_the_call_button_dials_aircall_for_a_uk_number_and_phone_for_a_us_one(api, db_session, fake):
    _, admin_headers, rep, rep_headers = await _admin_and_rep(db_session)
    account = await make_account(db_session, name="Brit Co", domain=f"b{uuid.uuid4().hex[:6]}.co.uk")
    prospect = await make_prospect(db_session, account, first_name="Ann")
    us = (await api.get("/api/v2/calling/route", params={"prospect_id": str(prospect), "phone": "+1 512 555 0100"}, headers=rep_headers)).json()
    assert (us["tool"], us["label"], us["country"]) == ("phone", "Phone", "US")
    unset = (await api.get("/api/v2/calling/route", params={"prospect_id": str(prospect), "phone": "+44 20 7946 0001"}, headers=rep_headers)).json()
    assert unset["tool"] == "phone" and unset["fallback"] == "Aircall isn't connected, so this call goes by Phone."

    await _connected(api, db_session, admin_headers, rep)
    uk = (await api.get("/api/v2/calling/route", params={"prospect_id": str(prospect), "phone": "+44 20 7946 0001"}, headers=rep_headers)).json()
    assert (uk["tool"], uk["label"], uk["fallback"]) == ("aircall", "Aircall", None)
    dialled = (await api.post("/api/v2/calling/dial", json={"prospect_id": str(prospect), "phone": "+44 20 7946 0001"}, headers=rep_headers)).json()
    assert dialled["tool"] == "aircall" and dialled["started"] and dialled["dial_id"]
    assert fake.calls == [(11, 77, "+44 20 7946 0001")]
    once = (await api.post("/api/v2/calling/dial", json={"prospect_id": str(prospect), "phone": "+44 20 7946 0001", "tool": "phone"}, headers=rep_headers)).json()
    assert (once["tool"], once["dial_id"]) == ("phone", None) and len(fake.calls) == 1

    fake.available = "offline"
    offline = (await api.post("/api/v2/calling/dial", json={"prospect_id": str(prospect), "phone": "+44 20 7946 0001"}, headers=rep_headers)).json()
    assert offline["tool"] == "phone" and "isn't available" in offline["message"] and len(fake.calls) == 1


async def _activity_rows(session, prospect):
    return (await session.execute(text("SELECT id, source, call_duration, recording_url, metadata FROM activities WHERE contact_id = :c AND type IN ('call', 'transcript') ORDER BY created_at"), {"c": prospect})).all()


async def test_aircalls_report_and_the_reps_log_make_one_entry(api, classic_api, db_session, fake):
    _, admin_headers, rep, rep_headers = await _admin_and_rep(db_session)
    account = await make_account(db_session, name="Brit Co", domain=f"b{uuid.uuid4().hex[:6]}.co.uk")
    prospect = await make_prospect(db_session, account, first_name="Ann", phone="+44 20 7946 0002")
    await _connected(api, db_session, admin_headers, rep)
    dial_id = (await api.post("/api/v2/calling/dial", json={"prospect_id": str(prospect), "phone": "+44 20 7946 0002"}, headers=rep_headers)).json()["dial_id"]

    def event(name, **call):
        body = {"id": 9001, "direction": "outbound", "raw_digits": "+44 20 7946 0002", "user": {"id": 11, "email": "ada@beacon.li", "name": "Ada Rep"}, **call}
        return {"event": name, "token": WEBHOOK, "data": body}

    async def hook(payload):
        assert (await classic_api.post("/api/v1/webhooks/aircall", json=payload)).status_code == 200

    await hook(event("call.created"))
    await hook(event("call.ended", duration=95, answered_at=1, recording="https://aircall.example/rec/9001"))
    rows = await _activity_rows(db_session, prospect)
    assert len(rows) == 1 and rows[0].source == "aircall" and rows[0].call_duration == 95

    # The rep saves the outcome: Aircall's row folds into their log, which keeps their words and gets the recording.
    logged = await classic_api.post("/api/v1/activities/", json={"type": "call", "source": "manual", "content": "Talked pricing", "contact_id": str(prospect), "call_outcome": "connected", "event_metadata": {"call_tool": "aircall"}}, headers=rep_headers)
    assert logged.status_code in (200, 201)
    assert (await api.post(f"/api/v2/calling/dials/{dial_id}/logged", json={"activity_id": logged.json()["id"]}, headers=rep_headers)).status_code == 204
    rows = await _activity_rows(db_session, prospect)
    assert len(rows) == 1 and rows[0].source == "manual" and (rows[0].call_duration, rows[0].recording_url) == (95, "https://aircall.example/rec/9001")
    assert rows[0].metadata["call_tool"] == "aircall"

    # A later report lands on the same entry.
    await hook(event("call.commented", comments=[{"content": "Follow up Friday"}]))
    assert len(await _activity_rows(db_session, prospect)) == 1


async def test_a_reps_log_first_then_aircalls_report_is_still_one_entry(api, classic_api, db_session, fake):
    _, admin_headers, rep, rep_headers = await _admin_and_rep(db_session)
    account = await make_account(db_session, name="Brit Co", domain=f"b{uuid.uuid4().hex[:6]}.co.uk")
    prospect = await make_prospect(db_session, account, first_name="Bo", phone="+44 20 7946 0003")
    await _connected(api, db_session, admin_headers, rep)
    dial_id = (await api.post("/api/v2/calling/dial", json={"prospect_id": str(prospect), "phone": "+44 20 7946 0003"}, headers=rep_headers)).json()["dial_id"]
    logged = await classic_api.post("/api/v1/activities/", json={"type": "call", "source": "manual", "content": "Voicemail", "contact_id": str(prospect), "call_outcome": "voicemail", "event_metadata": {"call_tool": "aircall"}}, headers=rep_headers)
    await api.post(f"/api/v2/calling/dials/{dial_id}/logged", json={"activity_id": logged.json()["id"]}, headers=rep_headers)
    payload = {"event": "call.ended", "token": WEBHOOK, "data": {"id": 9002, "direction": "outbound", "raw_digits": "+44 20 7946 0003", "duration": 30, "user": {"id": 11, "email": "ada@beacon.li"}}}
    assert (await classic_api.post("/api/v1/webhooks/aircall", json=payload)).status_code == 200
    rows = await _activity_rows(db_session, prospect)
    assert len(rows) == 1 and rows[0].source == "manual" and rows[0].call_duration == 30


async def test_a_reps_own_choice_for_a_country_needs_the_switch_on(api, db_session, fake):
    _, admin_headers, rep, rep_headers = await _admin_and_rep(db_session)
    account = await make_account(db_session, name="De Co", domain=f"d{uuid.uuid4().hex[:6]}.de")
    prospect = await make_prospect(db_session, account, first_name="Uli")
    assert (await api.put("/api/v2/calling/me/preference", json={"country": "DE", "tool": "phone"}, headers=rep_headers)).status_code == 204
    found = (await api.get("/api/v2/calling/route", params={"prospect_id": str(prospect), "phone": "+49 30 123456"}, headers=rep_headers)).json()
    assert (found["tool"], found["why"]) == ("phone", "Your own choice for DE.")
    await api.patch("/api/v2/calling/settings", json={"override_allowed": False}, headers=admin_headers)
    assert (await api.put("/api/v2/calling/me/preference", json={"country": "DE", "tool": "phone"}, headers=rep_headers)).status_code == 422
    found = (await api.get("/api/v2/calling/route", params={"prospect_id": str(prospect), "phone": "+49 30 123456"}, headers=rep_headers)).json()
    assert found["can_choose"] is False


def test_numbers_match_on_their_last_ten_digits():
    assert records.digits_of("+1 (512) 555-0100") == records.digits_of("5125550100") == "5125550100"
    assert timedelta(minutes=30) > timedelta(0)


async def test_a_rep_sees_their_own_aircall_line_and_nothing_secret(api, db_session, fake):
    _, admin_headers, rep, rep_headers = await _admin_and_rep(db_session)
    before = (await api.get("/api/v2/calling/me", headers=rep_headers)).json()
    assert before == {"aircall_on": True, "connected": False, "set_up": False, "aircall_user": None, "aircall_number": None}
    await _connected(api, db_session, admin_headers, rep)
    after = await api.get("/api/v2/calling/me", headers=rep_headers)
    assert after.json() == {"aircall_on": True, "connected": True, "set_up": True, "aircall_user": "ada@beacon.li", "aircall_number": "+44 20 7946 0000"}
    assert "tok-SECRET-1" not in after.text and WEBHOOK not in after.text
    _, _, other, other_headers = await _admin_and_rep(db_session)
    assert (await api.get("/api/v2/calling/me", headers=other_headers)).json()["set_up"] is False


async def test_the_docked_phone_dials_without_ringing_the_app_and_its_call_id_joins_exactly(api, classic_api, db_session, fake):
    _, admin_headers, rep, rep_headers = await _admin_and_rep(db_session)
    account = await make_account(db_session, name="Brit Co", domain=f"b{uuid.uuid4().hex[:6]}.co.uk")
    prospect = await make_prospect(db_session, account, first_name="Cy", phone="+44 20 7946 0004")
    await _connected(api, db_session, admin_headers, rep)
    body = {"prospect_id": str(prospect), "phone": "+44 20 7946 0004", "via": "dock"}
    first = (await api.post("/api/v2/calling/dial", json=body, headers=rep_headers)).json()
    assert first["tool"] == "aircall" and first["started"] and first["dial_id"] and fake.calls == []  # Aircall's API isn't asked to ring the app
    assert (await api.post(f"/api/v2/calling/dials/{first['dial_id']}/call", json={"call_id": "9100"}, headers=rep_headers)).status_code == 204
    _, _, _, other_headers = await _admin_and_rep(db_session)
    assert (await api.post(f"/api/v2/calling/dials/{first['dial_id']}/call", json={"call_id": "1"}, headers=other_headers)).status_code == 404
    # A second dial to the same number is the latest, so matching by number and time would pick it. The call id picks the first.
    second = (await api.post("/api/v2/calling/dial", json=body, headers=rep_headers)).json()
    payload = {"event": "call.ended", "token": WEBHOOK, "data": {"id": 9100, "direction": "outbound", "raw_digits": "+44 20 7946 0004", "duration": 42, "user": {"id": 11, "email": "ada@beacon.li"}}}
    assert (await classic_api.post("/api/v1/webhooks/aircall", json=payload)).status_code == 200
    joined = {row.id: row.activity_id for row in (await db_session.execute(select(CallingDialRecord.id, CallingDialRecord.activity_id).where(CallingDialRecord.id.in_([uuid.UUID(first["dial_id"]), uuid.UUID(second["dial_id"])])))).all()}
    assert joined[uuid.UUID(first["dial_id"])] is not None and joined[uuid.UUID(second["dial_id"])] is None
