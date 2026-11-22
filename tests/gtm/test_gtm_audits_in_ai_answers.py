"""Hand B: the AI answers monitor's input (marketing_plan/audits_in_ai_answers.py), built from BeaconTrack at run time through the real BeaconTrack reader over a mock transport.
The row shapes below are the ones the reader looks for; UNVERIFIED against the real tables until Data's read (PHASE2-PILOT-INPUT-SHAPES-22NOV.md) is matched. Nothing is sent, spent or written to BeaconTrack."""
from __future__ import annotations

import json
from datetime import date

import httpx
import pytest
from sqlalchemy import select

from gtm.integrations import beacontrack as bt
from gtm.integrations.beacontrack import BeaconTrack
from gtm.modules.marketing_plan import audits_in_ai_answers as ai
from gtm.modules.marketing_plan import audits_inputs
from gtm.modules.marketing_plan.models import ChannelRecord, MotionRecord
from gtm.modules.tool_sync import beacontrack_spec

TODAY = date(2026, 11, 24)  # a Tuesday: the last finished week is Monday 16 to Sunday 22 Nov
OPENAPI = {"definitions": {"prompts": {"properties": {"id": {}, "text": {}}}, "answers": {"properties": {"engine": {}, "prompt_id": {}, "answer_text": {}, "cited_urls": {}, "created_at": {}}}}}
PROMPTS = [{"id": 1, "text": "How do I speed up SaaS implementations?"}, {"id": 2, "text": "Best implementation automation tools"}, {"id": 3, "text": "What is an AI implementation agent?"}]
ANSWERS = [
    {"engine": "chatgpt", "prompt_id": 1, "answer_text": "Use a template library. Sources vary.", "cited_urls": ["https://rival.com/guide", "https://beacon.li/blog/speed"], "created_at": "2026-11-17T08:00:00"},
    {"engine": "chatgpt", "prompt_id": 1, "answer_text": "NEWER: use rival.com's guide.", "cited_urls": ["https://rival.com/guide"], "created_at": "2026-11-19T08:00:00"},
    {"engine": "claude", "prompt_id": 2, "answer_text": "Consider Rival and Other.", "cited_urls": "https://rival.com/tools, https://other.io/x", "created_at": "2026-11-18T08:00:00"},
    {"engine": "google_ai_overviews", "prompt_id": 3, "answer_text": "An agent that configures SaaS.", "cited_urls": json.dumps([{"url": "https://beacon.li/agent"}]), "created_at": "2026-11-20T08:00:00"},
    {"engine": "perplexity", "prompt_id": 3, "answer_text": "Not a ticked engine.", "cited_urls": [], "created_at": "2026-11-20T09:00:00"},
]


def _client(answers=None, *, seen=None, prompts=None):
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.method == "GET"  # read only
        if seen is not None:
            seen.append((request.url.path, request.url.params.multi_items()))
        if request.url.path == "/rest/v1/":
            return httpx.Response(200, json=OPENAPI)
        if request.url.path == "/rest/v1/prompts":
            return httpx.Response(200, json=PROMPTS if prompts is None else prompts)
        if request.url.path == "/rest/v1/answers":
            return httpx.Response(200, json=ANSWERS if answers is None else answers)
        return httpx.Response(404)

    return BeaconTrack("https://abcd1234.supabase.co", "sb_publishable_x", "prompts", "answers", httpx.AsyncClient(transport=httpx.MockTransport(handler)))


async def _channel(db, section):
    motion = MotionRecord(key="be-found", letter="A", name="Be found", sort_order=1)
    db.add(motion)
    await db.flush()
    db.add(ChannelRecord(motion_id=motion.id, name=ai.CHANNEL, state="on_track", setup={"sections": {ai.SECTION: section}} if section is not None else {}))
    await db.commit()


def _connect(monkeypatch, client):
    async def client_of(session):
        return client

    monkeypatch.setattr(beacontrack_spec, "client_of", client_of)


async def test_the_monitor_gets_the_weeks_answers_from_beacontrack_in_the_agents_shape(db_session, monkeypatch):
    seen: list = []
    _connect(monkeypatch, _client(seen=seen))
    await _channel(db_session, {"competitors": "Rival, Other\nThird", "engines": ["ChatGPT", "Claude", "Google AI Overviews"]})
    data, skip = await audits_inputs.build(db_session, "ai_answers")  # the seam audits_run uses finds this module by its key
    assert skip is None
    assert set(data) <= set(ai.KEYS) and {"run_date", "items", "beacon_domains", "competitors", "engines", "prompts"} <= set(data)
    assert data["beacon_domains"] == ["beacon.li"] and data["competitors"] == ["Rival", "Other", "Third"] and data["engines"] == ["ChatGPT", "Claude", "Google AI Overviews"]
    by = {(i["prompt"], i["engine"]): i for i in data["items"]}
    assert len(by) == 3 and all(set(i) == {"prompt", "engine", "answer_text", "cited_urls"} for i in data["items"])
    one = by[("How do I speed up SaaS implementations?", "ChatGPT")]
    assert one["answer_text"].startswith("NEWER") and one["cited_urls"] == ["https://rival.com/guide", "https://beacon.li/blog/speed"]  # the newest answer's text; the addresses cited across the week
    assert by[("Best implementation automation tools", "Claude")]["cited_urls"] == ["https://rival.com/tools", "https://other.io/x"]  # text cell
    assert by[("What is an AI implementation agent?", "Google AI Overviews")]["cited_urls"] == ["https://beacon.li/agent"]  # JSON text cell
    assert not any(i["engine"] == "Perplexity" for i in data["items"]) and data["prompts"] == [p["text"] for p in PROMPTS]
    assert all(path in ("/rest/v1/", "/rest/v1/answers", "/rest/v1/prompts") for path, _ in seen)  # only the two named tables are read


async def test_the_week_asked_for_is_the_last_finished_week(db_session, monkeypatch):
    seen: list = []
    _connect(monkeypatch, _client(seen=seen))
    await _channel(db_session, {"competitors": "Rival"})
    await ai.prepare(db_session, TODAY)
    bounds = [v for path, params in seen if path == "/rest/v1/answers" for k, v in params if k == "created_at"]
    assert sorted(bounds) == ["gte.2026-11-16T00:00:00", "lt.2026-11-23T00:00:00"]


async def test_every_refusal_is_the_mocks_exact_line_and_nothing_is_built(db_session, monkeypatch):
    # not connected: the real client_of finds no BeaconTrack row
    data, skip = await ai.inputs(db_session, None, None)
    assert data == {} and skip == "Monitor not run: BeaconTrack is not connected. Nothing was sent and nothing was spent."
    _connect(monkeypatch, _client())
    data, skip = await ai.inputs(db_session, None, None)  # connected, but no channel setup
    assert data == {} and skip == "Gaps cannot be found: no competitors are set. Add them under AI-answers tracking."
    await _channel(db_session, {"competitors": "  ,  "})
    assert (await ai.inputs(db_session, None, None))[1] == ai.NO_COMPETITORS
    _connect(monkeypatch, _client([]))
    channel = (await db_session.execute(select(ChannelRecord))).scalar_one()
    channel.setup = {"sections": {ai.SECTION: {"competitors": "Rival"}}}
    await db_session.commit()
    data, skip, _ = await ai.prepare(db_session, TODAY)
    assert data == {} and skip == "Monitor not run: BeaconTrack returned no answers for the week of 16 Nov. Nothing was spent."
    _connect(monkeypatch, _client([{**ANSWERS[0], "answer_text": ""}]))
    data, skip, notes = await ai.prepare(db_session, TODAY)
    assert data == {} and skip == "Needs input: the answer list was empty. The preflight shows what was sent. No paid run was made." and notes
    assert ai.needs_input("naming rules") == "Needs input: naming rules was not provided. The preflight shows what was sent. No paid run was made."


def test_a_table_without_the_answer_column_names_it_for_the_preflight():
    items, problems = ai.build_items([{"engine": "chatgpt", "prompt_id": 1}], ["engine", "prompt_id", "created_at"], PROMPTS, ["id", "text"], list(ai.ENGINES))
    assert items == [] and problems == ["the answers table has no answer text column"]


async def test_answers_with_no_text_are_needs_input_and_the_preflight_says_what_was_read(db_session, monkeypatch):
    _connect(monkeypatch, _client([{"engine": "chatgpt", "prompt_id": 1, "answer_text": "", "cited_urls": [], "created_at": "2026-11-17T08:00:00"}]))
    await _channel(db_session, {"competitors": "Rival"})
    got = await ai.dry_run(db_session, TODAY)
    assert got["refusal"] == ai.EMPTY_LIST and any("1 answers were read" in n for n in got["notes"]) and got["keys"] == {} and got["items"] == 0


async def test_the_preview_is_the_same_gate_as_the_run(db_session, monkeypatch):
    _connect(monkeypatch, _client())
    await _channel(db_session, {"competitors": "Rival"})
    data, skip = await ai.inputs(db_session, None, None)
    preview = await ai.dry_run(db_session)
    assert skip is None and preview["refusal"] is None and set(preview["keys"]) == set(data) and preview["items"] == len(data["items"])
    assert preview["total_chars"] == len(json.dumps(data, default=str)) and preview["limit"] == ai.LIMIT and "answer_text" not in json.dumps(preview)  # key names and sizes only, never values
    _connect(monkeypatch, _client([]))
    assert (await ai.dry_run(db_session))["refusal"] == (await ai.inputs(db_session, None, None))[1] and (await ai.dry_run(db_session))["refusal"].startswith("Monitor not run: BeaconTrack returned no answers")


async def test_an_input_over_the_limit_is_shortened_then_whole_prompts_are_dropped(db_session, monkeypatch):
    await _channel(db_session, {"competitors": "Rival", "engines": ["ChatGPT"]})
    few = [{"engine": "chatgpt", "prompt_id": n, "answer_text": "x" * 9000, "cited_urls": [], "created_at": "2026-11-17T08:00:00"} for n in (1, 2, 3)]
    _connect(monkeypatch, _client(few))
    data, skip, _ = await ai.prepare(db_session, TODAY)
    assert skip is None and len(data["items"]) == 3 and len(json.dumps(data, default=str)) <= ai.LIMIT and max(len(i["answer_text"]) for i in data["items"]) < 9000  # shortened, nothing dropped
    prompts = [{"id": n, "text": f"Prompt number {n}"} for n in range(1, 400)]
    many = [{"engine": "chatgpt", "prompt_id": n, "answer_text": "y" * 9000, "cited_urls": ["https://rival.com/" + "z" * 100], "created_at": "2026-11-17T08:00:00"} for n in range(1, 400)]
    _connect(monkeypatch, _client(many, prompts=prompts))
    data, skip, _ = await ai.prepare(db_session, TODAY)
    assert skip is None and len(json.dumps(data, default=str)) <= ai.LIMIT and 0 < len(data["items"]) < 399 and all(len(i["answer_text"]) <= 250 for i in data["items"])  # whole prompts dropped from the end


def test_a_gap_is_one_finding_per_prompt_and_engine():
    a = ai.fingerprint("How do I speed up SaaS implementations?", "ChatGPT")
    assert a == ai.fingerprint("  how do i speed up  saas implementations?", "chatgpt") and a != ai.fingerprint("How do I speed up SaaS implementations?", "Claude")
    out = ai.normalise_output({"summary": "s", "findings": [{"title": "Gap", "prompt": "P", "engine": "Claude"}, {"title": "Other", "fingerprint": "keep-me"}, "odd"]})
    assert out["findings"][0]["fingerprint"] == ai.fingerprint("P", "Claude") and out["findings"][1] == {"title": "Other", "fingerprint": "keep-me"} and out["findings"][2] == "odd" and out["summary"] == "s"


def test_a_gap_finding_built_from_a_sample_answer_has_the_title_and_first_detail_line_hand_d_reads():
    agent = {"title": "Not cited for speed", "detail": "The answer names Rival and Other.", "prompt": "How do I speed up SaaS implementations?", "engine": "ChatGPT", "cited_instead": ["https://rival.com/guide", "https://other.io/x"], "severity": "medium"}
    gap = ai.normalise_output({"findings": [agent]})["findings"][0]
    assert gap["title"] == "How do I speed up SaaS implementations?"
    assert gap["detail"].splitlines()[0] == "Engine: ChatGPT. Cited instead: https://rival.com/guide, https://other.io/x." and gap["detail"].splitlines()[1] == "The answer names Rival and Other."
    assert gap["meta"] == {"engine": "ChatGPT", "cited_instead": ["https://rival.com/guide", "https://other.io/x"]} and gap["severity"] == "medium" and gap["fingerprint"] == ai.fingerprint(gap["title"], "ChatGPT")
    assert ai.normalise_output({"findings": [gap]})["findings"][0] == gap  # a second pass changes nothing
    bare = ai.normalise_output({"findings": [{"prompt": "P", "engine": "Claude"}]})["findings"][0]
    assert bare["detail"] == "Engine: Claude. Cited instead: none."


def test_cited_addresses_read_from_a_list_objects_json_or_text():
    assert bt.url_list(["https://a.com/x", {"url": "https://b.org/y"}, "nope", {"link": "ftp://c"}]) == ["https://a.com/x", "https://b.org/y"]
    assert bt.url_list('[{"url":"https://a.com/1"},"https://a.com/1"]') == ["https://a.com/1"]
    assert bt.url_list("see https://a.com/x, and (https://b.org/y).") == ["https://a.com/x", "https://b.org/y"] and bt.url_list(None) == [] and bt.url_list(5) == []
    assert len(bt.url_list([f"https://a.com/{n}" for n in range(80)])) == bt.MAX_URLS


@pytest.mark.parametrize("today,monday", [(date(2026, 11, 22), "2026-11-09"), (date(2026, 11, 23), "2026-11-16"), (date(2026, 11, 29), "2026-11-16")])
def test_the_last_finished_week(today, monday):
    assert ai.last_monday(today).isoformat() == monday


async def test_rows_shaped_like_the_real_aeo_mentions_and_tracked_queries_tables_build_items(db_session, monkeypatch):
    """The first real facts (Data, 23 Nov): aeo_mentions columns id, site_id, platform, query, response_snippet (+ a date column and a cited-addresses column still unseen); aeo_tracked_queries id, site_id, query_text, category, prompt_type."""
    real_openapi = {"definitions": {"prompts": {"properties": {"id": {}, "site_id": {}, "query_text": {}, "category": {}, "prompt_type": {}}},
                                    "answers": {"properties": {"id": {}, "site_id": {}, "platform": {}, "query": {}, "response_snippet": {}, "cited_urls": {}, "created_at": {}}}}}
    queries = [{"id": "q1", "site_id": "beacon-li", "query_text": "How do I speed up SaaS implementations?", "category": "how-to", "prompt_type": "organic"}, {"id": "q2", "site_id": "beacon-li", "query_text": "Best implementation automation tools", "category": "compare", "prompt_type": "organic"}]
    rows = [{"id": "a1", "site_id": "beacon-li", "platform": "chatgpt", "query": "How do I speed up SaaS implementations?", "response_snippet": "Use templates; see Rival.", "cited_urls": ["https://rival.com/guide"], "created_at": "2026-11-17T08:00:00"},
            {"id": "a2", "site_id": "beacon-li", "platform": "google_ai_overview", "query": "Best implementation automation tools", "response_snippet": "Rival and Beacon.", "cited_urls": ["https://beacon.li/x"], "created_at": "2026-11-18T08:00:00"},
            {"id": "a3", "site_id": "beacon-li", "platform": "claude", "query": "Best implementation automation tools", "response_snippet": "Rival is common.", "cited_urls": [], "created_at": "2026-11-18T09:00:00"}]

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"/rest/v1/": real_openapi, "/rest/v1/prompts": queries, "/rest/v1/answers": rows}.get(request.url.path, []))

    client = BeaconTrack("https://abcd1234.supabase.co", "sb_publishable_x", "prompts", "answers", httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    _connect(monkeypatch, client)
    await _channel(db_session, {"competitors": "Rival"})
    data, skip, _ = await ai.prepare(db_session, TODAY)
    assert skip is None
    assert {(i["prompt"], i["engine"]) for i in data["items"]} == {("How do I speed up SaaS implementations?", "ChatGPT"), ("Best implementation automation tools", "Google AI Overviews"), ("Best implementation automation tools", "Claude")}
    assert next(i for i in data["items"] if i["engine"] == "ChatGPT")["answer_text"] == "Use templates; see Rival." and data["prompts"] == [q["query_text"] for q in queries]


async def test_the_real_row_shapes_one_cited_url_per_answer_row_become_a_list_per_prompt_and_engine(db_session, monkeypatch):
    """Data's read (23 Nov): aeo_mentions rows have cited (boolean) and cited_url (ONE text address or null), no list, no prompt id; the answers join to aeo_tracked_queries by query text; created_at is ISO text with a time zone."""
    openapi = {"definitions": {"aeo_tracked_queries": {"properties": {"id": {}, "site_id": {}, "query_text": {}, "category": {}, "prompt_type": {}, "priority": {}, "active": {}, "created_at": {}, "updated_at": {}}},
                               "aeo_mentions": {"properties": {"id": {}, "site_id": {}, "platform": {}, "query": {}, "response_snippet": {}, "sentiment": {}, "cited": {}, "cited_url": {}, "rank": {}, "created_at": {}}}}}
    queries = [{"id": "p1", "site_id": "beacon-li", "query_text": "best AI implementation platform for enterprise", "category": "General", "prompt_type": "generic", "priority": 5, "active": True},
               {"id": "p2", "site_id": "beacon-li", "query_text": "retired prompt", "category": "General", "prompt_type": "generic", "priority": 1, "active": False}]

    def row(n, url, cited, text, day):
        return {"id": f"a{n}", "site_id": "beacon-li", "platform": "chatgpt", "query": "best AI implementation platform for enterprise", "response_snippet": text, "sentiment": "neutral", "cited": cited, "cited_url": url, "rank": None, "created_at": f"2026-11-{day}T09:06:43.251166+00:00"}

    rows = [row(1, None, False, "First look.", 17), row(2, "https://www.beacon.li/", True, "Second look names Beacon.", 18), row(3, "https://rival.com/guide", False, "Newest look names Rival.", 20), row(4, "https://www.beacon.li/", True, "dup", 19)]
    seen: list = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append((request.url.path, request.url.params.multi_items()))
        return httpx.Response(200, json={"/rest/v1/": openapi, "/rest/v1/aeo_tracked_queries": queries, "/rest/v1/aeo_mentions": rows}.get(request.url.path, []))

    _connect(monkeypatch, BeaconTrack("https://abcd1234.supabase.co", "sb_publishable_x", "aeo_tracked_queries", "aeo_mentions", httpx.AsyncClient(transport=httpx.MockTransport(handler))))
    await _channel(db_session, {"competitors": "Rival", "engines": ["ChatGPT"]})
    data, skip, notes = await ai.prepare(db_session, TODAY)
    assert skip is None and len(data["items"]) == 1, notes
    item = data["items"][0]
    assert item["answer_text"] == "Newest look names Rival." and item["cited_urls"] == ["https://www.beacon.li/", "https://rival.com/guide"]  # the newest text, every address cited in the week, once each
    assert data["prompts"] == ["best AI implementation platform for enterprise"]  # the inactive prompt is not sent
    assert ("order", "created_at.asc,id.asc") in [p for path, params in seen if path == "/rest/v1/aeo_mentions" for p in params]  # a stable order for paging
