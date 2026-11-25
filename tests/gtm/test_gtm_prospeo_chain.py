"""Prospeo as the fourth step of the contact chain (after MoltSets, Apollo and Crustdata), for MOBILE numbers only: off by default, never over a person's own edit, never a masked or role value,
the email that comes with a mobile kept when the person has none, no credit cap and no end date, stopped for an hour when Prospeo is out of credits, and only for the people of a
run (contacts that were already blank are left alone). Prospeo is answered by a MockTransport; no live call. Times are fixed instants, so no test depends on the UTC or IST day."""
from __future__ import annotations

import json
import uuid
from datetime import datetime, timedelta
from typing import Any

import httpx
import pytest

from gtm.integrations.prospeo import ProspeoClient
from gtm.modules.enrichment import crustdata_fill, hooks, prospeo_fill, providers
from gtm.modules.prospecting.prospeo_people import ProspeoPeople
from gtm.modules.prospects.commands import PersonFacts
from gtm.modules.prospects.models import ProspectRecord
from gtm.platform.types import utc_now_naive
from tests.gtm.factories import bearer, make_account, make_prospect, make_user, token_for
from tests.gtm.test_gtm_crustdata_people import Server as Crustdata
from tests.gtm.test_gtm_enrichment_providers import FakeApollo, calls, finished_run, stamp

pytestmark = pytest.mark.asyncio
NOW = datetime(2026, 11, 26, 10, 0)
URL = "https://www.linkedin.com/in/ada-lovelace"
GOOD_EMAIL = {"status": "VERIFIED", "revealed": True, "email": "ada@acme.com"}
GOOD_MOBILE = {"status": "VERIFIED", "revealed": True, "mobile": "+14155550100"}


def found(email: dict | None = GOOD_EMAIL, mobile: dict | None = GOOD_MOBILE, **person: Any) -> dict:
    return {"error": False, "free_enrichment": False, "person": {"person_id": "p1", "first_name": "Ada", "last_name": "Lovelace", "linkedin_url": URL, "email": email or {"status": "UNAVAILABLE", "revealed": False},
            "mobile": mobile or {"status": "UNAVAILABLE", "revealed": False}, **person}, "company": None}  # fmt: skip


class Prospeo:
    def __init__(self, answer: Any = None, status: int = 200) -> None:
        self.seen: list[dict] = []
        self.answer, self.status = answer if answer is not None else found(), status

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.seen.append(json.loads(request.content))
        return httpx.Response(self.status, json=self.answer)

    def people(self) -> ProspeoPeople:
        return ProspeoPeople(ProspeoClient("KEY", transport=httpx.MockTransport(self)))


async def on(session, **more: Any) -> None:
    await providers.save_settings(session, providers.DEFAULT_ORDER, 10, 1000, [], None, NOW, prospeo_fill_on=True, **more)


async def named(session, company, **columns: Any) -> uuid.UUID:
    return await make_prospect(session, company, **{"first_name": "Ada", "last_name": "Lovelace", "title": "VP Engineering", "email": None, "linkedin_url": None, "phone": None, "prospect_status": "ready", "do_not_contact": False, **columns})


async def test_it_is_off_until_an_admin_turns_it_on_and_there_is_no_cap_or_end_date(db_session):
    assert (await providers.load_settings(db_session)).prospeo_fill_on is False
    saved = await providers.save_settings(db_session, providers.DEFAULT_ORDER, 10, 1000, [], None, NOW, prospeo_fill_on=True)
    assert (saved.prospeo_fill_on, saved.crustdata_fill_on, saved.apollo_fill_on) == (True, False, False)
    kept = await providers.save_settings(db_session, providers.DEFAULT_ORDER, 10, 1000, [], None, NOW)  # a save that says nothing about it keeps it
    assert kept.prospeo_fill_on is True
    assert not any(name.startswith("prospeo_") and name != "prospeo_fill_on" for name in vars(kept))  # no cap, no end date, no separate phone switch


async def test_it_asks_for_the_mobile_fills_it_and_the_free_email_marks_the_source_and_logs_the_credits_once(db_session):
    company = await make_account(db_session, name="Acme", domain="acme.com")
    ada = await named(db_session, company, linkedin_url=URL)
    await db_session.commit()
    server = Prospeo()
    changed = await prospeo_fill.prospeo_fill(db_session, ada, {"email", "phone"}, NOW, source=server.people(), reason="Apollo and Crustdata found nothing")
    await db_session.commit()
    mine = await db_session.get(ProspectRecord, ada)
    assert sorted(changed) == ["email", "phone"] and (mine.email, mine.phone, mine.phone_source, mine.phone_type) == ("ada@acme.com", "+14155550100", "prospeo", "mobile")
    assert {(c.provider, c.field, c.outcome, c.credits, c.estimated) for c in await calls(db_session)} == {("prospeo", "phone", "found", 10, True), ("prospeo", "email", "found", 0, True)}  # one call, 10 credits, once, on the phone row
    assert server.seen[0]["enrich_mobile"] is True and server.seen[0]["data"] == {"linkedin_url": URL}


async def test_an_email_alone_is_never_asked_for(db_session):
    company = await make_account(db_session, name="Acme", domain="acme.com")
    ada = await named(db_session, company, linkedin_url=URL)
    await db_session.commit()
    server = Prospeo()
    assert await prospeo_fill.prospeo_fill(db_session, ada, {"email", "linkedin_url"}, NOW, source=server.people()) == [] and server.seen == [] and await calls(db_session) == []


async def test_a_person_who_has_an_email_keeps_it_and_only_the_mobile_is_written(db_session):
    company = await make_account(db_session, name="Acme", domain="acme.com")
    ada = await named(db_session, company, linkedin_url=URL, email="typed@acme.example")
    await db_session.commit()
    changed = await prospeo_fill.prospeo_fill(db_session, ada, {"phone"}, NOW, source=Prospeo().people())
    await db_session.commit()
    mine = await db_session.get(ProspectRecord, ada)
    assert changed == ["phone"] and (mine.email, mine.phone) == ("typed@acme.example", "+14155550100")
    assert [(c.field, c.outcome) for c in await calls(db_session)] == [("phone", "found")]


async def test_a_masked_value_someone_else_and_a_role_address_are_never_written(db_session):
    company = await make_account(db_session, name="Acme", domain="acme.com")
    masked = await named(db_session, company, linkedin_url=URL)
    await db_session.commit()
    await prospeo_fill.prospeo_fill(db_session, masked, {"phone"}, NOW, source=Prospeo(found({**GOOD_EMAIL, "email": "ada.*****@acme.com"}, {**GOOD_MOBILE, "mobile": "+1 415-5**-****"})).people())
    mine = await db_session.get(ProspectRecord, masked)
    assert (mine.email, mine.phone) == (None, None) and {c.outcome for c in await calls(db_session)} == {"none"}
    wrong = await make_prospect(db_session, company, first_name="Grace", last_name="Hopper", email=None, linkedin_url=URL, phone=None, prospect_status="ready", do_not_contact=False)
    await prospeo_fill.prospeo_fill(db_session, wrong, {"phone"}, NOW + timedelta(minutes=1), source=Prospeo().people())
    assert (await db_session.get(ProspectRecord, wrong)).phone is None and "mismatch" in {c.outcome for c in await calls(db_session) if c.contact_id == wrong}
    role = await named(db_session, company, linkedin_url=URL)
    await prospeo_fill.prospeo_fill(db_session, role, {"phone"}, NOW + timedelta(minutes=2), source=Prospeo(found({**GOOD_EMAIL, "email": "info@acme.com"}, GOOD_MOBILE)).people())
    mine = await db_session.get(ProspectRecord, role)
    assert (mine.email, mine.phone) == (None, "+14155550100")  # the mobile is written, the role address is not


async def test_a_person_already_asked_is_not_asked_again_inside_a_month_unless_forced(db_session):
    company = await make_account(db_session, name="Acme", domain="acme.com")
    ada = await named(db_session, company, linkedin_url=URL)
    await db_session.commit()
    server = Prospeo({"error": True, "error_code": "NO_MATCH"}, status=400)
    await prospeo_fill.prospeo_fill(db_session, ada, {"phone"}, NOW, source=server.people())
    await prospeo_fill.prospeo_fill(db_session, ada, {"phone"}, NOW + timedelta(days=3), source=server.people())
    assert len(server.seen) == 1
    await prospeo_fill.prospeo_fill(db_session, ada, {"phone"}, NOW + timedelta(days=3), source=server.people(), force=True)
    await prospeo_fill.prospeo_fill(db_session, ada, {"phone"}, NOW + timedelta(days=34), source=server.people())
    assert len(server.seen) == 3
    assert await providers.asked_recently(db_session, ada, "phone", NOW + timedelta(days=32), "crustdata") is False  # another provider's memory is separate


async def test_nothing_stops_it_however_much_was_spent_or_whatever_the_date_but_the_switch_and_an_out_of_credits_answer(db_session):
    company = await make_account(db_session, name="Acme", domain="acme.com")
    ada = await named(db_session, company, linkedin_url=URL)
    providers.record(db_session, "prospeo", "phone", uuid.uuid4(), "found", NOW - timedelta(hours=1), credits=100_000, estimated=True)  # a lot already spent
    await db_session.commit()
    for moment in (NOW, datetime(2026, 12, 14, 0, 30), datetime(2027, 6, 1)):
        assert await prospeo_fill.stop_reason(db_session, moment) is None  # no cap, no end date
    server = Prospeo()
    assert sorted(await prospeo_fill.prospeo_fill(db_session, ada, {"phone"}, datetime(2026, 12, 20), source=server.people())) == ["email", "phone"] and len(server.seen) == 1


async def test_out_of_credits_stops_it_for_an_hour_and_nothing_more_is_sent_meanwhile(db_session):
    company = await make_account(db_session, name="Acme", domain="acme.com")
    first, second = await named(db_session, company, linkedin_url=URL), await named(db_session, company, linkedin_url=URL)
    await db_session.commit()
    broke = Prospeo({"error": True, "error_code": "INSUFFICIENT_CREDITS"}, status=400)
    await prospeo_fill.prospeo_fill(db_session, first, {"phone"}, NOW, source=broke.people())
    await prospeo_fill.prospeo_fill(db_session, second, {"phone"}, NOW + timedelta(minutes=30), source=broke.people())
    assert len(broke.seen) == 1 and [c.outcome for c in await calls(db_session)] == ["out_of_credits", "error"]
    await prospeo_fill.prospeo_fill(db_session, second, {"phone"}, NOW + timedelta(minutes=61), source=broke.people())
    assert len(broke.seen) == 2  # an hour on, it tries again


async def test_without_a_saved_key_it_says_so_in_the_log_and_sends_nothing(db_session):
    company = await make_account(db_session, name="Acme", domain="acme.com")
    ada = await named(db_session, company, linkedin_url=URL)
    await db_session.commit()
    assert await prospeo_fill.prospeo_fill(db_session, ada, {"phone"}, NOW) == []
    assert [(c.outcome, c.reason) for c in await calls(db_session)] == [("error", "Prospeo isn't connected: no API key is saved.")]


async def _run(session, company, *people, **fills: Any):
    await providers.save_settings(session, providers.DEFAULT_ORDER, 10, 1000, [], None, NOW, **fills)
    run = finished_run(request={"mode": "new", "company_id": str(company)}, error=None, status="succeeded")
    session.add(run)
    await session.commit()
    await stamp(session, run, *people)
    await hooks.after_run(session, run, NOW)
    return run


async def test_after_apollo_and_crustdata_found_no_phone_the_run_goes_to_prospeo_for_the_mobile_and_a_phone_an_earlier_step_found_is_not_asked_again(db_session, monkeypatch):
    company = await make_account(db_session, name="Acme", domain="acme.com")
    ada, grace = await named(db_session, company, linkedin_url=URL), await named(db_session, company, first_name="Grace", last_name="Hopper", linkedin_url="https://www.linkedin.com/in/grace-hopper")

    class Apollo(FakeApollo):
        async def enrich_person(self, **kwargs: Any) -> PersonFacts | None:
            self.calls.append(kwargs)
            return PersonFacts(first_name="Ada", last_name="Lovelace", phone="+14155550100", provider_id="ap-1") if kwargs["first_name"] == "Ada" else None  # Grace: Apollo finds nothing

    apollo, server = Apollo(), Prospeo(found(first_name="Grace", last_name="Hopper", linkedin_url="https://www.linkedin.com/in/grace-hopper", email={**GOOD_EMAIL, "email": "grace@acme.com"}, mobile={**GOOD_MOBILE, "mobile": "+14155550111"}))
    monkeypatch.setattr(providers, "ApolloPeople", lambda key: apollo)
    monkeypatch.setattr(providers.get_settings(), "apollo_api_key", "key")
    crust = Crustdata(profiles=[], contact={})

    async def built(session):
        return crust.people()

    monkeypatch.setattr(crustdata_fill, "source_for", built)

    async def theirs(session):
        return server.people()

    monkeypatch.setattr(prospeo_fill, "source_for", theirs)
    await _run(db_session, company, ada, grace, apollo_fill_on=True, crustdata_fill_on=True, prospeo_fill_on=True)
    assert await hooks.process_pending(db_session, NOW) == 2
    a, g = await db_session.get(ProspectRecord, ada), await db_session.get(ProspectRecord, grace)
    assert (a.phone, g.phone, g.email) == ("+14155550100", "+14155550111", "grace@acme.com")
    seen = {(c.contact_id, c.provider, c.field) for c in await calls(db_session)}
    assert (ada, "apollo", "phone") in seen and (grace, "prospeo", "phone") in seen
    assert not any(who == ada and provider == "prospeo" for who, provider, _ in seen)  # Apollo's phone stood, so Prospeo wasn't asked
    assert [body["data"] for body in server.seen] == [{"linkedin_url": "https://www.linkedin.com/in/grace-hopper"}]  # only Grace went to Prospeo


async def test_with_apollo_and_crustdata_off_prospeo_alone_fills_a_run(db_session, monkeypatch):
    company = await make_account(db_session, name="Acme", domain="acme.com")
    ada = await named(db_session, company, linkedin_url=URL)
    server = Prospeo()

    async def theirs(session):
        return server.people()

    monkeypatch.setattr(prospeo_fill, "source_for", theirs)
    await _run(db_session, company, ada, prospeo_fill_on=True)
    assert await hooks.process_pending(db_session, NOW) == 1
    mine = await db_session.get(ProspectRecord, ada)
    assert (mine.phone, mine.email) == ("+14155550100", "ada@acme.com")


async def test_contacts_that_are_already_blank_but_not_in_a_run_are_never_asked(db_session, monkeypatch):
    company = await make_account(db_session, name="Acme", domain="acme.com")
    in_run, left_alone = await named(db_session, company, linkedin_url=URL), await named(db_session, company, first_name="Old", last_name="Blank", linkedin_url="https://www.linkedin.com/in/old-blank")
    server = Prospeo()

    async def theirs(session):
        return server.people()

    monkeypatch.setattr(prospeo_fill, "source_for", theirs)
    await _run(db_session, company, in_run, prospeo_fill_on=True)
    await hooks.process_pending(db_session, NOW)
    assert {c.contact_id for c in await calls(db_session)} == {in_run} and (await db_session.get(ProspectRecord, left_alone)).email is None


async def test_with_the_switch_off_nothing_is_sent_to_prospeo_after_a_run(db_session, monkeypatch):
    company = await make_account(db_session, name="Acme", domain="acme.com")
    ada = await named(db_session, company, linkedin_url=URL)
    server = Prospeo()

    async def theirs(session):
        return server.people()

    monkeypatch.setattr(prospeo_fill, "source_for", theirs)
    monkeypatch.setattr(providers, "ApolloPeople", lambda key: FakeApollo(PersonFacts(provider_id="ap-1")))
    monkeypatch.setattr(providers.get_settings(), "apollo_api_key", "key")
    await _run(db_session, company, ada, apollo_fill_on=True)  # Prospeo's own switch is off
    await hooks.process_pending(db_session, NOW)
    assert server.seen == [] and {c.provider for c in await calls(db_session)} == {"apollo"}


async def test_the_admin_card_shows_and_saves_the_switch_and_reads_the_balance_live(api, db_session, monkeypatch):
    boss, rep = await make_user(db_session, role="ceo"), await make_user(db_session, role="ae")
    h, rh = bearer(token_for(boss, "ceo")), bearer(token_for(rep, "ae"))
    await db_session.commit()
    view = (await api.get("/api/v2/enrichment/settings", headers=h)).json()
    assert (view["prospeo_fill_on"], view["prospeo_credits_24h"]) == (False, 0) and not [k for k in view if k.startswith("prospeo_") and k not in ("prospeo_fill_on", "prospeo_credits_24h")]
    body = {"order": view["order"], "phone_token_floor": 10, "records_per_hour": 1000, "alert_emails": []}
    assert (await api.put("/api/v2/enrichment/settings", json={**body, "prospeo_fill_on": True}, headers=h)).json()["prospeo_fill_on"] is True
    assert (await api.put("/api/v2/enrichment/settings", json=body, headers=h)).json()["prospeo_fill_on"] is True  # a save that left it out keeps it
    assert (await api.get("/api/v2/enrichment/prospeo-balance", headers=rh)).status_code == 403
    nokey = (await api.get("/api/v2/enrichment/prospeo-balance", headers=h)).json()
    assert nokey["connected"] is False and nokey["credits_left"] is None and "No Prospeo API key" in nokey["message"]
    import gtm.integrations.prospeo as module

    real = module.ProspeoClient
    handler = lambda request: httpx.Response(200, json={"error": False, "response": {"current_plan": "STARTER", "remaining_credits": 1830}})  # noqa: E731
    monkeypatch.setattr(module, "ProspeoClient", lambda key: real(key, transport=httpx.MockTransport(handler)))

    async def key(session):
        return "KEY"

    monkeypatch.setattr(prospeo_fill, "saved_key", key)
    providers.record(db_session, "prospeo", "phone", None, "found", utc_now_naive(), credits=7, estimated=True)
    await db_session.commit()
    live = (await api.get("/api/v2/enrichment/prospeo-balance", headers=h)).json()
    assert live == {"connected": True, "credits_left": 1830, "plan": "STARTER", "message": None, "used_24h": 7} and "KEY" not in str(live)
    assert (await api.get("/api/v2/enrichment/provider-spend", headers=h)).json()["totals"]["prospeo"] == 7
