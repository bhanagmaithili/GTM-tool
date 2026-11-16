"""Events A27: the events.review payload now carries the lead funnel and logistics cost, and the Results page shows the CRM's own count of the reviewed edition beside the agent's numbers."""
from __future__ import annotations

import json
import uuid
from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import update

from gtm.modules.events import results_review as review
from gtm.modules.events.during_models import EventLeadDetailRecord
from gtm.modules.events.logistics_models import EventBoothItemRecord, EventGoodiesAllocRecord, EventShipmentRecord, EventTravellerRecord, GoodiesInventoryRecord
from gtm.modules.events.results_models import EventReviewRecord
from gtm.modules.intake.models import InboundLeadRecord as Lead
from gtm.modules.sourcing.models import StudioJobSlotRecord, StudioRunRecord
from tests.gtm.factories import make_account, make_user
from tests.gtm.test_gtm_events_results import NOW, edition, head, lead, meeting, url


async def test_the_payload_carries_the_funnel_and_logistics_cost_and_the_page_shows_the_crms_own_count(api, db_session):
    admin, rep = await head(db_session, "admin"), await head(db_session, "ae")
    last, this = await edition(db_session, "Pulse London", date(2025, 11, 3)), await edition(db_session, "Pulse London", date(2026, 12, 1))
    north = await make_account(db_session, name="Northwind", domain="northwind.example")
    south = await make_account(db_session, name="Southwind", domain="southwind.example")
    quiet = await make_account(db_session, name="Quiet", domain="quiet.example")
    await meeting(db_session, last, north)  # booked on the capture day: touched
    a = await lead(api, db_session, last, rep, company="Northwind", email="a@northwind.example")
    b = await lead(api, db_session, last, rep, company="Southwind", email="b@southwind.example")
    c = await lead(api, db_session, last, rep, company="Quiet", email="c@quiet.example")
    d = await lead(api, db_session, last, rep, company="Cold Co", email="d@cold.example")
    for lead_id, account in ((a, north), (b, south), (c, quiet)):
        await db_session.execute(update(Lead).where(Lead.id == lead_id).values(account_id=account))
    await db_session.execute(update(EventLeadDetailRecord).where(EventLeadDetailRecord.lead_id.in_([a, b, c, d])).values(captured_at=NOW))
    await db_session.execute(update(EventLeadDetailRecord).where(EventLeadDetailRecord.lead_id == b).values(outcome="demo_scheduled"))
    await db_session.execute(update(EventLeadDetailRecord).where(EventLeadDetailRecord.lead_id == c).values(outcome="no_show"))
    await db_session.execute(update(EventLeadDetailRecord).where(EventLeadDetailRecord.lead_id == d).values(outcome="cold"))
    traveller = await make_user(db_session, role="ae")
    db_session.add_all([
        EventTravellerRecord(id=uuid.uuid4(), event_id=last.id, user_id=traveller, items={"flights": {"status": "done", "amount": "450.50", "currency": "gbp"}, "hotel": {"status": "not_needed", "amount": "999", "currency": "GBP"}}),
        EventBoothItemRecord(id=uuid.uuid4(), event_id=last.id, group="booth", name="Stand", status="to_buy", amount=Decimal("1000"), currency="GBP"),
        EventBoothItemRecord(id=uuid.uuid4(), event_id=last.id, group="booth", name="Banner", status="covered_by_package", amount=Decimal("300"), currency="GBP"),
        EventShipmentRecord(id=uuid.uuid4(), event_id=last.id, amount=Decimal("80"), currency="USD"),
    ])
    stock = GoodiesInventoryRecord(id=uuid.uuid4(), item="Mug", location="sf_office", quantity=100, unit_amount=Decimal("2.50"), currency="USD")
    db_session.add(stock)
    await db_session.flush()
    db_session.add(EventGoodiesAllocRecord(id=uuid.uuid4(), event_id=last.id, item_id=stock.id, qty=40))
    slot = await db_session.get(StudioJobSlotRecord, "events.review")
    slot.enabled, slot.studio_id = True, "agent-1"
    await db_session.commit()

    started = await api.post(url(this, "/review/run"), headers=admin)
    assert started.status_code == 202, started.text
    run = await db_session.get(StudioRunRecord, uuid.UUID(started.json()["run_id"]))
    data = json.loads((await review.build(db_session, run, NOW))["data"])
    assert data["funnel"] == {"captured": 4, "touched_in_2_days": 2, "demo_scheduled": 1, "cold": 1, "no_show": 1, "untouched": 2}  # Northwind by its meeting, Southwind by its demo
    assert data["logistics_cost"] == {"travel": {"GBP": 45050}, "booth": {"GBP": 100000}, "goodies": {"USD": 10000}, "shipping": {"USD": 8000}}  # not-needed and package-covered rows left out

    assert (await api.get(url(this), headers=admin)).json()["lessons"]["crm_actuals"] is None  # nothing stored yet
    db_session.add(EventReviewRecord(id=uuid.uuid4(), event_id=this.id, workspace="sales", reviewed_event_id=last.id, summary="Fine.", vs_goal={"meetings": {"target": 3, "actual": 2, "delta": -1}}, what_worked=[], what_didnt=[], reasons=[], created_at=NOW))
    await db_session.commit()
    lessons = (await api.get(url(this), headers=admin)).json()["lessons"]
    assert lessons["crm_actuals"]["meetings"] == 1 and lessons["crm_actuals"]["leads"] == 4 and lessons["crm_actuals"]["deals"] == 0 and lessons["vs_goal"]["meetings"]["actual"] == 2  # the agent's 2 and the CRM's 1 sit side by side
    assert NOW - timedelta(days=1) < NOW  # the captured time is simulated, nothing real


async def test_a_lead_touched_after_two_days_is_not_counted_as_touched_in_2_days(db_session):
    from gtm.modules.events import results_review_data as data

    class Row:
        def __init__(self, account_id, at, outcome=None, end_status=None):
            self.account_id, self.captured_at, self.outcome, self.end_status = account_id, at, outcome, end_status

    account = await make_account(db_session, name="Late", domain="late.example")
    from gtm.modules.events.accounts_booth import _meetings

    await db_session.execute(_meetings.insert().values(id=uuid.uuid4(), title="Later", company_id=account, scheduled_at=NOW + timedelta(days=2, minutes=1), ends_at=NOW + timedelta(days=2, hours=1), status="scheduled", meeting_type="event_meeting",
                                                       event_id=None, is_internal=False, manually_linked=False, created_at=NOW + timedelta(days=2, minutes=1), updated_at=NOW, workspace="sales"))  # fmt: skip
    got = await data.funnel(db_session, [Row(account, NOW), Row(None, NOW, end_status="closed")])
    assert got["captured"] == 2 and got["touched_in_2_days"] == 1 and got["untouched"] == 1
