"""The context API for agents (spec section 27): everything about a person, account or deal in one object, behind a service token."""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta
from typing import Any

import httpx
import pytest
from sqlalchemy import text

from gtm.modules.accounts.models import AccountRecord
from gtm.modules.context import service
from gtm.modules.deals.stage_notes import StageNoteRecord
from gtm.modules.intent.models import IntentSignalRecord
from gtm.modules.sourcing.models import SourcingAccountRecord
from tests.gtm.factories import make_account, make_deal, make_prospect, make_user

NOW = datetime(2026, 10, 30, 17, 0)


async def activity(session, **fields: Any) -> uuid.UUID:
    activity_id = uuid.uuid4()
    values = {"id": activity_id, "type": "email", "medium": None, "source": None, "content": None, "ai_summary": None, "created_at": NOW, "created_by_id": None, "contact_id": None, "deal_id": None, "call_outcome": None, "email_subject": None, "email_from": None, "email_to": None, "metadata": "{}", **fields}
    await session.execute(
        text("INSERT INTO activities (id, type, medium, source, content, ai_summary, created_at, created_by_id, contact_id, deal_id, call_outcome, email_subject, email_from, email_to, metadata) VALUES (:id, :type, :medium, :source, :content, :ai_summary, :created_at, :created_by_id, :contact_id, :deal_id, :call_outcome, :email_subject, :email_from, :email_to, CAST(:metadata AS jsonb))"),
        values,
    )
    return activity_id


async def scene(session) -> dict[str, Any]:
    rep = await make_user(session, role="ae", name="Ada Rep")
    company = await make_account(session, name="Acme", domain="acme.com")
    dana = await make_prospect(session, company, first_name="Dana", last_name="Lee", email="dana@acme.com", title="VP", buying_role="champion", prospect_status="ready", why_this_person="Runs services", do_not_contact=False)
    sam = await make_prospect(session, company, first_name="Sam", last_name="Fox", email="sam@acme.com", title="CFO", buying_role="economic_buyer", prospect_status="ready")
    deal = await make_deal(session, company, name="Acme - Beacon", stage="demo_done")
    session.add(SourcingAccountRecord(
        section="sales", motion="M1", domain="acme.com", company_name="Acme", status="assigned", company_id=company, lead_package="P1", research={"verdict": "Target", "reason": "Good fit", "bucket": "core", "personas": ["VP"], "unrelated": "x"}, research_history=[], routing_notes=[], review_loop_state="none",
    ))  # fmt: skip
    session.add(IntentSignalRecord(domain="acme.com", company_id=company, source="salesnav", polarity="positive", type="job_change", detail="New VP", strength="strong", is_trigger=True, created_at=NOW - timedelta(days=10)))
    session.add(IntentSignalRecord(domain="acme.com", company_id=company, source="intent_agent", polarity="positive", type="hiring", detail="Too old", strength="medium", is_trigger=False, created_at=NOW - timedelta(days=91)))
    session.add(StageNoteRecord(id=uuid.uuid4(), deal_id=deal, to_stage="demo_done", note="Went well", reason_category="no_response", keep_watching="yes", created_at=NOW - timedelta(days=2)))
    await activity(session, contact_id=dana, created_by_id=rep, email_to="dana@acme.com", email_subject="Hello", content="First touch", created_at=NOW - timedelta(days=5), metadata='{"event": "email_sent"}')
    await activity(session, contact_id=dana, email_from="Dana@acme.com", email_subject="Re: Hello", content="Tell me more", ai_summary="Interested", created_at=NOW - timedelta(days=4), metadata='{"event": "reply_received", "reply_category": "interested"}')
    await activity(session, contact_id=dana, email_to="dana@acme.com", created_at=NOW - timedelta(days=4), metadata='{"event": "email_opened"}')
    await activity(session, type="call", contact_id=dana, created_by_id=rep, ai_summary="Asked about pricing", created_at=NOW - timedelta(days=3), metadata='{"call_disposition": "interested_follow_up_required"}')
    await activity(session, type="note", medium="note", contact_id=dana, content="A note isn't a touch")
    await activity(session, contact_id=sam, email_to="sam@acme.com", email_subject="To Sam", content="Someone else's", created_at=NOW - timedelta(days=1))
    await session.execute(
        text("INSERT INTO meetings (id, title, company_id, scheduled_at, status, ai_summary, is_internal, manually_linked, attendees, created_at, updated_at) VALUES (:id, :title, :company, :at, 'completed', 'Good demo', false, false, CAST(:attendees AS jsonb), :at, :at)"),
        {"id": uuid.uuid4(), "title": "Demo", "company": company, "at": NOW - timedelta(days=7), "attendees": '[{"email": "dana@acme.com"}]'},
    )
    await session.flush()
    return {"company": company, "dana": dana, "sam": sam, "deal": deal}


async def test_a_contacts_context_has_everything_about_them_in_one_object(db_session):
    ids = await scene(db_session)
    found = await service.for_contact(db_session, ids["dana"], NOW)

    assert found["contact"]["name"] == "Dana Lee" and found["contact"]["buying_role"] == "champion" and found["contact"]["why_this_person"] == "Runs services" and found["contact"]["email_status"] == "unknown"
    assert found["account"]["motion"] == "M1" and found["account"]["lead_package"] == "P1" and found["account"]["bucket"] == "core" and found["account"]["personas"] == ["VP"]
    assert found["account"]["research_summary"] == {"verdict": "Target", "reason": "Good fit"}
    assert [(item["name"], item["buying_role"], item["status"]) for item in found["other_contacts"]] == [("Sam Fox", "economic_buyer", "ready")]
    assert [item["detail"] for item in found["signals"]] == ["New VP"]
    assert [(item["channel"], item["direction"], item["subject"], item["rep"]) for item in found["touches"]] == [("call", "out", None, "Ada Rep"), ("email", "in", "Re: Hello", None), ("email", "out", "Hello", "Ada Rep")]
    assert found["replies"] == [{"date": (NOW - timedelta(days=4)).isoformat() + "Z", "category": "interested", "summary": "Interested", "text": "Tell me more"}]
    assert found["calls"] == [{"date": (NOW - timedelta(days=3)).isoformat() + "Z", "disposition": "interested_follow_up_required", "ai_summary": "Asked about pricing"}]
    assert found["meetings"][0]["title"] == "Demo" and found["meetings"][0]["summary"] == "Good demo"
    assert found["stage_notes"][0]["to_stage"] == "demo_done"
    assert found["drafts"] == [] and found["engagement"] == []


async def test_an_accounts_thesis_reaches_the_agents_labelled_as_older_research(db_session):
    company = await make_account(db_session, name="Older", domain="older.com")
    person = await make_prospect(db_session, company, first_name="Kim", last_name="Ng", email="kim@older.com", title="VP")
    record = await db_session.get(AccountRecord, company)
    record.account_thesis, record.why_now, record.beacon_angle = "A new partnership", "A new CTO", ""
    await db_session.flush()

    found = await service.for_contact(db_session, person, NOW)

    assert found["account"]["older_research"] == {"account_thesis": "A new partnership", "why_now": "A new CTO"}
    assert found["account"]["research_summary"] == {}


async def test_an_accounts_context_covers_everyone_on_it(db_session):
    ids = await scene(db_session)
    found = await service.for_account(db_session, ids["company"], NOW)
    assert found["contact"] is None and {item["name"] for item in found["other_contacts"]} == {"Dana Lee", "Sam Fox"}
    assert "To Sam" in {item["subject"] for item in found["touches"]}


async def test_a_deals_context_says_which_deal(db_session):
    ids = await scene(db_session)
    found = await service.for_deal(db_session, ids["deal"], NOW)
    assert found["deal"]["stage"] == "demo_done" and found["account"]["name"] == "Acme"


async def test_a_record_that_isnt_there_is_none(db_session):
    assert await service.for_contact(db_session, uuid.uuid4(), NOW) is None
    assert await service.for_account(db_session, uuid.uuid4(), NOW) is None
    assert await service.for_deal(db_session, uuid.uuid4(), NOW) is None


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


@pytest.mark.parametrize("sent", [None, "anything"])
async def test_the_api_refuses_without_the_right_token(v1_api, sent):
    headers = {"X-Beacon-Service-Token": sent} if sent else {}
    for path in ("contact", "account", "deal"):
        assert (await v1_api.get(f"/api/v1/context/{path}/{uuid.uuid4()}", headers=headers)).status_code == 401


@pytest.mark.parametrize("header", ["X-Beacon-Service-Token", "Authorization"])
async def test_the_generated_token_opens_it_until_its_revoked(v1_api, db_session, header):
    from gtm.modules.sourcing import connection
    from gtm.platform.auth import Actor

    admin = Actor(user_id=await make_user(db_session, role="admin"), email="a@beacon.li", name="A", role="admin")
    made = await connection.generate_token(db_session, admin, NOW)
    headers = {header: f"Bearer {made.token}" if header == "Authorization" else made.token}
    assert (await v1_api.get(f"/api/v1/context/contact/{uuid.uuid4()}", headers=headers)).status_code == 404
    await connection.revoke_token(db_session, admin, NOW)
    assert (await v1_api.get(f"/api/v1/context/contact/{uuid.uuid4()}", headers=headers)).status_code == 401


