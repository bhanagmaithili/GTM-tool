"""Track F (find people), the personas it searches with, the per-endpoint buckets and shared ledger, and run-all's three phases with their gate. Crustdata is a MockTransport; nothing is live.
Clocks are injected fakes, so no test waits or depends on the UTC or IST day."""
from __future__ import annotations

import asyncio
import json
from datetime import datetime, timedelta

import httpx
import pytest
from sqlalchemy import select, text

from gtm.integrations.crustdata import CrustdataClient
from gtm.modules.accounts.models import AccountRecord
from gtm.modules.enrichment import crustdata_personas as personas
from gtm.modules.prospecting.crustdata_people import facts_from_crustdata
from gtm.modules.prospects.models import ProspectRecord
from gtm.tools import crustdata_find as find
from gtm.tools import crustdata_journal as journal
from gtm.tools import crustdata_runall as runall
from gtm.tools import crustdata_tiers as tiers
from gtm.tools import undo_crustdata_backfill as undo
from gtm.tools.crustdata_limits import Buckets, Ledger
from tests.gtm.factories import make_account, make_deal, make_prospect, make_user
from gtm.tools import crustdata_backfill as cli
from tests.gtm.test_gtm_crustdata_backfill import A, Crust, tool  # noqa: F401  (the `tool` fixture)

NOW = datetime(2026, 11, 24, 10, 0)


def profile(pid: int, name: str, slug: str, title: str = "COO") -> dict:
    first, _, last = name.partition(" ")
    return {"crustdata_person_id": pid, "basic_profile": {"name": name, "first_name": first, "last_name": last}, "experience": {"employment_details": {"current": [{"title": title}]}},
            "social_handles": {"professional_network_identifier": {"profile_url": f"https://www.linkedin.com/in/{slug}"}}}


def test_the_titles_are_the_accounts_research_personas_else_its_motions_defaults():
    assert personas.titles_for(["Chief Revenue Officer", " chief  revenue officer ", "VP Sales"], "M1") == (["Chief Revenue Officer", "VP Sales"], "the account's research")
    titles, whence = personas.titles_for(None, "M4")
    assert "VP Customer Support" in titles and whence == "the default titles for M4"
    assert personas.titles_for([], None)[1] == "the default titles for M2" and personas.titles_for("Head of Delivery", "M3")[0] == ["Head of Delivery"]
    assert personas.titles_for(["x"] * 3 + [f"t{i}" for i in range(20)], "M1")[0].__len__() == personas.MAX_TITLES
    assert all(personas.DEFAULT_TITLES[m] for m in ("M1", "M2", "M3", "M4", "M5"))


def test_track_f_takes_accounts_with_three_or_fewer_prospects_not_dnc_in_the_account_order_and_asks_up_to_five():
    now = NOW
    accounts = [A(name="none", prospects=0, assigned=True), A(name="three", prospects=3, active_sequence=True), A(name="four", prospects=4, assigned=True), A(name="dnc", prospects=0, account_status="dnd"),
                A(name="nofit", prospects=1, account_status="not_a_fit"), A(name="asked", prospects=0, found_at=(now - timedelta(days=5)).isoformat() + "Z"), A(name="five", prospects=5)]
    planned = tiers.plan_find(accounts, now)
    names = {t: [f.name for f in rows] for t, rows in planned.items()}
    assert names == {"A1": ["three"], "A2": [], "A3": ["none"], "A4": [], "A5": ["nofit"]}  # 'asked' was looked up 5 days ago; dnc and the fuller accounts are out
    assert [tiers.find_slots(f) for f in (accounts[0], accounts[1], accounts[2])] == [5, 2, 1] and tiers.find_search_limit(accounts[0]) == 10
    assert tiers.find_cost(accounts[0]) == pytest.approx(10 * 0.43 + 5 * 2.0) and tiers.find_cost(accounts[0], with_email=False) == pytest.approx(10 * 0.43 + 5 * 1.0)  # 10 search results at 0.43 (0.03 + the company filter 0.1 + name, title and URL groups 0.1 each), then person enrich 1 (+1 for the contact field) for each of 5 kept
    assert [f.name for f in tiers.plan_find(accounts, now, force=True)["A4"]] == ["asked"]


def test_candidates_already_at_the_account_or_repeated_are_dropped_and_the_slots_cap_the_rest():
    people = [facts_from_crustdata(p) for p in (profile(1, "Ada Lovelace", "ada"), profile(2, "Grace Hopper", "grace-h"), profile(3, "Grace Hopper", "grace-hopper-2"), profile(4, "Alan Turing", "alan"), profile(5, "Edsger Dijkstra", "edsger"))]
    kept = find.keep_new(people, ["https://www.linkedin.com/in/ADA/"], set(), {"alan turing"}, 2)
    assert [p.first_name for p in kept] == ["Grace", "Edsger"]  # Ada: same LinkedIn address; Alan: same name; the second Grace repeats the first; two slots


async def test_buckets_give_each_endpoint_its_own_limit_and_the_account_one_global_cap():
    clock = {"t": 0.0}
    slept: list[float] = []

    async def sleep(seconds: float) -> None:
        slept.append(seconds)
        clock["t"] += seconds

    buckets = Buckets({"/person/search": 2, "/company/enrich": 3}, global_rpm=4, clock=lambda: clock["t"], sleep=sleep)
    await buckets.acquire("/person/search")
    await buckets.acquire("/person/search")
    await buckets.acquire("/company/enrich")  # its own endpoint: no wait
    assert slept == []
    await buckets.acquire("/company/enrich")  # the 4th request in the minute is still inside the global cap of 4
    assert slept == []
    await buckets.acquire("/person/search")  # a third on a 2-a-minute endpoint (and a 5th overall): waits for the window to open
    assert slept and slept[0] == pytest.approx(60.0) and clock["t"] >= 60.0


def test_limits_come_from_the_accounts_endpoints_and_adapt_to_the_rate_limit_headers():
    body = {"endpoints": [{"path": "/person/search", "status": "enabled", "effective_rate_limit_rpm": 30}, {"path": "/person/identify", "status": "disabled", "effective_rate_limit_rpm": 5}, {"path": "/x", "status": "enabled", "effective_rate_limit_rpm": "bad"}]}
    clock = {"t": 100.0}
    buckets = Buckets.from_endpoints(body, clock=lambda: clock["t"])
    assert buckets.limits == {"/person/search": 30}
    buckets.observe("/person/search", httpx.Headers({"x-ratelimit-limit": "5", "x-ratelimit-remaining": "0", "x-ratelimit-reset": "12"}))
    assert buckets.limits["/person/search"] == 5 and buckets._until["/person/search"] == 112.0
    buckets.observe("/person/search", httpx.Headers({"x-ratelimit-limit": "garbage"}))  # unreadable headers change nothing
    assert buckets.limits["/person/search"] == 5


async def test_the_client_waits_its_turn_and_shows_every_answers_headers_to_the_buckets():
    seen: list[str] = []
    heard: list[tuple[str, str | None]] = []

    async def throttle(path: str) -> None:
        seen.append(path)

    client = CrustdataClient("KEY", transport=httpx.MockTransport(lambda r: httpx.Response(200, json={"account": {"credits": 1}}, headers={"x-ratelimit-limit": "15"})), throttle=throttle, observe=lambda p, h: heard.append((p, h.get("x-ratelimit-limit"))))
    await client.balance()
    assert seen == ["/account/credits"] and heard == [("/account/credits", "15")]


def test_the_ledger_is_one_ceiling_for_every_track_and_a_402_halts_them_all():
    ledger = Ledger(100)
    assert ledger.reserve(60) is None and "shared ceiling" in (ledger.reserve(50) or "")  # a second track's batch can't squeeze past the first's held credits
    ledger.settle(60, 20)
    assert ledger.spent == 20 and ledger.reserved == 0 and ledger.reserve(80) is None
    ledger.halt("out of credits")
    assert ledger.reserve(1) == "out of credits"


async def test_run_all_runs_the_tracks_of_a_phase_together_gates_the_next_phase_and_never_skips_a_failure_silently(tmp_path):
    order: list[str] = []
    gate = asyncio.Event()

    async def runner(phase: int, track: str, tiers_: list[str], path: str) -> int:
        order.append(f"start {phase}{track}")
        if (phase, track) == (1, "A"):
            await gate.wait()  # A is held until P has started: the two run at the same time
        if (phase, track) == (1, "P"):
            assert "start 1A" in order
            gate.set()
        order.append(f"end {phase}{track}")
        return 0

    ledger = Ledger(100)
    assert await runall.run_all(runner, [1, 2, 3], journal_dir=str(tmp_path), ledger=ledger) == 0
    assert order.index("start 1A") < order.index("end 1P") and order.index("end 1A") < order.index("start 2F") and order.index("end 2F") < order.index("start 3A") and "start 3P" in order
    assert [e["event"] for e in journal.read(str(tmp_path / "run-all.jsonl"))].count("phase_end") == 3

    async def failing(phase: int, track: str, tiers_: list[str], path: str) -> int:
        order.append(f"fail-run {phase}{track}")
        return 1 if (phase, track) == (1, "P") else 0

    order.clear()
    assert await runall.run_all(failing, [1, 2, 3], journal_dir=str(tmp_path / "f"), ledger=Ledger(100)) == 1
    assert "fail-run 2F" not in order and any(e["event"] == "stopped" and "NOT started" in e["why"] for e in journal.read(str(tmp_path / "f" / "run-all.jsonl")))
    order.clear()
    assert await runall.run_all(failing, [1, 2, 3], journal_dir=str(tmp_path / "g"), ledger=Ledger(100), go_on_after_stop=True) == 0 and "fail-run 3A" in order  # only on the operator's explicit word
    halted = Ledger(100)

    async def broke(phase: int, track: str, tiers_: list[str], path: str) -> int:
        halted.halt("the account is out of credits")
        return 0

    assert await runall.run_all(broke, [1, 2], journal_dir=str(tmp_path / "h"), ledger=halted) == 1
    assert runall.phase_of("A", "A5") == 3 and runall.phase_of("A", "A4") == 1 and runall.phase_of("P", "T") == 1 and runall.phase_of("P", "P6") == 3 and runall.phase_of("F", "A1") == 2
    for bad in ("", "all", "0", "1,4"):
        with pytest.raises(SystemExit):
            runall.parse_phases(bad)
    assert runall.parse_phases("3, 1") == [1, 3]


async def _find_setup(tool):  # noqa: F811
    boss = await make_user(tool, role="ceo", email="boss@beacon.test")
    rep = await make_user(tool, role="ae")
    co = await make_account(tool, name="Retool", domain="retool.com")
    await tool.execute(text("UPDATE companies SET assigned_to_id = :r, motion = 'M1' WHERE id = :c"), {"r": rep, "c": co})
    await make_deal(tool, co, stage="qualified_lead")
    await make_prospect(tool, co, first_name="Ada", last_name="Lovelace", email="ada@retool.com", linkedin_url="https://www.linkedin.com/in/ada")
    await tool.commit()
    return boss, rep, co


def people_answers(request: httpx.Request) -> httpx.Response:
    path = request.url.path
    if path == "/person/search":
        found = [profile(1, "Ada Lovelace", "ada"), profile(2, "Grace Hopper", "grace-hopper"), profile(3, "Alan Turing", "alan-turing", "Chief Customer Officer")]
        return httpx.Response(200, json={"profiles": found, "next_cursor": None, "total_count": 3}, headers={"x-credits-used": "0.69"})
    urls = json.loads(request.content)["professional_network_profile_urls"]
    rows = [{"matched_on": u, "match_type": "professional_network_profile_url", "match_status": "matched", "matches": [{"confidence_score": 1.0, "person_data": {
        "basic_profile": {"name": "X", "current_title": "Chief Operating Officer"}, "experience": {"employment_details": {"current": [{"title": "Chief Operating Officer", "seniority_level": "CXO"}]}}, "social_handles": {"professional_network_identifier": {"profile_url": u}},
        "contact": {"business_emails": [{"email": f"{u.rsplit('/', 1)[1].split('-')[0]}@retool.com", "status": "deliverable"}], "phone_numbers": []}}}]} for u in urls]
    return httpx.Response(200, json=rows, headers={"x-credits-used": str(len(urls))})


async def test_find_creates_prospects_through_the_existing_path_enriched_in_the_same_pass_with_no_email_or_phone(tool, tmp_path):  # noqa: F811 - the `tool` fixture comes from test_gtm_crustdata_backfill
    boss, rep, co = await _find_setup(tool)
    _, _, planned = await cli.account_plans(False)
    assert [f.domain for f in planned["A2"]] == ["retool.com"] and planned["A2"][0].prospects == 1
    crust = Crust(people=people_answers)
    path = str(tmp_path / "f.jsonl")
    code = await find.apply_find(planned, ["A2"], size=25, ceiling=100, started_by="boss@beacon.test", path=path, make_client=crust.factory())
    assert code == 0
    search = json.loads(next(r for r in crust.seen if r.url.path == "/person/search").content)
    conditions = search["filters"]["conditions"]
    assert conditions[0] == {"field": "experience.employment_details.current.company_website_domain", "type": "=", "value": "retool.com"}
    assert {c["value"] for c in conditions[1]["conditions"]} >= {"Chief Operating Officer", "VP Professional Services"}  # M1's default titles: no research personas here
    assert search["limit"] == 8  # 4 slots left (one prospect already) x 2
    people = (await tool.scalars(select(ProspectRecord).where(ProspectRecord.company_id == co, ProspectRecord.first_name != "Ada"))).all()
    assert sorted(p.first_name for p in people) == ["Alan", "Grace"]  # Ada is already there (same LinkedIn address)
    assert {p.email for p in people} == {"grace@retool.com", "alan@retool.com"} and all(p.email_verified is False and p.assigned_to_id is not None and p.linkedin_url for p in people)  # business emails from person enrich's contact field, unverified
    assert {(p.first_name, p.title) for p in people} == {("Grace", "COO"), ("Alan", "Chief Customer Officer")}  # created from the search result itself: its title is kept
    enrolled = [(await tool.execute(text("SELECT count(*) FROM enrollments WHERE contact_id = :c"), {"c": p.id})).scalar() for p in people]
    assert enrolled == [0, 0]  # no enrollment, nothing sent
    assert crust.paths() == ["/person/search", "/person/enrich"] and json.loads(crust.seen[-1].content)["fields"] == ["basic_profile", "experience", "contact"]  # one enrich for both, with the contact field
    account = await tool.get(AccountRecord, co, populate_existing=True)
    assert account.enrichment_sources["crustdata_find"]["created"] == 2 and account.enrichment_sources["crustdata_find"]["titles_from"].startswith("the default titles for M1")
    log = (await tool.execute(text("SELECT field, outcome, credits FROM enrichment_provider_calls WHERE provider = 'crustdata'"))).all()
    assert log == [("find", "found", 3)]  # 0.69 for the search + 2 for the two enrichments, rounded up
    # Looked up once: the next plan leaves the account out; a resume of the same journal asks nothing.
    _, _, again = await cli.account_plans(False)
    assert all(not rows for rows in again.values()) and journal.done_ids(path) == {str(co)}
    # The undo removes exactly the people that run created, and leaves Ada.
    dry = await undo.run(path, apply_it=False)
    assert sum("would remove" in line for line in dry) == 2
    await undo.run(path, apply_it=True)
    left = (await tool.scalars(select(ProspectRecord.first_name).where(ProspectRecord.company_id == co))).all()
    assert left == ["Ada"]


async def test_a_402_during_find_halts_the_ledger_stamps_nothing_and_the_account_is_asked_again_on_a_resume(tool, tmp_path):  # noqa: F811 - the `tool` fixture comes from test_gtm_crustdata_backfill
    await _find_setup(tool)
    co = (await tool.execute(text("SELECT id FROM companies WHERE domain = 'retool.com'"))).scalar()
    _, _, planned = await cli.account_plans(False)

    def broke(request: httpx.Request) -> httpx.Response:
        return httpx.Response(402, json={"error": {"type": "insufficient_credits", "message": "x"}})

    ledger = Ledger(100)
    code = await find.apply_find(planned, ["A2"], size=25, ceiling=100, started_by="boss@beacon.test", path=str(tmp_path / "q.jsonl"), make_client=Crust(people=broke).factory(), ledger=ledger)
    assert code == 1 and ledger.halted and journal.done_ids(str(tmp_path / "q.jsonl")) == set()
    sources = (await tool.get(AccountRecord, co, populate_existing=True)).enrichment_sources or {}
    assert "crustdata_find" not in sources  # not stamped, so RECHECK doesn't hold it back


def test_research_personas_win_over_the_motions_defaults_in_what_find_searches_with():
    titles, whence = personas.titles_for(["Chief Revenue Officer"], "M1")
    assert titles == ["Chief Revenue Officer"] and whence == "the account's research"


def test_the_shared_ceiling_is_the_live_balance_minus_the_reserve_plus_what_was_spent():
    assert runall.next_ceiling(0, 10200, 510) == 9690 and runall.next_ceiling(1500, 8700, 510) == 9690  # the balance already fell by what was spent: the total ceiling holds
    assert runall.next_ceiling(0, 300, 510) == 0 and runall.next_ceiling(100, 400, 510) == 100  # under the reserve: nothing more may be spent
    assert runall.next_ceiling(0, 10200, 510, explicit=5000) == 5000 and runall.next_ceiling(0, 4000, 200, explicit=5000) == 3800


async def test_the_ceiling_is_refreshed_before_every_phase(tmp_path):
    seen: list[int] = []

    async def before(phase: int) -> None:
        seen.append(phase)

    async def runner(phase: int, track: str, tiers_: list[str], path: str) -> int:
        return 0

    await runall.run_all(runner, [2, 3], journal_dir=str(tmp_path), ledger=Ledger(1), before_phase=before)
    assert seen == [2, 3]


def test_the_ledger_takes_the_real_figure_from_the_live_balance():
    ledger = Ledger(1000)
    ledger.observe_balance(None)  # unreadable: nothing changes
    assert ledger.spent == 0
    ledger.observe_balance(5000)
    ledger.settle(0, 40)  # a track's own (header or estimated) figure
    ledger.observe_balance(4900)  # the balance really fell by 100: tracks side by side, or a call whose answer didn't say its price
    assert ledger.spent == 100
    ledger.observe_balance(4950)  # a refresh of credits never gives spend back
    assert ledger.spent == 100


async def test_find_with_no_email_buys_no_person_enrich_for_a_result_that_already_has_a_title(tool, tmp_path):  # noqa: F811
    await _find_setup(tool)
    _, _, planned = await cli.account_plans(False)
    complete = {"experience": {"employment_details": {"current": [{"title": "Chief Operating Officer", "seniority_level": "CXO"}]}}}

    def answers(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/person/search"  # nothing else is asked
        found = [{**profile(2, "Grace Hopper", "grace-hopper"), **complete}, {**profile(3, "Alan Turing", "alan-turing"), **complete}]
        return httpx.Response(200, json={"profiles": found, "next_cursor": None, "total_count": 2}, headers={"x-credits-used": "0.46"})

    crust = Crust(people=answers)
    code = await find.apply_find(planned, ["A2"], size=25, ceiling=100, started_by="boss@beacon.test", path=str(tmp_path / "c.jsonl"), make_client=crust.factory(), with_email=False)
    assert code == 0 and crust.paths() == ["/person/search"]  # --no-email: nothing is bought for a result that has what is needed
    made = (await tool.execute(text("SELECT first_name, title, seniority FROM contacts WHERE first_name IN ('Grace', 'Alan') ORDER BY first_name"))).all()
    assert made == [("Alan", "Chief Operating Officer", "c_suite"), ("Grace", "Chief Operating Officer", "c_suite")]
    log = (await tool.execute(text("SELECT credits FROM enrichment_provider_calls WHERE provider = 'crustdata' AND field = 'find'"))).scalar()
    assert log == 1  # 0.46 rounded up


def test_company_news_becomes_a_recent_news_signal_only_when_it_is_recent():
    from gtm.modules.intent import crustdata_signals as signals
    from gtm.modules.prospecting.crustdata_company import facts_from_company

    data = {"news": {"articles": [{"title": "Acme raises a round", "url": "https://n.example/1", "published_at": "2026-11-10T08:00:00Z"}, {"title": "Old story", "published_at": "2025-01-01"}, {"headline": "No date"}]}}
    raw = facts_from_company(data).raw
    assert [n["title"] for n in raw["news"]] == ["Acme raises a round", "Old story", "No date"] and raw["news"][0]["date"] == "2026-11-10"
    found = signals.candidates(raw, datetime(2026, 11, 24).date())
    assert [(k, d) for k, _p, _s, d in found if k == "news"] == [("news", "1 recent news item: Acme raises a round")]
    assert not [k for k, *_ in signals.candidates(raw, datetime(2027, 6, 1).date()) if k == "news"]


async def test_person_enrich_is_bought_only_for_a_found_person_whose_result_has_no_title(tool, tmp_path):  # noqa: F811
    await _find_setup(tool)
    _, _, planned = await cli.account_plans(False)
    seen_urls: list[list[str]] = []

    def answers(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/person/search":
            found = [{**profile(2, "Grace Hopper", "grace-hopper"), "experience": {}}, profile(3, "Alan Turing", "alan-turing", "Chief Customer Officer")]  # Grace's result has no title
            return httpx.Response(200, json={"profiles": found, "next_cursor": None, "total_count": 2}, headers={"x-credits-used": "0.46"})
        seen_urls.append(json.loads(request.content)["professional_network_profile_urls"])
        return people_answers(request)

    code = await find.apply_find(planned, ["A2"], size=25, ceiling=100, started_by="boss@beacon.test", path=str(tmp_path / "t.jsonl"), make_client=Crust(people=answers).factory(), with_email=False)
    assert code == 0 and seen_urls == [["https://www.linkedin.com/in/grace-hopper"]]  # one enrich, for her alone
    made = dict((await tool.execute(text("SELECT first_name, title FROM contacts WHERE first_name IN ('Grace', 'Alan')"))).all())
    assert made == {"Grace": "Chief Operating Officer", "Alan": "Chief Customer Officer"}
