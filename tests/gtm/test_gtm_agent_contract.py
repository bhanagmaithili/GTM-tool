"""Slice 0a: the written agent contract and the pre-send check. Pure and fixture based: Studio is never called, nothing is spent, no network. The channel's new-flow flag is stood in for, so these run without a channel row."""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from gtm.modules.content_sequences import agent_contract as ac
from gtm.modules.content_sequences import agent_gate, pipeline, run_steps
from tests.gtm import studio_answers as fx

GOOD_INPUT = {"request": {"asset_type": "article", "channel": "Blog articles", "theme": "handover", "notes": None, "program": "A Be found"}, "format": "article", "cluster": "A Be found"}


def test_every_first_channel_type_has_a_written_draft_contract():
    for kind in ("piece", "ai_answers", "community_answer"):
        found = ac.contract_for("draft", kind)
        assert found is not None and found.min_chars < found.max_chars and "request.channel" in found.required
    assert ac.contract_for("draft", "listing") is None and ac.contract_for("package", "piece") is None and ac.contract_for("draft", None) is None


def test_a_complete_input_has_nothing_missing_and_each_missing_field_is_named():
    rule = ac.contract_for("draft", "piece")
    assert ac.missing_input(rule, GOOD_INPUT) == []
    gone = ac.missing_input(rule, {"request": {"asset_type": "article", "theme": "x"}, "format": "article"})
    assert gone == ["request.channel"]
    gone = ac.missing_input(rule, {"request": {"asset_type": "", "channel": "Blog", "theme": ""}, "format": ""})
    assert gone == ["request.asset_type", "format", "one of theme, notes"]
    assert "request.channel" in ac.pre_send_message(rule, ["request.channel"]) and "Nothing was spent" in ac.pre_send_message(rule, ["request.channel"])


def test_an_oversize_input_is_not_a_missing_field():
    rule = ac.contract_for("draft", "piece")
    big = {**GOOD_INPUT, "request": {**GOOD_INPUT["request"], "notes": "x" * 500_000}}
    assert ac.missing_input(rule, big) == []


def test_the_envelope_is_read_as_the_crm_shape_and_v10_answers_pass_unchanged():
    assert ac.normalise(fx.GOOD_V10) is fx.GOOD_V10
    read = ac.normalise(fx.GOOD_ENVELOPE)
    assert read["draft"] == {"title": "Closing the handover gap", "body": fx.BODY} and "result" not in read and read["contract_version"] == "1.0"
    assert ac.CONTRACT_VERSION == "1.0"


def _seq(channel: str, kind: str = "article", program: str = "A Be found"):
    return SimpleNamespace(channel=channel, piece_kind=kind, program=program, id="s")


def _run(theme: str | None = "handover", notes: str | None = None):
    return SimpleNamespace(theme=theme, notes=notes, agent_state=None, agent_message=None)


@pytest.fixture
def flow(monkeypatch):
    state = {"on": True}

    async def on(session, seq):
        return state["on"]

    monkeypatch.setattr(run_steps, "new_flow_on", on)
    return state


async def test_pre_send_on_a_new_flow_channel_waits_and_names_the_missing_input(flow):
    run = _run(theme=None)
    said = await agent_gate.pre_send(None, _seq("Blog articles"), run, SimpleNamespace(agent="pipeline"))
    assert said == "Not sent to Studio: missing one of theme, notes. Nothing was spent; it is sent once this is set."
    assert run.agent_state == "waiting" and run.agent_message == said and "Not sent to Studio" in said


async def test_pre_send_passes_a_complete_run_and_leaves_it_alone(flow):
    run = _run()
    assert await agent_gate.pre_send(None, _seq("Blog articles"), run, SimpleNamespace(agent="pipeline")) is None
    assert run.agent_state is None and run.agent_message is None


async def test_old_channels_and_other_agents_and_unwritten_types_are_never_checked(flow):
    empty = _run(theme=None)
    flow["on"] = False
    assert await agent_gate.pre_send(None, _seq("Blog articles"), empty, SimpleNamespace(agent="pipeline")) is None  # new flow off: today's behaviour
    flow["on"] = True
    assert await agent_gate.pre_send(None, _seq("Blog articles"), empty, SimpleNamespace(agent="sequence_run")) is None
    assert await agent_gate.pre_send(None, _seq("Review sites", "listing"), empty, SimpleNamespace(agent="pipeline")) is None  # a channel type with no contract yet
    assert empty.agent_state is None


async def test_the_build_check_catches_a_payload_with_a_hole_and_lets_a_good_one_through(flow):
    assert await agent_gate.build_gap(None, _seq("Blog articles"), GOOD_INPUT) is None
    said = await agent_gate.build_gap(None, _seq("Blog articles"), {**GOOD_INPUT, "format": ""})
    assert said and "format" in said
    flow["on"] = False
    assert await agent_gate.build_gap(None, _seq("Blog articles"), {"request": {}}) is None


def test_the_recorded_answers_are_read_by_the_existing_reader_as_before():
    assert pipeline.answer(fx.as_string(fx.GOOD_V10))["status"] == "succeeded"
    assert pipeline.answer(fx.MALFORMED) is None
