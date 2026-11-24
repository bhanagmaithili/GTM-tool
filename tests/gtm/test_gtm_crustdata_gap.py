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
    done = await make_prospect(tool, co, first_name="Done", last_name="Person", linkedin_url="https://www.linkedin.com/in/done", title="VP", seniority="vp", **common)  # nothing a gap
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


async def test_people_are_gap_filled_a_batch_a_request_with_the_address_found_first_for_those_without_and_an_undo_puts_them_back(tool, tmp_path):  # noqa: F811 - the `tool` fixture comes from test_gtm_crustdata_backfill
    co, ada, grace, done = await _people(tool)
    planned, skipped = await cli.people_plan(False, False)
    got = {f.id: w for f, w in planned["P3"]}
    assert set(got) == {ada, grace} and got[ada] == {"title"} and got[grace] == {"linkedin_url"}  # the complete person is not even listed; seniority is no gap
    crust = PeopleCrust(people=enrich_server())
    path = str(tmp_path / "p.jsonl")
    code, spent = await apply.apply_people(planned["P3"], "P3", size=25, ceiling=50, started_by="boss@beacon.test", path=path, make_client=crust.factory())
    assert code == 0 and crust.paths() == ["/person/search", "/person/enrich"]  # one search for Grace, then ONE enrich request, for Ada alone: Grace's search result already has her title
    assert json.loads(crust.seen[-1].content)["fields"] == ["basic_profile", "experience"] and json.loads(crust.seen[-1].content)["professional_network_profile_urls"] == [URL]
    a, g, d = [await tool.get(ProspectRecord, i, populate_existing=True) for i in (ada, grace, done)]
    assert (a.title, a.seniority, a.linkedin_url) == ("VP Delivery", None, URL)  # the title filled; seniority is never written (the CRM derives it)
    assert (g.linkedin_url, g.title, g.seniority) == ("https://www.linkedin.com/in/grace-hopper", "Rear Admiral", None)  # her own title stays; the address filled
    assert (d.title, d.seniority) == ("VP", "vp") and a.email is None and a.phone is None  # nothing about emails or phones is ever asked or written
    assert all("contact" not in p for p in crust.paths()) and a.enrichment_data["providers"]["crustdata"]["past_companies"] == ["Navy"]
    units = [e for e in journal.read(path) if e["event"] == "unit"]
    assert len(units) == 2 and all(set(e["prior"]) == {"linkedin_url", "title"} for e in units) and spent > 0
    log = (await tool.execute(text("SELECT field, outcome FROM enrichment_provider_calls WHERE provider = 'crustdata' ORDER BY field"))).all()
    assert sorted(log) == [("linkedin_url", "found"), ("profile", "found"), ("profile", "found")]
    again, _ = await cli.people_plan(False, False)
    assert all(not rows for rows in again.values())  # asked once: not asked again inside 30 days
    await undo.run(path, apply_it=True)
    assert (await tool.get(ProspectRecord, ada, populate_existing=True)).title is None and (await tool.get(ProspectRecord, grace, populate_existing=True)).linkedin_url is None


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
