"""Zoom webinars (E50-1) on the tool connections engine: three fields (one secret), numbers into the metric store, people as event leads of the matching webinar event, no duplicates,
attended marking, unmatched webinars counted, a dry run that keeps nothing, Refresh only while on, and the real client only reading. A fake stands in for Zoom: nothing here reaches it."""

from __future__ import annotations

import uuid
from dataclasses import replace
from datetime import UTC, date, datetime
from types import SimpleNamespace

import httpx
import pytest
from cryptography.fernet import Fernet
from sqlalchemy import func, select

from gtm.integrations.brevo import ToolError
from gtm.integrations.zoom import Zoom
from gtm.modules.events.during_models import EventLeadDetailRecord
from gtm.modules.events.models import EventRecord
from gtm.modules.intake.models import InboundLeadRecord as Lead
from gtm.modules.marketing_plan.metric_models import MetricValueRecord
from gtm.modules.tool_sync import registry, service
from tests.gtm.test_gtm_marketing_control import _person, _plan

BASE = "/api/v2/marketing/tools"
TODAY = date(2026, 11, 17)  # the daily tool reads 16 Nov: webinars from 17 Oct to 16 Nov for the numbers, 17 Oct to 16 Dec for the people


class FakeZoom:
    def __init__(self, fail: str | None = None) -> None:
        self.fail = fail
        self.requests = 0

    async def whoami(self):
        if self.fail:
            raise ToolError(self.fail, access=True)
        return "hello@beacon.li"

    async def webinars(self, start, end):
        self.requests += 1
        rows = [
            {"id": "111", "topic": "Onboarding live", "start_time": "2026-11-10T16:00:00Z"},
            {"id": "222", "topic": "A webinar nobody made an event for", "start_time": "2026-11-12T16:00:00Z"},
            {"id": "333", "topic": "Upcoming one", "start_time": "2026-11-25T16:00:00Z"},
        ]
        return [r for r in rows if start <= date.fromisoformat(r["start_time"][:10]) <= end]

    async def registrants(self, webinar_id):
        return {
            "111": [
                {"email": "Ann@Acme.example", "first_name": "Ann", "last_name": "Lee", "org": "Acme", "job_title": "VP PS"},
                {"email": "bob@acme.example", "first_name": "Bob", "last_name": "Ray"},
                {"first_name": "No", "last_name": "Email"},
            ],
            "222": [{"email": "zed@elsewhere.example", "first_name": "Zed"}],
            "333": [{"email": "future@acme.example", "first_name": "Fay"}],
        }[webinar_id]

    async def attendees(self, webinar_id):
        return {"111": [{"user_email": "ann@acme.example", "name": "Ann Lee"}, {"user_email": "walkin@acme.example", "name": "Walk In"}]}.get(webinar_id, [])


@pytest.fixture
def sealed(monkeypatch):
    seal = SimpleNamespace(token_encryption_key=Fernet.generate_key().decode())
    monkeypatch.setattr(service, "get_settings", lambda: seal)
    monkeypatch.setattr("gtm.platform.secrets.get_settings", lambda: seal)


def _use(monkeypatch, fake):
    monkeypatch.setitem(registry.SPECS, "zoom", replace(registry.SPECS["zoom"], make_client=lambda values: fake))


async def _admin(db_session):
    ceo, h = await _person(db_session, "ceo")
    await _plan(db_session, ceo)
    return h


async def _event(session, name="Onboarding live", day=date(2026, 11, 10), type_="webinar", year=None) -> EventRecord:
    event = EventRecord(id=uuid.uuid4(), name=name, type=type_, date_start=day, date_end=day, edition_year=year, workspace="marketing")
    session.add(event)
    await session.commit()
    return event


async def _save_on(api, h):
    await _save(api, h)
    return await api.put(f"{BASE}/zoom/switch", json={"enabled": True}, headers=h)


async def _save(api, h):
    values = {"account_id": "acc-1", "client_id": "cid-1", "client_secret": "SECRETZOOM9"}
    return await api.put(f"{BASE}/zoom/values", json={"values": values}, headers=h)


async def test_the_secret_is_sealed_and_the_switch_needs_all_three_fields(api, db_session, sealed):
    h = await _admin(db_session)
    zoom = next(i for i in (await api.get(BASE, headers=h)).json()["items"] if i["tool"] == "zoom")
    assert zoom["enabled"] is False and zoom["ready"] is False and [f["secret"] for f in zoom["fields"]] == [False, False, True, False]  # the last is the optional name every card carries
    await api.put(f"{BASE}/zoom/values", json={"values": {"account_id": "acc-1"}}, headers=h)
    assert (await api.put(f"{BASE}/zoom/switch", json={"enabled": True}, headers=h)).status_code == 422
    saved = await _save(api, h)
    assert saved.json()["ready"] is True and "SECRETZOOM9" not in saved.text and "SECRETZOOM9" not in (await api.get(BASE, headers=h)).text
    assert "SECRETZOOM9" not in (await service.row_of(db_session, "zoom")).secrets
    assert (await api.put(f"{BASE}/zoom/switch", json={"enabled": True}, headers=h)).json()["enabled"] is True


async def test_test_connection_says_what_is_wrong_in_plain_words(api, db_session, sealed, monkeypatch):
    h = await _admin(db_session)
    await _save(api, h)
    _use(monkeypatch, FakeZoom())
    assert (await api.post(f"{BASE}/zoom/test", headers=h)).json() == {"ok": True, "message": "working: hello@beacon.li"}
    _use(monkeypatch, FakeZoom(fail="Zoom refused the account id, client id or client secret."))
    assert (await api.post(f"{BASE}/zoom/test", headers=h)).json()["ok"] is False


class _PinnedNow(datetime):
    """The dry run reads datetime.now(UTC) for its 30-day window: pinned to TODAY (noon UTC) so the numbers do not drift with the calendar."""

    @classmethod
    def now(cls, tz=None):  # noqa: ANN001, ANN206
        return datetime(TODAY.year, TODAY.month, TODAY.day, 12, tzinfo=tz or UTC)


async def test_a_dry_run_shows_the_numbers_and_the_people_and_keeps_nothing(api, db_session, sealed, monkeypatch):
    monkeypatch.setattr(service, "datetime", _PinnedNow)
    h = await _admin(db_session)
    await _event(db_session)
    await _save(api, h)
    _use(monkeypatch, FakeZoom())
    dry = (await api.post(f"{BASE}/zoom/dry-run", headers=h)).json()
    assert dry["numbers"]["zoom_webinars_30d"] == 2 and dry["numbers"]["zoom_registrants_30d"] == 4 and dry["numbers"]["zoom_attendees_30d"] == 2
    assert dry["numbers"]["leads_new"] == 3 and dry["numbers"]["leads_no_email"] == 1 and dry["numbers"]["webinars_unmatched"] == 2
    assert await db_session.scalar(select(func.count()).select_from(Lead)) == 0
    assert await db_session.scalar(select(func.count()).select_from(EventLeadDetailRecord)) == 0
    assert await db_session.scalar(select(func.count()).select_from(MetricValueRecord)) == 0


async def test_people_become_event_leads_once_attendees_are_warm_and_nothing_is_added_twice(api, db_session, sealed, monkeypatch):
    h = await _admin(db_session)
    event = await _event(db_session)
    await _save_on(api, h)
    _use(monkeypatch, FakeZoom())
    assert (await service.scheduled(db_session, TODAY))["zoom"] == "ok"
    details = {d.lead_id: d for d in (await db_session.scalars(select(EventLeadDetailRecord))).all()}
    leads = {lead.email: lead for lead in (await db_session.scalars(select(Lead))).all()}
    assert set(leads) == {"ann@acme.example", "bob@acme.example", "walkin@acme.example"}  # the one with no email is counted, not invented; other webinars have no event
    assert all(d.event_id == event.id and d.source == "zoom" for d in details.values())
    assert details[leads["ann@acme.example"].id].rating == "warm" and details[leads["ann@acme.example"].id].attended is True
    assert details[leads["bob@acme.example"].id].rating == "cold"
    assert all(lead.channel == "events:Onboarding live" and lead.status == "pending" for lead in leads.values())  # in the inbox, for a person
    before = await db_session.scalar(select(func.count()).select_from(Lead))
    assert await service.run_tool(db_session, registry.SPECS["zoom"], TODAY) == "ok"  # run it again
    assert await db_session.scalar(select(func.count()).select_from(Lead)) == before
    assert await db_session.scalar(select(func.count()).select_from(EventLeadDetailRecord)) == before
    values = {r.metric_key: float(r.value) for r in (await db_session.scalars(select(MetricValueRecord))).all()}
    assert values["zoom_webinars_30d"] == 2 and values["zoom_attendees_30d"] == 2


async def test_a_cold_registrant_who_later_attends_is_marked_and_made_warm_not_duplicated(api, db_session, sealed, monkeypatch):
    h = await _admin(db_session)
    await _event(db_session)
    await _save_on(api, h)
    fake = FakeZoom()
    _use(monkeypatch, fake)
    await service.run_tool(db_session, registry.SPECS["zoom"], TODAY)
    lead = await db_session.scalar(select(Lead).where(Lead.email == "bob@acme.example"))
    assert (await db_session.get(EventLeadDetailRecord, lead.id)).attended is None
    original = fake.attendees

    async def now_with_bob(webinar_id):
        return [*await original(webinar_id), *([{"user_email": "bob@acme.example", "name": "Bob Ray"}] if webinar_id == "111" else [])]

    fake.attendees = now_with_bob
    await service.run_tool(db_session, registry.SPECS["zoom"], TODAY)
    detail = await db_session.get(EventLeadDetailRecord, lead.id)
    assert detail.attended is True and detail.rating == "warm"
    assert await db_session.scalar(select(func.count()).select_from(Lead).where(Lead.email == "bob@acme.example")) == 1


async def test_a_webinar_matches_only_a_webinar_event_of_the_same_name_and_day(api, db_session, sealed, monkeypatch):
    h = await _admin(db_session)
    await _event(db_session, type_="tradeshow", year=2025)  # same name and day, but not a webinar
    await _event(db_session, name="Onboarding live", day=date(2026, 9, 1))  # a webinar on another day
    await _save_on(api, h)
    _use(monkeypatch, FakeZoom())
    dry = (await api.post(f"{BASE}/zoom/dry-run", headers=h)).json()
    assert dry["numbers"]["leads_new"] == 0 and dry["numbers"]["webinars_unmatched"] == 3


async def test_refresh_runs_only_while_the_sync_is_on_and_a_failure_is_shown(api, db_session, sealed, monkeypatch):
    h = await _admin(db_session)
    await _event(db_session)
    await _save(api, h)
    fake = FakeZoom()
    _use(monkeypatch, fake)
    assert (await api.post(f"{BASE}/zoom/refresh", headers=h)).status_code == 422
    assert fake.requests == 0
    await api.put(f"{BASE}/zoom/switch", json={"enabled": True}, headers=h)
    done = await api.post(f"{BASE}/zoom/refresh", headers=h)
    assert done.status_code == 200 and done.json()["last_status"] == "ok" and done.json()["recent"][0]["kind"] == "manual"
    assert await db_session.scalar(select(func.count()).select_from(Lead)) == 3


async def test_the_real_client_signs_in_with_the_keys_and_then_only_reads(monkeypatch):
    seen: list[tuple[str, str]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append((request.method, request.url.path))
        if request.url.host == "zoom.us":
            assert request.url.params["grant_type"] == "account_credentials" and request.url.params["account_id"] == "acc-1" and request.headers["authorization"].startswith("Basic ")
            return httpx.Response(200, json={"access_token": "tok"})
        assert request.headers["authorization"] == "Bearer tok"
        return httpx.Response(200, json={"email": "hello@beacon.li"})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
        zoom = Zoom("acc-1", "cid-1", "secret", http)
        assert await zoom.whoami() == "hello@beacon.li"
    assert [m for m, p in seen if p != "/oauth/token"] == ["GET"]


async def test_the_real_client_explains_a_refused_sign_in(monkeypatch):
    async with httpx.AsyncClient(transport=httpx.MockTransport(lambda r: httpx.Response(401, json={}))) as http:
        with pytest.raises(ToolError, match="refused the account id"):
            await Zoom("a", "b", "c", http).whoami()
