"""A PROJECT slot (a template with people steps and NO agent step): it is not a failed draft. It starts like any slot, shows on Plan's Started lane as Running with its step, the current step is one My day line for its person,
each completion opens the next, the Approval step is done by its approver, Launch needs a date. No piece, no agent, no Studio call, nothing spent."""
from __future__ import annotations

from datetime import date, datetime

from sqlalchemy import select

from gtm.modules.content_myday import service as myday
from gtm.modules.content_plan import slots
from gtm.modules.content_plan.schemas import SlotBrief
from gtm.modules.content_sequences.models import ContentRunRecord as Run
from gtm.modules.sourcing.models import StudioRunRecord
from tests.gtm.test_gtm_content_plan_research import CHANNEL, _person, switch_flow

BASE = "/api/v2/content-plan"
TODAY, NOW = date(2026, 12, 8), datetime(2026, 12, 8, 9)
BRIEF = SlotBrief(topic="ROI calculator", keyword_source="hand", hand_keywords=["roi"], reader="CFO", angle="How-to", cta="Book a demo", proof_points=[], notes=None)


async def _project_channel(db_session):
    harika, vinay, anna, raghav = (await _person(db_session, "marketing"), await _person(db_session, "marketing"), await _person(db_session, "marketing"), await _person(db_session, "marketing_head", admin=True))
    row = await switch_flow(db_session, CHANNEL, True)
    row.state, row.target_count, row.target_per, row.owner_user_id = "on_track", 2, "week", harika[0]
    steps = [{"kind": "review", "label": "Specify", "person_id": str(harika[0])}, {"kind": "review", "label": "Build", "person_id": str(vinay[0])}, {"kind": "review", "label": "Test", "person_id": str(anna[0])},
             {"kind": "approve", "label": "Approval", "approver_id": str(raghav[0])}, {"kind": "publish", "label": "Launch", "person_id": str(harika[0])}]
    row.setup = {"template": {"owner_id": str(harika[0]), "approver_ids": [str(raghav[0])], "persona": "Heads of Delivery", "motion": "M1 - Enterprise", "piece_kind": "post", "rhythm": "weekly", "steps": steps},
                 "template_approval": {"status": "approved", "by": str(raghav[0]), "at": "2026-12-01T09:00:00"}, "sections": {"Output goal and schedule": {"units": "2", "period": "week", "starts_on": "2026-12-07"}}}
    await db_session.flush()
    made = await slots.create_ahead(db_session, TODAY, NOW)
    assert made and made[0]["created"] >= 1, made
    run = (await db_session.scalars(select(Run).where(Run.slot_state == "to_plan").order_by(Run.publish_on))).first()
    return harika, vinay, anna, raghav, run


async def test_a_slot_with_no_agent_step_is_a_project_it_walks_its_people_steps_to_launch_with_no_piece_and_no_studio_call(api, db_session):
    harika, vinay, anna, raghav, run = await _project_channel(db_session)
    rid = run.id
    await slots.save_brief(db_session, rid, BRIEF, today=TODAY)
    await db_session.commit()
    fresh = await db_session.get(Run, rid)
    assert fresh.slot_state == "triggered" and fresh.agent_state is None and fresh.piece_id is None and "Needs attention" not in (fresh.agent_message or "")  # not a failed draft
    item = next(i for i in (await slots.listing(db_session)).started if i.run_id == rid)
    assert item.lane == "running" and item.project and item.step_text.startswith("Step 1 of 5: Specify (") and item.step_person_id == harika[0]
    assert (await db_session.scalars(select(StudioRunRecord))).all() == []

    async def lines(who):
        return [line for line in (await myday.lines(db_session, who[0], TODAY, {"plan": True, "research": True})).lines if line.target_id == str(rid)]

    async def done(who, **body):
        return await api.post(f"{BASE}/slots/{rid}/steps/next/done", headers=who[1], json=body)

    assert [line.step for line in await lines(harika)] == ["Specify"] and not await lines(vinay)  # step 1 is on Harika's My day only
    assert (await done(vinay)).status_code == 403  # not Vinay's step
    assert (await done(harika)).status_code == 200
    assert [line.step for line in await lines(vinay)] == ["Build"] and not await lines(harika)  # step 2 opened for Vinay
    assert (await done(vinay)).status_code == 200 and [line.step for line in await lines(anna)] == ["Test"]
    assert (await done(anna)).status_code == 200
    assert (await done(harika)).status_code == 403  # the Approval step is Raghav's, not the owner's
    assert (await done(raghav)).status_code == 200  # Approval by Raghav
    assert [line.step for line in await lines(harika)] == ["Launch"]
    assert (await done(harika)).status_code == 422  # Launch needs a date
    launched = await done(harika, launch_on="2026-12-18")
    assert launched.status_code == 200 and launched.json()["lane"] == "done" and launched.json()["step_text"] == "Launched on 2026-12-18."
    assert not await lines(harika)  # nothing left on anyone
    assert (await done(harika, launch_on="2026-12-18")).status_code == 409  # already launched
    again = await db_session.get(Run, rid)
    await db_session.refresh(again)
    assert again.piece_id is None and (await db_session.scalars(select(StudioRunRecord))).all() == []  # no piece, no Studio run, all the way
