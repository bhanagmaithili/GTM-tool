"""A new-flow slot run (sequence_id NULL, channel_key set) is drafted, built and finished with no Sequence at all: the resolver gives the agent a sequence-like record built from the channel's template. No network:
Studio is never called, the answer is the in-test stub, nothing is sent or posted."""
from __future__ import annotations

import json
import uuid
from datetime import date, datetime

from sqlalchemy import select

from gtm.modules.content.models import ContentPieceRecord
from gtm.modules.content_plan import flag
from gtm.modules.content_sequences import agent, run_steps, run_template
from gtm.modules.content_sequences.models import ContentRunRecord as Run
from gtm.modules.content_sequences.models import ContentSequenceRecord as Sequence
from gtm.modules.content_sequences.models import ContentStepRecord as Step
from gtm.modules.marketing_plan import channel_template
from gtm.modules.sourcing.models import StudioJobSlotRecord, StudioRunRecord
from tests.gtm.spend_cap_helpers import allow_real_agents
from tests.gtm.factories import make_user
from tests.gtm.test_gtm_content_plan_research import CHANNEL, switch_flow
from tests.gtm.test_gtm_content_sequence_agent import _slots

DAY = date(2026, 12, 7)
BODY = "We cut onboarding from 14 to 6 weeks. " * 8  # the contract wants at least 200 characters


async def _channel_slot(session, *, approved=True, theme="Encore recap"):
    owner = await make_user(session, role="marketing", name="Owner")
    approver = await make_user(session, role="marketing_head", name="Approver")
    row = await switch_flow(session, CHANNEL, True)
    row.setup = {"template": {"owner_id": str(owner), "approver_ids": [str(approver)], "persona": "Head of Implementation", "motion": "M2 - mid-market, Tier 1", "piece_kind": "post", "rhythm": "weekly",
                              "steps": [{"kind": "theme_request"}, {"kind": "agent"}, {"kind": "review"}]},
                 "template_approval": {"status": "approved" if approved else "not_approved", "by": str(approver), "at": "2026-12-01T09:00:00"}}
    await session.flush()
    run = Run(id=uuid.uuid4(), sequence_id=None, channel_key=flag.norm(CHANNEL), period_start=DAY, publish_on=date(2026, 12, 10), slot_state="triggered", theme=theme, agent_state="waiting")
    session.add(run)
    await session.flush()
    template = [Step(id=uuid.uuid4(), sequence_id=None, position=i, kind=k, agent="pipeline" if k == "agent" else None, user_id=owner, offset_days=i) for i, k in enumerate(["theme_request", "agent", "review"])]
    await run_steps.snapshot(session, run, template)
    return owner, approver, row, run


async def test_the_resolver_builds_a_sequence_like_record_from_the_channel_template_and_never_saves_it(db_session):
    owner, approver, row, run = await _channel_slot(db_session)
    got = await run_template.of_run(db_session, run)
    seq = got.seq
    assert seq is not None and seq.id == row.id and seq.name == CHANNEL and seq.channel == CHANNEL
    assert (seq.persona, seq.motion, seq.piece_kind, seq.rhythm, seq.status) == ("Head of Implementation", "M2 - mid-market, Tier 1", "post", "weekly", "approved")
    assert (seq.owner_id, seq.approver_id, seq.second_approver_id, seq.approval_stage, seq.approver_role) == (owner, approver, None, 0, None)
    assert [s.kind for s in got.steps] == ["theme_request", "agent", "review"]
    assert (await db_session.scalars(select(Sequence))).all() == []  # nothing reached the Sequence table
    assert seq not in db_session  # an in-memory view, never added to the session


async def test_a_channel_with_no_template_gives_no_sequence_like_record(db_session):
    _, _, row, run = await _channel_slot(db_session)
    row.setup = {}
    await db_session.flush()
    assert (await run_template.of_run(db_session, run)).seq is None


async def test_a_slot_run_goes_start_due_then_build_then_finish_and_lands_a_piece_with_no_sequence(db_session, monkeypatch):
    owner, approver, row, run = await _channel_slot(db_session)
    await _slots(db_session)
    # S3 hard guard: a channel-keyed run never falls back to today's paid agent, so its template names the agent: a named, ready Studio agent (the in-CRM stub has its own test)
    monkeypatch.setattr(channel_template, "STUDIO_AGENTS", (("real", "Real"),))
    row.setup = {**row.setup, "template": {**row.setup["template"], "steps": [{"kind": "theme_request"}, {"kind": "agent", "studio_agent": "real"}, {"kind": "review"}]}}
    db_session.add(StudioJobSlotRecord(key="marketing.agent.real", kind="agent", schedule="", enabled=True, studio_id="id-real"))
    await db_session.flush()
    settings = await agent.load_settings(db_session)
    settings.event_sweeps = {**(settings.event_sweeps or {}), agent.SWITCH_KEY: True}  # the admin's agent switch
    await db_session.flush()
    now = datetime(2026, 12, 8, 9)
    assert await agent.start_due(db_session, date(2026, 12, 8), now) == 1
    queued = (await db_session.scalars(select(StudioRunRecord))).all()
    assert len(queued) == 1 and queued[0].request["stage"] == "draft" and queued[0].request["content_run_id"] == str(run.id) and queued[0].job_slot == "marketing.agent.real"
    await allow_real_agents(db_session)  # the spend cap defaults to 0: a real agent needs a cap
    payload = await agent.build(db_session, queued[0], now)
    assert (payload["stage"], payload["theme"], payload["sequence"]["channel"], payload["nothing_is_sent"]) == ("draft", "Encore recap", CHANNEL, True)
    out = json.dumps({"status": "succeeded", "draft": {"title": "Encore: 6 weeks, not 14", "body": BODY}, "check": ["facts ok"]})
    await agent.finish(db_session, queued[0], status="succeeded", output=out, error=None, now=datetime(2026, 12, 8, 10))
    await db_session.flush()
    await db_session.refresh(run)
    piece = await db_session.get(ContentPieceRecord, run.piece_id)
    assert run.agent_state == "drafted" and run.sequence_id is None, run.agent_message
    assert (piece.status, piece.title, piece.body, piece.channel, piece.owner_id, piece.approver_id) == ("draft", "Encore: 6 weeks, not 14", BODY.strip(), CHANNEL, owner, approver)
    assert (await db_session.scalars(select(Sequence))).all() == []
