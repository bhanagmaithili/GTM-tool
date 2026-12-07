"""Demand gen bells: each thing waiting on a person rings once a day for the people it is waiting on, opens the item itself, and a budget request tells the right person at each step."""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta
from decimal import Decimal

from sqlalchemy import select

from app.models.notification import Notification
from gtm.modules import demand_nudges
from gtm.modules.email_replies.models import EmailReplyRecord as Reply
from gtm.modules.intake.models import LeadActivityRecord as Activity
from gtm.modules.platform_sends import service as sends
from gtm.modules.platform_sends.models import PlatformEventRecord as Event
from tests.gtm.test_gtm_lead_scoring import NOW, _lead
from tests.gtm.test_gtm_marketing_control import _person, _plan

BASE = "/api/v2/marketing-budget"


async def _told(session, user_id, kind):
    return list((await session.scalars(select(Notification).where(Notification.user_id == user_id, Notification.type == kind))).all())


async def test_each_morning_tells_the_people_each_thing_waits_on_once_and_opens_the_item(db_session):
    ceo_id, _ = await _person(db_session, "ceo")
    raghav_id, _ = await _person(db_session, "marketing_head", grant=True)
    vinay_id, _ = await _person(db_session, "marketing", name="Vinay")
    flagged = await _lead(db_session, company="Flagco", status="not_a_fit")
    db_session.add(Activity(id=uuid.uuid4(), lead_id=flagged.id, kind="not_a_fit", summary="Company outside target market", at=NOW))
    lead = await _lead(db_session, company="Paidco")
    db_session.add_all([
        Reply(id=uuid.uuid4(), message_id="m1", mailbox_kind="mass", owner_id=vinay_id, from_email="a@x.com", subject="Re", received_at=NOW, verdict="real", kind="question", state="to_sort", created_at=NOW),
        Reply(id=uuid.uuid4(), message_id="m2", mailbox_kind="mass", owner_id=vinay_id, from_email="b@x.com", subject="Re", received_at=NOW, verdict="real", kind="question", state="to_sort", created_at=NOW),
        Event(id=uuid.uuid4(), lead_id=lead.id, platform="google_ads", stage="mql", event_time=NOW, value=Decimal("100"), identifier_kind="click_id", identifier="x", status="pending", batch_date=NOW.date()),
    ])
    await db_session.flush()
    told = await demand_nudges.morning(db_session, NOW)
    assert told["not_a_fit"] == 2 and told["replies"] == 1 and told["send"] == 2  # the admins for Not a fit and for sending, the owner for the replies
    for who in (ceo_id, raghav_id):
        nf = (await _told(db_session, who, "not_a_fit_waiting"))[0]
        assert nf.title == "Review 1 lead marked Not a fit" and nf.action_payload == {"url": "/marketing/workflows/lead-scoring?tab=not-a-fit"}
        assert (await _told(db_session, who, "events_to_send"))[0].title == "Send 1 event to Google Ads"
    sort = (await _told(db_session, vinay_id, "replies_to_sort"))[0]
    assert sort.title == "Sort 2 email replies" and sort.workspace == "marketing"
    assert await _told(db_session, vinay_id, "not_a_fit_waiting") == []  # only the people it waits on
    again = await demand_nudges.morning(db_session, NOW + timedelta(hours=2))
    assert len(await _told(db_session, vinay_id, "replies_to_sort")) == 1 and again == {"not_a_fit": 0, "replies": 0, "send": 0, "gaps": 0}  # the same day: not told twice
    await demand_nudges.morning(db_session, NOW + timedelta(days=1))
    assert len(await _told(db_session, vinay_id, "replies_to_sort")) == 2  # the next day, while it still waits


async def test_failed_events_tell_the_senders_and_a_budget_request_tells_the_right_person_at_each_step(api, db_session):
    ceo_id, ceo = await _person(db_session, "ceo")
    await _plan(db_session, ceo_id)
    raghav_id, raghav = await _person(db_session, "marketing_head", grant=True)
    avinash_id, avinash = await _person(db_session, "marketing", name="Avinash")
    vaisakh_id, vaisakh = await _person(db_session, "marketing", name="Avinash's doer")
    await api.put("/api/v2/lead-scoring/roles", json={"people": {"budget_change": [str(vaisakh_id)]}}, headers=raghav)
    await api.put(f"{BASE}/plan", json={"fiscal_year": "FY26-27", "annual_total": "100000"}, headers=raghav)
    await api.put(f"{BASE}/lines", json={"channel": "Google Ads", "month": "2026-12", "amount": "5000"}, headers=raghav)
    made = (await api.post(f"{BASE}/requests", json={"channel": "Google Ads", "month": "2026-12", "to_amount": "6500", "reason": "Search demand is up"}, headers=avinash)).json()
    rid = made["id"]
    await api.post(f"{BASE}/requests/{rid}/submit", headers=avinash)
    waiting = (await _told(db_session, raghav_id, "budget_waiting"))[0]
    assert waiting.title == "Budget request waiting: Google Ads, 2026-12" and waiting.action_payload["url"] == f"/marketing/workflows/budget?request={rid}&tab=to_review"
    await api.post(f"{BASE}/requests/{rid}/send-back", json={"comment": "Which keywords?"}, headers=raghav)
    back = (await _told(db_session, avinash_id, "budget_sent_back"))[0]
    assert back.title.startswith("Sent back by") and back.body == "Which keywords?"
    await api.post(f"{BASE}/requests/{rid}/submit", headers=avinash)
    await api.post(f"{BASE}/requests/{rid}/approve", json={}, headers=raghav)
    ready = (await _told(db_session, vaisakh_id, "budget_ready"))[0]  # the person named for budget changes, not the writer
    assert ready.title == "Change the budget: Google Ads to 6500.00 for 2026-12" and ready.action_payload["url"].endswith("&tab=ready_to_do")
    lead = await _lead(db_session, company="Failco")
    db_session.add(Event(id=uuid.uuid4(), lead_id=lead.id, platform="linkedin", stage="mql", event_time=datetime.utcnow(), value=Decimal("100"), identifier_kind="click_id", identifier="x", status="pending", batch_date=NOW.date()))
    await db_session.commit()
    out = await sends.send(db_session, type("A", (), {"user_id": raghav_id})(), "linkedin", datetime.utcnow())  # no platform is connected: the row fails and is kept
    assert out["failed"] == 1
    failed = (await _told(db_session, raghav_id, "events_failed"))[0]
    assert failed.title == "1 event to LinkedIn Ads failed" and failed.action_payload["url"] == "/marketing/workflows/send-to-platforms?platform=linkedin"
