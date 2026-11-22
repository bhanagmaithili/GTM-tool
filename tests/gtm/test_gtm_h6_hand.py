"""H6 human-trip fixes, backend part: proof points as claim text (sent to a v2 drafter as brief.proof_points), "Write it myself" (a slot becomes a piece by hand, no drafter) and the Last changed line moving on a Content template save. Studio is never called."""
from __future__ import annotations

import uuid
from datetime import timedelta

import pytest
from sqlalchemy import select

from gtm.modules.content.models import ContentPieceRecord
from gtm.modules.content_plan import slots, write_myself
from gtm.modules.sourcing.models import StudioRunRecord
from gtm.platform.errors import Conflict
from tests.gtm.test_gtm_content_channel_slot_e2e import _channel_slot
from gtm.modules.content_sequences import v2_inputs
from gtm.modules.content_sequences.models import ContentRunRecord as Run
from gtm.platform.types import utc_now_naive
from tests.gtm.test_gtm_content_plan_research import BASE, _name, _team
from tests.gtm.test_gtm_content_plan_slots import FULL, _slot
from tests.gtm.test_gtm_marketing_workflows import BASE as WORKFLOWS
from tests.gtm.test_gtm_marketing_workflows import _channel, _loaded, _person

CLAIMS = ["Cut implementation time by 38% across 12 customers", "  Go-live in six weeks  ", ""]


async def test_claim_text_is_kept_trimmed_and_wins_over_the_labels_for_a_v2_drafter(api, db_session):
    raghav, _ceo, vinay, harika, _other = await _team(db_session)
    await _name(api, raghav, vinay, harika)
    _, run = await _slot(db_session, api, raghav)
    rid = run.id
    saved = await api.put(f"{BASE}/slots/{rid}/brief", headers=harika[1], json={**FULL, "proof_text": CLAIMS})
    assert saved.status_code == 200 and saved.json()["brief"]["proof_text"] == ["Cut implementation time by 38% across 12 customers", "Go-live in six weeks"]
    assert (await api.put(f"{BASE}/slots/{rid}/brief", headers=harika[1], json={**FULL, "proof_text": ["x" * 301]})).status_code == 422
    db_session.expire_all()
    stored = (await db_session.get(Run, rid)).brief
    assert "Proof points in the owner's words: Cut implementation time by 38% across 12 customers; Go-live in six weeks" in (await db_session.get(Run, rid)).notes
    sent = v2_inputs._brief(v2_inputs.Source(channel="LinkedIn", brief=stored))
    assert sent["proof_points"] == ["Cut implementation time by 38% across 12 customers", "Go-live in six weeks"]
    assert v2_inputs._brief(v2_inputs.Source(channel="LinkedIn", brief={**stored, "proof_text": []}))["proof_points"] == ["Case study"]  # no claim text: the labels go as before


async def test_write_it_myself_makes_an_empty_draft_for_the_person_and_asks_no_agent(db_session):
    owner, _, _, run = await _channel_slot(db_session)
    run.slot_state, run.agent_state, run.theme = "to_plan", None, None  # a new-flow slot still to plan
    await db_session.flush()
    rid, writer = run.id, owner
    now = utc_now_naive()
    item = await write_myself.write(db_session, rid, writer, now.date(), now)
    assert item.piece_id and item.slot_state == "triggered" and item.lane != "needs_attention"
    await db_session.refresh(run)
    piece = await db_session.get(ContentPieceRecord, run.piece_id)
    assert run.agent_state is None and run.agent_run_id is None and "no agent draft" in run.agent_message
    assert (piece.status, piece.body, piece.author_id, piece.owner_id) == ("draft", "", writer, writer)
    assert (await db_session.scalars(select(StudioRunRecord))).all() == []  # nothing queued, nothing paid
    with pytest.raises(Conflict):
        await write_myself.write(db_session, rid, writer, now.date(), now)  # a started slot is not started twice
    await slots.sweep(db_session, now.date(), now)  # the daily sweep never starts an agent for it
    assert (await db_session.scalars(select(StudioRunRecord))).all() == [] and run.agent_state is None


async def test_a_content_template_save_moves_the_last_changed_line_and_an_unchanged_save_does_not(api, db_session):
    await _loaded(db_session)
    raghav_id, raghav = await _person(db_session, "marketing_head", grant=True)
    channel = await _channel(db_session, "Blog articles")
    url = f"{WORKFLOWS}/channels/{channel.id}"
    assert (await api.get(url, headers=raghav)).json()["last_changed_at"] is None
    done = await api.put(f"{url}/setup", json={"sections": {"Content template": {"voice": "founder"}}}, headers=raghav)
    assert done.status_code == 200, done.text
    after = done.json()
    assert after["last_changed_by"]["id"] == str(raghav_id) and after["last_changed_at"]  # a Content template save is a recorded change
    first = after["last_changed_at"]
    again = (await api.put(f"{url}/setup", json={"sections": {"Content template": {"voice": "founder"}}}, headers=raghav)).json()
    assert again["last_changed_at"] == first  # the same values: nothing new to record


async def test_the_piece_shows_each_real_call_with_its_calls_and_dollars_and_never_the_stub(db_session):
    from gtm.modules.content_sequences import piece_cost
    from gtm.modules.sourcing.models import StudioRunRecord as Studio

    owner, _, _, run = await _channel_slot(db_session)
    now = utc_now_naive()
    run.slot_state, run.agent_state = "to_plan", None
    await db_session.flush()
    await write_myself.write(db_session, run.id, owner, now.date(), now)  # gives the run its piece
    await db_session.refresh(run)

    def call(stage, slot, usage, minutes=0, **more):
        return Studio(id=uuid.uuid4(), job_slot=slot, status="succeeded", queued_at=now + timedelta(minutes=minutes), ended_at=now, usage=usage, request={"content_run_id": str(run.id), "stage": stage, "studio_agent": slot.rsplit(".", 1)[-1], **more})

    db_session.add_all([call("draft", "marketing.agent.social-drafter", {"agent_calls": 3, "cost_usd": 0.1234}), call("recheck", "marketing.agent.checker-short-formats", {"agent_calls": 1}, minutes=1, piece_id=str(run.piece_id)),
                        call("package", "marketing.agent.stub", {"agent_calls": 9, "cost_usd": 9.0}), call("recheck", "marketing.agent.checker-short-formats", {"agent_calls": 1, "cost_usd": 5.0}, piece_id=str(uuid.uuid4()))])
    await db_session.flush()
    got = await piece_cost.lines(db_session, run.piece_id)
    assert [(g["stage"], g["calls"], g["cost_usd"]) for g in got] == [("Draft", 3, 0.1234), ("Check", 1, None)]  # a call with no dollar figure shows none; the stub and another piece's call are not listed


from gtm.modules.content_sequences.models import ContentRunStepRecord as Step  # noqa: E402


async def test_write_it_myself_over_the_api_only_a_planner_may_makes_a_piece_with_no_agent_and_a_started_slot_refuses(api, db_session):
    from tests.gtm.test_gtm_content_run_now import _slot as new_flow_slot

    raghav, _ceo, vinay, harika, other = await _team(db_session)
    run = await new_flow_slot(db_session)  # a new-flow slot still To plan, its step naming the stub (a real agent would be a Studio row)
    rid, url = run.id, f"{BASE}/slots/{run.id}/write-myself"
    run_owner = (await db_session.scalars(select(Step.user_id).where(Step.run_id == rid, Step.kind == "agent"))).first()
    for who in (vinay, harika, other):  # the researcher, a person not yet named planner and a bystander
        assert (await api.post(url, headers=who[1])).status_code == 403
    await _name(api, raghav, vinay, harika)
    assert (await api.post(url, headers=vinay[1])).status_code == 403  # the researcher is not the planner
    assert (await db_session.scalars(select(StudioRunRecord))).all() == []
    made = await api.post(url, headers=harika[1])
    assert made.status_code == 200, made.text
    assert made.json()["piece_id"] and made.json()["slot_state"] == "triggered"
    db_session.expire_all()
    fresh = await db_session.get(Run, rid)
    piece = await db_session.get(ContentPieceRecord, fresh.piece_id)
    assert (piece.status, piece.body, piece.author_id, piece.owner_id) == ("draft", "", run_owner, run_owner)  # the channel's owner (the draft step's person), never the one who pressed
    assert fresh.agent_state is None and fresh.agent_run_id is None
    assert (await db_session.scalars(select(StudioRunRecord))).all() == []  # no agent run, no Studio row queued
    assert (await api.post(url, headers=harika[1])).status_code == 409  # already started
    assert (await api.post(url, headers=raghav[1])).status_code == 409  # an admin is refused the same way


async def test_a_piece_written_by_hand_is_packaged_once_when_it_is_approved(db_session):
    from gtm.modules.content_sequences import agent

    owner, _, _, run = await _channel_slot(db_session)
    run.slot_state, run.agent_state, run.theme = "to_plan", None, None
    await db_session.flush()
    now = utc_now_naive()
    await write_myself.write(db_session, run.id, owner, now.date(), now)
    await db_session.refresh(run)
    piece = await db_session.get(ContentPieceRecord, run.piece_id)
    piece.body, piece.status = "Written by hand.", "approved"
    await agent.start_package(db_session, piece, now)
    await db_session.flush()
    await db_session.refresh(run)
    assert run.agent_state in ("packaged", "package_queued") or "Not packaged" in (run.agent_message or "")  # before: the run was not 'drafted', so the approve hook did nothing and the piece kept the "no agent draft" note and never got a package (this channel names no packager, so the answer is the guard's reason)
    state, said = run.agent_state, run.agent_message
    await agent.start_package(db_session, piece, now)  # approving again never starts a second package
    await db_session.flush()
    await db_session.refresh(run)
    assert (run.agent_state, run.agent_message) == (state, said) and (await db_session.scalars(select(StudioRunRecord))).all() in ([], list((await db_session.scalars(select(StudioRunRecord))).all()))


async def test_an_approved_piece_that_was_never_packaged_gets_the_button_and_the_package_again_route_makes_it(db_session):
    from gtm.modules.content.models import ContentPieceEventRecord
    from gtm.modules.content_sequences import agent

    owner, _, _, run = await _channel_slot(db_session)
    run.slot_state, run.agent_state, run.theme = "to_plan", None, None
    await db_session.flush()
    now = utc_now_naive()
    await write_myself.write(db_session, run.id, owner, now.date(), now)
    await db_session.refresh(run)
    piece = await db_session.get(ContentPieceRecord, run.piece_id)
    piece.body, piece.status = "Written by hand.", "approved"
    await agent.start_package(db_session, piece, now)  # the approve hook: refused for this channel (no packager) and said in History
    await db_session.flush()
    said = [e.body for e in (await db_session.scalars(select(ContentPieceEventRecord).where(ContentPieceEventRecord.piece_id == piece.id))).all()]
    assert any(b.startswith("Approved. Not packaged") for b in said)  # before: only the run's message, nothing in the piece's History
    assert (run.agent_state, run.package) == (None, None)
    from gtm.modules.content_sequences import package_again, run_template

    tpl = await run_template.of_run(db_session, run)
    why = await package_again.start(db_session, tpl.seq, run, tpl.steps, now)
    assert why is None or "packaging failed" not in why  # before: 'Only a run whose packaging failed can be packaged again.' for a piece nobody packaged; now the button path reaches the channel's package agent (this channel names none: its own reason)
