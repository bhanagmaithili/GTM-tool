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
    assert (sent["channel"], sent["due_hint"]) == ("LinkedIn company page", "2026-11-17") and sent["requested_by"] and sent["notes"].endswith("use the Encore story")
    assert (sent["motion"], sent["persona"], sent["tier"]) == ("M2", "Head of Implementation", "tier_1")  # derived from the sequence, never a default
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
    piece = (await api.get(f"/api/v2/content-pieces/{after['piece_id']}", headers=mine)).json()
    assert after["agent_state"] == "drafted" and (piece["status"], piece["title"]) == ("draft", "Encore: 6 weeks") and piece["posted_url"] is None  # the author's own draft first
    assert (await api.post(f"/api/v2/content-pieces/{after['piece_id']}/submit", headers=mine)).json()["status"] == "in_review"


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


async def test_motion_persona_and_tier_say_unknown_or_the_default_never_empty_and_the_program_goes_in_notes(db_session):
    base = {"asset_type": "article", "channel": "web", "theme": None, "request_id": "r-1", "due_hint": "2026-11-17", "requested_by": "Harika"}
    plain = await pipeline.payload(db_session, None, program="B Be there", notes="use the Encore story", **base)
    assert (plain["motion"], plain["persona"], plain["tier"]) == ("unknown", pipeline.PERSONA, "unknown")
    assert plain["notes"] == "Marketing program: B Be there. use the Encore story" and "B Be there" not in plain["motion"]
    for motion, persona in (("M1", pipeline.PERSONA), ("m2", pipeline.PERSONA), ("M3", pipeline.PARTNER_PERSONA), ("M5", pipeline.PARTNER_PERSONA), ("M4", pipeline.PERSONA)):
        got = await pipeline.payload(db_session, None, program=None, notes=None, sales_motion=motion, **base)
        assert (got["motion"], got["persona"]) == (motion.upper(), persona) and got["notes"] == ""
    assert (await pipeline.payload(db_session, None, program=None, notes=None, sales_motion="marketing-b", **base))["motion"] == "unknown"  # not a sales motion
    assert (await pipeline.payload(db_session, None, program=None, notes=None, persona="COO", **base))["persona"] == "COO"
    for key in pipeline.BRIEF_KEYS:
        assert isinstance(plain[key], str) and plain["request"][key] == plain[key], key
    for key in ("motion", "persona", "tier", "notes"):
        assert plain[key], f"{key} is never empty when the CRM has a program"


async def test_an_account_linked_piece_sends_its_approved_facts_and_the_source_library_lists_them(api, db_session):
    from tests.gtm.test_gtm_client_facts import _customer, _fact, _marketer

    sid, mine, theirs, run, studio = await _queued(api, db_session)
    author, headers = await _marketer(db_session)
    _, approver = await _marketer(db_session)
    company = await _customer(db_session)
    fact = (await api.post("/api/v2/client-facts", headers=headers, json=_fact(company))).json()
    assert (await api.post(f"/api/v2/client-facts/{fact['id']}/approve", headers=approver)).status_code == 200
    await api.post("/api/v2/client-facts", headers=headers, json=_fact(company, claim="Draft only", value="$1M"))  # a draft is never sent
    piece = (await api.get(f"/api/v2/content-pieces/{run['piece_id']}", headers=theirs)).json()
    await api.patch(f"/api/v2/content-pieces/{piece['id']}", headers=mine, json={"account_id": str(company)})
    sent = await agent.build(db_session, studio, datetime(2026, 11, 18))
    assert [f["text"].split(" (")[0] for f in sent["approved_facts"]] == ["Cut onboarding from 14 to 6 weeks"] and set(sent["approved_facts"][0]) == {"fact_id", "text", "source_id"}
    assert sent["accounts"][0]["id"] == str(company) and [e["source_id"] for e in sent["source_library"]] == [sent["approved_facts"][0]["source_id"]]  # the approved fact is the only entry (no permission in force)
