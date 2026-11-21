"""Slice 0b: the post-receive shape check and the one visible state, "Needs attention". Recorded Studio answers as fixtures; Studio is never called, nothing is retried or spent, no network."""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from gtm.modules.content_sequences import agent_contract as ac
from gtm.modules.content_sequences import agent_gate, pipeline, run_steps
from tests.gtm import studio_answers as fx

PIECE = ac.contract_for("draft", "piece")
COMMUNITY = ac.contract_for("draft", "community_answer")


def _read(answer):
    parsed = pipeline.answer(fx.as_string(answer) if isinstance(answer, dict) else answer)
    saying = pipeline.failure(parsed)
    found = pipeline.draft_of(parsed)[0] if parsed is not None and saying is None else []
    return parsed, found, saying


def _problem(rule, answer):
    parsed, found, saying = _read(answer)
    return ac.answer_problem(rule, parsed, found[0] if found else None, saying)


@pytest.mark.parametrize("answer", [fx.GOOD_V10, fx.GOOD_PAGE, fx.GOOD_ENVELOPE])
def test_a_good_answer_fits_the_contract(answer):
    assert _problem(PIECE, answer) is None


def test_each_bad_answer_gets_one_plain_reason():
    assert _problem(PIECE, fx.MALFORMED) == "Studio's answer could not be read"
    assert "brief: topic" in _problem(PIECE, fx.FAILED_MISSING)  # Studio's own reason
    assert "output was cut off" in _problem(PIECE, fx.TRUNCATED)  # partial, with Studio's reason
    assert "cut off" in _problem(PIECE, fx.TRUNCATED_NO_STATUS_CHANGE)  # flagged only by _truncated_repaired
    assert _problem(PIECE, fx.EMPTY_BODY) == "Studio sent back no draft text"
    assert _problem(PIECE, fx.NO_TITLE) == "Studio's draft has no title"
    assert "too short" in _problem(PIECE, fx.TOO_SHORT)
    assert "too long" in ac.answer_problem(PIECE, {"status": "succeeded"}, {"title": "t", "body": "x" * 130_000}, None)


def test_a_short_community_answer_needs_no_title_and_a_long_one_is_too_long():
    assert ac.answer_problem(COMMUNITY, {"status": "succeeded"}, {"title": "", "body": "A short helpful reply, no link."}, None) is None
    assert "too long" in ac.answer_problem(COMMUNITY, {"status": "succeeded"}, {"title": "", "body": "x" * 7000}, None)


def _seq(channel="Blog articles"):
    return SimpleNamespace(channel=channel, piece_kind="article", program="A Be found", id="s")


@pytest.fixture
def flow(monkeypatch):
    state = {"on": True}

    async def on(session, seq):
        return state["on"]

    monkeypatch.setattr(run_steps, "new_flow_on", on)
    return state


async def test_post_check_drops_a_bad_draft_and_keeps_a_good_one_on_a_new_flow_channel(flow):
    parsed, found, saying = _read(fx.TRUNCATED_NO_STATUS_CHANGE)
    out = await agent_gate.post_check(None, _seq(), parsed, found, "notes", {"v": 1}, saying)
    assert out[0] == [] and out[1] is None and out[2] is None and "cut off" in out[3]
    parsed, found, saying = _read(fx.GOOD_V10)
    assert await agent_gate.post_check(None, _seq(), parsed, found, "n", {"v": 1}, saying) == (found, "n", {"v": 1}, None)


async def test_old_channels_keep_every_answer_exactly_as_before(flow):
    flow["on"] = False
    parsed, found, saying = _read(fx.TRUNCATED_NO_STATUS_CHANGE)
    assert found and await agent_gate.post_check(None, _seq(), parsed, found, None, None, saying) == (found, None, None, saying)
    flow["on"] = True
    parsed, found, saying = _read(fx.EMPTY_BODY)  # a channel type with no written contract is never checked
    assert await agent_gate.post_check(None, _seq("Review sites"), parsed, found, None, None, saying) == (found, None, None, saying)


async def test_needs_attention_sets_the_state_the_message_the_task_and_the_piece_comment(flow, monkeypatch):
    made, events = [], []
    monkeypatch.setattr(agent_gate.service, "make_step_task", lambda *a, **k: _async(made.append((a, k))))
    session = SimpleNamespace(add=events.append)
    run = SimpleNamespace(agent_state="queued", agent_message="x", period_start="2026-11-16", piece_id="p1")
    step = SimpleNamespace(kind="agent", agent="pipeline")
    assert await agent_gate.needs_attention(session, _seq(), run, [step], "the output was cut off.", "now") is True
    assert run.agent_state == "needs_attention" and run.agent_message.startswith("Needs attention: the output was cut off. Nothing was retried or spent.")
    assert len(made) == 1 and made[0][1]["note"] == run.agent_message and events[0].body == run.agent_message
    flow["on"] = False
    run.agent_state = "queued"
    assert await agent_gate.needs_attention(session, _seq(), run, [step], "why", "now") is False and run.agent_state == "queued"


async def _async(value):
    return value
