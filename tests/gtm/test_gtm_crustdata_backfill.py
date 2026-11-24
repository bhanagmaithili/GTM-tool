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
from gtm.tools import crustdata_apply as apply
from gtm.tools import crustdata_backfill as cli
from gtm.tools import crustdata_journal as journal
from gtm.tools import crustdata_tiers as tiers
from gtm.tools import undo_crustdata_backfill as undo
from tests.gtm.factories import make_account, make_deal, make_prospect, make_user
from tests.gtm.test_gtm_crustdata_company import RETOOL, answer
from tests.gtm.test_gtm_crustdata_people import Server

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
    base = dict(id=uuid.uuid4(), company_id=uuid.uuid4(), name="Ada", email=None, email_status="unknown", phone=None, phone_status=None, linkedin_url=None, title=None, seniority=None, do_not_contact=False,
                active_sequence=False, owned=False, account_open_deal=False, account_not_a_fit=False)
    return tiers.PersonFacts(**{**base, **kw})


COMPLETE = dict(linkedin_url="https://www.linkedin.com/in/x", title="VP", seniority="vp", email="x@acme.com")


def test_gap_fill_sends_only_people_missing_a_linkedin_address_a_title_or_a_business_email():
    assert P().gaps() == {"linkedin_url", "title", "email"} and P(**COMPLETE).gaps() == set()
    assert P(**{**COMPLETE, "title": "  "}).gaps() == {"title"} and P(**{**COMPLETE, "linkedin_url": None}).gaps() == {"linkedin_url"}
    assert P(**{**COMPLETE, "email": None}).gaps() == {"email"} and P(**{**COMPLETE, "email_status": "bounced"}).gaps() == {"email"}  # a bounced address is a gap too
    assert P(**{**COMPLETE, "email": None}).gaps(with_email=False) == set()  # --no-email
    assert P(**{**COMPLETE, "seniority": None, "phone": None}).gaps() == set()  # neither seniority nor a phone is a reason to ask
    planned, _ = tiers.plan_people([P(**COMPLETE, owned=True), P(**{**COMPLETE, "email": None}, owned=True)], force=False)
    assert [f.email for f, _ in planned["P3"]] == [None]  # the complete one is not listed; the one lacking only an email is (2 credits)
    assert all(not rows for rows in tiers.plan_people([P(**{**COMPLETE, "email": None}, owned=True)], force=False, with_email=False)[0].values())


def test_a_person_lands_in_the_first_tier_and_t_holds_the_apollo_nones_for_an_address_or_an_email_that_would_have_waited_for_p6():
    assert [tiers.person_tier(P(**k)) for k in ({"active_sequence": True, "account_open_deal": True}, {"account_open_deal": True, "account_not_a_fit": True}, {"account_not_a_fit": True, "owned": True}, {"do_not_contact": True}, {"owned": True}, {})] == ["P1", "P2", "P6", "P6", "P3", "P4"]
    no_url = P(account_not_a_fit=True, apollo_none={"linkedin_url"})
    covered = P(owned=True, apollo_none={"linkedin_url"})
    no_email = P(account_not_a_fit=True, apollo_none={"email"}, **{**COMPLETE, "email": None})  # Apollo found no email: these run now
    other_none = P(account_not_a_fit=True, apollo_none={"phone"}, **{**COMPLETE, "title": None})  # Apollo's none was for a phone: stays in P6
    planned, skipped = tiers.plan_people([no_url, covered, no_email, other_none, P(**COMPLETE)], force=False)
    assert list(planned) == ["P1", "P2", "P3", "P4", "T", "P6"]
    assert [f.id for f, _ in planned["T"]] == [no_url.id, no_email.id] and [f.id for f, _ in planned["P3"]] == [covered.id] and [f.id for f, _ in planned["P6"]] == [other_none.id]
    assert [f.id for f, _ in tiers.third_source_people([covered, no_url, no_email, other_none])] == [covered.id, no_url.id, no_email.id]  # on its own: the address and email cases, by tier


def test_a_person_asked_of_crustdata_inside_30_days_is_skipped_and_counted():
    asked = P(owned=True, fetched={"profile": True})
    planned, skipped = tiers.plan_people([asked, P(owned=True)], force=False)
    assert skipped["P3"] == 1 and len(planned["P3"]) == 1
    assert len(tiers.plan_people([asked], force=True)[0]["P3"]) == 1


def test_a_persons_worst_case_cost_uses_this_keys_prices():
    assert tiers.PRICES == {"company": 2.0, "technographics": 2.0, "enrich": 1.0, "enrich_contact": 1.0, "identify": 1.0, "search_result": 0.43}
    assert tiers.person_cost(P(linkedin_url="u"), {"title"}) == 1.0 and tiers.person_cost(P(linkedin_url="u"), {"email"}) == 2.0  # person enrich 1; +1 for the contact field
    assert tiers.person_cost(P(), {"linkedin_url", "title", "email"}) == pytest.approx(2.43) and tiers.person_cost(P(email="a@b.c"), {"linkedin_url"}) == pytest.approx(2.43)  # a search (0.43), an identify, an enrich
    assert tiers.account_cost() == 2.5 and tiers.account_cost(technographics=True) == 4.5  # 2 a match with an allowance for a domain that returns several (each billed); technographics needs a grant this key lacks


def test_the_accounts_real_prices_replace_the_defaults_and_are_restored_by_the_caller():
    saved = dict(tiers.PRICES)
    try:
        body = {"endpoints": [{"path": "/company/enrich", "status": "enabled", "base_credits": 2.5, "premium_fields": [{"field": "technographics", "credits": 2.5}, {"field": "social_posts", "credits": 5}]},
                              {"path": "/person/enrich", "status": "enabled", "base_credits": 1, "premium_fields": [{"field": "contact", "credits": 1.5}]}, {"path": "/person/identify", "status": "disabled", "base_credits": 9},
                              {"path": "/person/search", "status": "enabled", "base_credits": 0.03, "premium_filters": [{"field": "experience", "credits": 0.1}],
                               "premium_fields": [{"field": "experience", "credits": 0.1}, {"field": "basic_profile", "credits": 0.1}, {"field": "social_handles", "credits": 0.1}]}]}
        assert tiers.set_prices(body) == {"company": 2.5, "technographics": 2.5, "enrich": 1.0, "enrich_contact": 1.5, "identify": 1.0, "search_result": 0.43}  # a disabled endpoint's price is not taken
    finally:
        tiers.PRICES.update(saved)


def test_the_plan_flags_the_tier_where_the_ceiling_is_crossed():
    rows = [{"phase": 1, "track": "A", "tier": "A1", "count": 1, "credits_worst_case": 400.0}, {"phase": 1, "track": "P", "tier": "P1", "count": 1, "credits_worst_case": 100.0},
            {"phase": 2, "track": "F", "tier": "A1", "count": 1, "credits_worst_case": 300.0}, {"phase": 3, "track": "A", "tier": "A5", "count": 1, "credits_worst_case": 200.0}]
    lines = cli.ceiling_flags(rows, 1000.0)  # the ceiling is 950
    assert "ceiling of 950" in lines[0] and not any("CROSSED" in line for line in lines[1:4]) and "CROSSED" in lines[4] and "A5" in lines[4]
    assert not any("CROSSED" in line for line in cli.ceiling_flags(rows, 2000.0))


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
    await make_deal(session, partner, stage="partner_discovery", workspace="partner")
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
    rows = cli.print_plan("accounts", planned, skipped, lambda _r: tiers.account_cost())
    cli.write_csv(str(out), {"A": planned})
    table = list(csv.DictReader(out.open()))
    assert {"phase", "track", "tier", "id", "name_or_domain", "asks", "worst_case_credits", "workspace", "motion"} == set(table[0]) and any(r["workspace"] == "partner" for r in table)
    assert {r["phase"] for r in table if r["tier"] == "A2"} == {"1"} and all(r["track"] == "A" for r in table)
    assert next(r for r in rows if r["tier"] == "A2")["credits_worst_case"] == 5.0  # two accounts at 2.5 (2 a match, with the multi-match allowance)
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


class Costly(Crust):
    """Charges 7 credits a matched company: far over the 5 an account this run is planned on."""

    def __call__(self, request: httpx.Request) -> httpx.Response:
        reply = super().__call__(request)
        if request.url.path != "/company/enrich":
            return reply
        matched = sum(1 for row in json.loads(reply.content) if row["matches"])
        return httpx.Response(200, json=json.loads(reply.content), headers={"x-credits-used": str(7 * matched)})


async def test_the_first_batch_is_small_the_real_credits_are_journalled_and_a_batch_over_5_an_account_stops_the_run(tool, tmp_path):
    await _accounts(tool)
    planned, _ = await _plan(tool)
    path = str(tmp_path / "g.jsonl")
    code = await apply.apply_accounts(planned, ["A2"], size=25, ceiling=1000, started_by="boss@beacon.test", path=path, make_client=Costly(companies=answers).factory(), first_batch=1)
    batches = [e for e in journal.read(path) if e["event"] == "batch"]
    assert code == 1 and len(batches) == 1 and batches[0]["accounts"] == 1 and batches[0]["per_account"] == 7.0 and batches[0]["credits_reported"] is True  # only the first, small batch went
    assert "7.00 credits an account" in [e for e in journal.read(path) if e["event"] == "stopped"][0]["why"]
    path2 = str(tmp_path / "h.jsonl")
    assert await apply.apply_accounts(planned, ["A2"], size=25, ceiling=1000, started_by="boss@beacon.test", path=path2, make_client=Crust(companies=answers).factory(), first_batch=1) == 0
    assert [e["accounts"] for e in journal.read(path2) if e["event"] == "batch"] == [1, 1]  # the small first batch, then the rest


async def test_a_companys_deals_are_read_on_its_own_side_only(tool):  # noqa: F811
    """Raw SQL isn't scoped by the listener: a partner company counts only its partner-workspace deals, a Sales company only its Sales deals."""
    await make_user(tool, role="ceo", email="boss@beacon.test")
    both = await make_account(tool, name="Both Co", domain="both.example")
    plain = await make_account(tool, name="Plain Co", domain="plain.example")
    await tool.execute(text("INSERT INTO company_workspace (id, company_id, workspace, created_at, updated_at) VALUES (gen_random_uuid(), :c, 'partner', now(), now())"), {"c": both})
    await make_deal(tool, both, stage="qualified_lead", workspace="sales")  # a Sales deal on a partner company: not that company's partner-side deal
    await make_deal(tool, plain, stage="qualified_lead", workspace="partner")  # a partner deal on a Sales-only company: not its Sales-side deal
    await tool.commit()
    async with Store(tool)() as session:
        facts = {f.domain: f for f in await tiers.account_facts(session)}
        people = await make_prospect(tool, both, first_name="Ada", last_name="Lovelace")
        await tool.commit()
        person = next(p for p in await tiers.person_facts(session, NOW) if p.id == people)
    assert facts["both.example"].stages == [] and facts["plain.example"].stages == []
    assert tiers.account_tier(facts["both.example"]) == "A4" and person.account_open_deal is False


async def test_a_refused_or_malformed_domain_is_stamped_and_journalled_and_the_run_goes_on(tool, tmp_path):  # noqa: F811
    boss, live_co, unmatched, partner = await _accounts(tool)
    refused = await make_account(tool, name="Refused Co", domain="refuse.example")
    malformed = await make_account(tool, name="Malformed Co", domain="not a domain")
    await tool.execute(text("UPDATE companies SET assigned_to_id = (SELECT id FROM users LIMIT 1) WHERE id IN (:a, :b)"), {"a": refused, "b": malformed})
    await tool.commit()
    planned, _ = await _plan(tool)
    assert cli.REJECTED["A"] == 1 and "not a domain" not in {f.domain for rows in planned.values() for f in rows}  # counted in the plan, never planned
    assert refused in {f.id for rows in planned.values() for f in rows}

    def answers_with_refusal(domains):
        return answers(domains)

    class Refusing(Crust):
        def __call__(self, request: httpx.Request) -> httpx.Response:
            if request.url.path == "/company/enrich" and "refuse.example" in json.loads(request.content)["domains"]:
                self.seen.append(request)
                return httpx.Response(422, json={"error": {"type": "invalid_request", "message": "bad"}})
            return super().__call__(request)

    path = str(tmp_path / "r.jsonl")
    crust = Refusing(companies=answers_with_refusal)
    order = [t for t in tiers.ACCOUNT_RUN_ORDER if planned[t]]
    code = await apply.apply_accounts(planned, order, size=25, ceiling=1000, started_by="boss@beacon.test", path=path, make_client=crust.factory(), first_batch=25)
    assert code == 0  # one bad domain did not stop the run
    stamp = (await tool.get(AccountRecord, refused, populate_existing=True)).enrichment_sources["crustdata"]
    assert stamp["matched"] is False and stamp["refused"] is True and stamp["reason"] == "Crustdata refused this domain" and stamp["fetched_at"]
    events = journal.read(path)
    assert any(e["event"] == "unit" and e["id"] == str(refused) and e["outcome"] == "refused" for e in events)
    assert any("refuse.example" in e.get("refused", []) for e in events if e["event"] == "batch")
    assert (await tool.get(AccountRecord, live_co, populate_existing=True)).employee_count == 416  # the others in the same tier were written
    again, skipped = await _plan(tool)
    assert refused not in {f.id for rows in again.values() for f in rows}  # RECHECK holds the refused domain back
