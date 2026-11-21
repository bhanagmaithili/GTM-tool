"""An admin's "Run now" on a new-flow slot (a test), and "Create slots now" making a newly approved channel's FIRST slots past the start-date / ahead limits. Nothing is sent, posted or paid: the in-CRM stub agent answers inside the CRM."""
from __future__ import annotations

import uuid
from datetime import date, datetime

from sqlalchemy import select

from gtm.modules.content.models import ContentPieceRecord
from gtm.modules.content_plan import slots
from gtm.modules.content_sequences import agent_binding
from gtm.modules.content_sequences.models import ContentRunRecord as Run
from gtm.modules.content_sequences.models import ContentRunStepRecord as RunStep
from tests.gtm.test_gtm_content_channel_slot_e2e import _channel_slot
from tests.gtm.test_gtm_content_create_ahead_channel import _patch, _set_up_channel, _steps
from tests.gtm.test_gtm_content_plan_research import BASE, CHANNEL, _team, switch_flow
from tests.gtm.test_gtm_content_plan_slots import MON
from tests.gtm.test_gtm_content_sequence_agent import _slots

FAR = date(2027, 6, 15)  # far beyond the slot schedule: Run now does not wait for it


async def _slot(session, *, stub=True, topic="Encore recap"):
    owner, approver, row, run = await _channel_slot(session)
    step = {"kind": "agent", **({"studio_agent": agent_binding.STUB} if stub else {})}
    row.setup = {**row.setup, "template": {**row.setup["template"], "steps": [{"kind": "theme_request"}, step, {"kind": "review"}]}}
    run.slot_state, run.publish_on, run.period_start, run.theme, run.agent_state = "to_plan", FAR, date(2026, 12, 7), None, None
    run.brief = {"planned_on": FAR.isoformat(), "topic": topic}
    await _slots(session)
    await session.commit()
    return run


async def test_run_now_starts_a_far_future_slot_at_once_with_the_stub_and_only_an_admin_may(api, db_session):
    raghav, ceo, vinay, harika, other = await _team(db_session)
    run = await _slot(db_session)
    for who in (vinay, harika, other):
        assert (await api.post(f"{BASE}/slots/{run.id}/run-now", headers=who[1])).status_code == 403  # not even the planner or the researcher
    got = await api.post(f"{BASE}/slots/{run.id}/run-now", headers=ceo[1])
    assert got.status_code == 200, got.text
    assert got.json()["slot"]["slot_state"] == "triggered" and got.json()["message"].startswith("Started")
    await db_session.refresh(run)
    assert run.agent_state == "drafted" and run.sequence_id is None and run.theme == "Encore recap", run.agent_message  # the stub answered inside the CRM, whatever the dates
    assert (await db_session.get(ContentPieceRecord, run.piece_id)) is not None
    assert (await api.post(f"{BASE}/slots/{run.id}/run-now", headers=raghav[1])).status_code == 409  # already started


async def test_run_now_refuses_no_agent_named_no_topic_and_a_slot_that_is_not_new_flow(api, db_session):
    _, ceo, *_ = await _team(db_session)
    no_agent = await _slot(db_session, stub=False)
    refused = await api.post(f"{BASE}/slots/{no_agent.id}/run-now", headers=ceo[1])
    assert refused.status_code == 422 and "Pick the agent for this step first." in refused.text
    await db_session.refresh(no_agent)
    assert no_agent.slot_state == "to_plan" and no_agent.agent_state is None  # nothing started
    no_agent.brief = {**no_agent.brief, "topic": ""}
    await db_session.commit()
    assert "topic" in (await api.post(f"{BASE}/slots/{no_agent.id}/run-now", headers=ceo[1])).text
    await switch_flow(db_session, CHANNEL, False)  # the channel's new flow is off: Run now is not offered
    await db_session.commit()
    assert (await api.post(f"{BASE}/slots/{no_agent.id}/run-now", headers=ceo[1])).status_code == 409  # slots.get refuses a flow-off channel: nothing starts
    assert (await api.post(f"{BASE}/slots/{uuid.uuid4()}/run-now", headers=ceo[1])).status_code in (404, 422)


async def test_create_slots_now_makes_the_first_slots_beyond_the_ahead_window_and_the_sweep_does_not(api, db_session, monkeypatch):
    await _set_up_channel(db_session)
    _patch(monkeypatch, template=_steps(), ready=True)
    from gtm.modules.content_plan import flag

    row = await flag.channel_of(db_session, CHANNEL)
    row.setup = {"sections": {"Output goal and schedule": {"units": "1", "period": "week", "starts_on": "2027-03-01", "ahead_weeks": "2"}}}
    await db_session.commit()
    now = datetime.combine(MON, datetime.min.time())
    swept = (await slots.create_ahead(db_session, MON, now))[0]
    assert swept["created"] == 0  # the sweep keeps its limit: the start date is beyond 'create slots ahead'
    first = (await slots.create_ahead(db_session, MON, now, first=True))[0]
    assert first["created"] >= 1  # a person asked: the first slots are made
    runs = (await db_session.scalars(select(Run).where(Run.sequence_id.is_(None), Run.channel_key == flag.norm(CHANNEL)))).all()
    assert runs and all(r.publish_on >= date(2027, 3, 1) for r in runs) and len(runs) <= 3
    again = (await slots.create_ahead(db_session, MON, now, first=True))[0]
    assert again["created"] == 0  # only a channel with no slots yet gets this; a second press adds nothing
    assert len((await db_session.scalars(select(RunStep))).all()) >= 1


async def test_run_now_restarts_a_started_slot_that_never_made_a_piece_and_refuses_one_that_has_it(api, db_session):
    _, ceo, *_ = await _team(db_session)
    run = await _slot(db_session)
    run.slot_state, run.agent_state, run.agent_message = "triggered", None, None  # Running: triggered, no agent state, no piece (the Sanity case)
    await db_session.commit()
    got = await api.post(f"{BASE}/slots/{run.id}/run-now", headers=ceo[1])
    assert got.status_code == 200, got.text
    await db_session.refresh(run)
    assert run.agent_state == "drafted" and run.piece_id is not None, run.agent_message  # the stub drafted it
    assert (await api.post(f"{BASE}/slots/{run.id}/run-now", headers=ceo[1])).status_code == 409  # it has its piece now
    run.piece_id, run.slot_state, run.agent_state, run.agent_message = None, "triggered", "needs_attention", "Needs attention: old reason. Nothing was spent."  # the same slot, back in Needs attention with no piece
    await db_session.commit()
    assert (await api.post(f"{BASE}/slots/{run.id}/run-now", headers=ceo[1])).status_code == 200  # Needs attention is run again, the old reason cleared
    await db_session.refresh(run)
    assert run.agent_state == "drafted" and "old reason" not in (run.agent_message or "")
    run.piece_id, run.agent_state = None, "queued"
    await db_session.commit()
    assert (await api.post(f"{BASE}/slots/{run.id}/run-now", headers=ceo[1])).status_code == 409  # its draft is running: not started twice
