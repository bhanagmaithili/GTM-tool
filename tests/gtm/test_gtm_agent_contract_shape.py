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
    assert _problem(PIECE, fx.TOO_SHORT) is None  # a length outside the range is a warning (length_warning), never a problem
    assert ac.answer_problem(PIECE, {"status": "succeeded"}, {"title": "t", "body": "x" * 130_000}, None) is None


def test_a_short_community_answer_needs_no_title():
    assert ac.answer_problem(COMMUNITY, {"status": "succeeded"}, {"title": "", "body": "A short helpful reply, no link."}, None) is None


def test_the_length_ranges_are_one_block_and_a_length_outside_is_a_plain_warning():
    assert ac.DEFAULT_LIMITS == {"piece": (200, 120_000), "ai_answers": (200, 60_000), "community_answer": (20, 6_000)}
    assert ac.length_warning(PIECE, "x" * 130_000) == "Length 130,000 is above the 120,000 limit for Piece"
    assert ac.length_warning(PIECE, "x" * 50) == "Length 50 is below the 200 minimum for Piece"
    assert ac.length_warning(PIECE, "x" * 5000) is None
    assert ac.length_warning(COMMUNITY, "x" * 7000) == "Length 7,000 is above the 6,000 limit for Community answer"
    assert ac.length_warning(ac.contract_for("draft", "ai_answers"), "x" * 61_000) == "Length 61,000 is above the 60,000 limit for AI answers"


def test_the_stored_override_is_validated_and_anything_invalid_keeps_its_default():
    assert ac.parse_limits(None) == ac.DEFAULT_LIMITS and ac.parse_limits("not json") == ac.DEFAULT_LIMITS
    got = ac.parse_limits('{"piece": {"min": 100, "max": 500}, "community_answer": {"min": 9, "max": 3}, "ai_answers": {"min": "a", "max": 9}, "other": {"min": 1, "max": 2}}')
    assert got == {"piece": (100, 500), "ai_answers": (200, 60_000), "community_answer": (20, 6_000)}  # the valid entry only; no unknown type, no min >= max, no text
    assert ac.length_warning(PIECE, "x" * 600, got) == "Length 600 is above the 500 limit for Piece"
    assert ac.parse_limits({"piece": {"min": True, "max": 5}}) == ac.DEFAULT_LIMITS


def _seq(channel="Blog articles"):
    return SimpleNamespace(channel=channel, piece_kind="article", program="A Be found", id="s")


@pytest.fixture
def flow(monkeypatch):
    state = {"on": True}

    async def on(session, seq):
        return state["on"]

    async def settings(session):
        return SimpleNamespace(event_sweeps=state.get("sweeps", {}))

    monkeypatch.setattr(run_steps, "new_flow_on", on)
    monkeypatch.setattr(agent_gate, "load_settings", settings)
    return state


async def test_post_check_drops_a_bad_draft_and_keeps_a_good_one_on_a_new_flow_channel(flow):
    parsed, found, saying = _read(fx.TRUNCATED_NO_STATUS_CHANGE)
    out = await agent_gate.post_check(None, _seq(), parsed, found, "notes", {"v": 1}, saying)
    assert out[0] == [] and out[1] is None and out[2] is None and "cut off" in out[3]
    parsed, found, saying = _read(fx.GOOD_V10)
    assert await agent_gate.post_check(None, _seq(), parsed, found, "n", {"v": 1}, saying) == (found, "n", {"v": 1}, None)


async def test_a_length_outside_the_range_lands_the_draft_with_a_warning_and_the_override_changes_the_limit(flow):
    parsed, found, saying = _read(fx.GOOD_V10)
    flow["sweeps"] = {ac.LIMITS_KEY: {"piece": {"min": 10, "max": 100}}}
    got, notes, checked, error = await agent_gate.post_check(None, _seq(), parsed, found, "n", {"v": 1}, saying)
    assert error is None and got[0]["body"] == found[0]["body"] and got[0]["warning"].startswith("Length ") and "above the 100 limit for Piece" in got[0]["warning"] and (notes, checked) == ("n", {"v": 1})
    flow["sweeps"] = {}
    parsed, found, saying = _read(fx.TOO_SHORT)
    got = (await agent_gate.post_check(None, _seq(), parsed, found, None, None, saying))[0]
    assert got[0]["warning"] == "Length 10 is below the 200 minimum for Piece"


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
