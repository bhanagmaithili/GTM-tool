"""Content sequences S2: a Draft step drafted by a Studio agent. Off by default (the step stays a task for a person and says so); with the switch and slots on, the draft lands as a piece in
Review and send for the approver, approval triggers the package call, a failure leaves a task for a person, and nothing is ever sent. Studio is never called: runs are only queued and finished by hand."""
from __future__ import annotations

import json
import re
import uuid
from datetime import date, datetime

from sqlalchemy import select, text

from gtm.modules.content.models import ContentPieceEventRecord, ContentPieceRecord
from gtm.modules.content_sequences import agent, pipeline, runner
from gtm.modules.content_sequences.models import ContentRunRecord
from gtm.modules.sourcing.models import StudioJobSlotRecord, StudioRunRecord
from gtm.platform import workspace
from tests.gtm.factories import bearer, make_user, token_for

MARKETING = {workspace.HEADER: "marketing"}
BASE = "/api/v2/content-sequences"
STEPS = [{"kind": "theme_request", "offset_days": 0}, {"kind": "agent", "label": "Draft the post", "offset_days": 1, "agent": "pipeline"}, {"kind": "review", "offset_days": 2}]


async def _marketer(session, role="marketing"):
    user = await make_user(session, role=role)
    await session.execute(text("INSERT INTO user_permissions (user_id, capability, allowed) VALUES (:id, 'marketing_workspace', true)"), {"id": user})
    return user, {**bearer(token_for(user, role)), **MARKETING}


async def _slots(session, ready=True):
    for key in agent.SLOTS.values():
        slot = await session.get(StudioJobSlotRecord, key) or StudioJobSlotRecord(key=key, kind="agent", schedule="")
        slot.enabled, slot.studio_id = ready, f"id-{key}"
        if key == agent.PIPELINE_SLOT:
            slot.kind, slot.webhook_sealed = "workflow", "sealed-address"  # the pipeline is a workflow slot started through its webhook, like marketing.qualify
        session.add(slot)
    await session.flush()


async def _setup(api, db_session, steps=STEPS, persona="Head of Implementation", motion="M2 - mid-market, Tier 1"):
    owner, mine = await _marketer(db_session)
    approver, theirs = await _marketer(db_session, "marketing_head")
    made = await api.post(BASE, headers=mine, json={"name": "Weekly post", "channel": "LinkedIn company page", "start_date": "2026-11-16", "approver_id": str(approver), "persona": persona, "motion": motion})
    sid = made.json()["id"]
    await api.put(f"{BASE}/{sid}/steps", headers=mine, json=[{**s, "user_id": str(owner)} for s in steps])
    await api.post(f"{BASE}/{sid}/submit", headers=mine)
    await api.post(f"{BASE}/{sid}/approve", headers=theirs)
    if not (persona and re.search(r"(?<![A-Za-z0-9])M[1-5](?![A-Za-z0-9])", motion or "", re.IGNORECASE)):  # approving an agent sequence now asks for both; one approved before that rule (or edited since) can still lack them
        await db_session.execute(text("UPDATE content_sequences SET status = 'approved', approved_at = now() WHERE id = :id"), {"id": sid})
        await db_session.commit()
    admin = await make_user(db_session, role="admin")
    return sid, owner, mine, theirs, {**bearer(token_for(admin, "admin")), **MARKETING}


async def _on(api, admin, runner_on=True, agent_on=True):
    return await api.put(f"{BASE}/settings", headers=admin, json={"runner_on": runner_on, "agent_on": agent_on})


async def _the_run(api, mine, sid):
    return (await api.get(f"{BASE}/{sid}", headers=mine)).json()["runs"][0]


async def test_with_the_switch_off_the_draft_step_stays_a_task_for_a_person_and_says_so(api, db_session):
    sid, _, mine, _, admin = await _setup(api, db_session)
    await _slots(db_session)
    await _on(api, admin, agent_on=False)
    assert await runner.sweep(db_session, date(2026, 11, 18)) == 1
    run = await _the_run(api, mine, sid)
    assert run["agent_state"] is None and "switched off" in run["agent_message"]
    items = (await api.get("/api/v2/tasks/queue?scope=mine&status=open", headers=mine)).json()["items"]
    assert any("Draft the post" in t["title"] for t in items)  # the step is a task, as before
    assert (await db_session.scalars(select(StudioRunRecord))).all() == []  # and nothing reached Studio


async def test_the_draft_waits_for_the_theme_then_one_studio_run_is_queued_and_the_piece_goes_to_review(api, db_session):
    sid, _, mine, theirs, admin = await _setup(api, db_session)
    await _slots(db_session)
    assert (await _on(api, admin)).json() == {"runner_on": True, "agent_on": True, "agent_ready": True, "comparison_competitor_on": False, "readable_drafts_on": False}
    assert await runner.sweep(db_session, date(2026, 11, 18)) == 1
    run = await _the_run(api, mine, sid)
    assert run["agent_state"] == "waiting"
    items = (await api.get("/api/v2/tasks/queue?scope=mine&status=open", headers=mine)).json()["items"]
    assert not any("Draft the post" in t["title"] for t in items), "an agent-drafted step makes no task while the agent is on it"
    assert (await api.post(f"{BASE}/runs/{run['id']}/draft", headers=mine)).status_code == 409  # no theme yet: plain words, nothing queued
    assert (await db_session.scalars(select(StudioRunRecord))).all() == []

    await api.patch(f"{BASE}/runs/{run['id']}", headers=mine, json={"theme": "Encore recap", "references": "https://example.com/x"})
    await runner.sweep(db_session, date(2026, 11, 18))
    queued = (await db_session.scalars(select(StudioRunRecord))).all()
    assert len(queued) == 1 and queued[0].job_slot == agent.PIPELINE_SLOT and queued[0].request["stage"] == "draft"
    await runner.sweep(db_session, date(2026, 11, 19))
    assert len((await db_session.scalars(select(StudioRunRecord))).all()) == 1, "a second sweep does not queue a second run"

    payload = await agent.build(db_session, queued[0], datetime(2026, 11, 18))
    assert (payload["stage"], payload["theme"], payload["sequence"]["name"], payload["nothing_is_sent"]) == ("draft", "Encore recap", "Weekly post", True)

    out = json.dumps({"status": "succeeded", "draft": {"title": "Encore: 6 weeks, not 14", "body": "We cut onboarding from 14 to 6 weeks."}, "check": ["facts ok"]})
    await agent.finish(db_session, queued[0], status="succeeded", output=out, error=None, now=datetime(2026, 11, 18, 9))
    await agent.finish(db_session, queued[0], status="succeeded", output=json.dumps({"status": "succeeded", "draft": {"body": "again"}}), error=None, now=datetime(2026, 11, 18, 10))  # once only
    run = await _the_run(api, mine, sid)
    piece = (await api.get(f"/api/v2/content-pieces/{run['piece_id']}", headers=mine)).json()
    assert run["agent_state"] == "drafted" and (piece["status"], piece["title"], piece["body"]) == ("draft", "Encore: 6 weeks, not 14", "We cut onboarding from 14 to 6 weeks.")
    assert piece["owner"]["id"] == piece["author"]["id"] and piece["posted_url"] is None  # the author's own draft first; nothing posted
    sent = (await api.post(f"/api/v2/content-pieces/{run['piece_id']}/submit", headers=mine)).json()
    assert sent["status"] == "in_review" and sent["owner"]["id"] == sent["approver"]["id"]  # only now it waits on its approver


async def test_approving_the_piece_makes_the_package_call_with_the_approver_set(api, db_session):
    sid, _, mine, theirs, admin = await _setup(api, db_session)
    await _slots(db_session)
    await _on(api, admin)
    await runner.sweep(db_session, date(2026, 11, 18))
    run = await _the_run(api, mine, sid)
    await api.patch(f"{BASE}/runs/{run['id']}", headers=mine, json={"theme": "t"})
    assert (await api.post(f"{BASE}/runs/{run['id']}/draft", headers=mine)).json()["agent_state"] == "queued"
    draft = (await db_session.scalars(select(StudioRunRecord))).one()
    now = datetime(2026, 11, 18, 9)
    await agent.finish(db_session, draft, status="succeeded", output=json.dumps({"status": "succeeded", "draft": {"body": "Hello"}, "check": ["facts ok"]}), error=None, now=now)

    await api.post(f"/api/v2/content-pieces/{(await _the_run(api, mine, sid))['piece_id']}/submit", headers=mine)  # the author sends the agent's draft for review
    approved = await api.post(f"/api/v2/content-pieces/{(await _the_run(api, mine, sid))['piece_id']}/approve", headers=theirs)
    assert approved.status_code == 200, approved.text
    runs = (await db_session.scalars(select(StudioRunRecord).order_by(StudioRunRecord.queued_at))).all()
    package = next(r for r in runs if r.request["stage"] == "package")
    payload = await agent.build(db_session, package, now)
    assert payload["approver"]["id"] and payload["approver"]["name"] and payload["piece"]["body"] == "Hello" and payload["stage"] == "package"
    await agent.finish(db_session, package, status="succeeded", output=json.dumps({"status": "succeeded", "package": {"variants": ["a", "b"]}}), error=None, now=now)
    run = await _the_run(api, mine, sid)
    assert run["agent_state"] == "packaged"
    row = await db_session.get(ContentRunRecord, uuid.UUID(run["id"]))
    assert row.package == {"variants": ["a", "b"]}
    events = (await db_session.scalars(select(ContentPieceEventRecord.body).where(ContentPieceEventRecord.piece_id == row.piece_id))).all()
    assert any("packaged" in (e or "") and "Nothing was posted" in e for e in events)


async def test_a_failed_agent_leaves_the_step_as_a_task_for_a_person_and_says_why(api, db_session):
    sid, _, mine, _, admin = await _setup(api, db_session)
    await _slots(db_session)
    await _on(api, admin)
    await runner.sweep(db_session, date(2026, 11, 18))
    run = await _the_run(api, mine, sid)
    await api.patch(f"{BASE}/runs/{run['id']}", headers=mine, json={"theme": "t"})
    await api.post(f"{BASE}/runs/{run['id']}/draft", headers=mine)
    draft = (await db_session.scalars(select(StudioRunRecord))).one()
    await agent.finish(db_session, draft, status="failed", output=None, error="Studio timed out", now=datetime(2026, 11, 18, 9))
    run = await _the_run(api, mine, sid)
    assert run["agent_state"] == "failed" and "Studio timed out" in run["agent_message"] and "task was made for a person" in run["agent_message"]
    items = (await api.get("/api/v2/tasks/queue?scope=mine&status=open", headers=mine)).json()["items"]
    assert sum("Draft the post" in t["title"] for t in items) == 1
    piece = await db_session.get(ContentPieceRecord, uuid.UUID(run["piece_id"]))
    assert piece.status == "draft" and piece.body == ""  # nothing half-written


async def test_the_sequence_agent_makes_up_to_five_pieces_and_adds_research_notes(api, db_session):
    steps = [{"kind": "agent", "offset_days": 0, "agent": "sequence_run"}]
    sid, _, mine, theirs, admin = await _setup(api, db_session, steps)
    await _slots(db_session)
    await _on(api, admin)
    await runner.sweep(db_session, date(2026, 11, 18))
    assert (await _the_run(api, mine, sid))["agent_state"] == "queued"  # no theme step: it starts on the day
    studio = (await db_session.scalars(select(StudioRunRecord))).one()
    assert studio.job_slot == agent.AGENT_SLOT
    payload = await agent.build(db_session, studio, datetime(2026, 11, 18))
    assert payload["max_drafts"] == 5
    drafts = [{"title": f"Idea {i}", "body": f"Body {i}"} for i in range(8)]
    await agent.finish(db_session, studio, status="succeeded", output={"research_notes": "Three angles", "drafts": drafts}, error=None, now=datetime(2026, 11, 18, 9))
    run = await _the_run(api, mine, sid)
    assert len(run["agent_piece_ids"]) == 5 and "Three angles" in run["notes"]
    pieces = (await db_session.scalars(select(ContentPieceRecord).where(ContentPieceRecord.id.in_([uuid.UUID(i) for i in run["agent_piece_ids"]])))).all()
    assert {p.status for p in pieces} == {"draft"} and {p.owner_id for p in pieces} == {p.author_id for p in pieces} and all(p.posted_url is None for p in pieces)


async def test_the_agent_switch_and_the_draft_button_are_for_the_right_people_and_leak_nowhere(api, db_session):
    sid, _, mine, theirs, admin = await _setup(api, db_session)
    assert (await api.put(f"{BASE}/settings", headers=mine, json={"agent_on": True})).status_code == 403  # admins only
    assert (await api.put(f"{BASE}/{sid}/steps", headers=mine, json=[{"kind": "review", "agent": "pipeline"}])).status_code == 422  # only a Draft step names an agent
    await _on(api, admin, runner_on=True)
    await runner.sweep(db_session, date(2026, 11, 18))
    run = await _the_run(api, mine, sid)
    assert (await api.post(f"{BASE}/runs/{run['id']}/draft", headers=theirs)).status_code == 403  # the approver does not start the agent
    for role in ("ae", "sdr", "partnerships", "viewer"):
        user = await make_user(db_session, role=role)
        for headers in (bearer(token_for(user, role)), {**bearer(token_for(user, role)), workspace.HEADER: "marketing"}, {**bearer(token_for(user, role)), workspace.HEADER: "partner"}):
            for call in (await api.post(f"{BASE}/runs/{run['id']}/draft", headers=headers), await api.put(f"{BASE}/settings", headers=headers, json={"agent_on": True}), await api.get(f"{BASE}/settings", headers=headers)):
                assert call.status_code == 403, (role, call.text)


async def test_the_pipeline_is_a_workflow_slot_with_no_address_in_the_code_and_is_not_ready_until_its_webhook_is_pasted(db_session):
    slot = StudioJobSlotRecord(key="x.pipeline", kind="workflow", studio_id="6afa9be548f78db8f95bd38e", enabled=True, schedule="")
    assert not slot.ready
    slot.webhook_sealed = "sealed-address"
    assert slot.ready


def test_the_answer_is_read_whether_it_is_the_json_string_or_wrapped_and_a_failed_or_partial_one_is_no_draft():
    good = json.dumps({"workflow": "marketing.content.pipeline", "crm_run_id": "r", "status": "succeeded", "draft_agent": "draft_article", "brief": {"title": "B"}, "draft": {"title": "T", "body": "Text"},
                       "check": {"verdict": "pass"}, "package": {"channels": ["blog"]}, "errors": []})
    for shape in (good, {"data": good}, {"output": {"result": good}}, json.loads(good)):
        found = pipeline.answer(shape)
        assert found is not None and pipeline.failure(found) is None
        drafts, notes = pipeline.draft_of(found)
        assert drafts[0]["title"] == "T" and drafts[0]["body"] == "Text" and "pass" in drafts[0]["check"] and "B" in (notes or "")
        assert pipeline.package_of(found) == {"channels": ["blog"]}
    assert pipeline.failure(pipeline.answer({"status": "failed", "errors": ["no usable brief"]})) == "the pipeline failed: no usable brief"
    assert "only partly" in pipeline.failure(pipeline.answer({"status": "partial", "draft": {"body": "x"}}))
    assert pipeline.answer("not json") is None and pipeline.failure(None) == "Studio's answer could not be read"
    assert pipeline.draft_of({"status": "succeeded", "draft": {"title": "no body"}}) == ([], None)
    assert pipeline.draft_of({"draft": "raw text"})[0][0]["body"] == "raw text"


async def test_a_pipeline_run_sends_the_flattened_input_with_only_approved_facts_and_a_partial_answer_leaves_a_task(api, db_session):
    sid, _, mine, _, admin = await _setup(api, db_session)
    await _slots(db_session)
    await _on(api, admin)
    await runner.sweep(db_session, date(2026, 11, 18))
    run = await _the_run(api, mine, sid)
    await api.patch(f"{BASE}/runs/{run['id']}", headers=mine, json={"theme": "onboarding"})
    assert (await api.post(f"{BASE}/runs/{run['id']}/draft", headers=mine)).json()["agent_state"] == "queued"
    studio = (await db_session.scalars(select(StudioRunRecord))).one()
    payload = await agent.build(db_session, studio, datetime(2026, 11, 18))
    for key in ("request", "format", "cluster", "accounts", "event", "source_library", "approved_facts", "client_permissions", "registry_overlap", "brief_rework"):
        assert key in payload, key
    assert payload["request"]["asset_type"] == payload["format"] and payload["nothing_is_sent"] is True
    await agent.finish(db_session, studio, status="succeeded", output=json.dumps({"status": "partial", "draft": {"body": "half"}, "errors": ["check agent timed out"]}), error=None, now=datetime(2026, 11, 18, 9))
    after = await _the_run(api, mine, sid)
    assert after["agent_state"] == "failed" and "only partly finished" in after["agent_message"] and "check agent timed out" in after["agent_message"]


async def test_an_old_flow_piece_a_person_drafted_is_never_packaged_by_a_paid_call_on_approval(api, db_session):
    from datetime import datetime

    from sqlalchemy import select

    from gtm.modules.content.models import ContentPieceRecord
    from gtm.modules.content_sequences.models import ContentRunRecord
    from gtm.modules.sourcing.models import StudioRunRecord

    sid, _, mine, _, admin = await _setup(api, db_session)
    await _slots(db_session)  # the old pipeline slot is on
    await _on(api, admin)
    await runner.sweep(db_session, date(2026, 11, 18))
    run = await _the_run(api, mine, sid)
    await api.patch(f"{BASE}/runs/{run['id']}", headers=mine, json={"theme": "Encore recap", "references": "https://example.com/x"})
    await runner.sweep(db_session, date(2026, 11, 18))
    record = await db_session.get(ContentRunRecord, uuid.UUID(run["id"]))
    piece = await db_session.get(ContentPieceRecord, record.piece_id)
    before = len((await db_session.scalars(select(StudioRunRecord))).all())
    record.agent_state, record.package = None, None  # the agent never ran: a person drafted the piece
    piece.body, piece.status = "Written by hand.", "approved"
    await db_session.flush()
    await agent.start_package(db_session, piece, datetime(2026, 11, 18, 12, 0))
    await db_session.flush()
    assert len((await db_session.scalars(select(StudioRunRecord))).all()) == before and record.agent_state is None  # before: a paid package call was queued
