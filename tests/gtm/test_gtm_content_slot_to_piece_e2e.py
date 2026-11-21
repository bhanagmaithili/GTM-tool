"""End to end on a new-flow channel, no network, no paid call: set up and approved channel (template names the in-CRM STUB agent) -> a slot (add by hand) -> brief saved with keywords -> the slot starts AT ONCE (no daily job, no runner switch,
no agent switch) -> the stub drafts -> a piece exists for the template's owner and approver. A real Studio agent still waits for its switch."""
from __future__ import annotations

from datetime import date, datetime

from sqlalchemy import select, text

from gtm.modules.content.models import ContentPieceRecord
from gtm.modules.content_plan import flag, slots
from gtm.modules.content_plan.schemas import SlotBrief
from gtm.modules.content_sequences import agent_binding
from gtm.modules.content_sequences.models import ContentRunRecord as Run
from gtm.modules.sourcing.models import StudioRunRecord
from tests.gtm.factories import make_user
from tests.gtm.test_gtm_content_plan_research import CHANNEL, switch_flow

TODAY = date(2026, 12, 8)
NOW = datetime(2026, 12, 8, 9)
BRIEF = SlotBrief(topic="Encore recap", keyword_source="hand", hand_keywords=["psa billing"], reader="CFO", angle="How-to", cta="Book a demo", proof_points=[], notes=None)


async def _ready_channel(session, studio_agent):
    owner = await make_user(session, role="marketing", name="Owner")
    approver = await make_user(session, role="marketing_head", name="Approver")
    row = await switch_flow(session, CHANNEL, True)
    row.state, row.target_count, row.target_per, row.owner_user_id = "on_track", 2, "week", owner
    row.setup = {"template": {"owner_id": str(owner), "approver_ids": [str(approver)], "persona": "Head of Implementation", "motion": "M2 - mid-market, Tier 1", "piece_kind": "post", "rhythm": "weekly",
                              "steps": [{"kind": "theme_request"}, {"kind": "agent", **({"studio_agent": studio_agent} if studio_agent else {})}, {"kind": "review"}]},
                 "template_approval": {"status": "approved", "by": str(approver), "at": "2026-12-01T09:00:00"},
                 "sections": {"Output goal and schedule": {"units": "2", "period": "week", "starts_on": "2026-12-07"}}}
    await session.flush()
    return owner, approver


async def test_a_saved_brief_starts_the_slot_and_the_stub_drafts_a_piece_with_no_switch_and_no_daily_job(db_session):
    owner, approver = await _ready_channel(db_session, agent_binding.STUB)
    item = await slots.add_one(db_session, CHANNEL, date(2026, 12, 14), TODAY, NOW)
    saved = await slots.save_brief(db_session, item.run_id, BRIEF, today=TODAY)
    assert saved.slot_state == "triggered"
    run = await db_session.get(Run, item.run_id)
    await db_session.refresh(run)
    assert run.sequence_id is None and run.period_start == TODAY and run.agent_state == "drafted", run.agent_message  # no runner switch, no agent switch, no sweep
    studio = (await db_session.scalars(select(StudioRunRecord))).all()
    assert len(studio) == 1 and studio[0].status == "succeeded" and studio[0].job_slot == f"{agent_binding.SLOT_PREFIX}stub"  # answered inside the CRM: Studio never called
    piece = await db_session.get(ContentPieceRecord, run.piece_id)
    assert (piece.status, piece.owner_id, piece.approver_id, piece.posted_url) == ("draft", owner, approver, None) and "Encore recap" in piece.title
    assert (await db_session.execute(text("SELECT count(*) FROM content_sequences"))).scalar() == 0  # no sequence anywhere


async def test_a_real_studio_agent_is_not_started_by_a_save_without_its_switch_and_slot(db_session):
    await _ready_channel(db_session, None)  # no studio agent named on the draft step
    item = await slots.add_one(db_session, CHANNEL, date(2026, 12, 14), TODAY, NOW)
    saved = await slots.save_brief(db_session, item.run_id, BRIEF, today=TODAY)
    run = await db_session.get(Run, item.run_id)
    await db_session.refresh(run)
    assert saved.slot_state == "triggered" and run.piece_id is None and run.agent_state == "waiting" and run.agent_message  # triggered, but no agent is bound: the refusal is stored on the run (and Plan shows it as Needs attention), nothing is spent
    assert (await db_session.scalars(select(StudioRunRecord))).all() == []
    assert flag.norm(CHANNEL)  # (the channel stays on the new flow)


async def test_a_slot_made_before_the_slot_key_change_still_starts_its_stub_draft_and_the_piece_shows_in_the_pieces_list(db_session):
    from gtm.modules.content_publish import service as publish_service
    from gtm.modules.content_sequences.models import ContentRunStepRecord as RunStep

    owner, approver = await _ready_channel(db_session, agent_binding.STUB)
    item = await slots.add_one(db_session, CHANNEL, date(2026, 12, 14), TODAY, NOW)
    rows = (await db_session.scalars(select(RunStep).where(RunStep.run_id == item.run_id))).all()
    for row in rows:
        if row.kind == "agent":
            row.agent = agent_binding.STUB  # how a slot made on the previous revision looks: the template's agent name, not the slot key
    await db_session.flush()
    saved = await slots.save_brief(db_session, item.run_id, BRIEF, today=TODAY)
    run = await db_session.get(Run, item.run_id)
    await db_session.refresh(run)
    assert saved.slot_state == "triggered" and run.agent_state == "drafted" and run.piece_id is not None, (run.agent_state, run.agent_message)
    shown, channels = await publish_service.piece_rows(db_session, {CHANNEL}, None, None)  # the Pieces list (any viewer on the Marketing menu)
    assert [r.title for r in shown if r.piece_id == run.piece_id] and channels == [CHANNEL]
