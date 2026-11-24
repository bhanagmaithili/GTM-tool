"""Gap-fill of existing prospects by the backfill: only a missing LinkedIn address or title is sent; the address is found first when missing; the identity guard; never an email or phone. MockTransport only."""
from __future__ import annotations

import json

import httpx
from sqlalchemy import text

from gtm.modules.prospects.models import ProspectRecord
from gtm.tools import crustdata_apply as apply
from gtm.tools import crustdata_backfill as cli
from gtm.tools import crustdata_journal as journal
from gtm.tools import undo_crustdata_backfill as undo
from gtm.tools.crustdata_limits import Ledger
from tests.gtm.factories import make_account, make_prospect, make_user
from tests.gtm.test_gtm_crustdata_backfill import Crust, tool  # noqa: F401  (the `tool` fixture)
from tests.gtm.test_gtm_crustdata_people import PROFILE, URL, Server


async def _people(tool):  # noqa: F811
    await make_user(tool, role="ceo", email="boss@beacon.test")
    co = await make_account(tool, name="Acme", domain="acme.com")
    rep = await make_user(tool, role="ae")
    await tool.execute(text("UPDATE companies SET assigned_to_id = :r WHERE id = :c"), {"r": rep, "c": co})
    common = dict(assigned_to_id=rep, do_not_contact=False, prospect_status="ready", email=None, phone=None)
    ada = await make_prospect(tool, co, first_name="Ada", last_name="Lovelace", linkedin_url=URL, title=None, **common)  # has the address, lacks title and seniority
    grace = await make_prospect(tool, co, first_name="Grace", last_name="Hopper", linkedin_url=None, title="Rear Admiral", **common)  # lacks the address and seniority
    done = await make_prospect(tool, co, first_name="Done", last_name="Person", linkedin_url="https://www.linkedin.com/in/done", title="VP", seniority="vp", **{**common, "email": "done@acme.com"})  # nothing a gap
    await tool.commit()
    return co, ada, grace, done


def enrich_server() -> Server:
    grace_profile = {**PROFILE, "crustdata_person_id": 9, "basic_profile": {"name": "Grace Hopper", "first_name": "Grace", "last_name": "Hopper"}, "social_handles": {"professional_network_identifier": {"profile_url": "https://www.linkedin.com/in/grace-hopper"}}}

    def answer_for(body: dict) -> list[dict]:
        rows = []
        for u in body["professional_network_profile_urls"]:
            who = "Grace Hopper" if "grace" in u else "Ada Lovelace"
            data = {"crustdata_person_id": 9 if "grace" in u else 4821, "basic_profile": {"name": who, "current_title": "Chief Scientist" if "grace" in u else "VP Delivery"},
                    "experience": {"employment_details": {"current": [{"title": "Chief Scientist", "seniority_level": "CXO"}] if "grace" in u else [{"title": "VP Delivery", "seniority_level": "Vice President"}], "past": [{"company_name": "Navy"}, {"company_name": "Navy"}]}},
                    "social_handles": {"professional_network_identifier": {"profile_url": u}}}
            if "contact" in body["fields"]:
                data["contact"] = {"business_emails": [{"email": f"{'grace' if 'grace' in u else 'ada'}@acme.com", "status": "deliverable"}], "phone_numbers": ["+1 415-555-0177"] if "grace" in u else []}
            rows.append({"matched_on": u, "match_type": "professional_network_profile_url", "match_status": "matched", "matches": [{"confidence_score": 1.0, "person_data": data}]})
        return rows

    server = Server(profiles=[grace_profile])
    server.enrich = answer_for
    return server


class PeopleCrust(Crust):
    """Crust with person enrich answered from a function; the search and identify answers come from the Server."""

    def __call__(self, request: httpx.Request) -> httpx.Response:
        if request.url.path == "/person/enrich":
            self.seen.append(request)
            rows = self.people.enrich(json.loads(request.content))
            return httpx.Response(200, json=rows, headers={"x-credits-used": str(len(rows))})
        return super().__call__(request)


async def test_people_are_gap_filled_with_their_business_email_in_one_enrich_request_and_an_undo_puts_them_back(tool, tmp_path):  # noqa: F811 - the `tool` fixture comes from test_gtm_crustdata_backfill
    co, ada, grace, done = await _people(tool)
    planned, skipped = await cli.people_plan(False, False)
    got = {f.id: w for f, w in planned["P3"]}
    assert set(got) == {ada, grace} and got[ada] == {"title", "email"} and got[grace] == {"linkedin_url", "email"}  # the complete person is not even listed; seniority is no gap
    crust = PeopleCrust(people=enrich_server())
    path = str(tmp_path / "p.jsonl")
    code, spent = await apply.apply_people(planned["P3"], "P3", size=25, ceiling=50, started_by="boss@beacon.test", path=path, make_client=crust.factory())
    assert code == 0 and crust.paths() == ["/person/search", "/person/enrich"]  # one search for Grace, then ONE enrich request for both, with the contact field
    sent = json.loads(crust.seen[-1].content)
    assert sent["fields"] == ["basic_profile", "experience", "contact"] and len(sent["professional_network_profile_urls"]) == 2
    a, g, d = [await tool.get(ProspectRecord, i, populate_existing=True) for i in (ada, grace, done)]
    assert (a.title, a.seniority, a.linkedin_url, a.email, a.email_verified) == ("VP Delivery", None, URL, "ada@acme.com", False)  # the email is written unverified; seniority never
    assert (g.linkedin_url, g.title, g.email, g.phone, g.phone_source) == ("https://www.linkedin.com/in/grace-hopper", "Rear Admiral", "grace@acme.com", "+14155550177", "crustdata")  # her own title stays; a phone the answer held is written
    assert (d.title, d.email) == ("VP", "done@acme.com") and a.phone is None
    assert a.enrichment_data["providers"]["crustdata"]["past_companies"] == ["Navy"]
    units = [e for e in journal.read(path) if e["event"] == "unit"]
    assert len(units) == 2 and all(set(e["prior"]) == set(apply.PERSON_PRIOR) for e in units) and spent > 0
    log = (await tool.execute(text("SELECT field, outcome FROM enrichment_provider_calls WHERE provider = 'crustdata' ORDER BY field"))).all()
    assert sorted(log) == [("email", "found"), ("email", "found"), ("linkedin_url", "found"), ("profile", "found"), ("profile", "found")]
    again, _ = await cli.people_plan(False, False)
    assert all(not rows for rows in again.values())  # asked once: not asked again inside 30 days
    await undo.run(path, apply_it=True)
    restored = [await tool.get(ProspectRecord, i, populate_existing=True) for i in (ada, grace)]
    assert (restored[0].title, restored[0].email) == (None, None) and (restored[1].linkedin_url, restored[1].email) == (None, None)


async def test_without_the_email_flag_the_gap_is_the_address_or_the_title_and_the_search_result_can_be_enough(tool, tmp_path):  # noqa: F811
    co, ada, grace, done = await _people(tool)
    planned, _ = await cli.people_plan(False, False, with_email=False)
    got = {f.id: w for f, w in planned["P3"]}
    assert set(got) == {ada, grace} and got[ada] == {"title"} and got[grace] == {"linkedin_url"}
    crust = PeopleCrust(people=enrich_server())
    code, _ = await apply.apply_people(planned["P3"], "P3", size=25, ceiling=50, started_by="boss@beacon.test", path=str(tmp_path / "n.jsonl"), make_client=crust.factory())
    assert code == 0 and crust.paths() == ["/person/search", "/person/enrich"]  # Grace's search result already has her title: only Ada is enriched, and without the contact field
    sent = json.loads(crust.seen[-1].content)
    assert sent["fields"] == ["basic_profile", "experience"] and sent["professional_network_profile_urls"] == [URL]
    assert (await tool.get(ProspectRecord, ada, populate_existing=True)).email is None


async def test_an_error_row_never_makes_a_person_asked_recently(tool):  # noqa: F811
    from datetime import timedelta

    from gtm.modules.enrichment import providers
    from gtm.platform.types import utc_now_naive

    co, ada, grace, done = await _people(tool)
    now = utc_now_naive()
    for field, outcome in (("profile", "error"), ("linkedin_url", "out_of_credits")):
        providers.record(tool, "crustdata", field, ada, outcome, now - timedelta(hours=1), credits=0, reason="403", estimated=False)  # what the first prod run left behind: 25 error rows
    providers.record(tool, "crustdata", "profile", grace, "none", now - timedelta(hours=1), credits=1, estimated=False)  # a real answer holds for 30 days
    await tool.commit()
    planned, skipped = await cli.people_plan(False, False)
    assert [f.id for f, _ in planned["P3"]] == [ada] and skipped["P3"] == 1  # Ada is asked again; Grace is skipped
    assert await providers.asked_recently(tool, ada, "profile", now, "crustdata") is False and await providers.asked_recently(tool, grace, "profile", now, "crustdata") is True


async def test_a_run_of_strangers_stops_at_the_mismatch_rule_and_a_402_stops_at_once(tool, tmp_path):  # noqa: F811 - the `tool` fixture comes from test_gtm_crustdata_backfill
    await make_user(tool, role="ceo", email="boss@beacon.test")
    co = await make_account(tool, name="Acme", domain="acme.com")
    rep = await make_user(tool, role="ae")
    ids = [await make_prospect(tool, co, first_name="Zed", last_name=f"Person{i}", email=None, linkedin_url=None, phone=None, title="VP", assigned_to_id=rep, do_not_contact=False, prospect_status="ready") for i in range(6)]
    await tool.commit()
    planned, _ = await cli.people_plan(False, False)
    stranger = Server(profiles=[PROFILE])  # every search returns Ada Lovelace
    stranger.enrich = enrich_server().enrich
    code, _ = await apply.apply_people(planned["P3"], "P3", size=25, ceiling=50, started_by="boss@beacon.test", path=str(tmp_path / "m.jsonl"), make_client=PeopleCrust(people=stranger).factory())
    stopped = [e for e in journal.read(str(tmp_path / "m.jsonl")) if e["event"] == "stopped"]
    assert code == 1 and stopped and "different person" in stopped[0]["why"]
    assert [(await tool.get(ProspectRecord, i, populate_existing=True)).linkedin_url for i in ids] == [None] * 6  # nothing from a stranger is written

    def broke(request: httpx.Request) -> httpx.Response:
        return httpx.Response(402, json={"error": {"type": "insufficient_credits", "message": "x"}})

    fresh = await make_prospect(tool, co, first_name="Yan", last_name="Wu", email=None, linkedin_url=None, phone=None, title="VP", assigned_to_id=rep, do_not_contact=False, prospect_status="ready")
    await tool.commit()
    again, _ = await cli.people_plan(False, False)
    mine = [(f, w) for f, w in again["P3"] if f.id == fresh]
    ledger = Ledger(50)
    code, _ = await apply.apply_people(mine, "P3", size=25, ceiling=50, started_by="boss@beacon.test", path=str(tmp_path / "q.jsonl"), make_client=Crust(people=broke).factory(), ledger=ledger)
    assert code == 1 and ledger.halted and "out of credits" in [e for e in journal.read(str(tmp_path / "q.jsonl")) if e["event"] == "stopped"][0]["why"]
    assert str(fresh) not in journal.done_ids(str(tmp_path / "q.jsonl"))  # an errored person is asked again on a resume


async def test_a_person_with_only_an_email_is_identified_then_enriched_and_a_different_person_is_dropped(tool, tmp_path):  # noqa: F811 - the `tool` fixture comes from test_gtm_crustdata_backfill
    await make_user(tool, role="ceo", email="boss@beacon.test")
    co = await make_account(tool, name="Acme", domain="acme.com")
    rep = await make_user(tool, role="ae")
    common = dict(assigned_to_id=rep, do_not_contact=False, prospect_status="ready", phone=None, linkedin_url=None, title="VP", seniority="vp")
    ada = await make_prospect(tool, co, first_name="Ada", last_name="Lovelace", email="ada@acme.com", **common)
    other = await make_prospect(tool, co, first_name="Zed", last_name="Nobody", email="zed@acme.com", **common)
    await tool.commit()
    planned, _ = await cli.people_plan(False, False)
    server = enrich_server()
    server.profiles = []  # the name search finds nobody: identify by email is the way
    server.identify = [{"matched_on": "x", "match_type": "email", "matches": [{"confidence_score": 1.0, "person_data": PROFILE}]}]  # both emails resolve to Ada's profile
    crust = PeopleCrust(people=server)
    code, _ = await apply.apply_people(planned["P3"], "P3", size=25, ceiling=50, started_by="boss@beacon.test", path=str(tmp_path / "i.jsonl"), make_client=crust.factory())
    assert code == 0  # two lookups are too few to trip the stranger rule
    assert crust.paths().count("/person/identify") == 2 and crust.paths().count("/person/enrich") == 0  # they only lacked the address, which the identify answer holds: no person enrich is bought
    assert (await tool.get(ProspectRecord, ada, populate_existing=True)).linkedin_url == URL  # the address of the profile the email resolved to
    assert (await tool.get(ProspectRecord, other, populate_existing=True)).linkedin_url is None  # the identity guard: a profile of someone else is never written
    log = {(cid, outcome) for cid, outcome in (await tool.execute(text("SELECT contact_id, outcome FROM enrichment_provider_calls WHERE provider = 'crustdata' AND field = 'profile'"))).all()}
    assert (ada, "found") in log and (other, "mismatch") in log


def test_only_a_profile_address_is_a_profile_address():
    from gtm.modules.prospecting.crustdata_people import valid_profile_url

    assert valid_profile_url("https://www.linkedin.com/in/ada-lovelace/") and valid_profile_url("linkedin.com/in/ada") and valid_profile_url("https://uk.linkedin.com/in/ada?x=1")
    assert not any(valid_profile_url(u) for u in ("https://www.linkedin.com/company/acme", "https://www.linkedin.com/sales/people/ABC", "ada lovelace", "", None, "https://example.com/in/ada"))


async def test_a_malformed_address_or_no_name_is_left_out_of_the_plan_and_counted(tool):  # noqa: F811
    await make_user(tool, role="ceo", email="boss@beacon.test")
    co = await make_account(tool, name="Acme", domain="acme.com")
    common = dict(assigned_to_id=None, do_not_contact=False, prospect_status="ready", phone=None, title="VP")
    await make_prospect(tool, co, first_name="Co", last_name="Page", linkedin_url="https://www.linkedin.com/company/acme", email="co@acme.com", **common)  # not a profile address
    await make_prospect(tool, co, first_name="", last_name="", linkedin_url=None, email="none@acme.com", **common)  # nothing to search by
    ok = await make_prospect(tool, co, first_name="Ada", last_name="Lovelace", linkedin_url=None, email="ada1@acme.com", **common)
    await tool.commit()
    planned, _ = await cli.people_plan(False, False)
    assert [f.id for rows in planned.values() for f, _ in rows] == [ok] and cli.REJECTED["P"] == 2


async def test_a_refused_address_in_a_batch_is_isolated_and_the_others_are_enriched(tool, tmp_path):  # noqa: F811
    co, ada, grace, done = await _people(tool)
    bad = await make_prospect(tool, co, first_name="Bad", last_name="Address", linkedin_url="https://www.linkedin.com/in/refuse-me", title=None, email="b@acme.com", phone=None, assigned_to_id=None, do_not_contact=False, prospect_status="ready")
    await tool.commit()
    planned, _ = await cli.people_plan(False, False)
    server = enrich_server()
    original = server.enrich

    class Picky(PeopleCrust):
        def __call__(self, request: httpx.Request) -> httpx.Response:
            if request.url.path == "/person/enrich" and any("refuse-me" in u for u in json.loads(request.content)["professional_network_profile_urls"]):
                self.seen.append(request)
                if len(json.loads(request.content)["professional_network_profile_urls"]) > 0:
                    return httpx.Response(422, json={"error": {"type": "invalid_request", "message": "bad"}})
            return super().__call__(request)

    server.enrich = original
    rows = [(f, w) for rows in planned.values() for f, w in rows]
    code, _ = await apply.apply_people(rows, "P3", size=25, ceiling=50, started_by="boss@beacon.test", path=str(tmp_path / "b.jsonl"), make_client=Picky(people=server).factory())
    assert code == 0
    assert (await tool.get(ProspectRecord, ada, populate_existing=True)).email == "ada@acme.com"  # the others were enriched
    log = dict((await tool.execute(text("SELECT contact_id, reason FROM enrichment_provider_calls WHERE provider = 'crustdata' AND field = 'profile' AND outcome = 'none'"))).all())
    assert log[bad] == "Crustdata refused this address"


class NoIdentify(PeopleCrust):
    """This key may not use person identify (403), as in production; search and enrich work."""

    def __call__(self, request: httpx.Request) -> httpx.Response:
        if request.url.path == "/person/identify":
            self.seen.append(request)
            return httpx.Response(403, json={"error": {"type": "permission_error", "message": "You do not have permission to access /person/identify. KEY secret"}})
        return super().__call__(request)


async def test_a_403_on_person_identify_is_skipped_remembered_recorded_as_none_and_the_batch_completes(tool, tmp_path):  # noqa: F811
    co, ada, grace, done = await _people(tool)
    rep = (await tool.execute(text("SELECT assigned_to_id FROM contacts WHERE id = :i"), {"i": ada})).scalar()
    lost = [await make_prospect(tool, co, first_name=name, last_name="Nobody", linkedin_url=None, title="VP", seniority="vp", email=f"{name.lower()}@acme.com", phone=None, assigned_to_id=rep, do_not_contact=False, prospect_status="ready") for name in ("Zed", "Yan", "Xia")]
    await tool.commit()
    planned, _ = await cli.people_plan(False, False)
    server = enrich_server()
    server.profiles = []  # the name + company search finds none of the three (but it IS the first thing asked)
    crust = NoIdentify(people=server)
    path = str(tmp_path / "i.jsonl")
    code, _ = await apply.apply_people(planned["P3"], "P3", size=25, ceiling=50, started_by="boss@beacon.test", path=path, make_client=crust.factory())
    assert code == 0  # an endpoint that is denied is not a failed lookup: it doesn't trip the error rule
    paths = crust.paths()
    assert paths.count("/person/search") == 4 and paths.count("/person/identify") == 1 and paths.count("/person/enrich") == 1  # the search for Grace and the three; identify tried ONCE, then remembered; the others enriched in one request
    assert (await tool.get(ProspectRecord, ada, populate_existing=True)).email == "ada@acme.com"  # the people who could be enriched were
    rows = (await tool.execute(text("SELECT contact_id, outcome, reason FROM enrichment_provider_calls WHERE provider = 'crustdata' AND field = 'profile'"))).all()
    assert not [r for r in rows if r[1] in ("error", "out_of_credits")]  # not one error row
    for person in lost:
        reason = next(r[2] for r in rows if r[0] == person)
        assert "identify is not allowed" in reason
    batch = next(e for e in journal.read(path) if e["event"] == "batch")
    assert batch["errors"] == 0 and "KEY" not in json.dumps(journal.read(path))


async def test_one_persons_failed_search_is_that_persons_error_row_and_the_others_in_the_batch_are_still_enriched(tool, tmp_path):  # noqa: F811
    co, ada, grace, done = await _people(tool)
    planned, _ = await cli.people_plan(False, False)

    class Boom(PeopleCrust):
        def __call__(self, request: httpx.Request) -> httpx.Response:
            if request.url.path == "/person/search" and "Grace" in request.content.decode():
                self.seen.append(request)
                return httpx.Response(500, json={})
            return super().__call__(request)

    code, _ = await apply.apply_people(planned["P3"], "P3", size=25, ceiling=50, started_by="boss@beacon.test", path=str(tmp_path / "b.jsonl"), make_client=Boom(people=enrich_server()).factory())
    assert (await tool.get(ProspectRecord, ada, populate_existing=True)).email == "ada@acme.com"  # Ada was enriched though Grace's search failed
    rows = {r[0]: r[1] for r in (await tool.execute(text("SELECT contact_id, outcome FROM enrichment_provider_calls WHERE provider = 'crustdata' AND field = 'profile'"))).all()}
    assert rows[grace] == "error" and rows[ada] == "found" and code == 1  # one failure in two is over the error rule: the run stops after the batch
