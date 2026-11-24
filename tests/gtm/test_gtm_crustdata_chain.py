"""Crustdata as the third step of the contact chain (after MoltSets and Apollo): off by default, never over a person's own edit, stopped by the cap, the run ceiling and a 402,
and logged as credits. Crustdata is answered by a MockTransport; no live call. Times are fixed instants and the cap is a rolling 24 hours, so no test depends on the UTC or IST day."""
from __future__ import annotations

import json
import uuid
from datetime import datetime, timedelta
from typing import Any

import httpx
import pytest

from gtm.integrations.crustdata import CrustdataClient
from gtm.modules.enrichment import crustdata_fill, hooks, providers
from gtm.modules.prospecting.crustdata_people import CrustdataPeople
from gtm.modules.prospects.commands import PersonFacts
from gtm.modules.prospects.models import ProspectRecord
from gtm.platform.types import utc_now_naive
from tests.gtm.factories import bearer, make_account, make_prospect, make_user, token_for
from tests.gtm.test_gtm_crustdata_people import CONTACT, PROFILE, URL, Server
from tests.gtm.test_gtm_enrichment_providers import FakeApollo, calls, finished_run, stamp

pytestmark = pytest.mark.asyncio
NOW = datetime(2026, 11, 24, 10, 0)


async def on(session, **more: Any) -> None:
    await providers.save_settings(session, providers.DEFAULT_ORDER, 10, 1000, [], None, NOW, crustdata_fill_on=True, **more)


async def named(session, company, **columns: Any) -> uuid.UUID:
    return await make_prospect(session, company, **{"first_name": "Ada", "last_name": "Lovelace", "email": None, "linkedin_url": None, "phone": None, "prospect_status": "ready", "do_not_contact": False, **columns})


async def test_it_is_off_until_an_admin_turns_it_on_and_the_cap_defaults_to_none(db_session):
    got = await providers.load_settings(db_session)
    assert (got.crustdata_fill_on, got.crustdata_daily_cap) == (False, 0)
    saved = await providers.save_settings(db_session, providers.DEFAULT_ORDER, 10, 1000, [], None, NOW, crustdata_fill_on=True, crustdata_daily_cap=250)
    assert (saved.crustdata_fill_on, saved.crustdata_daily_cap, saved.apollo_fill_on) == (True, 250, False)
    kept = await providers.save_settings(db_session, providers.DEFAULT_ORDER, 10, 1000, [], None, NOW)  # a save that says nothing about it keeps it
    assert (kept.crustdata_fill_on, kept.crustdata_daily_cap) == (True, 250)
    with pytest.raises(Exception):  # noqa: B017 - Unprocessable
        await providers.save_settings(db_session, providers.DEFAULT_ORDER, 10, 1000, [], None, NOW, crustdata_daily_cap=-1)
    assert (await providers.save_settings(db_session, {**providers.DEFAULT_ORDER, "email": ["apollo", "crustdata"]}, 10, 1000, [], None, NOW)).order["email"] == ["apollo", "crustdata"]


async def test_it_fills_the_blanks_logs_the_credits_on_the_first_row_and_marks_the_source(db_session):
    company = await make_account(db_session, name="Acme", domain="acme.com")
    ada = await named(db_session, company)
    await db_session.commit()
    server = Server(charged={"/person/search": "0.13", "/person/contact/enrich": "3"})
    changed = await crustdata_fill.crustdata_fill(db_session, ada, {"email", "phone", "linkedin_url"}, NOW, source=server.people(), reason="Apollo found nothing")
    await db_session.commit()
    mine = await db_session.get(ProspectRecord, ada)
    assert sorted(changed) == ["email", "linkedin_url", "phone"] and (mine.email, mine.linkedin_url, mine.phone) == ("ada@acme.com", URL, "+14155550100")
    marks = mine.enrichment_data["field_provenance"] if "field_provenance" in (mine.enrichment_data or {}) else None
    assert marks is None or all(marks[f]["source"] == "crustdata" for f in ("email", "linkedin_url"))
    rows = [(c.provider, c.field, c.outcome, c.credits, c.estimated) for c in await calls(db_session)]
    assert rows == [("crustdata", "email", "found", 4, False), ("crustdata", "linkedin_url", "found", 0, False), ("crustdata", "phone", "found", 0, False)]  # 3.13 rounded UP to 4, once
    assert mine.phone_source == "crustdata"


async def test_a_person_who_typed_their_own_email_keeps_it_and_the_log_says_so(db_session):
    company = await make_account(db_session, name="Acme", domain="acme.com")
    ada = await named(db_session, company, email="typed@acme.example")
    await db_session.commit()
    await crustdata_fill.crustdata_fill(db_session, ada, {"email", "linkedin_url"}, NOW, source=Server().people())
    await db_session.commit()
    mine = await db_session.get(ProspectRecord, ada)
    assert mine.email == "typed@acme.example" and mine.linkedin_url == URL
    assert {(c.field, c.outcome) for c in await calls(db_session)} == {("email", "kept"), ("linkedin_url", "found")}


async def test_someone_else_the_wrong_surname_and_a_role_address_are_never_written(db_session):
    company = await make_account(db_session, name="Acme", domain="acme.com")
    wrong = await make_prospect(db_session, company, first_name="Grace", last_name="Hopper", email=None, linkedin_url=None, phone=None, prospect_status="ready", do_not_contact=False)
    await db_session.commit()
    await crustdata_fill.crustdata_fill(db_session, wrong, {"email", "linkedin_url"}, NOW, source=Server(profiles=[PROFILE]).people())
    mine = await db_session.get(ProspectRecord, wrong)
    assert (mine.email, mine.linkedin_url) == (None, None) and {c.outcome for c in await calls(db_session)} == {"mismatch"}
    role = [{**CONTACT[0], "matches": [{"confidence_score": 1.0, "person_data": {"contact": {"business_emails": [{"email": "info@acme.com", "status": "deliverable"}], "phone_numbers": []}}}]}]
    ada = await named(db_session, company)
    await crustdata_fill.crustdata_fill(db_session, ada, {"email", "linkedin_url"}, NOW + timedelta(minutes=1), source=Server(contact=role).people())
    again = await db_session.get(ProspectRecord, ada)
    assert again.email is None and again.linkedin_url == URL


async def test_a_person_already_asked_is_not_asked_again_inside_a_month_unless_forced(db_session):
    company = await make_account(db_session, name="Acme", domain="acme.com")
    ada = await named(db_session, company)
    await db_session.commit()
    server = Server(profiles=[])
    await crustdata_fill.crustdata_fill(db_session, ada, {"linkedin_url"}, NOW, source=server.people())
    await crustdata_fill.crustdata_fill(db_session, ada, {"linkedin_url"}, NOW + timedelta(days=3), source=server.people())
    assert server.paths() == ["/person/search"]
    await crustdata_fill.crustdata_fill(db_session, ada, {"linkedin_url"}, NOW + timedelta(days=3), source=server.people(), force=True)
    await crustdata_fill.crustdata_fill(db_session, ada, {"linkedin_url"}, NOW + timedelta(days=34), source=server.people())
    assert server.paths() == ["/person/search"] * 3
    assert await providers.asked_recently(db_session, ada, "linkedin_url", NOW + timedelta(days=32), "apollo") is False  # Apollo's own memory is separate


async def test_the_daily_cap_is_a_rolling_24_hours_and_stops_the_asking(db_session):
    company = await make_account(db_session, name="Acme", domain="acme.com")
    ada = await named(db_session, company)
    await on(db_session, crustdata_daily_cap=5)
    providers.record(db_session, "crustdata", "email", uuid.uuid4(), "found", NOW - timedelta(hours=23), credits=5, estimated=False)
    providers.record(db_session, "crustdata", "email", uuid.uuid4(), "found", NOW - timedelta(hours=26), credits=50, estimated=False)  # older than 24 h: not counted
    await db_session.commit()
    server = Server()
    assert await crustdata_fill.stop_reason(db_session, NOW) == "The Crustdata daily cap of 5 credits was reached."
    assert await crustdata_fill.crustdata_fill(db_session, ada, {"linkedin_url"}, NOW, source=server.people()) == [] and server.seen == []
    rows = [c for c in await calls(db_session) if c.contact_id == ada]
    assert [(c.outcome, "cap" in (c.reason or "")) for c in rows] == [("error", True)]
    assert await crustdata_fill.stop_reason(db_session, NOW + timedelta(hours=2)) is None  # the 23-hour-old row has aged out of the window
    await providers.save_settings(db_session, providers.DEFAULT_ORDER, 10, 1000, [], None, NOW, crustdata_daily_cap=0)
    assert await crustdata_fill.stop_reason(db_session, NOW) is None  # 0: no cap


async def test_one_run_cannot_spend_past_its_ceiling(db_session):
    run_id = uuid.uuid4()
    providers.record(db_session, "crustdata", "email", uuid.uuid4(), "found", NOW - timedelta(minutes=5), run_id=run_id, credits=crustdata_fill.RUN_CEILING, estimated=False)
    await db_session.commit()
    assert "already used" in (await crustdata_fill.stop_reason(db_session, NOW, run_id) or "")
    assert await crustdata_fill.stop_reason(db_session, NOW, uuid.uuid4()) is None and await crustdata_fill.stop_reason(db_session, NOW) is None


async def test_a_402_stops_it_for_an_hour_and_nothing_more_is_sent_meanwhile(db_session):
    company = await make_account(db_session, name="Acme", domain="acme.com")
    first, second = await named(db_session, company), await named(db_session, company)
    await db_session.commit()
    hits: list[str] = []

    def broke(request: httpx.Request) -> httpx.Response:
        hits.append(request.url.path)
        return httpx.Response(402, json={"error": {"type": "insufficient_credits", "message": "Buy credits"}})

    def source() -> CrustdataPeople:
        return CrustdataPeople(CrustdataClient("KEY", transport=httpx.MockTransport(broke)))

    await crustdata_fill.crustdata_fill(db_session, first, {"linkedin_url"}, NOW, source=source())
    await crustdata_fill.crustdata_fill(db_session, second, {"linkedin_url"}, NOW + timedelta(minutes=30), source=source())
    assert len(hits) == 1
    assert [c.outcome for c in await calls(db_session)] == ["out_of_credits", "error"] and "out of credits" in (await calls(db_session))[1].reason
    await crustdata_fill.crustdata_fill(db_session, second, {"linkedin_url"}, NOW + timedelta(minutes=61), source=source())
    assert len(hits) == 2  # an hour on, it tries again


async def test_without_a_saved_key_it_says_so_in_the_log_and_sends_nothing(db_session):
    company = await make_account(db_session, name="Acme", domain="acme.com")
    ada = await named(db_session, company)
    await db_session.commit()
    assert await crustdata_fill.crustdata_fill(db_session, ada, {"email"}, NOW) == []
    assert [(c.outcome, c.reason) for c in await calls(db_session)] == [("error", "Crustdata isn't connected: no API key is saved.")]


async def test_after_apollo_found_nothing_the_run_goes_to_crustdata_and_what_apollo_found_is_not_asked_again(db_session, monkeypatch):
    await on(db_session)
    await providers.save_settings(db_session, providers.DEFAULT_ORDER, 10, 1000, [], None, NOW, apollo_fill_on=True)
    company = await make_account(db_session, name="Acme", domain="acme.com")
    ada, grace = await named(db_session, company), await named(db_session, company, first_name="Grace", last_name="Hopper")
    run = finished_run(request={"mode": "new", "company_id": str(company)}, error=None, status="succeeded")
    db_session.add(run)
    await db_session.commit()
    await stamp(db_session, run, ada, grace)

    class Apollo(FakeApollo):
        async def enrich_person(self, **kwargs: Any) -> PersonFacts | None:
            self.calls.append(kwargs)
            return PersonFacts(first_name="Ada", last_name="Lovelace", email="ada@acme.com", email_verified=True, provider_id="ap-1") if kwargs["first_name"] == "Ada" else None  # Grace: Apollo finds nothing

    grace_profile = {**PROFILE, "crustdata_person_id": 9, "basic_profile": {"name": "Grace Hopper", "first_name": "Grace", "last_name": "Hopper"}, "social_handles": {"professional_network_identifier": {"profile_url": "https://www.linkedin.com/in/grace-hopper"}}}
    hers = {"business_emails": [{"email": "grace@acme.com", "status": "deliverable"}], "phone_numbers": []}
    server = Server(profiles=[PROFILE, grace_profile], contact=lambda body: [{"matched_on": body["professional_network_profile_urls"][0], "match_type": "professional_network_profile_url", "matches": [{"confidence_score": 1.0, "person_data": {"contact": hers}}]}])
    apollo = Apollo()
    monkeypatch.setattr(providers, "ApolloPeople", lambda key: apollo)
    monkeypatch.setattr(providers.get_settings(), "apollo_api_key", "key")
    monkeypatch.setattr(crustdata_fill, "source_for", lambda session: _built(server))
    await hooks.after_run(db_session, run, NOW)
    assert await hooks.process_pending(db_session, NOW) == 2
    a, g = await db_session.get(ProspectRecord, ada), await db_session.get(ProspectRecord, grace)
    assert (a.email, g.email, g.linkedin_url) == ("ada@acme.com", "grace@acme.com", "https://www.linkedin.com/in/grace-hopper")
    seen = {(c.contact_id, c.provider, c.field) for c in await calls(db_session)}
    assert (ada, "apollo", "email") in seen and (grace, "crustdata", "email") in seen and (grace, "crustdata", "linkedin_url") in seen
    assert (ada, "crustdata", "email") not in seen  # Apollo's email stood, so Crustdata wasn't asked for it
    asked = [json.loads(r.content) for r in server.seen if r.url.path == "/person/search"]
    assert len(asked) == 2  # Ada still lacked a LinkedIn address: that alone went to Crustdata


async def _built(server: Server) -> CrustdataPeople:
    return server.people()


async def test_with_the_switch_off_nothing_is_sent_to_crustdata_after_a_run(db_session, monkeypatch):
    await providers.save_settings(db_session, providers.DEFAULT_ORDER, 10, 1000, [], None, NOW, apollo_fill_on=True)
    company = await make_account(db_session, name="Acme", domain="acme.com")
    ada = await named(db_session, company)
    run = finished_run(request={"mode": "new", "company_id": str(company)}, error=None, status="succeeded")
    db_session.add(run)
    await db_session.commit()
    await stamp(db_session, run, ada)
    monkeypatch.setattr(providers, "ApolloPeople", lambda key: FakeApollo(PersonFacts(provider_id="ap-1")))
    monkeypatch.setattr(providers.get_settings(), "apollo_api_key", "key")
    server = Server()
    monkeypatch.setattr(crustdata_fill, "source_for", lambda session: _built(server))
    await hooks.after_run(db_session, run, NOW)
    await hooks.process_pending(db_session, NOW)
    assert server.seen == [] and {c.provider for c in await calls(db_session)} == {"apollo"}


async def test_the_admin_card_shows_and_saves_the_switch_and_cap_and_reads_the_balance_live(api, db_session, monkeypatch):
    boss = await make_user(db_session, role="ceo")
    rep = await make_user(db_session, role="ae")
    h, rh = bearer(token_for(boss, "ceo")), bearer(token_for(rep, "ae"))
    await db_session.commit()
    view = (await api.get("/api/v2/enrichment/settings", headers=h)).json()
    assert (view["crustdata_fill_on"], view["crustdata_daily_cap"], view["crustdata_credits_24h"]) == (False, 0, 0)
    body = {"order": view["order"], "phone_token_floor": 10, "records_per_hour": 1000, "alert_emails": []}
    saved = await api.put("/api/v2/enrichment/settings", json={**body, "crustdata_fill_on": True, "crustdata_daily_cap": 400}, headers=h)
    assert saved.status_code == 200 and saved.json()["crustdata_fill_on"] is True and saved.json()["crustdata_daily_cap"] == 400
    left_out = await api.put("/api/v2/enrichment/settings", json=body, headers=h)
    assert left_out.json()["crustdata_fill_on"] is True and left_out.json()["crustdata_daily_cap"] == 400
    assert (await api.put("/api/v2/enrichment/settings", json={**body, "crustdata_daily_cap": -1}, headers=h)).status_code == 422
    assert (await api.get("/api/v2/enrichment/settings", headers=rh)).status_code == 403 and (await api.get("/api/v2/enrichment/crustdata-balance", headers=rh)).status_code == 403
    nokey = (await api.get("/api/v2/enrichment/crustdata-balance", headers=h)).json()
    assert nokey["connected"] is False and nokey["credits_left"] is None and "No Crustdata API key" in nokey["message"]
    handler = lambda request: httpx.Response(200, json={"account": {"credits": 8123.5}})  # noqa: E731
    import gtm.integrations.crustdata as module

    real = module.CrustdataClient
    monkeypatch.setattr(module, "CrustdataClient", lambda key: real(key, transport=httpx.MockTransport(handler)))
    async def key(session): return "KEY"  # noqa: E704
    monkeypatch.setattr(crustdata_fill, "saved_key", key)
    providers.record(db_session, "crustdata", "email", None, "found", utc_now_naive(), credits=7, estimated=False)
    await db_session.commit()
    live = (await api.get("/api/v2/enrichment/crustdata-balance", headers=h)).json()
    assert live == {"connected": True, "credits_left": 8123.5, "message": None, "used_24h": 7} and "KEY" not in str(live)
    spend = (await api.get("/api/v2/enrichment/provider-spend", headers=h)).json()
    assert spend["totals"]["crustdata"] == 7


async def test_a_key_without_contact_access_never_gets_an_email_or_phone_asked(monkeypatch):
    import httpx

    from gtm.modules.enrichment import crustdata_fill

    def endpoints(status: str | None):
        def handler(request: httpx.Request) -> httpx.Response:
            assert request.url.path == "/account/endpoints" and dict(request.url.params) == {"path": "/person/contact/enrich"}
            return httpx.Response(200, json={"endpoints": [{"path": "/person/contact/enrich", "status": status}] if status else []})

        return CrustdataClient("KEY", transport=httpx.MockTransport(handler))

    crustdata_fill._ACCESS.clear()
    assert await crustdata_fill.contact_allowed(endpoints("disabled"), "k1") is False and await crustdata_fill.contact_allowed(endpoints(None), "k2") is False
    assert await crustdata_fill.contact_allowed(endpoints("enabled"), "k3") is True
    assert await crustdata_fill.contact_allowed(CrustdataClient("KEY", transport=httpx.MockTransport(lambda r: httpx.Response(500, json={}))), "k4") is False  # unreadable: not allowed, never a guess
    assert await crustdata_fill.contact_allowed(endpoints("disabled"), "k3") is True  # kept for ten minutes, per key (a hash of it, never the key)
    assert all("k" not in tag or len(tag) == 12 for tag in crustdata_fill._ACCESS)
    # And a source made for such a key asks nothing of the contact endpoints, whatever fields are wanted.
    hits: list[str] = []

    def answer(request: httpx.Request) -> httpx.Response:
        hits.append(request.url.path)
        return httpx.Response(200, json={"profiles": [PROFILE], "next_cursor": None, "total_count": 1})

    source = CrustdataPeople(CrustdataClient("KEY", transport=httpx.MockTransport(answer)))
    source.denied.add("contact")
    facts = await source.enrich_person(first_name="Ada", last_name="Lovelace", domain="acme.com", email=None, linkedin_url=None, want=frozenset({"email", "phone", "linkedin_url"}))
    assert hits == ["/person/search"] and facts.linkedin_url == URL and facts.email is None and facts.phone is None


async def test_contact_enrich_not_enabled_means_no_email_or_phone_ask_and_no_asked_and_failed_row(db_session):
    company = await make_account(db_session, name="Acme", domain="acme.com")
    ada = await named(db_session, company)
    await db_session.commit()
    server = Server()
    source = server.people()
    source.denied.add("contact")  # what source_for does for a key whose /account/endpoints says contact enrich is not enabled
    assert await crustdata_fill.crustdata_fill(db_session, ada, {"email", "phone"}, NOW, source=source) == [] and server.seen == []  # nothing asked, nothing sent
    assert [c for c in await calls(db_session)] == []  # and no row: a later key that CAN give emails is not held back for 30 days by a 'none'
    changed = await crustdata_fill.crustdata_fill(db_session, ada, {"email", "phone", "linkedin_url"}, NOW, source=source)
    assert changed == ["linkedin_url"] and server.paths() == ["/person/search"] and not any("contact" in p for p in server.paths())
    assert [(c.field, c.outcome) for c in await calls(db_session)] == [("linkedin_url", "found")]
