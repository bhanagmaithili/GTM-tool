"""The Crustdata backfill: who goes in which tier and in what order, what a dry run shows, and what an apply does (batches, ceiling, balance, journal, resume, stop rules, undo).
Crustdata is a MockTransport; nothing is live. Dates are fixed instants and RECHECK is 30 days back from them, so no test depends on the UTC or IST day."""
from __future__ import annotations

import csv
import json
import uuid
from datetime import datetime, timedelta
from decimal import Decimal

import httpx
import pytest
from sqlalchemy import select

from gtm.integrations.crustdata import CrustdataClient
from gtm.modules.accounts.models import AccountRecord
from sqlalchemy import text

from gtm.modules.enrichment import crustdata_fill
from gtm.modules.intent.models import IntentSignalRecord
from gtm.modules.prospects.models import ProspectRecord
from gtm.tools import crustdata_apply as apply
from gtm.tools import crustdata_backfill as cli
from gtm.tools import crustdata_journal as journal
from gtm.tools import crustdata_tiers as tiers
from gtm.tools import undo_crustdata_backfill as undo
from tests.gtm.factories import make_account, make_deal, make_prospect, make_user
from tests.gtm.test_gtm_crustdata_company import RETOOL, answer
from tests.gtm.test_gtm_crustdata_people import PROFILE, URL, Server

NOW = datetime(2026, 11, 24, 10, 0)


def A(**kw) -> tiers.AccountFacts:
    base = dict(id=uuid.uuid4(), domain="a.example", partner=False, active_sequence=False, stages=[], do_not_target=False, account_status=None, assigned=False, motion=None, fetched_at=None, name="A")
    return tiers.AccountFacts(**{**base, **kw})


def test_an_account_lands_in_the_first_tier_that_fits():
    assert tiers.account_tier(A(active_sequence=True, stages=["demo_done"])) == "A1"  # an active campaign beats a live deal
    assert tiers.account_tier(A(stages=["qualified_lead"])) == "A2" and tiers.account_tier(A(stages=["poc_wip", "cold"])) == "A2"
    assert tiers.account_tier(A(partner=True, stages=["partner_discovery"])) == "A2"  # a partner account: any open deal
    assert tiers.account_tier(A(stages=["closed_won"], assigned=True)) == "A3" and tiers.account_tier(A(assigned=True)) == "A3"
    assert tiers.account_tier(A(account_status="not_a_fit", assigned=True)) == "A5" and tiers.account_tier(A(account_status="dnd")) == "A5"  # not a fit and do-not-contact go LAST
    assert tiers.account_tier(A(stages=["on_hold"], assigned=True)) == "A4" and tiers.account_tier(A(stages=["not_a_fit"])) == "A5" and tiers.account_tier(A(do_not_target=True, stages=["cold"])) == "A5"
    assert tiers.account_tier(A(stages=["cold", "nurture"], assigned=True)) == "A5"  # only parked deals, though a rep owns it
    assert tiers.account_tier(A(stages=["cold", "closed_lost"])) == "A5" and tiers.account_tier(A()) == "A4"


def test_the_plan_runs_a1_to_a5_puts_no_motion_first_and_leaves_out_what_was_asked_inside_30_days():
    accounts = [A(name="b", motion="M2", assigned=True), A(name="a", assigned=True), A(name="stale", assigned=True, fetched_at=(NOW - timedelta(days=10)).isoformat() + "Z"),
                A(name="old", assigned=True, fetched_at=(NOW - timedelta(days=40)).isoformat() + "Z"), A(name="junk", assigned=True, fetched_at="not a date")]
    planned = tiers.plan_accounts(accounts, NOW)
    assert list(planned) == ["A1", "A2", "A3", "A4", "A5"]
    assert [f.name for f in planned["A3"]] == ["a", "junk", "old", "b"]  # unset motion first; a stamp 40 days old or unreadable counts as not asked
    assert [f.name for f in tiers.plan_accounts(accounts, NOW, force=True)["A3"]] == ["a", "junk", "old", "stale", "b"]


def P(**kw) -> tiers.PersonFacts:
    base = dict(id=uuid.uuid4(), company_id=uuid.uuid4(), name="Ada", email=None, email_status="unknown", phone=None, phone_status=None, linkedin_url=None, do_not_contact=False,
                active_sequence=False, owned=False, account_open_deal=False, account_not_a_fit=False)
    return tiers.PersonFacts(**{**base, **kw})


def test_a_person_lands_in_the_first_tier_and_t_holds_the_apollo_nones_that_would_have_waited_for_p6():
    assert [tiers.person_tier(P(**k)) for k in ({"active_sequence": True, "account_open_deal": True}, {"account_open_deal": True, "account_not_a_fit": True}, {"account_not_a_fit": True, "owned": True}, {"do_not_contact": True}, {"owned": True}, {})] == ["P1", "P2", "P6", "P6", "P3", "P4"]
    waiting, covered = P(account_not_a_fit=True, apollo_none={"email"}), P(owned=True, apollo_none={"email"})
    planned, skipped = tiers.plan_people([waiting, covered, P(account_not_a_fit=True), P(email="x@a.com", linkedin_url="u", phone="1")], force=False)
    assert list(planned) == ["P1", "P2", "P3", "P4", "T", "P6"]
    assert [f.id for f, _ in planned["T"]] == [waiting.id] and [f.id for f, _ in planned["P3"]] == [covered.id] and len(planned["P6"]) == 1  # the complete person is not listed at all
    assert [f.id for f, _ in tiers.third_source_people([covered, waiting])] == [covered.id, waiting.id]  # on its own: every Apollo none still blank, by tier


def test_a_field_asked_of_crustdata_inside_30_days_is_skipped_and_counted():
    asked = P(owned=True, fetched={"email": True, "linkedin_url": True, "phone": True})
    half = P(owned=True, fetched={"email": True})
    planned, skipped = tiers.plan_people([asked, half], force=False)
    assert skipped["P3"] == 1 and planned["P3"][0][1] == {"linkedin_url", "phone"}
    assert tiers.plan_people([asked], force=True)[0]["P3"][0][1] == {"email", "linkedin_url", "phone"}


def test_a_persons_worst_case_cost_follows_what_is_asked():
    assert tiers.person_cost(P(), {"email", "phone", "linkedin_url"}) == pytest.approx(3.13) and tiers.person_cost(P(linkedin_url="u"), {"email"}) == 1.0
    assert tiers.person_cost(P(linkedin_url="u"), {"linkedin_url"}) == 0.0


def test_the_stop_rules():
    assert journal.stop_reason(10, 0, 0, True) and journal.stop_reason(10, 6, 0, False) and journal.stop_reason(10, 3, 0, False)
    assert journal.stop_reason(10, 1, 3, False) is None and "different person" in journal.stop_reason(10, 0, 5, False)
    assert journal.stop_reason(4, 0, 4, False) is None  # too few lookups to judge a share


def test_apply_is_refused_without_every_condition_and_batches_never_pass_25():
    import argparse

    base = dict(i_have_rakeshs_word=True, started_by="a@b.c", tier="A1", ceiling=100.0)
    base["command"] = "accounts"
    for bad in ({"i_have_rakeshs_word": False}, {"started_by": ""}, {"tier": ""}, {"ceiling": 0.0}):
        with pytest.raises(SystemExit):
            cli.refuse_unless_ready(argparse.Namespace(**{**base, **bad}))
    cli.refuse_unless_ready(argparse.Namespace(**base))
    for bad_phases in ("", "all", "4"):
        with pytest.raises(SystemExit):  # run-all names its phases, never "all"
            cli.refuse_unless_ready(argparse.Namespace(**{**base, "command": "run-all", "tier": "", "phases": bad_phases}))
    cli.refuse_unless_ready(argparse.Namespace(**{**base, "command": "run-all", "tier": "", "phases": "1,2,3"}))
    assert cli.chosen_tiers("A2, a1", tiers.ACCOUNT_RUN_ORDER) == ["A1", "A2"]  # always the tool's order
    for bad in ("", "all", "A9", "P1"):
        with pytest.raises(SystemExit):
            cli.chosen_tiers(bad, tiers.ACCOUNT_RUN_ORDER)
    args = cli.parser().parse_args(["accounts", "--batch", "500"])
    assert args.apply is False and args.ceiling == 0.0 and args.command == "accounts"


class Store:
    """The tool modules open sessions with get_session_factory(): every one gets the test's session."""

    def __init__(self, session) -> None:
        self.session = session

    def __call__(self):
        outer = self

        class Context:
            async def __aenter__(self_c):
                return outer.session

            async def __aexit__(self_c, *exc):
                return None

        return Context()


@pytest.fixture
def tool(db_session, monkeypatch):
    for module in (apply, cli, undo):
        monkeypatch.setattr(module, "get_session_factory", lambda: Store(db_session))

    async def key(session):
        return "KEY"

    monkeypatch.setattr(crustdata_fill, "saved_key", key)
    return db_session


class Crust:
    """An answer for each path; the balance is whatever the test sets."""

    def __init__(self, *, balance: float = 5000.0, companies=None, people: Server | None = None) -> None:
        self.seen: list[httpx.Request] = []
        self.balance, self.companies, self.people = balance, companies, people

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.seen.append(request)
        if request.url.path == "/account/credits":
            return httpx.Response(200, json={"account": {"credits": self.balance}})
        if request.url.path == "/company/enrich":
            body = json.loads(request.content)
            rows = self.companies(body["domains"]) if callable(self.companies) else [answer(d, RETOOL) for d in body["domains"]]
            return httpx.Response(200, json=rows, headers={"x-credits-used": str(2 * sum(1 for r in rows if r["matches"]))})
        return self.people(request)

    def factory(self):
        return lambda key: CrustdataClient(key, transport=httpx.MockTransport(self), sleep=_nap)

    def paths(self) -> list[str]:
        return [r.url.path for r in self.seen if r.url.path != "/account/credits"]


async def _nap(seconds: float) -> None:
    return None


async def _accounts(session):
    boss = await make_user(session, role="ceo", email="boss@beacon.test")
    live_co = await make_account(session, name="Retool", domain="retool.com", employee_count=None, industry="Typed by a rep")
    await make_deal(session, live_co, stage="qualified_lead")
    unmatched = await make_account(session, name="Nobody", domain="nobody.example")
    partner = await make_account(session, name="Partner Co", domain="partnerco.example")
    await session.execute(text("INSERT INTO company_workspace (id, company_id, workspace, created_at, updated_at) VALUES (gen_random_uuid(), :c, 'partner', now(), now())"), {"c": partner})
    await make_deal(session, partner, stage="partner_discovery")
    await session.commit()
    return boss, live_co, unmatched, partner


def answers(domains):
    return [answer(d, RETOOL if d in ("retool.com", "partnerco.example") else None) for d in domains]


async def _plan(tool):
    planned, skipped = await cli.account_plan(False)
    return planned, skipped


async def test_the_dry_run_reads_the_real_tables_and_changes_nothing(tool, tmp_path):
    boss, live_co, unmatched, partner = await _accounts(tool)
    planned, skipped = await _plan(tool)
    assert {f.domain for f in planned["A2"]} == {"retool.com", "partnerco.example"} and {f.domain for f in planned["A4"]} >= {"nobody.example"}
    assert [f.partner for f in planned["A2"] if f.domain == "partnerco.example"] == [True]
    out = tmp_path / "plan.csv"
    rows = cli.print_plan("accounts", planned, skipped, lambda _r: tiers.ACCOUNT_PRICE)
    cli.write_csv(str(out), {"A": planned})
    table = list(csv.DictReader(out.open()))
    assert {"phase", "track", "tier", "id", "name_or_domain", "asks", "worst_case_credits", "workspace", "motion"} == set(table[0]) and any(r["workspace"] == "partner" for r in table)
    assert {r["phase"] for r in table if r["tier"] == "A2"} == {"1"} and all(r["track"] == "A" for r in table)
    assert next(r for r in rows if r["tier"] == "A2")["credits_worst_case"] == 4.0
    assert (await tool.get(AccountRecord, live_co)).employee_count is None  # a plan writes nothing


async def test_apply_writes_data_a_motion_signals_and_marks_the_unmatched_and_resumes_from_the_journal(tool, tmp_path):
    boss, live_co, unmatched, partner = await _accounts(tool)
    planned, _ = await _plan(tool)
    crust = Crust(companies=answers)
    path = str(tmp_path / "j.jsonl")
    code = await apply.apply_accounts(planned, ["A2", "A4"], size=25, ceiling=100, started_by="boss@beacon.test", path=path, make_client=crust.factory())
    assert code == 0 and crust.paths().count("/company/enrich") == 2  # one request a tier
    retool = await tool.get(AccountRecord, live_co, populate_existing=True)
    assert retool.industry == "Typed by a rep" and retool.employee_count == 416 and retool.funding_stage == "Series C"  # a rep's value stays, blanks fill
    assert retool.arr_estimate == Decimal("35000000") and retool.motion == "M2"  # 416 employees: M2; set because it had none
    other = await tool.get(AccountRecord, partner, populate_existing=True)
    assert other.employee_count == 416 and not (other.motion or "")  # a partner account gets its data and no Sales motion
    nobody = await tool.get(AccountRecord, unmatched, populate_existing=True)
    assert nobody.enrichment_sources["crustdata"]["matched"] is False and nobody.enrichment_sources["crustdata"]["fetched_at"]
    kinds = {s.type for s in (await tool.scalars(select(IntentSignalRecord).where(IntentSignalRecord.source == "crustdata", IntentSignalRecord.domain == "retool.com"))).all()}
    assert {"hiring", "headcount_decline"} <= kinds and all(not s.is_trigger for s in (await tool.scalars(select(IntentSignalRecord).where(IntentSignalRecord.source == "crustdata"))).all())
    events = journal.read(path)
    assert [e["event"] for e in events if e["event"] != "unit"] == ["start", "batch", "batch", "done"] and journal.done_ids(path) >= {str(live_co), str(unmatched), str(partner)}
    # Same journal: nothing is asked again. A fresh journal: the 30-day rule skips them.
    again = Crust(companies=answers)
    await apply.apply_accounts(planned, ["A2", "A4"], size=25, ceiling=100, started_by="boss@beacon.test", path=path, make_client=again.factory())
    assert again.paths() == []
    replanned, skipped = await cli.account_plan(False)
    assert sum(len(v) for v in replanned.values()) == 0 and sum(skipped.values()) == 3


async def test_the_ceiling_and_the_live_balance_stop_a_batch_before_it_is_sent(tool, tmp_path):
    await _accounts(tool)
    planned, _ = await _plan(tool)
    broke = Crust(companies=answers, balance=3.0)
    assert await apply.apply_accounts(planned, ["A2"], size=25, ceiling=100, started_by="boss@beacon.test", path=str(tmp_path / "b.jsonl"), make_client=broke.factory()) == 0
    assert broke.paths() == [] and "balance is 3" in [e for e in journal.read(str(tmp_path / "b.jsonl")) if e["event"] == "stopped"][0]["why"]
    capped = Crust(companies=answers)
    assert await apply.apply_accounts(planned, ["A2"], size=25, ceiling=3, started_by="boss@beacon.test", path=str(tmp_path / "c.jsonl"), make_client=capped.factory()) == 0
    assert capped.paths() == [] and "ceiling would be passed" in [e for e in journal.read(str(tmp_path / "c.jsonl")) if e["event"] == "stopped"][0]["why"]


async def test_the_undo_puts_back_account_values_a_crustdata_run_wrote_removes_its_signals_and_leaves_a_persons_change(tool, tmp_path):
    boss, live_co, unmatched, partner = await _accounts(tool)
    planned, _ = await _plan(tool)
    path = str(tmp_path / "j.jsonl")
    await apply.apply_accounts(planned, ["A2"], size=25, ceiling=100, started_by="boss@beacon.test", path=path, make_client=Crust(companies=answers).factory())
    mine = await tool.get(AccountRecord, partner, populate_existing=True)
    mine.headquarters = "Typed afterwards"
    await tool.commit()
    from gtm.modules.accounts import service as accounts

    accounts.mark_provenance(mine, ["headquarters"], "manual")
    await tool.commit()
    dry = await undo.run(path, apply_it=False)
    assert any(str(live_co) in line and "would put back" in line and "motion" in line for line in dry)
    await undo.run(path, apply_it=True)
    retool = await tool.get(AccountRecord, live_co, populate_existing=True)
    assert retool.employee_count is None and not (retool.motion or "") and retool.industry == "Typed by a rep"
    assert (await tool.get(AccountRecord, partner, populate_existing=True)).headquarters == "Typed afterwards"
    assert (await tool.scalars(select(IntentSignalRecord).where(IntentSignalRecord.source == "crustdata", IntentSignalRecord.domain == "retool.com"))).all() == []


async def _people(tool):
    boss = await make_user(tool, role="ceo", email="boss@beacon.test")
    co = await make_account(tool, name="Acme", domain="acme.com")
    rep = await make_user(tool, role="ae")
    await tool.execute(text("UPDATE companies SET assigned_to_id = :r WHERE id = :c"), {"r": rep, "c": co})
    ada = await make_prospect(tool, co, first_name="Ada", last_name="Lovelace", email=None, linkedin_url=URL, phone=None, assigned_to_id=rep, do_not_contact=False, prospect_status="ready")
    grace = await make_prospect(tool, co, first_name="Grace", last_name="Hopper", email=None, linkedin_url=None, phone="+14155550101", assigned_to_id=rep, do_not_contact=False, prospect_status="ready")
    await tool.commit()
    return boss, co, ada, grace


def people_server() -> Server:
    grace_profile = {**PROFILE, "crustdata_person_id": 9, "basic_profile": {"name": "Grace Hopper", "first_name": "Grace", "last_name": "Hopper"}, "social_handles": {"professional_network_identifier": {"profile_url": "https://www.linkedin.com/in/grace-hopper"}}}
    return Server(profiles=[grace_profile], contact=lambda body: [{"matched_on": u, "match_type": "professional_network_profile_url", "matches": [{"confidence_score": 1.0, "person_data": {"contact": {"business_emails": [{"email": f"{u.rsplit('/', 1)[1].split('-')[0]}@acme.com", "status": "deliverable"}], "phone_numbers": ["+1 415-555-0111"]}}}]} for u in body["professional_network_profile_urls"]])


async def test_people_are_asked_a_batch_a_request_their_missing_fields_are_filled_and_an_undo_puts_them_back(tool, tmp_path):
    boss, co, ada, grace = await _people(tool)
    planned, skipped = await cli.people_plan(False, False)
    assert {f.id for f, _ in planned["P3"]} == {ada, grace} and dict((f.id, w) for f, w in planned["P3"])[ada] == {"email", "phone"}  # Ada has a LinkedIn address; Grace has a phone
    server = people_server()
    crust = Crust(people=server)
    path = str(tmp_path / "p.jsonl")
    code, spent = await apply.apply_people(planned["P3"], "P3", size=25, ceiling=50, started_by="boss@beacon.test", path=path, pause=0, make_client=crust.factory())
    assert code == 0
    assert crust.paths().count("/person/contact/enrich") == 1 or crust.paths().count("/person/contact/enrich") == 2  # Ada's addresses in one request; Grace is found by search first
    a, g = await tool.get(ProspectRecord, ada, populate_existing=True), await tool.get(ProspectRecord, grace, populate_existing=True)
    assert a.email == "ada@acme.com" and a.phone and g.email == "grace@acme.com" and g.linkedin_url == "https://www.linkedin.com/in/grace-hopper" and g.phone == "+14155550101"  # Grace's own phone stays
    units = [e for e in journal.read(path) if e["event"] == "unit"]
    assert len(units) == 2 and all(e["prior"]["email"] is None for e in units) and spent > 0
    # asked once: an immediate second plan leaves both out.
    again, skipped_now = await cli.people_plan(False, False)
    assert all(not rows for rows in again.values())
    await undo.run(path, apply_it=True)
    assert (await tool.get(ProspectRecord, ada, populate_existing=True)).email is None


async def test_a_run_of_strangers_stops_at_the_mismatch_rule_and_a_402_stops_at_once(tool, tmp_path):
    boss = await make_user(tool, role="ceo", email="boss@beacon.test")
    co = await make_account(tool, name="Acme", domain="acme.com")
    rep = await make_user(tool, role="ae")
    ids = [await make_prospect(tool, co, first_name="Zed", last_name=f"Person{i}", email=None, linkedin_url=None, phone="+14155550100", assigned_to_id=rep, do_not_contact=False, prospect_status="ready") for i in range(6)]
    await tool.commit()
    planned, _ = await cli.people_plan(False, False)
    stranger = Server(profiles=[PROFILE])  # every search returns Ada Lovelace
    code, _ = await apply.apply_people(planned["P4"] + planned["P3"], "P3", size=25, ceiling=50, started_by="boss@beacon.test", path=str(tmp_path / "m.jsonl"), pause=0, make_client=Crust(people=stranger).factory())
    stopped = [e for e in journal.read(str(tmp_path / "m.jsonl")) if e["event"] == "stopped"]
    assert code == 1 and stopped and "different person" in stopped[0]["why"]
    assert [(await tool.get(ProspectRecord, i)).email for i in ids] == [None] * 6  # nothing from a stranger is written

    def broke(request: httpx.Request) -> httpx.Response:
        return httpx.Response(402, json={"error": {"type": "insufficient_credits", "message": "x"}})

    fresh = await make_prospect(tool, co, first_name="Yan", last_name="Wu", email=None, linkedin_url=None, phone="+14155550100", assigned_to_id=rep, do_not_contact=False, prospect_status="ready")
    await tool.commit()
    again, _ = await cli.people_plan(False, False)
    mine = [(f, w) for f, w in again["P3"] + again["P4"] if f.id == fresh]
    code, _ = await apply.apply_people(mine, "P3", size=25, ceiling=50, started_by="boss@beacon.test", path=str(tmp_path / "q.jsonl"), pause=0, make_client=Crust(people=broke).factory())
    assert code == 1 and "out of credits" in [e for e in journal.read(str(tmp_path / "q.jsonl")) if e["event"] == "stopped"][0]["why"]
    assert fresh not in {uuid.UUID(i) for i in journal.done_ids(str(tmp_path / "q.jsonl"))}  # an errored person is asked again on a resume
