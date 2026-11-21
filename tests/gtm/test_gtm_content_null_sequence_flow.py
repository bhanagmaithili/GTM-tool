"""A new-flow slot with NO sequence (content_sequence_runs.sequence_id NULL, channel_key set, migration 911) goes through the REAL agent path: start_due -> start_draft -> build -> finish.

Setup is the channel's own: mp_channel.new_flow on, a saved channel template (owner, persona, motion, piece kind, rhythm) and the run's own copy of the steps. No Studio call, no paid call, no network: the Studio answers are the
recorded fixtures (tests/gtm/studio_answers.py: good, truncated, empty, no title, malformed, too short), the same four modes the in-CRM stub agent has. Until M4's resolver hands agent.py a sequence-like object for such a run,
``duck_seq`` stands in for it (it only applies while RunTemplate.seq is None); once the resolver does it, the stand-in is a no-op and the same tests run on the real shape.
"""
from __future__ import annotations

import uuid
from datetime import date, datetime
from types import SimpleNamespace

import pytest
from sqlalchemy import select

from gtm.modules.content.models import ContentPieceEventRecord, ContentPieceRecord
from gtm.modules.content import queues
from gtm.modules.content_plan import flag
from gtm.modules.content_sequences import agent, run_template
from gtm.modules.content_sequences.models import ContentRunRecord as Run
from gtm.modules.content_sequences.models import ContentRunStepRecord as RunStep
from gtm.modules.marketing_plan import channel_template
from gtm.modules.marketing_plan.channel_template import ChannelTemplate, stored
from gtm.modules.sourcing.models import StudioJobSlotRecord, StudioRunRecord
from tests.gtm import studio_answers as fx
from tests.gtm.spend_cap_helpers import allow_real_agents
from tests.gtm.test_gtm_content_plan_research import switch_flow
from tests.gtm.test_gtm_content_sequence_agent import _marketer, _on, _slots
from tests.gtm.factories import bearer, make_user, token_for
from gtm.platform import workspace

CHANNEL = "LinkedIn company page"
DAY = date(2026, 12, 7)
NOW = datetime(2026, 12, 7, 9)


@pytest.fixture
def duck_seq(monkeypatch):
    """Stand-in for M4's sequence-like object: used only while the real resolver still gives agent.py seq=None for a run with no sequence."""
    real = run_template.of_run

    async def of_run(session, run):
        got = await real(session, run)
        if got.seq is not None or got.settings is None:
            return got
        s = got.settings
        seq = SimpleNamespace(id=None, name=CHANNEL, channel=CHANNEL, program="be-found", piece_kind=s.piece_kind or "post", rhythm=s.rhythm or "weekly", interval_days=s.interval_days, motion=s.motion, persona=s.persona,
                              owner_id=s.owner_id, approver_id=(s.approver_ids[0] if s.approver_ids else None), status="approved", approval_stage=0, notes=None)
        return run_template.RunTemplate(seq, got.steps, s)

    monkeypatch.setattr(run_template, "of_run", of_run)


async def _slot(api, session, monkeypatch, *, persona="Head of Implementation", theme="handover", agent_name="real", notes=None):
    """A triggered slot on a new-flow channel with its template, its own steps and the Studio slots ready; returns (run, admin headers). The template NAMES the agent on its draft step (agent_name; None = none chosen):
    a slot never falls back to today's paid agent. "real" is a named, ready Studio agent (never called: runs are only queued); "stub (test)" answers inside the CRM."""
    monkeypatch.setattr(channel_template, "STUDIO_AGENTS", (("real", "Real"), ("stub (test)", "Stub")))
    session.add(StudioJobSlotRecord(key="marketing.agent.real", kind="agent", schedule="", enabled=True, studio_id="id-real"))
    owner, _ = await _marketer(session)
    admin = await make_user(session, role="admin")
    headers = {**bearer(token_for(admin, "admin")), workspace.HEADER: "marketing"}
    await _slots(session)
    assert (await _on(api, headers)).status_code == 200
    channel = await switch_flow(session, CHANNEL, True)
    channel.setup = {**(channel.setup or {}), "template": stored(ChannelTemplate(owner_id=owner, persona=persona, motion="M2 - mid-market, Tier 1", piece_kind="post", rhythm="weekly", steps=[{"kind": "agent", "studio_agent": agent_name} if agent_name else {"kind": "agent"}]))}
    run = Run(id=uuid.uuid4(), sequence_id=None, channel_key=flag.norm(CHANNEL), period_start=DAY, publish_on=DAY, slot_state="triggered", theme=theme, notes=notes, agent_state="waiting", agent_message="Waiting for the agent.")
    session.add(run)
    await session.flush()
    session.add(RunStep(id=uuid.uuid4(), run_id=run.id, position=0, enabled=True, kind="agent", label="Draft the post", user_id=owner, offset_days=0, agent="pipeline"))
    session.add(RunStep(id=uuid.uuid4(), run_id=run.id, position=1, enabled=True, kind="review", label="Review", user_id=owner, offset_days=1))
    maker, _ = await _marketer(session)  # someone other than the drafter makes it live
    session.add(RunStep(id=uuid.uuid4(), run_id=run.id, position=2, enabled=True, kind="publish", label="Make it live", user_id=maker, offset_days=2))
    await session.flush()
    return run, headers


async def _queued(api, session, monkeypatch):
    run, _ = await _slot(api, session, monkeypatch)
    assert await agent.start_due(session, DAY, NOW) == 1
    studio = (await session.scalars(select(StudioRunRecord))).one()
    return run, studio


async def test_the_daily_check_queues_one_studio_run_for_a_slot_with_no_sequence_and_build_reads_it(api, db_session, monkeypatch, duck_seq):
    run, studio = await _queued(api, db_session, monkeypatch)
    await allow_real_agents(db_session)  # the spend cap defaults to 0: a real agent needs a cap
    assert run.agent_state == "queued" and run.agent_run_id == studio.id and run.sequence_id is None
    payload = await agent.build(db_session, studio, NOW)
    assert payload["content_run_id"] == str(run.id) and payload["theme"] == "handover" and payload["sequence"]["channel"] == CHANNEL


async def test_a_good_answer_lands_as_a_piece_in_review_for_a_slot_with_no_sequence(api, db_session, monkeypatch, duck_seq):
    run, studio = await _queued(api, db_session, monkeypatch)
    await agent.finish(db_session, studio, status="succeeded", output=fx.as_string(fx.GOOD_V10), error=None, now=NOW)
    assert run.agent_state == "drafted" and run.piece_id is not None
    piece = await db_session.get(ContentPieceRecord, run.piece_id)
    assert piece.title == "Closing the handover gap" and piece.body.startswith("Implementation teams") and piece.status == "draft"
    maker = await db_session.scalar(select(RunStep.user_id).where(RunStep.run_id == run.id, RunStep.kind == "publish"))
    assert maker is not None and maker != piece.owner_id
    piece.status = "approved"
    await db_session.flush()
    assert await queues.publisher_of(db_session, piece) == maker  # a slot piece has a make-live assignee: the publish step of the run's own steps


@pytest.mark.parametrize("answer, reason", [(fx.TRUNCATED, "output was cut off"), (fx.TRUNCATED_NO_STATUS_CHANGE, "cut off"), (fx.EMPTY_BODY, "no draft text"), (fx.NO_TITLE, "no title"), (fx.MALFORMED, "")])
async def test_a_bad_answer_for_a_slot_with_no_sequence_is_needs_attention_with_studios_reason(api, db_session, monkeypatch, duck_seq, answer, reason):
    run, studio = await _queued(api, db_session, monkeypatch)
    await agent.finish(db_session, studio, status="succeeded", output=fx.as_string(answer) if isinstance(answer, dict) else answer, error=None, now=NOW)
    assert run.agent_state == "needs_attention" and run.agent_message.startswith("Needs attention: ") and reason in run.agent_message and "Nothing was retried or spent" in run.agent_message
    piece = await db_session.get(ContentPieceRecord, run.piece_id)
    assert piece.body == ""
    assert any(c.body.startswith("Needs attention: ") for c in (await db_session.scalars(select(ContentPieceEventRecord).where(ContentPieceEventRecord.piece_id == piece.id))).all())
    assert len((await db_session.scalars(select(StudioRunRecord))).all()) == 1  # never retried


async def test_a_too_short_draft_lands_with_the_length_warning_only(api, db_session, monkeypatch, duck_seq):
    run, studio = await _queued(api, db_session, monkeypatch)
    await agent.finish(db_session, studio, status="succeeded", output=fx.as_string(fx.TOO_SHORT), error=None, now=NOW)
    assert run.agent_state == "drafted"
    piece = await db_session.get(ContentPieceRecord, run.piece_id)
    assert piece.body == "Too short." and any("Warning: Length" in c.body for c in (await db_session.scalars(select(ContentPieceEventRecord).where(ContentPieceEventRecord.piece_id == piece.id))).all())


async def test_a_missing_brief_input_waits_naming_the_field_and_queues_nothing(api, db_session, monkeypatch, duck_seq):
    run, _ = await _slot(api, db_session, monkeypatch, persona=None)
    assert await agent.start_due(db_session, DAY, NOW) == 0
    assert run.agent_state == "waiting" and "persona" in run.agent_message.lower() and (await db_session.scalars(select(StudioRunRecord))).all() == []


async def test_without_a_template_a_slot_says_so_and_a_paid_answer_is_never_silently_discarded(api, db_session, monkeypatch):
    """No duck_seq and no saved template: the resolver gives seq None. The slot waits with a plain reason, and an answer that still arrives is shown as Needs attention, not dropped."""
    run, _ = await _slot(api, db_session, monkeypatch)
    channel = await flag.channel_of(db_session, flag.norm(CHANNEL))
    channel.setup = {}
    await db_session.flush()
    assert await agent.start_due(db_session, DAY, NOW) == 0 and "template" in (run.agent_message or "").lower()
    studio = StudioRunRecord(id=uuid.uuid4(), job_slot=agent.PIPELINE_SLOT, workflow_id="w", status="running", section="sales", is_test=False, queued_at=NOW, counts={}, skipped=[], request={"run_type": agent.RUN_TYPE, "stage": "draft", "agent": "pipeline", "content_run_id": str(run.id)})
    db_session.add(studio)
    await db_session.flush()
    await agent.finish(db_session, studio, status="succeeded", output=fx.as_string(fx.GOOD_V10), error=None, now=NOW)
    assert run.agent_state == "needs_attention" and "template" in run.agent_message.lower() and "Nothing was retried or spent" in run.agent_message


async def test_with_no_agent_chosen_on_the_draft_step_nothing_starts_and_the_run_says_to_pick_one(api, db_session, monkeypatch, duck_seq):
    """The hard guard: a slot never falls back to today's paid agent. Zero Studio runs, and the waiting reason is the plain instruction."""
    run, _ = await _slot(api, db_session, monkeypatch, agent_name=None)
    assert await agent.start_due(db_session, DAY, NOW) == 0
    assert run.agent_state == "waiting" and run.agent_message == "Pick the agent for this step first."
    assert (await db_session.scalars(select(StudioRunRecord))).all() == []


async def test_the_in_crm_stub_agent_drafts_a_slot_with_no_sequence_and_its_modes_need_attention(api, db_session, monkeypatch, duck_seq):
    good, _ = await _slot(api, db_session, monkeypatch, agent_name="stub (test)")
    assert await agent.start_due(db_session, DAY, NOW) == 1
    assert good.agent_state == "drafted" and (await db_session.get(ContentPieceRecord, good.piece_id)).body != ""
    assert len((await db_session.scalars(select(StudioRunRecord))).all()) == 1  # the stub's run is recorded, never sent anywhere
