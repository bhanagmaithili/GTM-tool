"""Run-1 defect: a slot never vanishes from Plan, never stalls silently, and a slot made before the slot-key change is repaired in code. Starts like production: "Create slots now" (create_ahead) from a V8-style template
whose agent steps name the stub; then the brief is saved. No network, nothing paid."""
from __future__ import annotations

from datetime import date, datetime

from sqlalchemy import select

from gtm.modules.content_myday import service as myday
from gtm.modules.content_plan import slots
from gtm.modules.content_plan.schemas import SlotBrief
from gtm.modules.content_publish import service as publish_service
from gtm.modules.content_sequences import agent, agent_binding
from gtm.modules.content_sequences.models import ContentRunRecord as Run
from gtm.modules.content_sequences.models import ContentRunStepRecord as RunStep
from gtm.modules.sourcing.models import StudioRunRecord
from tests.gtm.factories import make_user
from tests.gtm.test_gtm_content_plan_research import CHANNEL
from tests.gtm.test_gtm_content_slot_to_piece_e2e import BRIEF, _ready_channel

TODAY = date(2026, 12, 8)
NOW = datetime(2026, 12, 8, 9)
V8 = [{"kind": "agent", "label": "Research", "studio_agent": agent_binding.STUB}, {"kind": "theme_request"}, {"kind": "agent", "label": "Draft", "studio_agent": agent_binding.STUB}, {"kind": "review"}, {"kind": "approve"}, {"kind": "publish"}]


async def _slot_from_create_slots_now(session, steps=V8):
    owner, approver = await _ready_channel(session, agent_binding.STUB)
    from gtm.modules.marketing_plan.models import ChannelRecord

    row = await session.scalar(select(ChannelRecord).where(ChannelRecord.name == CHANNEL))
    row.setup = {**row.setup, "template": {**row.setup["template"], "steps": steps}}
    await session.flush()
    made = await slots.create_ahead(session, TODAY, NOW)  # "Create slots now"
    assert made and made[0]["created"] >= 1, made
    run = (await session.scalars(select(Run).where(Run.slot_state == "to_plan").order_by(Run.publish_on))).first()
    return owner, approver, run


def _lane_of(listing, run_id):
    for lane in ("to_plan", "in_queue", "started"):
        for item in getattr(listing, lane):
            if item.run_id == run_id:
                return lane, item
    return None, None


async def test_from_create_slots_now_a_slot_is_always_in_a_named_lane_and_the_stub_draft_makes_a_piece_that_pieces_and_my_day_show(db_session):
    owner, approver, run = await _slot_from_create_slots_now(db_session)
    rid = run.id
    lane, item = _lane_of(await slots.listing(db_session), rid)
    assert lane == "to_plan" and item.lane == "to_plan"
    await slots.save_brief(db_session, rid, BRIEF, today=TODAY)
    lane, item = _lane_of(await slots.listing(db_session), rid)  # started: it never leaves Plan
    assert lane == "started" and item.lane == "done" and item.piece_id is not None, (lane, item and (item.lane, item.note))
    assert len((await db_session.scalars(select(StudioRunRecord))).all()) >= 1 and all(r.job_slot.endswith("stub") for r in (await db_session.scalars(select(StudioRunRecord))).all())  # the stub: Studio never called
    shown, _ = await publish_service.piece_rows(db_session, {CHANNEL}, None, None)
    assert item.piece_id in [r.piece_id for r in shown]  # Pieces lists it
    got = await myday.lines(db_session, owner, TODAY, {"plan": True, "research": True})
    assert any(str(item.piece_id) == line.target_id for line in got.lines), [line.target_id for line in got.lines]  # a My day line for the piece's current step


async def test_a_slot_made_on_the_earlier_revision_is_repaired_when_it_triggers_and_by_the_sweep(db_session):
    _, _, run = await _slot_from_create_slots_now(db_session)
    rid = run.id
    for row in (await db_session.scalars(select(RunStep).where(RunStep.run_id == rid))).all():
        if row.kind == "agent":
            row.agent = agent_binding.STUB  # how the production rows look: the template's agent name, not the slot key
    await db_session.flush()
    await slots.save_brief(db_session, rid, BRIEF, today=TODAY)
    assert (await db_session.get(Run, rid)).piece_id is not None
    assert {r.agent for r in (await db_session.scalars(select(RunStep).where(RunStep.run_id == rid, RunStep.kind == "agent"))).all()} == {"pipeline"}  # repaired in the rows, idempotent
    # a slot already triggered by the old code with nothing started (agent_state NULL): the sweep starts it
    _, _, other = await _slot_after(db_session, rid)
    other.slot_state, other.agent_state, other.theme, other.period_start = "triggered", None, "Encore recap", TODAY
    for row in (await db_session.scalars(select(RunStep).where(RunStep.run_id == other.id, RunStep.kind == "agent"))).all():
        row.agent = agent_binding.STUB
    await db_session.flush()
    oid = other.id
    await slots.trigger_due(db_session, TODAY, NOW)
    started = await db_session.get(Run, oid)
    assert started.piece_id is not None and started.agent_state == "drafted", started.agent_message
    before = len((await db_session.scalars(select(StudioRunRecord))).all())
    await slots.trigger_due(db_session, TODAY, NOW)  # idempotent: a second sweep changes nothing
    assert len((await db_session.scalars(select(StudioRunRecord))).all()) == before


async def _slot_after(session, first_id):
    run = (await session.scalars(select(Run).where(Run.slot_state == "to_plan", Run.id != first_id).order_by(Run.publish_on))).first()
    assert run is not None
    return None, None, run


async def test_a_draft_that_cannot_start_puts_the_slot_in_needs_attention_with_the_reason_and_it_stays_visible(db_session):
    from gtm.modules.marketing_plan.models import ChannelRecord

    _, _, run = await _slot_from_create_slots_now(db_session, steps=[{"kind": "theme_request"}, {"kind": "agent", "label": "Draft"}, {"kind": "review"}])  # no agent named on the draft step
    rid = run.id
    await slots.save_brief(db_session, rid, SlotBrief(**BRIEF.model_dump()), today=TODAY)
    lane, item = _lane_of(await slots.listing(db_session), rid)
    assert lane == "started" and item.lane == "needs_attention" and item.note, (lane, item and item.note)  # the agent's own refusal ("Pick the agent for this step first.") shown as it said it
    assert (await db_session.scalars(select(StudioRunRecord))).all() == []  # nothing was spent
    assert item.note and "agent" in item.note.lower()
    assert await db_session.scalar(select(ChannelRecord.id).limit(1)) is not None


async def test_any_exception_in_the_draft_path_is_shown_as_needs_attention_never_swallowed(db_session, monkeypatch):
    _, _, run = await _slot_from_create_slots_now(db_session)
    rid = run.id

    async def boom(*a, **k):
        raise RuntimeError("the agent exploded")

    monkeypatch.setattr(agent, "start_draft", boom)
    saved = await slots.save_brief(db_session, rid, BRIEF, today=TODAY)
    assert saved.slot_state == "triggered"
    lane, item = _lane_of(await slots.listing(db_session), rid)
    assert lane == "started" and item.lane == "needs_attention" and "the agent exploded" in item.note and "RuntimeError" in item.note


async def test_a_started_slot_in_needs_attention_with_no_piece_has_a_my_day_line_for_its_owner_opening_plan(db_session):
    owner, _, run = await _slot_from_create_slots_now(db_session, steps=[{"kind": "theme_request"}, {"kind": "agent", "label": "Draft"}, {"kind": "review"}])  # no agent named
    rid = run.id
    await slots.save_brief(db_session, rid, BRIEF, today=TODAY)
    got = await myday.lines(db_session, owner, TODAY, {"plan": True, "research": True})
    mine = [line for line in got.lines if line.target_id == str(rid)]
    assert len(mine) == 1 and mine[0].step == "Needs attention" and "agent" in mine[0].sentence.lower() and mine[0].screen == "plan", [(line.step, line.sentence) for line in got.lines]
    stranger = await myday.lines(db_session, await make_user(db_session, role="marketing", name="Other"), TODAY, {"plan": True, "research": True})
    assert not [line for line in stranger.lines if line.target_id == str(rid)]  # only the slot's owner gets the line
