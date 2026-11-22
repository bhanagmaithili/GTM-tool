"""Hand B: the AI answers monitor (marketing_plan/audits_in_ai_answers.py) against the Marketing agent's real contract (PHASE2-STUDIO-CONTRACTS-23NOV.md, POINT 1) and BeaconTrack rows shaped like the real aeo_mentions / aeo_tracked_queries
(PHASE2-BEACONTRACK-SHAPES-23NOV.md). The BeaconTrack reader is the real one over a mock transport; the agent's answer is a stand-in shaped like its documented results[]. Nothing is sent, spent or written to BeaconTrack."""
from __future__ import annotations

import json
from datetime import date

import httpx
import pytest
from sqlalchemy import select

from gtm.integrations import beacontrack as bt
from gtm.integrations.beacontrack import BeaconTrack
from gtm.modules.marketing_plan import audits_claims, audits_inputs
from gtm.modules.marketing_plan import audits_in_ai_answers as ai
from gtm.modules.marketing_plan.models import ChannelRecord, MotionRecord
from gtm.modules.tool_sync import beacontrack_spec

TODAY = date(2026, 11, 24)  # a Tuesday: the last finished week is Monday 16 to Sunday 22 Nov
OPENAPI = {"definitions": {"aeo_tracked_queries": {"properties": {"id": {}, "site_id": {}, "query_text": {}, "category": {}, "prompt_type": {}, "priority": {}, "active": {}}},
                           "aeo_mentions": {"properties": {"id": {}, "site_id": {}, "platform": {}, "query": {}, "response_snippet": {}, "sentiment": {}, "cited": {}, "cited_url": {}, "rank": {}, "created_at": {}}}}}
QUERIES = [{"id": f"q{n}", "site_id": "beacon-li", "query_text": t, "category": "General", "prompt_type": "generic", "priority": p, "active": a}
           for n, (t, p, a) in enumerate([("How do I speed up SaaS implementations?", 5, True), ("Best implementation automation tools", 3, True), ("What is an AI implementation agent?", 4, True), ("Retired prompt", 9, False)], start=1)]
FACTS = {"approved_facts": [{"fact_id": "f1", "text": "Beacon is an AI implementation platform."}, {"fact_id": "f2", "text": "Beacon automates configuration work."}]}
COMPETITORS = "Rival Corp (rival.com), Other Inc (https://www.other.io/about), Nameonly"


def _row(n, platform, query, text, cited, url, day):
    return {"id": f"a{n}", "site_id": "beacon-li", "platform": platform, "query": query, "response_snippet": text, "sentiment": "neutral", "cited": cited, "cited_url": url, "rank": None, "created_at": f"2026-11-{day}T09:06:43.251166+00:00"}


ANSWERS = [
    _row(1, "chatgpt", "How do I speed up SaaS implementations?", "Older look.", False, None, 17),
    _row(2, "chatgpt", "How do I speed up SaaS implementations?", "NEWER: use Rival Corp's guide.", False, "https://rival.com/guide", 19),
    _row(3, "claude", "Best implementation automation tools", "Rival Corp and Other Inc.", False, "https://other.io/x", 18),
    _row(4, "google_ai_overview", "What is an AI implementation agent?", "Beacon builds agents.", True, "https://www.beacon.li/", 20),
    _row(5, "claude", "How do I speed up SaaS implementations?", "Beacon named.", True, "https://www.beacon.li/blog", 18),
    _row(6, "chatgpt", "Retired prompt", "Not checked.", False, None, 18),
    _row(7, "perplexity", "Best implementation automation tools", "Not a ticked engine.", False, None, 18),
]


def _client(answers=None, *, seen=None, queries=None):
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.method == "GET"  # read only
        if seen is not None:
            seen.append((request.url.path, request.url.params.multi_items()))
        table = {"/rest/v1/": OPENAPI, "/rest/v1/aeo_tracked_queries": QUERIES if queries is None else queries, "/rest/v1/aeo_mentions": ANSWERS if answers is None else answers}
        return httpx.Response(200, json=table[request.url.path]) if request.url.path in table else httpx.Response(404)

    return BeaconTrack("https://abcd1234.supabase.co", "sb_publishable_x", "aeo_tracked_queries", "aeo_mentions", httpx.AsyncClient(transport=httpx.MockTransport(handler)))


async def _channel(db, competitors=COMPETITORS, engines=("ChatGPT", "Claude", "Google AI Overviews")):
    motion = MotionRecord(key="be-found", letter="A", name="Be found", sort_order=1)
    db.add(motion)
    await db.flush()
    section = {} if competitors is None else {"competitors": competitors, "engines": list(engines)}
    db.add(ChannelRecord(motion_id=motion.id, name=ai.CHANNEL, state="on_track", setup={"sections": {ai.SECTION: section}}))
    await db.commit()


def _connect(monkeypatch, client, facts=FACTS):
    async def client_of(session):
        return client

    async def claims(session, key="claims", run_id=None):
        return facts

    monkeypatch.setattr(beacontrack_spec, "client_of", client_of)
    monkeypatch.setattr(audits_claims, "inputs", claims)


async def test_the_first_call_is_the_agents_contract_and_only_that(db_session, monkeypatch):
    seen: list = []
    _connect(monkeypatch, _client(seen=seen))
    await _channel(db_session)
    data, skip = await audits_inputs.build(db_session, "ai_answers")  # the seam audits_run uses finds this module by its key
    assert skip is None
    assert set(data) == {"run_date", "items", "beacon_domains", "approved_facts", "tracked_vendors"}  # no run_id, engines, prompts, competitors, callback
    assert data["run_date"] == date.today().isoformat() and data["beacon_domains"] == ["beacon.li"] and data["tracked_vendors"] == ["Rival Corp", "Other Inc", "Nameonly"]
    assert data["approved_facts"] == ["Beacon is an AI implementation platform.", "Beacon automates configuration work."]
    assert 0 < len(data["items"]) <= 2
    for item in data["items"]:
        assert set(item) == {"question_id", "question", "engine", "answer_text", "cited_urls", "previous"} and item["previous"] is None and item["engine"] in ("chatgpt", "claude", "google_aio")
        assert item["question_id"] in {q["id"] for q in QUERIES} and len(item["answer_text"]) <= 6000 and isinstance(item["cited_urls"], list)
    assert all(path in ("/rest/v1/", "/rest/v1/aeo_mentions", "/rest/v1/aeo_tracked_queries") for path, _ in seen)  # only the two named tables are read


async def test_only_answers_that_did_not_cite_beacon_are_sent_best_priority_first_and_in_calls_of_two(db_session, monkeypatch):
    _connect(monkeypatch, _client())
    await _channel(db_session)
    built, skip, notes = await ai.plan(db_session, TODAY)
    assert skip is None and built.available == 4 and built.candidates == 2  # chatgpt+speed and claude+tools did not cite Beacon; claude+speed and google+agent did; the retired prompt and perplexity are out
    assert [(i["question"], i["engine"]) for i in built.items] == [("How do I speed up SaaS implementations?", "chatgpt"), ("Best implementation automation tools", "claude")]  # priority 5 before 3
    first = built.items[0]
    assert first["answer_text"] == "NEWER: use Rival Corp's guide." and first["cited_urls"] == ["https://rival.com/guide"] and first["question_id"] == "q1"  # the newest text; the tracked query's id
    assert [len(c) for c in built.chunks] == [2] and built.query_of(0, "run-1")["crm_run_id"] == "run-1" and "run_id" not in built.query_of(0, "run-1") and any("2 of 4" in n for n in notes)


async def test_a_bounded_run_takes_at_most_six_in_three_calls(db_session, monkeypatch):
    queries = [{"id": f"q{n}", "query_text": f"Prompt {n}", "priority": n, "active": True} for n in range(1, 11)]
    answers = [_row(n, "chatgpt", f"Prompt {n}", f"Answer {n}", False, None, 18) for n in range(1, 11)]
    _connect(monkeypatch, _client(answers, queries=queries))
    await _channel(db_session, engines=("ChatGPT",))
    built, skip, _ = await ai.plan(db_session, TODAY)
    assert skip is None and built.available == 10 and len(built.items) == ai.ITEMS_PER_RUN == 6 and [len(c) for c in built.chunks] == [2, 2, 2]
    assert [i["question_id"] for i in built.items] == ["q10", "q9", "q8", "q7", "q6", "q5"]  # best priority first
    assert all(set(built.query_of(n)) == {"run_date", "items", "beacon_domains", "approved_facts", "tracked_vendors"} for n in range(3))


async def test_the_week_asked_for_is_the_last_finished_week_in_a_stable_order(db_session, monkeypatch):
    seen: list = []
    _connect(monkeypatch, _client(seen=seen))
    await _channel(db_session)
    await ai.plan(db_session, TODAY)
    asked = [(k, v) for path, params in seen if path == "/rest/v1/aeo_mentions" for k, v in params if k in ("created_at", "order")]
    assert sorted(v for k, v in asked if k == "created_at") == ["gte.2026-11-16T00:00:00", "lt.2026-11-23T00:00:00"] and ("order", "created_at.asc,id.asc") in asked


async def test_every_refusal_is_the_mocks_exact_line_and_nothing_is_built(db_session, monkeypatch):
    data, skip = await ai.inputs(db_session, None, None)  # the real client_of finds no BeaconTrack row
    assert data == {} and skip == "Monitor not run: BeaconTrack is not connected. Nothing was sent and nothing was spent."
    _connect(monkeypatch, _client())
    assert (await ai.inputs(db_session, None, None))[1] == "Gaps cannot be found: no competitors are set. Add them under AI-answers tracking."  # connected, no channel setup
    await _channel(db_session, competitors="  ,  ")
    assert (await ai.inputs(db_session, None, None))[1] == ai.NO_COMPETITORS
    channel = (await db_session.execute(select(ChannelRecord))).scalar_one()
    channel.setup = {"sections": {ai.SECTION: {"competitors": "Rival Corp (rival.com)"}}}
    await db_session.commit()
    _connect(monkeypatch, _client([]))
    built, skip, _ = await ai.plan(db_session, TODAY)
    assert built is None and skip == "Monitor not run: BeaconTrack returned no answers for the week of 16 Nov. Nothing was spent."
    _connect(monkeypatch, _client([{**ANSWERS[0], "response_snippet": ""}]))
    built, skip, notes = await ai.plan(db_session, TODAY)
    assert built is None and skip == "Needs input: the answer list was empty. The preflight shows what was sent. No paid run was made." and notes
    channel.setup = {"sections": {ai.SECTION: {"competitors": "Nameonly, Other"}}}
    await db_session.commit()
    _connect(monkeypatch, _client())
    assert (await ai.plan(db_session, TODAY))[1] is None  # names alone are enough: BeaconTrack stores no competitor address
    channel.setup = {"sections": {ai.SECTION: {"competitors": "Rival Corp (rival.com)"}}}
    await db_session.commit()
    _connect(monkeypatch, _client(), facts={"approved_facts": []})
    assert (await ai.plan(db_session, TODAY))[1] == "Needs input: approved facts was not provided. The preflight shows what was sent. No paid run was made."
    _connect(monkeypatch, _client([_row(1, "chatgpt", "How do I speed up SaaS implementations?", "Beacon!", True, "https://beacon.li/", 18)]))
    assert (await ai.plan(db_session, TODAY))[1] == ai.NOTHING_TO_CHECK
    assert ai.needs_input("naming rules") == "Needs input: naming rules was not provided. The preflight shows what was sent. No paid run was made."


async def test_the_preview_is_the_same_gate_as_the_run(db_session, monkeypatch):
    _connect(monkeypatch, _client())
    await _channel(db_session)
    data, skip = await ai.inputs(db_session, None, None)
    preview = await ai.dry_run(db_session)
    assert skip is None and preview["refusal"] is None and set(preview["keys"]) == set(data) and preview["items"] == 2 and preview["calls"] == 1 and preview["candidates"] == 2
    assert preview["total_chars"] == len(json.dumps(data, default=str)) and "answer_text" not in json.dumps(preview)  # key names and sizes only, never values
    _connect(monkeypatch, _client([]))
    assert (await ai.dry_run(db_session))["refusal"] == (await ai.inputs(db_session, None, None))[1]


def _result(qid, engine, cited, sources=(), vendors=(), alert=False, opportunity=None):
    return {"question_id": qid, "engine": engine, "beacon_mentioned": cited, "beacon_cited": cited, "beacon_urls": [], "rank": None, "vendors_named": list(vendors), "description_accuracy": "not_applicable", "inaccuracy": None,
            "winning_sources": [{"domain": d, "type": "vendor_blog", "url": f"https://{d}/p"} for d in sources], "change": "first_check", "opportunity": opportunity, "alert": alert}


def test_a_gap_is_beacon_not_cited_and_a_competitor_domain_winning(monkeypatch):
    vendors = ai.competitors_of(COMPETITORS)
    answer = {"status": "ok", "results": [_result("q1", "chatgpt", False, ["www.rival.com", "reddit.com"], ["Rival Corp"], True, "Publish a how-to."), _result("q2", "claude", False, ["reddit.com"], ["Someone"]),
                                          _result("q3", "google_aio", True, ["rival.com"]), _result("q4", "claude", False, [], ["Nameonly"])], "open_questions": ["Is Rival Corp a client?"]}
    out = ai.derive(answer, vendors, {"q1": "How do I speed up SaaS implementations?"})
    by = {f["fingerprint"]: f for f in out["findings"]}
    assert len(out["findings"]) == 2  # q1 (a competitor's domain won) and q4 (a tracked competitor was named); q2 no tracked competitor won or was named; q3 cited Beacon
    gap = by[ai.fingerprint("q1", "chatgpt")]
    assert gap["title"] == "How do I speed up SaaS implementations?" and gap["detail"].splitlines()[0] == "Engine: ChatGPT. Cited instead: Rival Corp." and gap["severity"] == "high" and gap["channel"] == ai.CHANNEL
    assert gap["detail"].splitlines()[1] == "Winning sources: www.rival.com (vendor_blog); reddit.com (vendor_blog)." and gap["detail"].splitlines()[2] == "Publish a how-to." and gap["url"] == "https://www.rival.com/p"
    named = ai.derive({"results": [_result("q9", "claude", False, ["other.io"], ["Nameonly"])]}, vendors)["findings"][0]
    assert named["title"] == "q9" and named["detail"].splitlines()[0] == "Engine: Claude. Cited instead: Other Inc, Nameonly." and named["severity"] == "medium"  # no question text known: the id is the title; the matching names are listed
    by_name = ai.derive({"status": "ok", "results": [{"question_id": "q7", "engine": "chatgpt", "beacon_cited": False, "vendors_named": ["rocketlane"], "winning_sources": []}]}, ai.competitors_of("Rocketlane, Other Inc (other.io)"))
    assert [f["detail"] for f in by_name["findings"]] == ["Engine: ChatGPT. Cited instead: Rocketlane."] and by_name["findings"][0]["fingerprint"] == ai.fingerprint("q7", "chatgpt")  # a competitor named, no winning source, no domain: a gap
    assert ai.derive({"results": [{"question_id": "q7", "engine": "chatgpt", "beacon_cited": True, "vendors_named": ["Rocketlane"]}]}, ai.competitors_of("Rocketlane"))["findings"] == []  # Beacon cited: never a gap
    assert ai.derive({"results": [{"question_id": "q7", "engine": "chatgpt", "beacon_cited": False, "vendors_named": ["Unlisted Co"]}]}, ai.competitors_of("Rocketlane"))["findings"] == []  # not a tracked competitor
    assert ai.fingerprint("q1", "chatgpt") == ai.fingerprint("Q1 ", "ChatGPT") and ai.fingerprint("q1", "chatgpt") != ai.fingerprint("q1", "claude")
    assert out["complete"] is False and out["checked"] == ["q1|ChatGPT", "q2|Claude", "q3|Google AI Overviews", "q4|Claude"] and "4 question and engine pairs: 2 gaps found" in out["summary"] and out["notes"] == ["Is Rival Corp a client?"] and "Is Rival Corp" not in out["summary"]  # the agent's questions are plain notes, not in the summary
    assert "results" not in out and "engines" not in out and "metrics" not in out  # no per-engine numbers from a bounded set
    assert ai.derive({"status": "ok", "results": []}, vendors)["findings"] == []  # nothing returned is a run that looked at nothing: needs_input refuses it (complete false, nothing checked)
    assert ai.derive({"findings": [1]}, vendors) == {"findings": [1]}  # not a results answer: unchanged


async def test_the_callback_hook_turns_a_results_answer_into_findings_with_the_questions_text(db_session, monkeypatch):
    _connect(monkeypatch, _client())
    await _channel(db_session)
    answer = {"status": "ok", "results": [_result("q1", "chatgpt", False, ["rival.com"], ["Rival Corp"])]}
    out = await ai.derive_output(db_session, answer)
    assert out["findings"][0]["title"] == "How do I speed up SaaS implementations?" and out["findings"][0]["fingerprint"] == ai.fingerprint("q1", "chatgpt")
    assert await ai.derive_output(db_session, {"findings": []}) == {"findings": []}
    assert ai.normalise_output(answer) == answer  # the sync hook leaves a results answer alone


def test_an_older_findings_answer_keeps_its_gap_shape():
    out = ai.normalise_output({"summary": "s", "findings": [{"title": "Gap", "detail": "x", "prompt": "P", "engine": "Claude", "cited_instead": ["https://rival.com/g"]}, {"title": "Other", "fingerprint": "keep"}, "odd"]})
    assert out["findings"][0]["detail"].splitlines()[0] == "Engine: Claude. Cited instead: https://rival.com/g." and out["findings"][0]["title"] == "P" and out["findings"][1] == {"title": "Other", "fingerprint": "keep"} and out["findings"][2] == "odd"


def test_competitors_are_names_with_optional_domains():
    got = ai.competitors_of("Rival Corp (rival.com), Other Inc (https://www.other.io/about); Nameonly\nsolo.com\nrival corp")
    assert [(c.name, c.domain) for c in got] == [("Rival Corp", "rival.com"), ("Other Inc", "other.io"), ("Nameonly", None), ("solo.com", "solo.com")] and ai.competitors_of(None) == [] and ai.competitors_of(" , ") == []


def test_a_beacon_address_counts_as_cited_when_there_is_no_yes_no_column():
    columns = ["platform", "query", "response_snippet", "cited_url", "created_at"]
    items, _ = ai.build_items([{"platform": "claude", "query": "q", "response_snippet": "x" * 9000, "cited_url": "https://www.beacon.li/x", "created_at": "2026-11-17"}], columns, [], [], ["Claude"])
    assert len(items[0]["answer_text"]) == 9000 and items[0]["beacon_cited"] is True and items[0]["question_id"].startswith("q-") and items[0]["engine"] == "claude"  # never cut here
    unknown, _ = ai.build_items([{"platform": "SomeNewEngine", "query": "q", "response_snippet": "a", "created_at": "2026-11-17"}], ["platform", "query", "response_snippet", "created_at"], [], [], ["somenewengine"])
    assert unknown[0]["engine"] == "somenewengine"
    assert ai.build_items([{"platform": "x", "query": "q"}], ["platform", "query"], [], [], ["x"])[1] == ["the answers table has no answer text column"]


async def test_an_answer_is_sent_whole_or_not_at_all(db_session, monkeypatch):
    answers = [_row(1, "chatgpt", "How do I speed up SaaS implementations?", "w" * 9000, False, None, 18), _row(2, "claude", "Best implementation automation tools", "f" * 5000, False, None, 18)]
    _connect(monkeypatch, _client(answers))
    await _channel(db_session)
    built, skip, notes = await ai.plan(db_session, TODAY)
    assert skip is None and [(i["engine"], len(i["answer_text"])) for i in built.items] == [("claude", 5000)]  # 5,000 whole; the 9,000 one is skipped, never cut
    assert any("1 answers skipped: longer than 6,000 characters" in n for n in notes) and all(len(i["answer_text"]) <= 6000 for c in range(len(built.chunks)) for i in built.query_of(c)["items"])
    _connect(monkeypatch, _client(answers[:1]))
    built, skip, notes = await ai.plan(db_session, TODAY)
    assert built is None and skip == "Monitor not run: every answer last week is longer than the agent accepts (6,000 characters). Nothing was spent." and any("skipped" in n for n in notes)


def test_cited_addresses_read_from_a_list_objects_json_or_text():
    assert bt.url_list(["https://a.com/x", {"url": "https://b.org/y"}, "nope", {"link": "ftp://c"}]) == ["https://a.com/x", "https://b.org/y"]
    assert bt.url_list('[{"url":"https://a.com/1"},"https://a.com/1"]') == ["https://a.com/1"]
    assert bt.url_list("see https://a.com/x, and (https://b.org/y).") == ["https://a.com/x", "https://b.org/y"] and bt.url_list(None) == [] and bt.url_list(5) == []
    assert len(bt.url_list([f"https://a.com/{n}" for n in range(80)])) == bt.MAX_URLS


@pytest.mark.parametrize("today,monday", [(date(2026, 11, 22), "2026-11-09"), (date(2026, 11, 23), "2026-11-16"), (date(2026, 11, 29), "2026-11-16")])
def test_the_last_finished_week(today, monday):
    assert ai.last_monday(today).isoformat() == monday


async def test_a_short_snippet_is_sent_and_an_empty_answer_is_skipped(db_session, monkeypatch):
    answers = [_row(1, "chatgpt", "How do I speed up SaaS implementations?", "Rival Corp.", False, None, 18), _row(2, "claude", "Best implementation automation tools", "", False, None, 18), _row(3, "chatgpt", "What is an AI implementation agent?", "   ", False, None, 18)]
    _connect(monkeypatch, _client(answers))
    await _channel(db_session)
    built, skip, _ = await ai.plan(db_session, TODAY)
    assert skip is None and [(i["engine"], i["answer_text"]) for i in built.items] == [("chatgpt", "Rival Corp.")]  # 11 characters is sent; empty or blank answers are not


async def test_a_pair_naming_a_tracked_competitor_is_chosen_over_a_higher_priority_one_naming_none(db_session, monkeypatch):
    queries = [{"id": f"q{n}", "query_text": f"Prompt {n}", "priority": n, "active": True} for n in range(1, 11)]
    answers = [_row(n, "chatgpt", f"Prompt {n}", "Rocketlane is popular." if n in (1, 2) else "Nothing relevant.", False, None, 18) for n in range(1, 11)]
    _connect(monkeypatch, _client(answers, queries=queries))
    await _channel(db_session, competitors="Rocketlane, Other Inc (other.io)", engines=("ChatGPT",))
    built, skip, notes = await ai.plan(db_session, TODAY)
    assert skip is None and built.named == 2 and built.candidates == 10 and any("2 of 10 not-cited pairs name a tracked competitor" in n for n in notes)
    assert [i["question_id"] for i in built.items] == ["q2", "q1", "q10", "q9", "q8", "q7"]  # the two that name Rocketlane first (priority 1 and 2), then the rest best priority first, cap 6
    out = await ai.derive_output(db_session, {"status": "ok", "results": [{"question_id": "q2", "engine": "chatgpt", "beacon_cited": False, "vendors_named": ["Rocketlane"], "winning_sources": []}], "open_questions": ["The snippet looks cut off."]})
    assert out["summary"].startswith("2 of 10 not-cited pairs name a tracked competitor; checked: Prompt 2. Checked 1 question and engine pairs: 1 gap found.") and out["notes"] == ["The snippet looks cut off."] and "cut off" not in out["summary"]
