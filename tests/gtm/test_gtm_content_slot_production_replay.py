"""Production replay of run 1 (live rev 730): a channel approved with the motion text "Be there" (a registry name, not an M1 to M5 token), "Create slots now" from a V8-style template whose agent steps name the stub ("stub (test)"),
keywords approved, brief saved. On rev 730 the Brief agent's motion check refused even the in-CRM stub, the slot left Plan, and nothing said so. Must: the stub draft runs, a piece exists (Pieces and My day show it), the slot stays on
Plan in a named lane; a REAL agent's refusal shows as Needs attention with its exact message; saving the brief again restarts a started slot whose draft has not begun. No network, nothing paid."""
from __future__ import annotations

import uuid
from datetime import date, datetime

import pytest
from sqlalchemy import select

from gtm.modules.content_myday import service as myday
from gtm.modules.content_plan import slots
from gtm.modules.content_plan.models import ContentResearchSetRecord as ResearchSet
from gtm.modules.content_plan.schemas import SlotBrief
from gtm.modules.content_publish import service as publish_service
from gtm.modules.content_sequences import agent, agent_binding, run_template
from gtm.modules.content_sequences.models import ContentRunRecord as Run
from gtm.modules.content_sequences.models import ContentRunStepRecord as RunStep
from gtm.modules.marketing_plan.models import ChannelRecord
from gtm.modules.sourcing.models import StudioRunRecord
from tests.gtm.factories import make_user
from tests.gtm.test_gtm_content_plan_research import CHANNEL, switch_flow

TODAY, NOW = date(2026, 12, 8), datetime(2026, 12, 8, 9)
V8 = [{"kind": "agent", "label": "Research", "studio_agent": agent_binding.STUB}, {"kind": "theme_request"}, {"kind": "agent", "label": "Draft", "studio_agent": agent_binding.STUB}, {"kind": "review"}, {"kind": "approve"}, {"kind": "publish"}]
BRIEF = SlotBrief(topic="Employee share kit", keyword_source="approved_set", hand_keywords=[], reader="CFO", angle="How-to", cta="Book a demo", proof_points=[], notes=None)


async def _production_channel(session, motion="Be there", steps=V8):
    owner = await make_user(session, role="marketing", name="Harika")
    approver = await make_user(session, role="marketing_head", name="Raghav")
    row = await switch_flow(session, CHANNEL, True)
    row.state, row.target_count, row.target_per, row.owner_user_id = "on_track", 2, "week", owner
    row.setup = {"template": {"owner_id": str(owner), "approver_ids": [str(approver)], "persona": "Head of Implementation", "motion": motion, "piece_kind": "post", "rhythm": "weekly", "steps": steps},
                 "template_approval": {"status": "approved", "by": str(approver), "at": "2026-12-01T09:00:00"},
                 "sections": {"Output goal and schedule": {"units": "2", "period": "week", "starts_on": "2026-12-07"}}}
    await session.flush()
    return owner, approver, row


async def _create_slots_now(session):
    made = await slots.create_ahead(session, TODAY, NOW)
    assert made and made[0]["created"] >= 1, made
    run = (await session.scalars(select(Run).where(Run.slot_state == "to_plan").order_by(Run.publish_on))).first()
    for step in (await session.scalars(select(RunStep).where(RunStep.run_id == run.id))).all():
        if step.kind == "agent":
            step.agent = agent_binding.STUB  # the rows exactly as the earlier revisions created them
    await session.flush()
    return run


async def _approve_keywords(session, run_id):
    session.add(ResearchSet(id=uuid.uuid4(), run_id=run_id, keywords=[{"keyword": "employee share kit", "impressions": 300, "clicks": 9, "source": "search_console"}], state="approved"))
    await session.flush()


async def test_be_there_motion_with_the_stub_starts_the_draft_makes_a_piece_and_the_slot_stays_visible_on_plan(db_session):
    owner, approver, _ = await _production_channel(db_session)
    run = await _create_slots_now(db_session)
    rid = run.id
    await _approve_keywords(db_session, rid)
    await slots.save_brief(db_session, rid, BRIEF, today=TODAY)
    fresh = await db_session.get(Run, rid)
    await db_session.refresh(fresh)
    assert fresh.piece_id is not None, (fresh.slot_state, fresh.agent_state, fresh.agent_message)  # rev 730: None, state waiting, "the Brief agent needs a motion and a persona"
    assert all(r.job_slot.endswith("stub") for r in (await db_session.scalars(select(StudioRunRecord))).all())  # the stub: Studio never called
    listing = await slots.listing(db_session)
    seen = [i for lane in (listing.to_plan, listing.in_queue, getattr(listing, "started", [])) for i in lane if i.run_id == rid]
    assert len(seen) == 1 and seen[0].lane == "done"  # never in neither list
    shown, _ = await publish_service.piece_rows(db_session, {CHANNEL}, None, None)
    assert fresh.piece_id in [r.piece_id for r in shown]
    got = await myday.lines(db_session, owner, TODAY, {"plan": True, "research": True})
    assert any(str(fresh.piece_id) == line.target_id for line in got.lines)


async def test_a_real_agents_input_gap_refusal_shows_as_needs_attention_with_its_exact_message(db_session, monkeypatch):
    from tests.gtm.spend_cap_helpers import allow_real_agents

    _, _, channel = await _production_channel(db_session)
    await allow_real_agents(db_session)  # the spend cap defaults to 0 (no real agent call); this test is about the input gap, so a cap is set first
    run = await _create_slots_now(db_session)
    channel.setup = {**channel.setup, "template": {**channel.setup["template"], "motion": None, "persona": None}}  # the setup is edited after the slots exist: no motion, no persona (a saved non-empty motion now defaults to M1 Enterprise, so only an empty one is refused)
    await db_session.flush()
    rid = run.id
    await _approve_keywords(db_session, rid)
    settings = await agent.load_settings(db_session)
    settings.event_sweeps = {**(settings.event_sweeps or {}), agent.SWITCH_KEY: True}

    async def real(session, seq, r):
        return agent_binding.Binding(name="Social drafter", slot_key=None, extra={})

    async def ok(session, name, bound, r):
        return None

    monkeypatch.setattr(agent_binding, "resolve", real)
    monkeypatch.setattr(agent_binding, "why_not", ok)
    await slots.save_brief(db_session, rid, BRIEF, today=TODAY)
    fresh = await db_session.get(Run, rid)
    await db_session.refresh(fresh)
    lane = next(i for i in (await slots.listing(db_session)).started if i.run_id == rid)
    assert fresh.piece_id is None and lane.lane == "needs_attention" and lane.note == fresh.agent_message and "motion" in lane.note.lower(), (lane.lane, lane.note)  # the agent's own words, on the Started lane


async def test_saving_the_brief_again_restarts_a_started_slot_whose_draft_has_not_begun(db_session):
    await _production_channel(db_session)
    run = await _create_slots_now(db_session)
    rid = run.id
    await _approve_keywords(db_session, rid)
    fresh = await db_session.get(Run, rid)
    fresh.slot_state, fresh.agent_state, fresh.agent_message, fresh.theme, fresh.period_start = "triggered", "waiting", "Not started: something was missing", "Employee share kit", TODAY  # stuck like production
    fresh.brief = {**fresh.brief, **BRIEF.model_dump()}
    await db_session.flush()
    await slots.save_brief(db_session, rid, BRIEF, today=TODAY)
    again = await db_session.get(Run, rid)
    await db_session.refresh(again)
    assert again.piece_id is not None and again.agent_state == "drafted", (again.agent_state, again.agent_message)
    row = await db_session.scalar(select(ChannelRecord.id).limit(1))
    assert row is not None


async def test_with_the_spend_cap_at_its_default_of_zero_a_real_agents_studio_run_is_refused_with_the_cap_text_and_the_stub_is_not(db_session):
    from types import SimpleNamespace

    from gtm.modules.content_sequences import agent_spend
    from tests.gtm.spend_cap_helpers import allow_real_agents

    await _production_channel(db_session)
    run = await _create_slots_now(db_session)
    seq = (await run_template.of_run(db_session, run)).seq
    real = agent._queue(db_session, run, agent="pipeline", stage="draft", now=NOW, slot=SimpleNamespace(key=f"{agent_binding.SLOT_PREFIX}social-drafter", studio_id="x"))  # type: ignore[arg-type]
    stub = agent._queue(db_session, run, agent="pipeline", stage="draft", now=NOW, slot=SimpleNamespace(key=f"{agent_binding.SLOT_PREFIX}stub", studio_id=None))  # type: ignore[arg-type]
    why = await agent_spend.refuse(db_session, real, run, seq, NOW)
    assert why is not None and agent_spend.REFUSED in why  # the default cap of 0: the real agent is refused with the cap's own text
    assert await agent_spend.refuse(db_session, stub, run, seq, NOW) is None  # the stub is free
    await allow_real_agents(db_session)
    again = agent._queue(db_session, run, agent="pipeline", stage="draft", now=NOW, slot=SimpleNamespace(key=f"{agent_binding.SLOT_PREFIX}social-drafter", studio_id="x"))  # type: ignore[arg-type]
    assert await agent_spend.refuse(db_session, again, run, seq, NOW) is None  # with a cap set it is let through


async def test_a_done_slot_shows_its_real_piece_and_a_missing_piece_is_needs_attention(db_session):
    from gtm.modules.content.models import ContentPieceRecord as Piece

    await _production_channel(db_session)
    run = await _create_slots_now(db_session)
    rid = run.id
    await _approve_keywords(db_session, rid)
    await slots.save_brief(db_session, rid, SlotBrief(**{**BRIEF.model_dump(), "topic": "TEST employee share kit"}), today=TODAY)
    fresh = await db_session.get(Run, rid)
    await db_session.refresh(fresh)
    item = next(i for i in (await slots.listing(db_session)).started if i.run_id == rid)
    assert item.lane == "done" and item.piece_id == fresh.piece_id and item.piece_title.startswith("TEST employee share kit") and item.piece_status == "draft"  # the slot shows the piece it claims (its title and status), whatever the Pieces list filters
    piece = await db_session.get(Piece, fresh.piece_id)
    await db_session.delete(piece)
    fresh.piece_id = None
    await db_session.flush()
    gone = next(i for i in (await slots.listing(db_session)).started if i.run_id == rid)
    assert gone.lane == "needs_attention" and "piece could not be found" in gone.note  # never Done without a piece


async def _real_agent_slot(db_session, monkeypatch, *, slot_row):
    from tests.gtm.spend_cap_helpers import allow_real_agents

    await _production_channel(db_session)
    await allow_real_agents(db_session)
    run = await _create_slots_now(db_session)
    rid = run.id
    await _approve_keywords(db_session, rid)
    settings = await agent.load_settings(db_session)
    settings.event_sweeps = {**(settings.event_sweeps or {}), agent.SWITCH_KEY: True}
    if slot_row == "disabled":
        from gtm.modules.sourcing.models import StudioJobSlotRecord

        db_session.add(StudioJobSlotRecord(key=f"{agent_binding.SLOT_PREFIX}social-drafter", kind="agent", schedule="", enabled=False))
    await db_session.flush()

    async def real(session, seq, r):
        return agent_binding.Binding(name="Social drafter", slot_key=f"{agent_binding.SLOT_PREFIX}social-drafter", extra={})

    monkeypatch.setattr(agent_binding, "resolve", real)
    if slot_row == "missing":  # skip the binding's own slot check so the queue itself meets the missing row
        async def ok(session, name, bound, r):
            return None

        monkeypatch.setattr(agent_binding, "why_not", ok)
    await slots.save_brief(db_session, rid, BRIEF, today=TODAY)
    fresh = await db_session.get(Run, rid)
    await db_session.refresh(fresh)
    return rid, fresh


@pytest.mark.parametrize("slot_row", ["missing", "disabled"])
async def test_a_named_real_agent_with_no_usable_slot_row_is_a_plain_refusal_never_an_exception_and_nothing_is_queued(db_session, monkeypatch, slot_row):
    rid, fresh = await _real_agent_slot(db_session, monkeypatch, slot_row=slot_row)
    assert fresh.piece_id is None and "isn't set up yet" in (fresh.agent_message or ""), fresh.agent_message
    lane = next(i for i in (await slots.listing(db_session)).started if i.run_id == rid)
    assert lane.lane == "needs_attention" and "isn't set up yet" in lane.note
    assert (await db_session.scalars(select(StudioRunRecord))).all() == []
