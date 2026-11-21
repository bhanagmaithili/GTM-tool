"""Hotfix: approving a stub-drafted piece on a NEW-FLOW channel made a REAL Studio call (slot marketing.content_pipeline, stage 'package'). Every stage after the draft (package, package again, re-check, redraft) now goes through
the channel's binding: the stub answers locally, a real agent only through its own slot/switch, none named = the guard's refusal; a new-flow run is never queued on the old pipeline slot. Old-flow approval unchanged (its own tests)."""
from __future__ import annotations

import pytest
from sqlalchemy import select

from gtm.modules.content.models import ContentPieceRecord as Piece
from gtm.modules.content_plan import slots
from gtm.modules.content_sequences import agent, agent_binding, package_again, recheck, redraft, run_template, stage_gate
from gtm.modules.content_sequences.models import ContentRunRecord as Run
from gtm.modules.sourcing.models import StudioJobSlotRecord, StudioRunRecord
from tests.gtm.test_gtm_content_slot_production_replay import BRIEF, NOW, TODAY, V8, _approve_keywords, _create_slots_now, _production_channel


async def _stub_piece(session, steps=V8):
    await _production_channel(session, motion="M1 - Enterprise", steps=steps)
    run = await _create_slots_now(session)
    rid = run.id
    await _approve_keywords(session, rid)
    await slots.save_brief(session, rid, BRIEF, today=TODAY)
    fresh = await session.get(Run, rid)
    await session.refresh(fresh)
    piece = await session.get(Piece, fresh.piece_id)
    return fresh, piece


async def _studio_count(session):
    return len((await session.scalars(select(StudioRunRecord))).all())


async def test_approving_a_stub_piece_packages_it_locally_with_no_studio_run_and_it_stays_ready_to_publish(db_session):
    run, piece = await _stub_piece(db_session)
    before = await _studio_count(db_session)
    piece.status = "approved"
    await agent.start_package(db_session, piece, NOW)
    assert await _studio_count(db_session) == before  # no content_pipeline run, nothing paid
    assert not [r for r in (await db_session.scalars(select(StudioRunRecord))).all() if r.job_slot in stage_gate.OLD_SLOTS]
    assert run.agent_state == "packaged" and run.package["stub"] is True and piece.status == "approved"  # a package result is present; the piece goes on to Ready to publish


async def test_package_again_re_check_and_redraft_never_touch_the_old_slot_for_a_stub_run(db_session):
    run, piece = await _stub_piece(db_session)
    before = await _studio_count(db_session)
    tpl = await run_template.of_run(db_session, run)
    piece.status = "approved"
    run.agent_state = "package_failed"
    assert await package_again.start(db_session, tpl.seq, run, tpl.steps, NOW) is None and run.agent_state == "packaged"
    piece.status, run.agent_state = "draft", "drafted"
    assert await redraft.start(db_session, tpl.seq, run, tpl.steps, NOW) == stage_gate.STUB_NO_STAGE
    assert await recheck.why_not(db_session, piece, run, NOW) == stage_gate.STUB_NO_STAGE
    assert await _studio_count(db_session) == before


async def test_a_new_flow_channel_with_no_agent_named_is_refused_with_the_guard_text_and_calls_nothing(db_session):
    steps = [{"kind": "theme_request"}, {"kind": "agent", "label": "Draft"}, {"kind": "review"}]
    await _production_channel(db_session, motion="M1 - Enterprise", steps=steps)
    run = await _create_slots_now(db_session)
    piece = Piece(kind="post", title="A post", channel=run.channel_key, owner_id=None, status="approved")
    db_session.add(piece)
    await db_session.flush()
    run.piece_id, run.agent_state = piece.id, "drafted"
    before = await _studio_count(db_session)
    await agent.start_package(db_session, piece, NOW)
    assert "Not packaged" in (run.agent_message or "") and agent_binding.PICK in run.agent_message and await _studio_count(db_session) == before


async def test_the_queue_itself_refuses_the_old_slot_for_a_new_flow_run(db_session):
    run, _ = await _stub_piece(db_session)
    old = StudioJobSlotRecord(key=agent.PIPELINE_SLOT, kind="workflow", schedule="")
    with pytest.raises(RuntimeError):
        agent._queue(db_session, run, agent="pipeline", stage="package", now=NOW, slot=old)


async def test_with_the_agent_switch_and_the_studio_slots_on_like_production_approval_still_makes_no_studio_run(db_session):
    from tests.gtm.test_gtm_content_sequence_agent import _slots

    run, piece = await _stub_piece(db_session)
    await _slots(db_session)
    settings = await agent.load_settings(db_session)
    settings.event_sweeps = {**(settings.event_sweeps or {}), agent.SWITCH_KEY: True}
    await db_session.flush()
    before = await _studio_count(db_session)
    piece.status = "approved"
    await agent.start_package(db_session, piece, NOW)
    assert await _studio_count(db_session) == before and run.agent_state == "packaged"  # on rev 730 this queued a marketing.content_pipeline package run (failing output saved)


async def test_a_stub_drafts_piece_history_and_the_run_message_say_the_stub_agent_and_no_studio_call(db_session):
    from gtm.modules.content.models import ContentPieceEventRecord as PieceEvent

    run, piece = await _stub_piece(db_session)
    notes = [e.body for e in (await db_session.scalars(select(PieceEvent).where(PieceEvent.piece_id == piece.id))).all()]
    assert any("Drafted by the stub agent (test) inside the CRM (no Studio call)" in n or "the stub agent (test) inside the CRM (no Studio call)" in n for n in notes), notes
    assert not any("in Studio (run" in n for n in notes) and "Marketing content pipeline" not in " ".join(notes)
    assert "Drafted by the stub agent (test):" in run.agent_message and "pipeline" not in run.agent_message.lower()
