"""How the CRM talks to Agent Studio (spec section 29): webhooks, runAgent, results posted back, and the service token."""
from __future__ import annotations

import json
import logging
import uuid
from datetime import timedelta
from typing import Any

import httpx
import pytest
from sqlalchemy import select, text

from gtm.integrations.studio import AgentAccess, StudioClient, StudioError, StudioNotConnected
from gtm.modules.notifications.models import NotificationSendRecord
from gtm.modules.outreach import drafter
from gtm.modules.outreach.models import OutreachDraftRecord
from gtm.modules.prospect_runs import payload as prospect_payload
from gtm.modules.sourcing import connection, connection_api, results, runs
from gtm.modules.sourcing import settings as sourcing_settings
from gtm.modules.sourcing.models import StudioConnectionRecord, StudioJobSlotRecord, StudioRunRecord
from gtm.modules.sourcing.schemas import AgentAccessChange, SlotChange
from gtm.platform.auth import Actor
from gtm.platform.config import get_settings
from gtm.platform.errors import Conflict, Forbidden, NotFound, Unprocessable
from gtm.platform.secrets import unseal
from tests.gtm.factories import bearer, make_account, make_user, token_for
from tests.gtm.sourcing_helpers import NOW, FakeStudio, account, output, rows, run_through, wire_agents

WEBHOOK = "https://external.beacon.li/api/v1/webhook/abcd1234/runWorkflow?apiKey=the-secret-key"
ACCESS = AgentAccess(api_key="key-1", api_secret="secret-1", user_id="user-1", callback_url="https://gtm.beacon.li/api/v1/studio/results", callback_token="service-1")


@pytest.fixture
def studio() -> FakeStudio:
    return FakeStudio()


async def admin_of(session) -> Actor:
    user = await make_user(session, role="admin", name="Ada Admin", email=f"ada.{uuid.uuid4().hex[:6]}@beacon.li")
    return Actor(user_id=user, email="ada@beacon.li", name="Ada Admin", role="admin")


# The client


async def test_a_workflow_is_started_as_the_spec_says_and_a_bad_answer_hides_the_key():
    seen: list[httpx.Request] = []

    def answer(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200 if len(seen) == 1 else 500, json={"result": True}, text=None) if len(seen) == 1 else httpx.Response(500, text="the-secret-key leaked?")

    client = StudioClient("https://external.beacon.li", httpx.MockTransport(answer))
    await client.trigger_workflow(WEBHOOK, {"data": '{"crm_run_id": "x"}'})
    assert str(seen[0].url) == WEBHOOK and json.loads(seen[0].content) == {"data": '{"crm_run_id": "x"}'}
    with pytest.raises(StudioError) as caught:
        await client.trigger_workflow(WEBHOOK, {"data": "{}"})
    assert "500" in str(caught.value) and "the-secret-key" not in str(caught.value) and "abcd1234" not in str(caught.value)


async def test_an_unreachable_webhook_doesnt_name_its_address():
    def answer(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError(f"couldn't reach {request.url}")

    with pytest.raises(StudioError) as caught:
        await StudioClient("https://external.beacon.li", httpx.MockTransport(answer)).trigger_workflow(WEBHOOK, {"data": "{}"})
    assert "the-secret-key" not in str(caught.value)


def test_request_logging_stays_off_because_the_address_holds_a_key():
    assert logging.getLogger("httpx").getEffectiveLevel() >= logging.WARNING


async def test_an_agent_is_started_as_the_spec_says():
    seen: list[httpx.Request] = []

    def answer(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json={"ok": True})

    client = StudioClient("https://external.beacon.li/", httpx.MockTransport(answer))
    await client.run_agent(ACCESS, agent_id="agent-1", query='{"a": 1}', metadata={"crm_run_id": "r1", "job": "outreach_drafter", "entity_type": "outreach_draft", "entity_id": "d1"})
    request = seen[0]
    body = json.loads(request.content)
    assert str(request.url) == "https://external.beacon.li/api/v1/runAgent" and request.headers["x-api-key"] == "key-1" and request.headers["x-api-secret"] == "secret-1"
    assert (body["id"], body["type"], body["userId"], body["query"], body["source"], body["createNewSession"]) == ("agent-1", "agent", "user-1", '{"a": 1}', "beacon-crm", True)
    config = body["callback"]["config"]
    assert body["callback"]["transport"] == "https" and config["url"] == ACCESS.callback_url and config["headers"] == {"Authorization": "Bearer service-1"}
    assert config["requestMetadata"]["metadata"]["crm_run_id"] == "r1"


# Settings


async def test_a_webhook_is_sealed_masked_and_only_on_studios_host(db_session, monkeypatch):
    monkeypatch.setattr(get_settings(), "token_encryption_key", "OPgmKyVYKBKMOaG_Y4cDPnr4O7XwNPVqTAvlqLgEefM=")
    user = await make_user(db_session, role="admin")
    await sourcing_settings.save_slot(db_session, user, "prospecting", SlotChange(webhook_url=WEBHOOK))
    slot = await db_session.get(StudioJobSlotRecord, "prospecting")
    assert slot.webhook_sealed.startswith("fernet:") and unseal(slot.webhook_sealed) == WEBHOOK and sourcing_settings.webhook_hint(slot) == "…1234" and slot.ready
    for bad in ("https://evil.example/api/v1/webhook/x/runWorkflow?apiKey=k", "http://external.beacon.li/api/v1/webhook/x/runWorkflow?apiKey=k", "https://external.beacon.li/api/v1/webhook/x", "https://external.beacon.li.evil.example/api/v1/webhook/x/runWorkflow?apiKey=k"):
        with pytest.raises(Unprocessable) as caught:
            await sourcing_settings.save_slot(db_session, user, "prospecting", SlotChange(webhook_url=bad))
        assert bad not in str(caught.value)
    # What Studio's Triggers page gives now.
    edge = "https://edge.beacon.li/api/v1/external/webhook/bca86ef3-0000-4000-8000-b818/runWorkflow?apiKey=the-secret-key"
    await sourcing_settings.save_slot(db_session, user, "prospecting", SlotChange(webhook_url=edge))
    assert unseal(slot.webhook_sealed) == edge and sourcing_settings.webhook_hint(slot) == "…b818" and "the-secret-key" not in sourcing_settings.webhook_hint(slot)
    for bad in ("https://edge.beacon.li.evil.example/api/v1/external/webhook/x/runWorkflow?apiKey=k", "http://edge.beacon.li/api/v1/external/webhook/x/runWorkflow?apiKey=k", "https://edge.beacon.li/api/v1/external/webhook/x"):
        with pytest.raises(Unprocessable):
            await sourcing_settings.save_slot(db_session, user, "prospecting", SlotChange(webhook_url=bad))
    await sourcing_settings.save_slot(db_session, user, "prospecting", SlotChange(webhook_url=""))
    assert slot.webhook_sealed is None and not slot.ready


async def test_settings_never_return_the_webhook(api, db_session):
    admin = bearer(token_for(await make_user(db_session, role="admin"), "admin"))
    saved = await api.put("/api/v2/sourcing/settings/slots/prospecting", json={"webhook_url": WEBHOOK, "max_run_minutes": 40}, headers=admin)
    assert saved.status_code == 200 and "the-secret-key" not in saved.text and "abcd1234" not in saved.text
    row = next(item for item in saved.json()["slots"] if item["key"] == "prospecting")
    assert row["webhook_set"] is True and row["webhook_hint"] == "…1234" and row["max_run_minutes"] == 40 and row["default_max_run_minutes"] == 10
    assert "the-secret-key" not in (await api.get("/api/v2/sourcing/settings", headers=admin)).text
    check = (await api.post("/api/v2/sourcing/settings/slots/prospecting/check", headers=admin)).json()
    assert check["ok"] is None and "format" in check["message"]


async def test_the_token_is_shown_once_and_a_new_one_ends_the_last(db_session):
    admin = await admin_of(db_session)
    made = await connection.generate_token(db_session, admin, NOW)
    assert made.token.startswith("bstudio_") and made.connection.token_set and made.connection.token_last4 == made.token[-4:] and made.connection.token_created_by.name == "Ada Admin"
    assert made.token not in (await connection.view(db_session)).model_dump_json()
    assert await connection.token_ok(db_session, made.token) and not await connection.token_ok(db_session, "wrong") and not await connection.token_ok(db_session, None)
    again = await connection.generate_token(db_session, admin, NOW)
    assert not await connection.token_ok(db_session, made.token) and await connection.token_ok(db_session, again.token)
    await connection.revoke_token(db_session, admin, NOW)
    assert not await connection.token_ok(db_session, again.token) and not (await connection.view(db_session)).token_set


async def test_only_an_admin_touches_the_connection(api, db_session):
    rep_id = await make_user(db_session, role="sdr")
    rep = Actor(user_id=rep_id, email="r@beacon.li", name="R", role="sdr")
    with pytest.raises(Forbidden):
        await connection.generate_token(db_session, rep, NOW)
    with pytest.raises(Forbidden):
        await connection.save_agent_access(db_session, rep, AgentAccessChange(api_key="k"), NOW)
    assert (await api.get("/api/v2/studio-connection", headers=bearer(token_for(rep_id, "sdr")))).status_code == 403
    assert (await api.post("/api/v2/studio-connection/token", headers=bearer(token_for(rep_id, "sdr")))).status_code == 403


async def test_production_wont_keep_these_in_the_clear(db_session, monkeypatch):
    admin = await admin_of(db_session)
    monkeypatch.setattr(get_settings(), "environment", "production")
    monkeypatch.setattr(get_settings(), "token_encryption_key", "")
    with pytest.raises(Conflict, match="TOKEN_ENCRYPTION_KEY"):
        await connection.generate_token(db_session, admin, NOW)
    with pytest.raises(Conflict, match="TOKEN_ENCRYPTION_KEY"):
        await connection.save_agent_access(db_session, admin, AgentAccessChange(api_key="k"), NOW)


async def test_saving_one_field_keeps_the_others_and_nothing_comes_back(db_session):
    admin = await admin_of(db_session)
    await connection.save_agent_access(db_session, admin, AgentAccessChange(api_key="key-1", api_secret="secret-1", user_id="u1"), NOW)
    await connection.generate_token(db_session, admin, NOW)
    view = await connection.save_agent_access(db_session, admin, AgentAccessChange(api_key=""), NOW)
    assert view.agent_key_set and view.agent_secret_set and view.agent_user_id == "u1" and "key-1" not in view.model_dump_json()
    access = await connection.agent_access(db_session)
    assert (access.api_key, access.api_secret, access.user_id) == ("key-1", "secret-1", "u1") and access.callback_url.endswith("/api/v1/studio/results")


# Starting


async def test_every_payload_goes_inside_data_with_its_run_id(db_session, studio):
    run = await run_through(db_session, studio, "M1")
    target, payload = studio.started[-1]
    assert target == "6ae4de1829c58bb191244238"
    assert payload["crm_run_id"] == str(run.id) and json.loads(payload["data"])["crm_run_id"] == str(run.id) and payload["motion"] == "M1" and "past_context" in payload
    assert run.payload_hash and run.execution_id == str(run.id)


async def test_a_run_with_no_webhook_says_so(db_session, studio):
    run = await runs.queue_run(db_session, "M1")
    slot = await db_session.get(StudioJobSlotRecord, run.job_slot)
    slot.webhook_sealed = None
    await db_session.flush()
    await runs.tick(db_session, studio, NOW)
    await db_session.refresh(run)
    assert run.status == "failed_to_start" and "no webhook" in run.error and studio.started == []


async def test_an_agent_job_needs_its_key_and_says_so(db_session, studio):
    slot = await db_session.get(StudioJobSlotRecord, "prospecting.fix")
    slot.studio_id = "agent-fix"
    company = await make_account(db_session, name="Acme", domain="acme-fix.com")
    run = StudioRunRecord(id=uuid.uuid4(), job_slot="prospecting.fix", status="queued", is_test=False, queued_at=NOW, counts={}, skipped=[], request={"mode": "fix_contact", "company_id": str(company), "company_name": "Acme"})
    db_session.add(run)
    await db_session.flush()
    await runs.tick(db_session, studio, NOW)
    await db_session.refresh(run)
    assert run.status == "failed_to_start" and "key and secret" in run.error
    assert (await db_session.get(StudioConnectionRecord, 1)) is None


async def test_an_agent_job_carries_its_run_id_back(db_session, studio):
    await wire_agents(db_session, "prospecting.fix")
    company = await make_account(db_session, name="Acme", domain="acme-agent.com")
    run = StudioRunRecord(id=uuid.uuid4(), job_slot="prospecting.fix", status="queued", is_test=False, queued_at=NOW, counts={}, skipped=[], request={"mode": "fix_contact", "company_id": str(company), "company_name": "Acme"})
    db_session.add(run)
    await db_session.flush()
    await runs.tick(db_session, studio, NOW)
    await db_session.refresh(run)
    call = studio.agent_calls[-1]
    assert run.status == "running" and call["agent_id"] == "agent-prospecting.fix"
    assert call["metadata"] == {"crm_run_id": str(run.id), "job": "prospecting.fix", "entity_type": "company", "entity_id": str(company)}
    assert (run.entity_type, run.entity_id) == ("company", company)


async def test_reverify_lists_the_contacts_so_only_gaps_get_looked_up(db_session):
    company = await make_account(db_session, name="Acme", domain="acme-verify.com")
    run = StudioRunRecord(id=uuid.uuid4(), job_slot="prospecting", status="queued", is_test=False, queued_at=NOW, counts={}, skipped=[], request={"mode": "reverify", "company_id": str(company)})
    built = await prospect_payload.build(db_session, run, NOW)
    assert built["accounts"][0]["company_id"] == str(company) and "contacts" in built["accounts"][0]
    run.request = {"mode": "new", "company_id": str(company)}
    fresh = await prospect_payload.build(db_session, run, NOW)
    # A new run also sends its one account as a list, as a batch does (Studio found no account without it, 3 Nov), but no contacts to reverify.
    assert fresh["accounts"][0]["company_id"] == str(company) and "contacts" not in fresh["accounts"][0]


# Results


def workflow_body(run: StudioRunRecord, result: dict, status: str = "succeeded", **fields) -> dict:
    return {"workflow": "Sourcing 1", "crm_run_id": str(run.id), "status": status, "output": json.dumps(result), "error": None, **fields}


async def test_a_workflows_result_reaches_its_handler_once(db_session, studio):
    run = await run_through(db_session, studio, "M1")
    body = workflow_body(run, output([account("acme.com", "Acme")], usage={"exa_searches": 3}))
    assert await results.receive(db_session, body, NOW) == {"ok": True}
    await db_session.refresh(run)
    assert run.status == "succeeded" and run.usage == {"exa_searches": 3} and run.output_hash and [row.domain for row in await rows(db_session)] == ["acme.com"]
    assert (await results.receive(db_session, body, NOW))["duplicate"] is True
    assert len(await rows(db_session)) == 1


async def test_a_different_result_after_a_good_one_doesnt_overwrite_it(db_session, studio):
    run = await run_through(db_session, studio, "M1")
    await results.receive(db_session, workflow_body(run, output([account("acme.com", "Acme")])), NOW)
    assert (await results.receive(db_session, workflow_body(run, output([account("other.com", "Other")])), NOW))["ignored"] is True
    assert [row.domain for row in await rows(db_session)] == ["acme.com"]


async def test_a_partial_result_is_taken_in_and_says_so(db_session, studio):
    run = await run_through(db_session, studio, "M1")
    await results.receive(db_session, workflow_body(run, output([account("acme.com", "Acme")]), status="partial"), NOW)
    await db_session.refresh(run)
    assert run.status == "succeeded" and run.counts["partial"] is True and len(await rows(db_session)) == 1


async def test_a_result_can_arrive_before_the_retry_it_made_unnecessary(db_session, studio):
    """The webhook timed out but Studio had heard. The result lands, and the CRM doesn't start it again."""
    from gtm.integrations.studio import StudioError as Refused

    studio.fail_start = Refused("Studio couldn't be reached when starting a workflow (ReadTimeout)")
    run = await runs.queue_run(db_session, "M1")
    await runs.tick(db_session, studio, NOW)
    await db_session.refresh(run)
    assert run.status == "queued"
    studio.fail_start = None
    await results.receive(db_session, workflow_body(run, output([account("acme.com", "Acme")])), NOW + timedelta(seconds=10))
    await runs.tick(db_session, studio, NOW + timedelta(minutes=1))
    await db_session.refresh(run)
    assert run.status == "succeeded" and studio.started == []


async def test_an_unknown_or_missing_run_is_refused(db_session):
    with pytest.raises(NotFound):
        await results.receive(db_session, {"crm_run_id": str(uuid.uuid4()), "status": "succeeded", "output": "{}"}, NOW)
    with pytest.raises(Unprocessable):
        await results.receive(db_session, {"status": "succeeded", "output": "{}"}, NOW)


@pytest.mark.parametrize(
    "shape",
    [
        lambda run_id, words: {"requestMetadata": {"metadata": {"crm_run_id": run_id, "job": "outreach_drafter"}}, "output": words},
        lambda run_id, words: {"requestMetadata": {"metadata": {"crm_run_id": run_id}}, "response": words},
        lambda run_id, words: {"metadata": {"crm_run_id": run_id}, "data": {"answer": words}, "status": "completed"},
    ],
)
async def test_an_agents_callback_is_read_however_it_holds_the_answer(db_session, studio, shape):
    from tests.gtm.test_gtm_outreach import drafter_scene

    soon_tick = NOW + timedelta(days=30)
    _rep, _contact, draft = await drafter_scene(db_session)
    await wire_agents(db_session)
    assert await drafter.queue_one(db_session, draft, None, None, _rep.user_id, soon_tick) is not None
    await db_session.commit()
    await runs.tick(db_session, studio, soon_tick)
    await db_session.refresh(draft)
    run = await db_session.scalar(select(StudioRunRecord).where(StudioRunRecord.job_slot == "outreach_drafter").order_by(StudioRunRecord.queued_at.desc()))
    words = json.dumps({"subject": "Quick question", "body": "Hello Dana"})
    await results.receive(db_session, shape(str(run.id), words), soon_tick)
    found = await db_session.get(OutreachDraftRecord, draft.id, populate_existing=True)
    await db_session.refresh(run)
    assert run.status == "succeeded" and found.subject == "Quick question" and found.body.startswith("Hello Dana") and run.output["requestMetadata" if "requestMetadata" in run.output else "metadata"]


async def test_a_failed_agent_says_so_on_the_card(db_session, studio):
    from tests.gtm.test_gtm_outreach import drafter_scene

    rep, _contact, draft = await drafter_scene(db_session)
    await wire_agents(db_session)
    await drafter.queue_one(db_session, draft, None, None, rep.user_id, NOW)
    await db_session.commit()
    await runs.tick(db_session, studio, NOW + timedelta(days=30))
    run = await db_session.scalar(select(StudioRunRecord).where(StudioRunRecord.job_slot == "outreach_drafter").order_by(StudioRunRecord.queued_at.desc()))
    await results.receive(db_session, {"requestMetadata": {"metadata": {"crm_run_id": str(run.id)}}, "status": "failed", "error": "The agent ran out of tokens"}, NOW + timedelta(days=30))
    found = await db_session.get(OutreachDraftRecord, draft.id, populate_existing=True)
    assert found.drafting_run_id is None and "out of tokens" in found.error


# The endpoint


@pytest.fixture
async def v1_api(db_session):
    from app.database import get_session
    from app.main import app

    async def same_session():
        yield db_session

    app.dependency_overrides[get_session] = same_session
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        yield client
    app.dependency_overrides.pop(get_session, None)


@pytest.mark.parametrize("headers", [{}, {"Authorization": "Bearer wrong"}, {"Authorization": "Basic abc"}])
async def test_the_endpoint_refuses_without_the_token(v1_api, headers):
    assert (await v1_api.post("/api/v1/studio/results", json={"crm_run_id": str(uuid.uuid4())}, headers=headers)).status_code == 401


async def test_the_endpoint_takes_a_result_with_the_token(v1_api, db_session, studio):
    made = await connection.generate_token(db_session, await admin_of(db_session), NOW)
    run = await run_through(db_session, studio, "M1")
    answer = await v1_api.post("/api/v1/studio/results", json=workflow_body(run, output([account("acme.com", "Acme")])), headers={"Authorization": f"Bearer {made.token}"})
    assert answer.status_code == 200 and answer.json() == {"ok": True}
    assert [row.domain for row in await rows(db_session)] == ["acme.com"]
    unknown = await v1_api.post("/api/v1/studio/results", json={"crm_run_id": str(uuid.uuid4()), "output": "{}"}, headers={"Authorization": f"Bearer {made.token}"})
    assert unknown.status_code == 404
    # What a test post with a made-up ID gets back: a clear refusal, never a 500.
    for body in ({"crm_run_id": "connector-test-1"}, {}):
        refused = await v1_api.post("/api/v1/studio/results", json=body, headers={"Authorization": f"Bearer {made.token}"})
        assert refused.status_code == 422 and "no crm_run_id" in refused.text


async def test_the_ping_says_only_whether_the_token_is_current(v1_api, db_session, caplog):
    made = await connection.generate_token(db_session, await admin_of(db_session), NOW)
    good = await v1_api.post("/api/v1/studio/ping", headers={"Authorization": f"Bearer {made.token}"})
    assert good.status_code == 200 and good.json() == {"ok": True}
    # What the connector held: a pasted sentence, not a token.
    pasted = "On production, please set the secret, then restart the app."
    with caplog.at_level(logging.WARNING):
        assert (await v1_api.post("/api/v1/studio/ping", headers={"Authorization": f"Bearer {pasted}"})).status_code == 401
    assert (await v1_api.post("/api/v1/studio/ping")).status_code == 401
    assert (await v1_api.post("/api/v1/studio/results", json={"crm_run_id": str(uuid.uuid4())}, headers={"Authorization": f"Bearer {pasted}"})).status_code == 401
    assert pasted not in caplog.text and f"a {len(pasted)}-character token" in caplog.text


async def _ready_for_a_test(session) -> Actor:
    admin = await admin_of(session)
    await wire_agents(session, "outreach_drafter")
    await connection.generate_token(session, admin, NOW)
    return admin


async def test_the_connection_test_goes_there_and_back_and_changes_nothing(v1_api, db_session):
    admin = await _ready_for_a_test(db_session)
    studio = FakeStudio()
    started = await connection.start_test(db_session, admin, studio, NOW)
    assert started.last_test.state == "waiting" and started.last_result_at is None
    sent = studio.started[0][1]
    assert studio.agent_calls[0]["agent_id"] == "agent-outreach_drafter" and sent["mode"] == "connection_test"
    run_id = studio.agent_calls[0]["metadata"]["crm_run_id"]
    assert sent["crm_run_id"] == run_id
    with pytest.raises(Conflict, match="already waiting"):
        await connection.start_test(db_session, admin, studio, NOW + timedelta(minutes=1))
    token = (await connection.agent_access(db_session)).callback_token
    # As an agent's callback brings it back.
    answer = await v1_api.post("/api/v1/studio/results", json={"output": '{"ok": true}', "requestMetadata": {"metadata": {"crm_run_id": run_id, "job": "outreach_drafter"}}}, headers={"Authorization": f"Bearer {token}"})
    assert answer.status_code == 200
    db_session.expire_all()
    done = await connection.view(db_session)
    assert done.last_test.state == "connected" and "came back" in done.last_test.message and done.last_result_at is not None
    assert await db_session.scalar(select(OutreachDraftRecord.id).limit(1)) is None


async def test_the_connection_test_says_where_it_broke(db_session):
    admin = await _ready_for_a_test(db_session)
    studio = FakeStudio()
    studio.fail_start = StudioError("Studio answered 401 when starting an agent")
    refused = await connection.start_test(db_session, admin, studio, NOW)
    assert refused.last_test.state == "refused" and "401" in refused.last_test.message and "runAgent key" in refused.last_test.message
    studio.fail_start = None
    # A failure doesn't hold up the next try, and one that never answers says so.
    await connection.start_test(db_session, admin, studio, NOW + timedelta(minutes=1))
    run = await db_session.scalar(select(StudioRunRecord).where(StudioRunRecord.status == "running", StudioRunRecord.is_test.is_(True)))
    await runs.finish(db_session, run, status="failed", output=None, error="No result within 30 minutes.", now=NOW + timedelta(minutes=40))
    run.status = "no_result"
    await db_session.flush()
    assert (await connection.view(db_session)).last_test.state == "no_answer"


async def test_the_connection_test_can_tell_an_answer_it_couldnt_read(v1_api, db_session):
    admin = await _ready_for_a_test(db_session)
    studio = FakeStudio()
    await connection.start_test(db_session, admin, studio, NOW)
    run_id = studio.agent_calls[0]["metadata"]["crm_run_id"]
    token = (await connection.agent_access(db_session)).callback_token
    answer = await v1_api.post("/api/v1/studio/results", json={"output": "Sure, happy to help", "requestMetadata": {"metadata": {"crm_run_id": run_id}}}, headers={"Authorization": f"Bearer {token}"})
    assert answer.status_code == 200
    db_session.expire_all()
    found = (await connection.view(db_session)).last_test
    assert found.state == "unreadable" and "couldn't be read" in found.message and "requestMetadata" in found.message


@pytest.mark.parametrize("field", ["api_key", "api_secret"])
async def test_a_key_that_cant_go_in_a_request_says_so_and_never_shows_it(field):
    pasted = "On production, it\u2019s the wrong thing to paste"
    client = StudioClient("https://external.beacon.li/", httpx.MockTransport(lambda request: httpx.Response(200)))
    access = AgentAccess(**{"api_key": "key-1", "api_secret": "secret-1", "user_id": None, "callback_url": ACCESS.callback_url, "callback_token": "service-1", field: pasted})
    with pytest.raises(StudioNotConnected) as caught:
        await client.run_agent(access, agent_id="agent-1", query="{}", metadata={})
    assert "Paste it again" in str(caught.value) and pasted not in str(caught.value)


@pytest.mark.parametrize("field", ["api_key", "api_secret"])
@pytest.mark.parametrize("pasted", ["On production, please set the secret", "it\u2019s-curly", "two words"])
async def test_saving_refuses_what_isnt_a_key(db_session, field, pasted):
    admin = await admin_of(db_session)
    await connection.save_agent_access(db_session, admin, AgentAccessChange(**{field: "good-Key_1.2"}), NOW)
    with pytest.raises(Unprocessable, match="doesn't look like"):
        await connection.save_agent_access(db_session, admin, AgentAccessChange(**{field: pasted}), NOW)
    row = await db_session.get(StudioConnectionRecord, 1)
    assert unseal(row.agent_key_sealed if field == "api_key" else row.agent_secret_sealed) == "good-Key_1.2"


@pytest.mark.parametrize("answers,state,words", [(200, "waiting", "accepted"), (401, "refused", "401")])
async def test_the_button_works_with_the_real_client(api, db_session, monkeypatch, answers, state, words):
    admin = await _ready_for_a_test(db_session)
    await db_session.commit()
    monkeypatch.setattr(connection_api, "studio_client", lambda: StudioClient("https://external.beacon.li", httpx.MockTransport(lambda request: httpx.Response(answers, json={}))))
    answer = await api.post("/api/v2/studio-connection/test", headers=bearer(token_for(admin.user_id, "admin")))
    assert answer.status_code == 200 and answer.json()["last_test"]["state"] == state and words in answer.json()["last_test"]["message"]


async def test_the_button_says_what_went_wrong_when_a_saved_key_is_bad(api, db_session, monkeypatch):
    """What production did: a saved key that can't go in a header, which used to be a 500."""
    admin = await _ready_for_a_test(db_session)
    pasted = "it\u2019s a pasted sentence"
    (await db_session.get(StudioConnectionRecord, 1)).agent_key_sealed = pasted
    await db_session.commit()
    monkeypatch.setattr(connection_api, "studio_client", lambda: StudioClient("https://external.beacon.li", httpx.MockTransport(lambda request: httpx.Response(200))))
    answer = await api.post("/api/v2/studio-connection/test", headers=bearer(token_for(admin.user_id, "admin")))
    found = answer.json()["last_test"]
    assert answer.status_code == 200 and found["state"] == "refused" and "Paste it again" in found["message"] and pasted not in answer.text


async def test_the_button_survives_anything_else_and_names_only_the_kind_of_error(db_session):
    admin = await _ready_for_a_test(db_session)

    class Broken(FakeStudio):
        async def run_agent(self, access, *, agent_id, query, metadata):
            raise RuntimeError("something quoting a secret-value")

    found = (await connection.start_test(db_session, admin, Broken(), NOW)).last_test
    assert found.state == "refused" and "RuntimeError" in found.message and "secret-value" not in found.message


async def test_a_run_with_a_key_that_cant_be_sent_stops_rather_than_retrying_for_a_day(db_session, monkeypatch):
    await wire_agents(db_session, "outreach_drafter")

    async def payload(session, run, now):
        return {"mode": "single", "data": "{}"}

    monkeypatch.setattr(runs.outreach_drafter, "build", payload)
    client = StudioClient("https://external.beacon.li", httpx.MockTransport(lambda request: httpx.Response(200)))
    (await db_session.get(StudioConnectionRecord, 1)).agent_key_sealed = "it\u2019s a pasted sentence"
    run = StudioRunRecord(id=uuid.uuid4(), job_slot="outreach_drafter", workflow_id="x", status="queued", is_test=False, queued_at=NOW, counts={}, skipped=[], request={"mode": "batch", "draft_ids": [str(uuid.uuid4())]})
    db_session.add(run)
    await db_session.flush()
    await runs.tick(db_session, client, NOW)
    await db_session.refresh(run)
    assert run.status == "failed_to_start" and "Paste it again" in run.error


async def test_runagents_accepted_is_a_start_not_a_failure():
    """Studio answers 202. Treating that as a failure would start every agent up to four times."""
    client = StudioClient("https://external.beacon.li/", httpx.MockTransport(lambda request: httpx.Response(202, json={"ok": True})))
    await client.run_agent(ACCESS, agent_id="agent-1", query="{}", metadata={})
    refusing = StudioClient("https://external.beacon.li/", httpx.MockTransport(lambda request: httpx.Response(401, json={})))
    with pytest.raises(StudioError, match="401"):
        await refusing.run_agent(ACCESS, agent_id="agent-1", query="{}", metadata={})


def _callback(run_id: str, answer: Any) -> dict[str, Any]:
    """As Studio sends it: seen on production on 2026-11-01."""
    return {"agent_response": answer, "metadata": {"crm_run_id": run_id, "job": "outreach_drafter"}}


@pytest.mark.parametrize("answer", [
    # As Studio really sends it: seen on production on 2026-11-01.
    {"files": [], "result": '{"ok":true}', "sessionId": "6ae6ffb3d04c90d30f25f609"}, {"files": [], "result": {"ok": True}, "sessionId": "x"},
    '{"ok": true}', '```json\n{"ok": true}\n```', 'Here you go: {"ok": true} Thanks!', {"ok": True}, {"text": '{"ok": true}'}, {"output": '{"ok": true}'}, {"content": [{"type": "text", "text": '{"ok": true}'}]}, [{"type": "text", "text": '{"ok": true}'}],
])
async def test_an_agents_answer_is_read_however_studio_wraps_it(v1_api, db_session, answer):
    admin = await _ready_for_a_test(db_session)
    studio = FakeStudio()
    await connection.start_test(db_session, admin, studio, NOW)
    run_id = studio.agent_calls[0]["metadata"]["crm_run_id"]
    token = (await connection.agent_access(db_session)).callback_token
    got = await v1_api.post("/api/v1/studio/results", json=_callback(run_id, answer), headers={"Authorization": f"Bearer {token}"})
    assert got.status_code == 200
    db_session.expire_all()
    assert (await connection.view(db_session)).last_test.state == "connected"


async def test_a_real_callback_ends_the_run_as_succeeded(v1_api, db_session):
    rep = await admin_of(db_session)
    await wire_agents(db_session, "outreach_drafter")
    made = await connection.generate_token(db_session, rep, NOW)
    run_id = uuid.uuid4()
    run = StudioRunRecord(id=run_id, job_slot="outreach_drafter", workflow_id="x", status="running", is_test=False, queued_at=NOW, started_at=NOW, counts={}, skipped=[], request={"mode": "single", "draft_ids": []})
    db_session.add(run)
    await db_session.commit()
    answer = {"files": [], "result": '{"subject": "Hi", "body": "Hello"}', "sessionId": "x"}
    got = await v1_api.post("/api/v1/studio/results", json=_callback(str(run_id), answer), headers={"Authorization": f"Bearer {made.token}"})
    assert got.status_code == 200 and got.json() == {"ok": True}
    db_session.expire_all()
    assert (await db_session.get(StudioRunRecord, run_id)).status == "succeeded"


async def test_a_test_answer_that_cant_be_read_shows_what_the_agent_said(v1_api, db_session):
    admin = await _ready_for_a_test(db_session)
    studio = FakeStudio()
    await connection.start_test(db_session, admin, studio, NOW)
    run_id = studio.agent_calls[0]["metadata"]["crm_run_id"]
    token = (await connection.agent_access(db_session)).callback_token
    await v1_api.post("/api/v1/studio/results", json=_callback(run_id, "Sure, happy to help"), headers={"Authorization": f"Bearer {token}"})
    db_session.expire_all()
    found = (await connection.view(db_session)).last_test
    assert found.state == "unreadable" and "happy to help" in found.message and "agent_response" in found.message


async def test_only_an_admin_tests_the_connection_and_it_needs_an_agent(api, db_session):
    rep = await make_user(db_session, role="sdr")
    await db_session.commit()
    assert (await api.post("/api/v2/studio-connection/test", headers=bearer(token_for(rep, "sdr")))).status_code == 403
    admin = await admin_of(db_session)
    slot = await db_session.get(StudioJobSlotRecord, "outreach_drafter")
    slot.studio_id = None
    await db_session.flush()
    with pytest.raises(Conflict, match="no agent ID"):
        await connection.start_test(db_session, admin, FakeStudio(), NOW)


# Telling people


async def test_a_workflow_that_never_answers_tells_someone(db_session, studio):
    await db_session.execute(text("UPDATE notification_settings SET sales_reviewers = '[\"annie@beacon.li\"]'::jsonb, paused = false"))
    company = await make_account(db_session, name="Acme", domain="acme-quiet.com")
    slot = await db_session.get(StudioJobSlotRecord, "prospecting")
    slot.webhook_sealed = WEBHOOK
    run = StudioRunRecord(id=uuid.uuid4(), job_slot="prospecting", status="queued", section="sales", is_test=False, queued_at=NOW, counts={}, skipped=[], request={"mode": "new", "company_id": str(company)})
    db_session.add(run)
    await db_session.flush()
    await runs.tick(db_session, studio, NOW)
    await db_session.refresh(run)
    assert run.status == "running"
    await runs.tick(db_session, studio, NOW + timedelta(minutes=21))
    await db_session.refresh(run)
    assert run.status == "no_result"
    sent = (await db_session.scalars(select(NotificationSendRecord).where(NotificationSendRecord.event == "run.problem"))).all()
    assert any("sent no result" in (row.subject or "") for row in sent)
    assert run.status == "no_result" and "10 minutes" in run.error


def test_prospecting_gets_more_time_for_more_accounts():
    slot = StudioJobSlotRecord(key="prospecting", kind="workflow", enabled=True, schedule="")
    run = StudioRunRecord(request={"company_ids": [str(index) for index in range(25)]})
    assert runs.max_minutes(slot, run) == 30
    run.request = {"company_id": "one"}
    assert runs.max_minutes(slot, run) == 10
