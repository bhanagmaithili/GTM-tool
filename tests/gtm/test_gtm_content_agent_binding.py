"""S3: the Studio agent chosen on a new-flow channel's Draft step, and the in-CRM stub agent.
Flag off or no choice = today's agent, untouched; a named agent is its own slot; a named agent with no ready slot leaves the step for a person; the stub answers inside the CRM in four modes.
Studio is never called: runs are only queued, and the stub's answers go through the normal finish."""
from __future__ import annotations

import uuid
from datetime import date, datetime

from sqlalchemy import select

from gtm.modules.content.models import ContentPieceRecord
from gtm.modules.content_sequences import agent, agent_binding, agent_gate, agent_stub, run_steps, runner
from gtm.modules.content_sequences.models import ContentRunRecord, ContentSequenceRecord
from gtm.modules.marketing_plan import channel_template
from gtm.modules.sourcing.models import StudioJobSlotRecord, StudioRunRecord
from tests.gtm.test_gtm_content_sequence_agent import BASE, _on, _setup, _slots, _the_run

REAL = f"{agent_binding.SLOT_PREFIX}real"


def _tpl(name: str | None, **more) -> dict:
    return {"template": {"steps": [{"kind": "theme_request"}, {"kind": "agent", "studio_agent": name}, {"kind": "review"}]}, **more}


def _channel(monkeypatch, *, on: bool, setup: dict | None):
    async def new_flow_on(session, seq):
        return on

    async def setup_of(session, seq):
        return setup

    monkeypatch.setattr(run_steps, "new_flow_on", new_flow_on)
    monkeypatch.setattr(agent_binding, "_setup_of", setup_of)
    monkeypatch.setattr(channel_template, "STUDIO_AGENTS", (("stub (test)", "Stub"), ("real", "Real"), ("ghost", "Ghost")))


async def _real_slot(session, ready=True):
    session.add(StudioJobSlotRecord(key=REAL, kind="agent", schedule="", enabled=ready, studio_id="id-real"))
    await session.flush()


async def _queue_one(api, db_session, notes=None):
    sid, _, mine, _, admin = await _setup(api, db_session)
    await _slots(db_session)
    await _on(api, admin)
    await runner.sweep(db_session, date(2026, 11, 18))
    run = await _the_run(api, mine, sid)
    await api.patch(f"{BASE}/runs/{run['id']}", headers=mine, json={"theme": "Encore recap", "references": "https://example.com/x", **({"notes": notes} if notes else {})})
    await runner.sweep(db_session, date(2026, 11, 18))
    return (await db_session.scalars(select(StudioRunRecord))).all(), await _the_run(api, mine, sid)


def test_the_reader_takes_the_agent_step_of_the_channel_template(monkeypatch):
    monkeypatch.setattr(channel_template, "STUDIO_AGENTS", (("stub (test)", "Stub"),))
    assert agent_binding._template_agent(_tpl("stub (test)")) == "stub (test)"
    assert agent_binding._template_agent(_tpl(None)) == "" and agent_binding._template_agent({}) == "" and agent_binding._template_agent(None) == ""
    assert agent_binding._template_agent(_tpl("any-slot-suffix")) == "any-slot-suffix"  # the name is checked against the CRM's Studio slots when the template is saved (CP1) and when the run starts, not here


def test_the_reader_skips_switched_off_steps_and_other_agent_actions_and_ignores_the_other_fields(monkeypatch):
    monkeypatch.setattr(channel_template, "STUDIO_AGENTS", (("stub (test)", "Stub"), ("real", "Real")))

    def tpl(*steps):
        return {"template": {"steps": list(steps)}}

    assert agent_binding._template_agent(tpl({"kind": "agent", "studio_agent": "real", "enabled": False})) == ""
    assert agent_binding._template_agent(tpl({"kind": "agent", "studio_agent": "real", "agent_action": "checker"})) == ""
    assert agent_binding._template_agent(tpl({"kind": "agent", "studio_agent": "real", "agent_action": "package"}, {"kind": "agent", "studio_agent": "stub (test)", "agent_action": "draft"})) == "stub (test)"
    assert agent_binding._template_agent(tpl({"kind": "agent", "studio_agent": "real", "who": "agent", "starts": "previous", "due": "3"})) == "real"  # the other keys are tolerated
    assert agent_binding._template_agent(tpl({"kind": "agent", "studio_agent": "real", "enabled": False}, {"kind": "agent", "studio_agent": "stub (test)"})) == "stub (test)"


def test_each_stage_role_reads_its_own_step_in_cp1s_shape(monkeypatch):
    from types import SimpleNamespace as N

    def step(kind, action=None, agent=None, label=None, enabled=True):
        return N(kind=kind, agent_action=action, studio_agent=agent, label=label, enabled=enabled)

    steps = [step("theme_request"), step("agent", "research", "researcher"), step("agent", None, "drafter"), step("review", "checker", "chk"), step("approve"), step("publish", "package", "pkg"), step("agent", "draft", "off", enabled=False)]
    monkeypatch.setattr(agent_binding.channel_template, "template_of", lambda setup: N(steps=steps))
    pick = lambda action: agent_binding._template_agent({}, None, action)  # noqa: E731
    assert (pick("draft"), pick("research"), pick("checker"), pick("package")) == ("drafter", "researcher", "chk", "pkg")
    assert agent_binding.ACTION_OF["recheck"] == "checker" and agent_binding.ACTION_OF["redraft"] == "draft"
    steps[3].studio_agent = "none"  # a stage with no agent named: nothing to route to
    steps[5].enabled = False
    assert (pick("checker"), pick("package")) == ("", "")
    steps[2].agent_action, steps[2].studio_agent = "checker", "wrong-kind"  # an agent step acting as the checker still counts (any kind)
    assert pick("checker") == "wrong-kind"


def test_the_stub_modes():
    for mode, partial in (("good", False), ("truncated", True), ("malformed", False), ("empty", False)):
        out, was = agent_stub.answer(mode, theme="Encore recap", notes="stub: " + mode, name="Weekly post", channel="LinkedIn", persona="Head of Implementation")
        assert was is partial
        assert (mode == "malformed") == (not out.endswith("}"))
    assert agent_stub.mode_of("stub: Truncated please", {"stub_mode": "empty"}) == "truncated"  # the notes win
    assert agent_stub.mode_of(None, {"stub_mode": "empty"}) == "empty" and agent_stub.mode_of(None, {"stub_mode": "x"}) == "good" and agent_stub.mode_of("", None) == "good"


async def test_flag_off_keeps_todays_agent_even_when_the_template_names_one(api, db_session, monkeypatch):
    _channel(monkeypatch, on=False, setup=_tpl("stub (test)"))
    queued, run = await _queue_one(api, db_session)
    assert len(queued) == 1 and queued[0].job_slot == agent.PIPELINE_SLOT and "studio_agent" not in queued[0].request and run["agent_state"] == "queued"


async def test_a_new_flow_run_with_an_old_approved_sequence_and_no_agent_named_is_refused_and_no_paid_call_is_made(api, db_session, monkeypatch):
    for setup in (_tpl(None), _tpl("none"), {}):  # no agent on the step, "none", and no template at all
        _channel(monkeypatch, on=True, setup=setup)
        queued, run = await _queue_one(api, db_session)  # the sequence is approved and has its own pipeline agent step: it is never read
        assert queued == [], setup  # not even today's paid draft agent
        record = await db_session.get(ContentRunRecord, uuid.UUID(run["id"]))
        assert record.sequence_id is not None and (record.agent_state, record.agent_message) == ("waiting", "Pick the agent for this step first."), setup
        await db_session.rollback()


async def test_a_named_agent_queues_on_its_slot_with_the_contract_version(api, db_session, monkeypatch):
    _channel(monkeypatch, on=True, setup=_tpl("real"))
    await _real_slot(db_session)
    queued, _ = await _queue_one(api, db_session)
    assert len(queued) == 1 and queued[0].job_slot == REAL and queued[0].workflow_id == "id-real" and queued[0].status == "queued"
    assert queued[0].request["studio_agent"] == "real" and queued[0].request["contract_version"] == "1.0" and queued[0].request["stage"] == "draft"


async def test_a_named_agent_that_is_not_set_up_leaves_the_step_for_a_person_and_never_runs_another_agent(api, db_session, monkeypatch):
    _channel(monkeypatch, on=True, setup=_tpl("ghost"))
    queued, run = await _queue_one(api, db_session)
    assert queued == []
    record = await db_session.get(ContentRunRecord, uuid.UUID(run["id"]))
    seq = await db_session.get(ContentSequenceRecord, record.sequence_id)
    why = await agent.start_draft(db_session, seq, record, await run_steps.steps_for(db_session, seq.id, record), datetime(2026, 11, 18))
    assert "'ghost'" in why and "for a person" in why
    assert (await db_session.scalars(select(StudioRunRecord))).all() == []
    await _real_slot(db_session, ready=False)


async def test_the_stub_good_lands_a_draft_in_review_and_send_with_no_studio_call(api, db_session, monkeypatch):
    _channel(monkeypatch, on=True, setup=_tpl("stub (test)"))
    queued, run = await _queue_one(api, db_session)
    assert len(queued) == 1 and queued[0].status == "succeeded" and queued[0].request["contract_version"] == "1.0"  # answered in the CRM: never left queued for Studio
    assert run["agent_state"] == "drafted"
    piece = await db_session.get(ContentPieceRecord, uuid.UUID(run["piece_id"]))
    assert piece.status == "draft" and "Encore recap" in piece.title and "no agent was called" in piece.body and piece.posted_url is None


async def test_the_stub_in_each_failure_mode_shows_needs_attention_with_the_reason(api, db_session, monkeypatch):
    for mode in ("truncated", "malformed", "empty"):
        _channel(monkeypatch, on=True, setup=_tpl("stub (test)"))
        queued, run = await _queue_one(api, db_session, notes=f"stub: {mode}")
        assert queued[-1].status == "succeeded" and run["agent_state"] == agent_gate.STATE, (mode, run["agent_state"])  # S0b's one visible state; nothing retried or spent
        assert (run["agent_message"] or "").startswith("Needs attention: ") and len(run["agent_message"]) > 30, (mode, run["agent_message"])
        await db_session.rollback()


async def test_the_stub_mode_can_also_be_a_channel_setting(api, db_session, monkeypatch):
    _channel(monkeypatch, on=True, setup=_tpl("stub (test)", stub_mode="empty"))
    _, run = await _queue_one(api, db_session)
    assert run["agent_state"] == agent_gate.STATE and "no draft text" in (run["agent_message"] or "")


async def _for(monkeypatch, db_session, setup, stage, steps=None):
    from types import SimpleNamespace as N

    from gtm.modules.content_sequences import run_steps

    async def on(session, seq):
        return True

    async def setup_of(session, seq):
        return setup

    monkeypatch.setattr(run_steps, "new_flow_on", on)
    monkeypatch.setattr(agent_binding, "_setup_of", setup_of)
    if steps is not None:
        monkeypatch.setattr(channel_template, "template_of", lambda _setup: N(steps=[N(label=None, enabled=True, **step) for step in steps]))
    return await agent_binding.for_stage(db_session, N(), N(), stage)


async def test_a_later_stage_with_no_agent_on_its_own_step_follows_a_stub_drafter(db_session, monkeypatch):
    for stage in ("redraft", "recheck", "package"):  # (a) the draft agent is the stub: the stub answers the stage locally
        bound = await _for(monkeypatch, db_session, _tpl("stub (test)"), stage)
        assert bound is not None and bound.stub and not bound.refusal, stage


async def test_a_later_stage_with_no_agent_on_its_own_step_is_refused_for_a_real_drafter(db_session, monkeypatch):
    for stage in ("recheck", "package"):  # (b) a real draft agent is never reused as checker or packager, and never the old slot
        refused = await _for(monkeypatch, db_session, _tpl("some-real-agent"), stage)
        assert refused is not None and refused.refusal == agent_binding.PICK and not refused.stub, stage


async def test_a_name_on_the_stages_own_step_wins_over_the_stub_drafter(db_session, monkeypatch):
    steps = [{"kind": "agent", "agent_action": None, "studio_agent": "stub (test)"}, {"kind": "review", "agent_action": "checker", "studio_agent": "chk"}, {"kind": "publish", "agent_action": "package", "studio_agent": "pkg"}]
    for stage, want in (("recheck", "chk"), ("package", "pkg")):  # (c)
        bound = await _for(monkeypatch, db_session, {}, stage, steps)
        assert bound is not None and bound.name == want and not bound.stub and bound.slot_key == f"marketing.agent.{want}", stage
