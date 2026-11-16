"""The S2 Content Pipeline call against Studio's trigger and callback: every call carries crm_run_id, the Marketing Brief agent's eight required inputs are always present, and Studio's callback
({workflow, crm_run_id, status, output:<json string>, error}) is taken in through the same handler and token as marketing.qualify. Studio is never called."""
from __future__ import annotations

import json
import uuid
from datetime import date, datetime

import httpx
import pytest
from sqlalchemy import select

from gtm.modules.content_sequences import agent, pipeline, runner
from gtm.modules.sourcing import connection, results, runs
from gtm.modules.sourcing.models import StudioRunRecord
from gtm.platform.errors import NotFound, Unprocessable
from tests.gtm.sourcing_helpers import NOW
from tests.gtm.test_gtm_content_sequence_agent import BASE, _on, _setup, _slots, _the_run

ANSWER = {"workflow": "marketing.content.pipeline", "status": "succeeded", "draft_agent": "draft_article", "brief": {"title": "B"}, "draft": {"title": "Encore: 6 weeks", "body": "We cut onboarding to 6 weeks."},
          "check": {"verdict": "pass"}, "package": {"channels": ["blog"]}, "errors": []}


@pytest.fixture
async def v1_api(db_session):
    from app.database import get_session
    from app.main import app

    async def same_session():
        yield db_session

    app.dependency_overrides[get_session] = same_session
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app, raise_app_exceptions=True), base_url="http://test") as client:
        yield client
    app.dependency_overrides.pop(get_session, None)


async def _queued(api, db_session):
    sid, owner, mine, theirs, admin = await _setup(api, db_session)
    await _slots(db_session)
    await _on(api, admin)
    await runner.sweep(db_session, date(2026, 11, 18))
    run = await _the_run(api, mine, sid)
    await api.patch(f"{BASE}/runs/{run['id']}", headers=mine, json={"theme": "onboarding", "notes": "use the Encore story"})
    assert (await api.post(f"{BASE}/runs/{run['id']}/draft", headers=mine)).json()["agent_state"] == "queued"
    return sid, mine, theirs, run, (await db_session.scalars(select(StudioRunRecord))).one()


async def test_every_call_carries_crm_run_id_and_the_brief_agents_eight_inputs(api, db_session):
    sid, mine, _, run, studio = await _queued(api, db_session)
    sent = runs._flatten(studio, await agent.build(db_session, studio, datetime(2026, 11, 18)))
    assert sent["crm_run_id"] == str(studio.id) and sent["request_id"] == str(studio.id)
    for key in pipeline.BRIEF_KEYS:
        assert key in sent and key in sent["request"], key
        assert isinstance(sent[key], str), f"{key} is sent as text, empty when the CRM has no value"
    assert (sent["channel"], sent["due_hint"], sent["notes"]) == ("LinkedIn company page", "2026-11-17", "use the Encore story") and sent["requested_by"] and sent["persona"] == ""
    for key in ("request", "format", "cluster", "accounts", "event", "source_library", "approved_facts", "client_permissions", "registry_overlap", "brief_rework"):
        assert key in sent, key
    studio.request = {**studio.request, "stage": "package"}  # the second call is built the same way
    again = runs._flatten(studio, await agent.build(db_session, studio, datetime(2026, 11, 18)))
    assert again["crm_run_id"] == str(studio.id) and all(key in again for key in pipeline.BRIEF_KEYS)


async def test_studios_callback_with_the_answer_as_a_json_string_lands_the_draft_in_review(api, db_session):
    sid, mine, theirs, run, studio = await _queued(api, db_session)
    body = {"workflow": "marketing.content.pipeline", "crm_run_id": str(studio.id), "status": "succeeded", "output": json.dumps({**ANSWER, "crm_run_id": str(studio.id)}), "error": ""}
    assert await results.receive(db_session, body, NOW) == {"ok": True}
    assert await results.receive(db_session, body, NOW) == {"ok": True, "duplicate": True}
    after = await _the_run(api, mine, sid)
    piece = (await api.get(f"/api/v2/content-pieces/{after['piece_id']}", headers=theirs)).json()
    assert after["agent_state"] == "drafted" and (piece["status"], piece["title"]) == ("in_review", "Encore: 6 weeks") and piece["posted_url"] is None


@pytest.mark.parametrize("outer, inner", [("partial", "succeeded"), ("failed", "failed"), ("succeeded", "partial")])
async def test_a_failed_or_partial_callback_is_never_a_draft_and_leaves_a_task_with_the_reason(api, db_session, outer, inner):
    sid, mine, _, run, studio = await _queued(api, db_session)
    body = {"workflow": "marketing.content.pipeline", "crm_run_id": str(studio.id), "status": outer, "output": json.dumps({**ANSWER, "status": inner}), "error": "check agent timed out"}
    await results.receive(db_session, body, NOW)
    after = await _the_run(api, mine, sid)
    assert after["agent_state"] == "failed" and "Draft task was made for a person" in after["agent_message"]
    assert "check agent timed out" in after["agent_message"] or "partly" in after["agent_message"] or "failed" in after["agent_message"]


async def test_a_callback_without_a_known_run_is_refused_in_words_and_the_endpoint_needs_the_token(api, db_session, v1_api):
    with pytest.raises(Unprocessable):
        await results.receive(db_session, {"workflow": "marketing.content.pipeline", "crm_run_id": "", "status": "succeeded", "output": "{}"}, NOW)
    with pytest.raises(NotFound):
        await results.receive(db_session, {"workflow": "marketing.content.pipeline", "crm_run_id": str(uuid.uuid4()), "status": "succeeded", "output": "{}"}, NOW)
    assert (await v1_api.post("/api/v1/studio/results", json={"crm_run_id": str(uuid.uuid4())})).status_code == 401
    from tests.gtm.test_gtm_studio_connection import admin_of

    made = await connection.generate_token(db_session, await admin_of(db_session), NOW)
    headers = {"Authorization": f"Bearer {made.token}"}
    assert (await v1_api.post("/api/v1/studio/results", json={"workflow": "marketing.content.pipeline", "output": "{}"}, headers=headers)).status_code == 422
    assert (await v1_api.post("/api/v1/studio/results", json={"crm_run_id": str(uuid.uuid4()), "output": "{}"}, headers=headers)).status_code == 404
