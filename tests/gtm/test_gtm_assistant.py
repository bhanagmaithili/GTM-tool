"""Zippy, rebuilt: turns run through the real Anthropic SDK against recorded responses, never the live API."""
from __future__ import annotations

import json
from datetime import timedelta
from decimal import Decimal

import anthropic
import httpx2
import pytest
from sqlalchemy import text

from gtm.modules.assistant import engine
from gtm.modules.dealcycle.models import CommitmentRecord, DealStateRecord
from gtm.modules.intent.models import IntentAlertRecord
from gtm.modules.meddpicc import readiness
from gtm.platform import ai
from gtm.platform.types import utc_now_naive
from tests.gtm.factories import bearer, make_account, make_deal, make_user, token_for


def _stream(*blocks: dict, stop: str = "end_turn", usage: tuple[int, int] = (1200, 80)) -> bytes:
    """One streamed Messages response, as the API sends it."""
    events = [("message_start", {"type": "message_start", "message": {
        "id": "msg_test", "type": "message", "role": "assistant", "model": "claude-sonnet-5-5", "content": [], "stop_reason": None,
        "stop_sequence": None, "usage": {"input_tokens": usage[0], "output_tokens": 1, "cache_read_input_tokens": 5000, "cache_creation_input_tokens": 0}}})]  # fmt: skip
    for index, block in enumerate(blocks):
        if block["type"] == "text":
            events.append(("content_block_start", {"type": "content_block_start", "index": index, "content_block": {"type": "text", "text": ""}}))
            events.append(("content_block_delta", {"type": "content_block_delta", "index": index, "delta": {"type": "text_delta", "text": block["text"]}}))
        elif block["type"] == "thinking":
            events.append(("content_block_start", {"type": "content_block_start", "index": index, "content_block": {"type": "thinking", "thinking": "", "signature": ""}}))
            events.append(("content_block_delta", {"type": "content_block_delta", "index": index, "delta": {"type": "signature_delta", "signature": "sig-1"}}))
        else:
            events.append(("content_block_start", {"type": "content_block_start", "index": index,
                                                   "content_block": {"type": "tool_use", "id": block["id"], "name": block["name"], "input": {}}}))  # fmt: skip
            events.append(("content_block_delta", {"type": "content_block_delta", "index": index,
                                                   "delta": {"type": "input_json_delta", "partial_json": json.dumps(block["input"])}}))  # fmt: skip
        events.append(("content_block_stop", {"type": "content_block_stop", "index": index}))
    events.append(("message_delta", {"type": "message_delta", "delta": {"stop_reason": stop, "stop_sequence": None}, "usage": {"output_tokens": usage[1]}}))
    events.append(("message_stop", {"type": "message_stop"}))
    return b"".join(f"event: {name}\ndata: {json.dumps(data)}\n\n".encode() for name, data in events)


class Claude:
    """A Claude that answers from a script and remembers every request it got."""

    def __init__(self) -> None:
        self.script: list[bytes] = []
        self.requests: list[dict] = []

    def client(self) -> anthropic.AsyncAnthropic:
        def answer(request: httpx2.Request) -> httpx2.Response:
            self.requests.append({"body": json.loads(request.content), "beta": request.headers.get("anthropic-beta", "")})
            return httpx2.Response(200, headers={"content-type": "text/event-stream"}, content=self.script.pop(0))

        return anthropic.AsyncAnthropic(api_key="test", max_retries=0, http_client=anthropic.DefaultAsyncHttpxClient(transport=httpx2.MockTransport(answer)))


@pytest.fixture
def claude(gtm_app) -> Claude:
    fake = Claude()
    client = fake.client()
    gtm_app.dependency_overrides[ai.claude_client] = lambda: client
    return fake


def _events(body: str) -> list[dict]:
    return [json.loads(line[6:]) for line in body.splitlines() if line.startswith("data: ")]


async def _thread(api, token, context=None) -> str:
    return (await api.post("/api/v2/assistant/threads", json={"context": context}, headers=bearer(token))).json()["id"]


async def test_zippy_reads_the_crm_streams_and_links_what_it_used(api, db_session, claude):
    rep = token_for(await make_user(db_session, role="ae", name="Ada Lovelace"), "ae")
    deal = await make_deal(db_session, await make_account(db_session, name="Acme"), name="Acme – Beacon", stage="poc_wip")
    page = {"type": "deal", "id": str(deal), "label": "Acme – Beacon"}
    thread = await _thread(api, rep, page)
    claude.script = [
        _stream({"type": "thinking"}, {"type": "tool_use", "id": "toolu_1", "name": "get_deal", "input": {"deal_id": str(deal)}}, stop="tool_use"),
        _stream({"type": "text", "text": f"[Acme – Beacon](/deals/{deal}) is in POC WIP with no next step."}),
    ]

    response = await api.post(f"/api/v2/assistant/threads/{thread}/messages?tz=Asia/Kolkata", json={"playbook": "deal_brief", "context": page}, headers=bearer(rep))

    events = _events(response.text)
    assert [e["type"] for e in events][:3] == ["start", "thinking", "step"] and events[-1]["type"] == "done"
    done = events[-1]["message"]
    assert done["text"].startswith("[Acme – Beacon]") and f"/deals/{deal}" in done["records"] and done["steps"] == ["Read the deal"]
    first, second = claude.requests[0]["body"], claude.requests[1]["body"]
    # Haiku 5.5 at medium effort by default; it has no server-side fallback, so none is asked for (Sonnet and Opus still get one).
    assert first["model"] == "claude-haiku-5-5" and first["output_config"] == {"effort": "medium"} and "fallbacks" not in first
    assert "server-side-fallback" not in claude.requests[0]["beta"] and first["cache_control"] == {"type": "ephemeral"}
    assert engine.request("claude-sonnet-5-5", "low", [], [])["fallbacks"] == "default"
    assert all(tool.get("eager_input_streaming") for tool in first["tools"]) and first["system"][-1]["cache_control"]["type"] == "ephemeral"
    assert "How this team writes" in first["system"][-1]["text"] and "60-120 words" in first["system"][-1]["text"]
    assert first["messages"][0] == {"role": "user", "content": "Brief me on this deal."}
    assert first["messages"][1]["role"] == "system" and "Ada Lovelace" in first["messages"][1]["content"] and "Five lines at most" in first["messages"][1]["content"]
    result = second["messages"][-1]["content"][0]
    assert result["tool_use_id"] == "toolu_1" and "Acme – Beacon" in result["content"] and "is_error" not in result
    stored = (await db_session.execute(text("SELECT title FROM assistant_threads WHERE id = :t"), {"t": thread})).scalar()
    calls = (await db_session.execute(text("SELECT count(*), sum(cost_usd) FROM ai_calls WHERE feature = 'zippy.deal_brief'"))).one()
    assert stored == "Brief me on this deal." and calls[0] == 2 and calls[1] > 0


async def test_zippy_reads_what_the_agents_wrote_on_a_deal_and_is_told_what_they_have_not(api, db_session, claude):
    rep = token_for(await make_user(db_session, role="ae"), "ae")
    account = await make_account(db_session, name="Acme")
    deal, untouched = await make_deal(db_session, account, name="Acme – Beacon", stage="poc_wip"), await make_deal(db_session, account, name="Acme – New")
    now = utc_now_naive()
    note = {"stands": "Waiting on numbers from Dana", "next_action": "Call Dana on Tuesday"}
    db_session.add_all([
        DealStateRecord(deal_id=deal, deal_note=note, note_at=now, brief="## The whole brief", highlights="A VP is joining", brief_at=now, assessed_at=now,
                        assessment={"learned": "40 people in services", "meddpicc": {"paper_process": {"score": 2, "evidence": "Weeks lost", "gap": "Who signs"}, "champion": {"score": 1}}}),
        CommitmentRecord(deal_id=deal, owner_side="prospect", text="Send the numbers", due_at=now - timedelta(days=1)),
        CommitmentRecord(deal_id=deal, owner_side="beacon", text="Share the deck", status="done"),
        IntentAlertRecord(idempotency_key="older", domain="acme.example", deal_id=deal, title="Older news", created_at=now - timedelta(days=3)),
        IntentAlertRecord(idempotency_key="newest", domain="acme.example", deal_id=deal, kind="hiring", title="Hiring a VP of Services", created_at=now,
                          payload={"why_now": "Posted this week", "suggested_next_step": "Call Dana"}),
        IntentAlertRecord(idempotency_key="dealt", domain="acme.example", deal_id=deal, title="Dealt with", status="resolved", created_at=now + timedelta(days=1)),
        IntentAlertRecord(idempotency_key="snoozed", domain="acme.example", deal_id=deal, title="Snoozed", snoozed_until=now.date() + timedelta(days=5), created_at=now + timedelta(days=1)),
        IntentAlertRecord(idempotency_key="silent", domain="acme.example", deal_id=deal, title="Silent", silent=True, created_at=now + timedelta(days=1)),
    ])  # fmt: skip
    await db_session.commit()
    thread = await _thread(api, rep)
    claude.script = [
        _stream({"type": "tool_use", "id": "toolu_1", "name": "get_deal", "input": {"deal_id": str(deal)}},
                {"type": "tool_use", "id": "toolu_2", "name": "get_deal", "input": {"deal_id": str(untouched)}}, stop="tool_use"),  # fmt: skip
        _stream({"type": "text", "text": "Dana owes us the numbers."}),
    ]

    events = _events((await api.post(f"/api/v2/assistant/threads/{thread}/messages", json={"text": "How are these going?"}, headers=bearer(rep))).text)

    assert "not_written_yet" in claude.requests[0]["body"]["system"][0]["text"]
    written, unwritten = claude.requests[1]["body"]["messages"][-1]["content"]
    read = json.loads(written["content"])
    agent = read["deal_assistant"]
    # Ahead of the rest, as a long result is cut from the end.
    assert written["content"].startswith('{"deal_assistant":') and "is_error" not in written
    assert agent["note"] == note and agent["learned"] == "40 people in services" and agent["highlights"] == "A VP is joining"
    assert agent["note_at"] and agent["assessed_at"] and agent["brief_at"] and "not_written_yet" not in agent
    # The gap the agent wrote, without its score: MEDDPICC levels stay the deal's own. The full brief isn't sent.
    assert agent["gaps"] == ["paper process: Who signs"] and '"score"' not in written["content"] and "The whole brief" not in written["content"]
    commitment = agent["open_commitments"]
    assert [(c["text"], c["side"], c["overdue"]) for c in commitment] == [("Send the numbers", "prospect", True)] and commitment[0]["due"]
    alert = read["high_intent_alert"]
    assert {key: alert[key] for key in ("title", "kind", "why_now", "next_step")} == {"title": "Hiring a VP of Services", "kind": "hiring", "why_now": "Posted this week", "next_step": "Call Dana"}
    assert alert["raised"]
    quiet = json.loads(unwritten["content"])
    assert "is_error" not in unwritten and quiet["high_intent_alert"] == "None open."
    assert quiet["deal_assistant"] == {"open_commitments": "None on record.", "not_written_yet": ["deal note", "what was learned", "gaps", "brief highlights"]}
    # Reading changes nothing and proposes nothing.
    assert await db_session.get(DealStateRecord, untouched) is None and not [e for e in events if e["type"] == "card"]


async def test_zippy_reads_an_account_without_writing_and_text_around_tools_stays_in_paragraphs(api, db_session, claude):
    rep = token_for(await make_user(db_session, role="ae"), "ae")
    account = await make_account(db_session, name="Globex", email_cc_alias=None)
    thread = await _thread(api, rep)
    claude.script = [
        _stream({"type": "text", "text": "Checking Globex."}, {"type": "tool_use", "id": "toolu_1", "name": "get_account", "input": {"account_id": str(account)}}, stop="tool_use"),
        _stream({"type": "text", "text": "Globex has no deals yet."}),
    ]

    response = await api.post(f"/api/v2/assistant/threads/{thread}/messages", json={"text": "How is Globex doing?"}, headers=bearer(rep))

    done = _events(response.text)[-1]["message"]
    result = claude.requests[1]["body"]["messages"][-1]["content"][0]
    # Reading an account writes nothing (Zippy CC aliases were retired), so the turn survives.
    assert done["status"] == "ok" and "is_error" not in result and "Globex" in result["content"]
    assert done["text"] == "Checking Globex.\n\nGlobex has no deals yet."
    assert (await db_session.execute(text("SELECT email_cc_alias FROM companies WHERE id = :a"), {"a": account})).scalar() is None


async def test_the_next_turn_replays_the_conversation_unchanged(api, db_session, claude):
    rep = token_for(await make_user(db_session, role="sdr"), "sdr")
    thread = await _thread(api, rep)
    claude.script = [_stream({"type": "thinking"}, {"type": "text", "text": "Nothing due today."})]
    await api.post(f"/api/v2/assistant/threads/{thread}/messages", json={"text": "Anything due?"}, headers=bearer(rep))
    claude.script = [_stream({"type": "text", "text": "Still nothing."})]

    await api.post(f"/api/v2/assistant/threads/{thread}/messages", json={"text": "And tomorrow?"}, headers=bearer(rep))

    replayed = claude.requests[1]["body"]["messages"]
    assert replayed[0] == claude.requests[0]["body"]["messages"][0] and replayed[1]["role"] == "system"
    assert replayed[2]["role"] == "assistant" and replayed[2]["content"][0] == {"type": "thinking", "thinking": "", "signature": "sig-1"}
    assert replayed[3] == {"role": "user", "content": "And tomorrow?"} and replayed[4]["role"] == "system"
    detail = (await api.get(f"/api/v2/assistant/threads/{thread}", headers=bearer(rep))).json()
    assert [m["role"] for m in detail["messages"]] == ["user", "zippy", "user", "zippy"] and detail["messages"][3]["text"] == "Still nothing."


async def test_changes_are_cards_that_change_nothing_until_applied(api, db_session, claude):
    rep = token_for(await make_user(db_session, role="ae"), "ae")
    deal = await make_deal(db_session, await make_account(db_session), stage="demo_done", next_step="Old step")
    thread = await _thread(api, rep)
    change = {"deal_id": str(deal), "next_step": "Send the POC plan", "next_step_due": "2026-11-03", "close_date": "2026-12-31",
              "evidence": [{"dimension": "champion", "notes": "Priya offered to run the internal review"}]}  # fmt: skip
    claude.script = [
        _stream({"type": "tool_use", "id": "toolu_1", "name": "propose_deal_update", "input": change}, stop="tool_use"),
        _stream({"type": "text", "text": "Here's the update to apply."}),
    ]

    events = _events((await api.post(f"/api/v2/assistant/threads/{thread}/messages", json={"text": "Update it"}, headers=bearer(rep))).text)

    card = next(e["card"] for e in events if e["type"] == "card")
    assert card["kind"] == "deal" and card["payload"]["changes"] == {"next_step": "Send the POC plan", "next_step_due_at": "2026-11-03T09:00:00", "close_date": "2026-12-31"}
    assert "Close date: none → 2026-12-31" in card["lines"]
    assert card["payload"]["notes"][0]["key"] == "champion" and "Next step: Send the POC plan" in card["lines"]
    assert (await db_session.execute(text("SELECT next_step FROM deals WHERE id = :d"), {"d": deal})).scalar() == "Old step"
    assert (await api.post(f"/api/v2/assistant/actions/{card['id']}", json={"status": "applied"}, headers=bearer(rep))).status_code == 204
    claude.script = [_stream({"type": "text", "text": "Done."})]
    await api.post(f"/api/v2/assistant/threads/{thread}/messages", json={"text": "Thanks"}, headers=bearer(rep))
    assert "applied" in claude.requests[-1]["body"]["messages"][-1]["content"]


async def test_stage_rules_are_checked_before_any_card(api, db_session, claude):
    rep = token_for(await make_user(db_session, role="ae"), "ae")
    deal = await make_deal(db_session, await make_account(db_session), stage="commercial_negotiation")
    thread = await _thread(api, rep)
    claude.script = [
        _stream({"type": "tool_use", "id": "toolu_1", "name": "propose_deal_update", "input": {"deal_id": str(deal), "stage": "Closed Lost"}}, stop="tool_use"),
        _stream({"type": "text", "text": "Which close reason?"}),
    ]

    events = _events((await api.post(f"/api/v2/assistant/threads/{thread}/messages", json={"text": "We lost it"}, headers=bearer(rep))).text)

    result = claude.requests[1]["body"]["messages"][-1]["content"][0]
    assert result["is_error"] is True and "close reason" in result["content"]
    assert not [e for e in events if e["type"] == "card"]


async def test_a_stage_that_asks_for_the_first_year_acv_gets_it_before_the_card(api, db_session, claude):
    ae = await make_user(db_session, role="ae")
    deal = await make_deal(db_session, await make_account(db_session), stage="commercial_negotiation", assigned_to_id=ae, value=300000)
    thread = await _thread(api, token_for(ae, "ae"))
    won = {"deal_id": str(deal), "stage": "Closed Won"}
    claude.script = [
        _stream({"type": "tool_use", "id": "toolu_1", "name": "propose_deal_update", "input": won}, stop="tool_use"),
        _stream({"type": "tool_use", "id": "toolu_2", "name": "propose_deal_update", "input": {**won, "first_year_acv": 900000}}, stop="tool_use"),
        _stream({"type": "tool_use", "id": "toolu_3", "name": "propose_deal_update", "input": {**won, "first_year_acv": 120000}}, stop="tool_use"),
        _stream({"type": "text", "text": "Here's the move."}),
    ]

    events = _events((await api.post(f"/api/v2/assistant/threads/{thread}/messages", json={"text": "We won it"}, headers=bearer(token_for(ae, "ae")))).text)

    missing, too_much = (claude.requests[i]["body"]["messages"][-1]["content"][0] for i in (1, 2))
    assert missing["is_error"] is True and "first-year ACV" in missing["content"]
    assert too_much["is_error"] is True and "more than the deal's value" in too_much["content"]
    card = next(e["card"] for e in events if e["type"] == "card")
    assert card["payload"]["first_year_acv"] == 120000 and "First-year ACV: 120,000 USD" in card["lines"]


async def test_a_stage_that_needs_a_value_gets_one_before_the_card(api, db_session, claude, monkeypatch):
    monkeypatch.setattr(readiness, "shortfalls", lambda *_: [])  # what the stage asks of MEDDPICC: the next test
    ae = await make_user(db_session, role="ae")
    deal = await make_deal(db_session, await make_account(db_session), stage="commercial_negotiation", assigned_to_id=ae)
    thread = await _thread(api, token_for(ae, "ae"))
    move = {"deal_id": str(deal), "stage": "Workshop/MSA"}
    claude.script = [
        _stream({"type": "tool_use", "id": "toolu_1", "name": "propose_deal_update", "input": move}, stop="tool_use"),
        _stream({"type": "tool_use", "id": "toolu_2", "name": "propose_deal_update", "input": {**move, "value": 250000}}, stop="tool_use"),
        _stream({"type": "text", "text": "Here's the move."}),
    ]

    events = _events((await api.post(f"/api/v2/assistant/threads/{thread}/messages", json={"text": "Move it to MSA"}, headers=bearer(token_for(ae, "ae")))).text)

    missing = claude.requests[1]["body"]["messages"][-1]["content"][0]
    assert missing["is_error"] is True and "needs a value" in missing["content"]
    assert next(e["card"] for e in events if e["type"] == "card")["payload"]["changes"]["value"] == 250000


async def test_zippy_wont_propose_a_move_short_of_the_stages_meddpicc_and_says_whats_short(api, db_session, claude):
    ae = await make_user(db_session, role="ae")
    deal = await make_deal(db_session, await make_account(db_session), stage="demo_done", assigned_to_id=ae, value=60000, use_case=["implementation"])
    thread = await _thread(api, token_for(ae, "ae"))
    claude.script = [
        _stream({"type": "tool_use", "id": "toolu_1", "name": "propose_deal_update", "input": {"deal_id": str(deal), "stage": "Qualified Lead", "use_cases": []}}, stop="tool_use"),
        _stream({"type": "text", "text": "It needs more MEDDPICC first."}),
    ]

    events = _events((await api.post(f"/api/v2/assistant/threads/{thread}/messages", json={"text": "Qualify it"}, headers=bearer(token_for(ae, "ae")))).text)

    refused = claude.requests[1]["body"]["messages"][-1]["content"][0]
    assert refused["is_error"] is True and "needs more MEDDPICC first: Identified Pain: Validated needed, you have Not started" in refused["content"]
    assert not [e for e in events if e["type"] == "card"]


async def test_spend_is_tracked_limited_and_shown_to_admins_only(api, db_session, claude):
    admin = token_for(await make_user(db_session, role="admin", name="Ada Admin"), "admin")
    rep_id = await make_user(db_session, role="sdr", name="Sam Rep")
    rep = token_for(rep_id, "sdr")
    thread = await _thread(api, rep)
    claude.script = [_stream({"type": "text", "text": "Hi."}, usage=(20000, 4000))]
    await api.post(f"/api/v2/assistant/threads/{thread}/messages", json={"text": "Hello"}, headers=bearer(rep))

    saved = await api.put("/api/v2/assistant/settings", json={"monthly_limit_usd": 0.001, "company_context": "We sell X."}, headers=bearer(admin))
    blocked = await api.post(f"/api/v2/assistant/threads/{thread}/messages", json={"text": "Again"}, headers=bearer(rep))
    report = (await api.get("/api/v2/assistant/usage", headers=bearer(admin))).json()

    assert saved.json()["company_context"] == "We sell X." and blocked.status_code == 429
    sam = next(p for p in report["by_person"] if p["user"]["name"] == "Sam Rep")
    assert sam["answers"] == 1 and sam["calls"] == 1 and sam["cost_usd"] == pytest.approx(float(ai.cost("claude-haiku-5-5", _Usage())), rel=1e-3)
    assert (await api.get("/api/v2/assistant/usage", headers=bearer(rep))).status_code == 403


async def test_the_spend_totals_count_calls_no_one_asked_for_directly(api, db_session):
    admin = await make_user(db_session, role="admin", name="Ada Admin")
    db_session.add_all([
        ai.AiCall(user_id=admin, feature="zippy", model="claude-haiku-5-5", cost_usd=Decimal("0.01"), outcome="end_turn"),
        # An account's research when it's added runs for the account, not for anyone.
        ai.AiCall(user_id=None, feature="accounts.research", model="claude-opus-4-6", cost_usd=Decimal("0.02"), outcome="end_turn"),
    ])  # fmt: skip
    await db_session.commit()
    report = (await api.get("/api/v2/assistant/usage", headers=bearer(token_for(admin, "admin")))).json()

    assert (report["total_usd"], report["calls"], report["people"]) == (pytest.approx(0.03), 2, 1)
    assert report["total_usd"] == pytest.approx(sum(line["cost_usd"] for line in report["by_feature"])) == pytest.approx(report["month_usd"])
    assert {line["label"] for line in report["by_model"]} == {"Claude Haiku 5.5", "Claude Opus 4.6"}


class _Usage:
    input_tokens, output_tokens, cache_read_input_tokens, cache_creation_input_tokens = 20000, 4000, 5000, 0


async def test_conversations_are_private_and_zippy_says_when_it_is_not_set_up(api, db_session, gtm_app):
    mine = token_for(await make_user(db_session, role="ae"), "ae")
    theirs = token_for(await make_user(db_session, role="ae"), "ae")
    gtm_app.dependency_overrides[ai.claude_client] = lambda: None
    thread = await _thread(api, mine)

    assert (await api.get(f"/api/v2/assistant/threads/{thread}", headers=bearer(theirs))).status_code == 404
    assert (await api.post(f"/api/v2/assistant/threads/{thread}/messages", json={"text": "Hi"}, headers=bearer(mine))).status_code == 503
    status = (await api.get("/api/v2/assistant/status", headers=bearer(mine))).json()
    assert status["configured"] is False and status["available"] is False
    # The refused question left an empty conversation, which history doesn't list.
    assert [t["id"] for t in (await api.get("/api/v2/assistant/threads", headers=bearer(mine))).json()] == []


def test_cost_uses_the_model_price():
    assert ai.cost("claude-sonnet-5-5", _Usage()) == Decimal("0.081")
    # Haiku 5.5 bills a prompt over 100K tokens at five times its normal rates.
    assert ai.cost("claude-haiku-5-5", _Usage()) == Decimal("0.00405")
    assert ai.cost("claude-haiku-5-5", _LongUsage()) == Decimal("0.0485")


class _LongUsage:
    input_tokens, output_tokens, cache_read_input_tokens, cache_creation_input_tokens = 90000, 1000, 20000, 0


async def test_documents_are_proposed_with_their_cost_and_created_only_on_click(api, db_session, claude):
    rep = token_for(await make_user(db_session, role="ae"), "ae")
    deal = await make_deal(db_session, await make_account(db_session, name="Acme"), name="Acme – Beacon")
    thread = await _thread(api, rep)
    doc = {"kind": "doc", "title": "Acme PoC kickoff plan", "markdown": "# Goals\n- Go live in 6 weeks\n# Team\n- Priya (champion)", "deal_id": str(deal)}
    claude.script = [
        _stream({"type": "tool_use", "id": "toolu_1", "name": "propose_document", "input": doc}, stop="tool_use"),
        _stream({"type": "tool_use", "id": "toolu_2", "name": "propose_document", "input": {"kind": "nda"}}, stop="tool_use"),
        _stream({"type": "text", "text": "Here's the plan; which NDA do they need?"}),
    ]

    events = _events((await api.post(f"/api/v2/assistant/threads/{thread}/messages", json={"text": "Kickoff plan and an NDA"}, headers=bearer(rep))).text)

    card = next(e["card"] for e in events if e["type"] == "card")
    assert card["kind"] == "document" and card["title"] == "Acme PoC kickoff plan" and card["payload"]["deal_name"] == "Acme – Beacon"
    assert card["lines"][0] == "A Google Doc in your Drive folder, filed on Acme – Beacon" and "no extra AI cost" in card["lines"][-1]
    nda = claude.requests[2]["body"]["messages"][-1]["content"][0]
    assert nda["is_error"] is True and "India, US or Singapore" in nda["content"]
    applied = {"status": "applied", "result": {"name": "Acme PoC kickoff plan.docx", "drive_url": "https://docs.google.com/document/d/x"}}
    assert (await api.post(f"/api/v2/assistant/actions/{card['id']}", json=applied, headers=bearer(rep))).status_code == 204
    stored = (await api.get(f"/api/v2/assistant/threads/{thread}", headers=bearer(rep))).json()["messages"][1]["cards"][0]
    assert stored["status"] == "applied" and stored["result"]["drive_url"].startswith("https://docs.google.com")


async def test_zippy_searches_drive_knowledge_scoped_to_the_person(api, db_session, claude, monkeypatch):
    from gtm.platform import knowledge

    me = await make_user(db_session, role="sdr")
    asked: list = []

    async def fake_search(query, user_id, limit=6):
        asked.append((query, user_id))
        return [knowledge.Snippet(file="Security answers 2026", url="https://drive.google.com/file/d/1", text="Beacon is SOC 2 Type II.", score=0.82)]

    monkeypatch.setattr(knowledge, "search", fake_search)
    thread = await _thread(api, token_for(me, "sdr"))
    claude.script = [
        _stream({"type": "tool_use", "id": "toolu_1", "name": "search_drive", "input": {"query": "SOC 2"}}, stop="tool_use"),
        _stream({"type": "text", "text": "Yes: SOC 2 Type II ([Security answers 2026](https://drive.google.com/file/d/1))."}),
    ]

    await api.post(f"/api/v2/assistant/threads/{thread}/messages", json={"text": "Are we SOC 2?"}, headers=bearer(token_for(me, "sdr")))

    result = claude.requests[1]["body"]["messages"][-1]["content"][0]["content"]
    assert asked == [("SOC 2", me)] and "Security answers 2026" in result and "SOC 2 Type II" in result


async def test_zippy_links_shareable_data_room_content_for_a_stage(api, db_session, claude):
    me = await make_user(db_session, role="ae")
    rep = token_for(me, "ae")
    for title, category, internal in (("POC success criteria", "decks", False), ("Beacon vs Rocketlane battlecard", "documentation", True)):
        await api.post("/api/v2/library/items", json={"title": title, "url": "https://docs.google.com/document/d/1Collateral1/edit", "category": category,
                                                      "stages": ["poc_wip"], "internal": internal}, headers=bearer(rep))  # fmt: skip
    thread = await _thread(api, rep)
    claude.script = [
        _stream({"type": "tool_use", "id": "toolu_1", "name": "search_library", "input": {"stage": "POC WIP", "for_customer": True}}, stop="tool_use"),
        _stream({"type": "text", "text": "Send them the POC success criteria."}),
    ]

    await api.post(f"/api/v2/assistant/threads/{thread}/messages", json={"text": "What can I send for the POC?"}, headers=bearer(rep))

    # The stage is found by its name, and internal items stay out of anything meant for a customer.
    result = claude.requests[1]["body"]["messages"][-1]["content"][0]
    assert "is_error" not in result and "POC success criteria" in result["content"] and "battlecard" not in result["content"]
    assert any(tool["name"] == "search_library" for tool in claude.requests[0]["body"]["tools"])


async def test_zippy_proposes_beacons_templates_filled_from_the_deal(api, db_session, claude):
    rep = token_for(await make_user(db_session, role="ae"), "ae")
    deal = await make_deal(db_session, await make_account(db_session, name="Northwind"), name="Northwind – Beacon")
    thread = await _thread(api, rep)
    claude.script = [
        _stream({"type": "tool_use", "id": "toolu_1", "name": "propose_document", "input": {"kind": "proposal", "deal_id": str(deal), "variant": "lite"}},
                {"type": "tool_use", "id": "toolu_2", "name": "propose_document", "input": {"kind": "roi", "deal_id": str(deal)}}, stop="tool_use"),  # fmt: skip
        _stream({"type": "text", "text": "The proposal is ready to create; the ROI needs their survey answers."}),
    ]

    events = _events((await api.post(f"/api/v2/assistant/threads/{thread}/messages", json={"text": "Proposal and ROI for Northwind"}, headers=bearer(rep))).text)

    card = next(e["card"] for e in events if e["type"] == "card")
    assert card["title"] == "Business proposal: Northwind" and card["lines"][:3] == [
        "A Google Doc in your Drive folder, filed on Northwind – Beacon",
        "Beacon's business proposal template, filled from the deal's emails and latest meeting",
        "The 7-section lite version",
    ]
    assert "Uses Claude" in card["lines"][-1] and card["payload"]["kind"] == "proposal" and card["payload"]["deal_id"] == str(deal)
    roi = claude.requests[1]["body"]["messages"][-1]["content"][1]
    assert roi["is_error"] is True and "survey answers" in roi["content"]
