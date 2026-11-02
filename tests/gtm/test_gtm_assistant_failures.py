"""Zippy never leaves someone with nothing: a tool that breaks, an empty reply, a failed call and a thread a dead turn left broken (spec 39.12)."""
from __future__ import annotations

import json

import anthropic
import httpx2
import pytest
from sqlalchemy import select, text

from gtm.modules.assistant import chat, toolkit
from gtm.modules.assistant.engine import UNFINISHED, WROTE_NOTHING, closed
from gtm.modules.assistant.models import MessageRecord
from gtm.modules.assistant.toolkit import Tool
from gtm.platform import ai
from tests.gtm.factories import bearer, make_account, make_user, token_for
from tests.gtm.test_gtm_assistant import Claude, _events, _stream, _thread


@pytest.fixture
def claude(gtm_app) -> Claude:
    fake = Claude()
    client = fake.client()
    gtm_app.dependency_overrides[ai.claude_client] = lambda: client
    return fake


def _use(tool: str, **tool_input) -> bytes:
    return _stream({"type": "tool_use", "id": "toolu_1", "name": tool, "input": tool_input}, stop="tool_use")


async def _ask(api, token, thread, question="What happened on Zellis?") -> list[dict]:
    response = await api.post(f"/api/v2/assistant/threads/{thread}/messages", json={"text": question}, headers=bearer(token))
    assert response.status_code == 200, response.text
    return _events(response.text)


@pytest.fixture
def broken_list(monkeypatch):
    """list_team raises the first ``times`` calls, the way a bug in a read would."""
    tool = chat.TOOLS["list_team"]
    calls = {"count": 0, "times": 99}

    async def raises(ctx, params):
        calls["count"] += 1
        if calls["count"] <= calls["times"]:
            raise KeyError("boom")
        return {"team": ["Mahesh"]}

    monkeypatch.setitem(chat.TOOLS, "list_team", Tool(tool.name, tool.description, tool.params, raises, tool.doing, tool.label))
    return calls


async def test_a_tool_that_keeps_breaking_is_named_and_the_answer_goes_on(api, db_session, claude, broken_list):
    user = await make_user(db_session, email="ae@beacon.test")
    token = token_for(user)
    thread = await _thread(api, token)
    claude.script = [_use("list_team"), _stream({"type": "text", "text": "I couldn't read the team just now. Zellis is on track."})]

    events = await _ask(api, token, thread)

    assert broken_list["count"] == 2  # tried once more, then left
    step = next(e for e in events if e["type"] == "step")
    assert step["error"] is True
    sent = claude.requests[1]["body"]["messages"][-1]["content"][0]
    assert sent["is_error"] is True and "tried twice" in sent["content"] and "boom" not in sent["content"]
    done = events[-1]["message"]
    assert done["status"] == "ok" and "Zellis is on track" in done["text"]
    stored = await db_session.scalar(select(MessageRecord).where(MessageRecord.role == "zippy", MessageRecord.thread_id == thread))
    assert stored.display["failures"] == [{"tool": "list_team", "label": step["label"], "error": "KeyError: 'boom'"}]
    detail = (await api.get(f"/api/v2/assistant/threads/{thread}", headers=bearer(token))).json()
    assert detail["messages"][-1]["failed_steps"] == [step["label"]]  # it still shows as failed when the conversation is reopened


async def test_a_tool_that_breaks_once_is_not_a_failure(api, db_session, claude, broken_list):
    broken_list["times"] = 1
    user = await make_user(db_session, email="ae@beacon.test")
    token = token_for(user)
    thread = await _thread(api, token)
    claude.script = [_use("list_team"), _stream({"type": "text", "text": "Mahesh is on the team."})]

    events = await _ask(api, token, thread)

    assert next(e for e in events if e["type"] == "step")["error"] is False
    stored = await db_session.scalar(select(MessageRecord).where(MessageRecord.role == "zippy", MessageRecord.thread_id == thread))
    assert "failures" not in stored.display


async def test_an_empty_reply_is_asked_for_again_and_never_kept(api, db_session, claude):
    user = await make_user(db_session, email="ae@beacon.test")
    token = token_for(user)
    thread = await _thread(api, token)
    claude.script = [_stream({"type": "thinking"}), _stream({"type": "thinking"}, {"type": "text", "text": "Here it is."})]

    done = (await _ask(api, token, thread))[-1]["message"]

    assert done["text"] == "Here it is." and done["status"] == "ok"
    assert len(claude.requests) == 2
    assert claude.requests[0]["body"]["messages"] == claude.requests[1]["body"]["messages"]


async def test_two_empty_replies_still_say_something(api, db_session, claude):
    user = await make_user(db_session, email="ae@beacon.test")
    token = token_for(user)
    thread = await _thread(api, token)
    claude.script = [_stream({"type": "thinking"}), _stream({"type": "thinking"})]

    done = (await _ask(api, token, thread))[-1]["message"]

    assert done["text"] == WROTE_NOTHING and done["status"] == "error"
    # Nothing to replay, so the next question starts clean.
    claude.script = [_stream({"type": "text", "text": "Back."})]
    assert (await _ask(api, token, thread))[-1]["message"]["text"] == "Back."


async def test_a_failed_call_is_tried_once_more_and_its_cost_survives(api, db_session, gtm_app):
    answers = [httpx2.Response(500, json={"type": "error", "error": {"type": "api_error", "message": "down"}}), httpx2.Response(200, headers={"content-type": "text/event-stream"}, content=_stream({"type": "text", "text": "Answered."}))]
    client = anthropic.AsyncAnthropic(api_key="test", max_retries=0, http_client=anthropic.DefaultAsyncHttpxClient(transport=httpx2.MockTransport(lambda request: answers.pop(0))))
    gtm_app.dependency_overrides[ai.claude_client] = lambda: client
    user = await make_user(db_session, email="ae@beacon.test")
    token = token_for(user)
    thread = await _thread(api, token)

    done = (await _ask(api, token, thread))[-1]["message"]

    assert done["text"] == "Answered."
    logged = (await db_session.execute(text("SELECT outcome FROM ai_calls WHERE feature = 'zippy' ORDER BY id"))).scalars().all()
    assert logged == ["error", "end_turn"]


async def test_when_claude_stays_down_the_person_hears_what_was_read_and_why(api, db_session, gtm_app):
    answers = [
        httpx2.Response(200, headers={"content-type": "text/event-stream"}, content=_use("list_team")),
        httpx2.Response(500, json={"type": "error", "error": {"type": "api_error", "message": "down"}}),
        httpx2.Response(500, json={"type": "error", "error": {"type": "api_error", "message": "down"}}),
    ]
    client = anthropic.AsyncAnthropic(api_key="test", max_retries=0, http_client=anthropic.DefaultAsyncHttpxClient(transport=httpx2.MockTransport(lambda request: answers.pop(0))))
    gtm_app.dependency_overrides[ai.claude_client] = lambda: client
    user = await make_user(db_session, email="ae@beacon.test")
    token = token_for(user)
    thread = await _thread(api, token)

    done = (await _ask(api, token, thread))[-1]["message"]

    assert done["status"] == "error"
    assert "Claude returned an error" in done["text"] and "I did get this far" in done["text"]
    assert "hit a problem" not in done["text"]
    stored = await db_session.scalar(select(MessageRecord).where(MessageRecord.role == "zippy", MessageRecord.thread_id == thread))
    assert stored.display["failures"][0]["tool"] == "claude"


async def test_a_thread_a_dead_turn_left_open_answers_the_next_question(api, db_session, claude):
    """As production stored them on 2 Nov: the model's tool call, then nothing."""
    user = await make_user(db_session, email="ae@beacon.test")
    token = token_for(user)
    thread = await _thread(api, token)
    open_call = {"role": "assistant", "content": [{"type": "tool_use", "id": "toolu_old", "name": "find_records", "input": {"query": "Zellis"}}]}
    db_session.add(MessageRecord(thread_id=thread, seq=0, role="user", api_messages=[], display={"text": "Zellis?"}))
    db_session.add(MessageRecord(thread_id=thread, seq=1, role="zippy", api_messages=[{"role": "user", "content": "Zellis?"}, open_call], display={"text": "Zippy hit a problem answering. Try again."}, status="error"))
    await db_session.flush()
    claude.script = [_stream({"type": "text", "text": "Working again."})]

    done = (await _ask(api, token, thread))[-1]["message"]

    assert done["text"] == "Working again."
    sent = claude.requests[0]["body"]["messages"]
    assert sent[1] == open_call
    assert sent[2] == {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "toolu_old", "content": UNFINISHED, "is_error": True}]}


def test_closing_a_conversation_leaves_answered_calls_as_they_are():
    answered = [
        {"role": "user", "content": "Hi"},
        {"role": "assistant", "content": [{"type": "tool_use", "id": "a", "name": "x", "input": {}}]},
        {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "a", "content": "ok"}]},
        {"role": "assistant", "content": [{"type": "text", "text": "Done"}]},
    ]
    assert closed(answered) == answered


async def test_a_card_a_broken_tool_made_does_not_survive_its_retry(db_session):
    user = await make_user(db_session, email="ae@beacon.test")

    async def half_done(ctx, params):
        ctx.cards.append({"id": "half"})
        raise ValueError("broke after the card")

    class Nothing(toolkit.BaseModel):
        pass

    tool = Tool("half", "x", Nothing, half_done, "x", lambda p: "Did it")
    ctx = toolkit.ToolContext(session=db_session, actor=None, tz="UTC", thread_id=user)
    result, is_error, _ = await toolkit.run({"half": tool}, "half", {}, ctx)
    assert is_error and ctx.cards == [] and ctx.failures[0]["tool"] == "half" and "tried twice" in result


async def test_system_health_counts_failed_turns_by_day_and_tool_for_admins_only(api, db_session, claude, broken_list):
    rep = await make_user(db_session, email="ae@beacon.test")
    admin = await make_user(db_session, email="boss@beacon.test", role="admin")
    token = token_for(rep)
    thread = await _thread(api, token)
    claude.script = [_use("list_team"), _stream({"type": "text", "text": "Without the team."}), _stream({"type": "text", "text": "Fine."})]
    await _ask(api, token, thread)
    await _ask(api, token, thread, "And now?")

    assert (await api.get("/api/v2/assistant/health", headers=bearer(token))).status_code == 403
    health = (await api.get("/api/v2/assistant/health", headers=bearer(token_for(admin)))).json()

    assert len(health["days"]) == 7
    assert health["days"][-1]["answers"] == 2 and health["days"][-1]["failed"] == 1
    assert health["tools"] == [{"tool": "list_team", "failures": 1}]
    assert "And now" not in json.dumps(health)


async def test_a_refused_question_still_has_a_stored_answer(api, db_session, claude):
    """Nothing about an account here: the same rule when the model declines."""
    user = await make_user(db_session, email="ae@beacon.test")
    await make_account(db_session, name="Zellis")
    token = token_for(user)
    thread = await _thread(api, token)
    claude.script = [_stream(stop="refusal")]

    done = (await _ask(api, token, thread))[-1]["message"]

    assert done["status"] == "refused" and done["text"]
