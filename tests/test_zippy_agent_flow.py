"""Zippy agent loop: date awareness, degraded retrieval, truncated tool calls.

* Zippy was never told today's date, so "tomorrow" landed on a guessed day.
* A Qdrant outage made every turn 500 (the retrieval preview runs each turn).
* A response cut off at max_tokens mid tool call was executed anyway, with
  truncated arguments.
* tool_trace stored whole transcripts and email threads.
The Anthropic client, database and tools are faked.
"""
from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from types import SimpleNamespace
from uuid import uuid4

import pytest

from app.models.zippy import ZippyMessage
from app.services import zippy_agent
from app.services.knowledge_search import KnowledgeSearchUnavailable
from app.services.zippy_tools import ToolOutcome


def test_trace_keeps_args_small():
    compact = zippy_agent.compact_for_trace(
        {"transcript": "x" * 20_000, "ids": list(range(50)), "n": 3}
    )
    assert len(compact["transcript"]) < 400 and compact["transcript"].endswith("(20000 chars)")
    assert len(compact["ids"]) == zippy_agent.TRACE_MAX_ITEMS + 1
    assert compact["n"] == 3


def test_time_note_carries_the_users_date_and_offset():
    now = datetime(2026, 10, 25, 20, 30, tzinfo=timezone.utc)
    note = zippy_agent.current_time_note("Asia/Kolkata", now)
    assert "Monday 26 October 2026, 02:00" in note
    assert "UTC+05:30" in note
    assert "2026-10-26T09:00:00+05:30" in note


def test_timezone_falls_back_from_browser_to_workspace_to_utc(monkeypatch):
    async def workspace(session):
        return {"workspace_timezone": "America/New_York"}

    monkeypatch.setattr("app.services.analytics_settings.get_analytics_settings", workspace)
    assert asyncio.run(zippy_agent.resolve_user_timezone(None, "Europe/London")) == "Europe/London"
    assert asyncio.run(zippy_agent.resolve_user_timezone(None, "Not/AZone")) == "America/New_York"

    async def broken(session):
        raise RuntimeError("db down")

    monkeypatch.setattr("app.services.analytics_settings.get_analytics_settings", broken)
    assert asyncio.run(zippy_agent.resolve_user_timezone(None, None)) == "UTC"


def test_history_tells_the_model_what_happened_to_a_proposal_and_drops_bodies():
    assistant = ZippyMessage(
        conversation_id=uuid4(),
        role="assistant",
        content="Review the change below.",
        artifacts=[
            {"type": "pending_action", "kind": "deal_update", "action_id": "a1", "status": "applied"},
            {"type": "poc_kickoff", "url": "/d", "body_text": "BODY " * 5000},
        ],
    )
    text = zippy_agent._to_api_messages([assistant])[0]["content"][0]["text"]
    assert "[deal_update proposal a1: applied]" in text
    assert "BODY BODY" not in text
    assert len(text) < 500


def test_only_the_last_proposal_per_deal_survives_a_turn():
    first = {"type": "pending_action", "kind": "deal_update", "deal_id": "d1", "action_id": "1"}
    second = {"type": "pending_action", "kind": "deal_update", "deal_id": "d1", "action_id": "2"}
    other = {"type": "pending_action", "kind": "deal_update", "deal_id": "d2", "action_id": "3"}
    doc = {"type": "mom", "url": "/x"}
    assert zippy_agent._latest_proposals_only([first, doc, second, other]) == [doc, second, other]


# ── run_turn with fakes ───────────────────────────────────────────────────────


class _Block(SimpleNamespace):
    def model_dump(self):
        return dict(self.__dict__)


def _text(text):
    return _Block(type="text", text=text)


def _tool_use(name, args, call_id="call_1"):
    return _Block(type="tool_use", name=name, input=args, id=call_id)


class FakeMessages:
    def __init__(self, responses):
        self.responses = list(responses)
        self.requests = []

    async def create(self, **kwargs):
        # Snapshot: the loop mutates these lists after the call.
        self.requests.append({
            "system": kwargs["system"],
            "messages": [dict(m, content=list(m["content"])) for m in kwargs["messages"]],
        })
        return self.responses.pop(0)


class FakeSession:
    def add(self, obj):
        pass

    async def flush(self):
        pass

    async def commit(self):
        pass


@pytest.fixture
def turn_fakes(monkeypatch):
    convo = SimpleNamespace(id=uuid4(), updated_at=None)

    async def load_convo(session, **kwargs):
        return convo

    async def recent(session, **kwargs):
        return [ZippyMessage(conversation_id=convo.id, role="user", content=kwargs.get("_text", "hi"))]

    async def prompt(session):
        return "SYSTEM PROMPT"

    async def tz(session, requested):
        return "Asia/Kolkata"

    monkeypatch.setattr(zippy_agent, "_load_or_create_conversation", load_convo)
    monkeypatch.setattr(zippy_agent, "_load_recent_messages", recent)
    monkeypatch.setattr(zippy_agent, "_resolve_system_prompt", prompt)
    monkeypatch.setattr(zippy_agent, "resolve_user_timezone", tz)

    def install(responses, search=None, execute=None):
        messages = FakeMessages(responses)
        monkeypatch.setattr(zippy_agent, "get_anthropic_client", lambda: SimpleNamespace(messages=messages))

        async def no_hits(*a, **k):
            return []

        monkeypatch.setattr(zippy_agent, "search_knowledge", search or no_hits)
        calls = []

        async def default_execute(name, args, **kwargs):
            calls.append((name, args, kwargs))
            return ToolOutcome(result_text="ok")

        monkeypatch.setattr(zippy_agent, "execute_tool", execute or default_execute)
        return messages, calls

    return convo, install


def _run(message="What changed on Acme?"):
    return asyncio.run(zippy_agent.run_turn(FakeSession(), user_id=uuid4(), user_message=message))


def test_qdrant_outage_degrades_to_no_preview(turn_fakes):
    _convo, install = turn_fakes

    async def down(*a, **k):
        raise KnowledgeSearchUnavailable("connection refused")

    install([SimpleNamespace(stop_reason="end_turn", content=[_text("Here's what I know.")])], search=down)
    turn = _run()
    assert turn.content == "Here's what I know."
    assert turn.citations == []


def test_date_note_rides_after_the_cache_anchor_not_in_the_system_prompt(turn_fakes):
    _convo, install = turn_fakes
    messages, _ = install([SimpleNamespace(stop_reason="end_turn", content=[_text("ok")])])
    _run()
    request = messages.requests[0]
    # System prompt stays one byte-stable cached block.
    assert len(request["system"]) == 1 and request["system"][0]["text"] == "SYSTEM PROMPT"
    user_blocks = request["messages"][0]["content"]
    assert user_blocks[0]["cache_control"] == {"type": "ephemeral"}
    assert user_blocks[-1]["text"].startswith("[Current date and time]")


def test_tool_call_cut_off_at_max_tokens_is_not_executed(turn_fakes):
    _convo, install = turn_fakes
    messages, calls = install([
        SimpleNamespace(stop_reason="max_tokens", content=[_tool_use("generate_poc_ppt", {"client_name": "Ac"})]),
        SimpleNamespace(stop_reason="end_turn", content=[_text("Retrying needed.")]),
    ])
    turn = _run()
    assert calls == []
    tool_result = messages.requests[1]["messages"][-1]["content"][0]
    assert tool_result["type"] == "tool_result" and tool_result["is_error"] is True
    assert "NOT run" in tool_result["content"]
    assert turn.content == "Retrying needed."


def test_tools_get_the_conversation_context_and_traces_are_compact(turn_fakes):
    convo, install = turn_fakes
    _messages, calls = install([
        SimpleNamespace(stop_reason="tool_use", content=[_tool_use("generate_mom", {"transcript": "y" * 30_000})]),
        SimpleNamespace(stop_reason="end_turn", content=[_text("Done.")]),
    ])
    turn = _run()
    name, _args, kwargs = calls[0]
    assert name == "generate_mom"
    assert kwargs["context"].conversation_id == convo.id
    assert len(turn.tool_trace[0]["args"]["transcript"]) < 400
