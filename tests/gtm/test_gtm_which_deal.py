"""Which deal a new meeting goes on when its account has more than one open (one deal per account, Rakesh 10 Nov), and John told of doubles."""
from __future__ import annotations

import json
import uuid
from datetime import datetime, timedelta

from sqlalchemy import select, text

from gtm.modules.dealcycle import duplicates, meetings, store
from gtm.modules.deals.models import DealRecord
from tests.gtm.factories import add_activity, make_account, make_deal, make_prospect
from tests.gtm.test_gtm_deal_cycle import NOW, _meeting_row, person, wired


async def _account(session):
    ae = await person(session, "ae", "Ada")
    company = await make_account(session, name="HireVue", domain=f"hirevue{uuid.uuid4().hex[:5]}.example", assigned_to_id=ae.user_id)
    await wired(session)
    return ae, company


async def _book(session, company, *, title="HireVue intro", attendees=None):
    meeting_id = await _meeting_row(session, title=title, company_id=company, scheduled_at=NOW + timedelta(days=2), status="scheduled", external_source="google_calendar",
                                    external_source_id=f"gcal:{uuid.uuid4().hex[:8]}", attendees=json.dumps(attendees or [{"email": "dana@hirevue.example", "name": "Dana"}]))  # fmt: skip
    await meetings.scan_booked(session, NOW)
    return meeting_id, (await session.execute(text("SELECT deal_id FROM meetings WHERE id = :id"), {"id": meeting_id})).scalar()


async def test_two_open_deals_with_no_thread_of_their_own_the_meeting_goes_to_the_one_worked_most_recently(db_session):
    ae, company = await _account(db_session)
    old = await make_deal(db_session, company, name="HireVue - Beacon", stage="demo_scheduled", assigned_to_id=ae.user_id)
    newer = await make_deal(db_session, company, name="HireVue (Sam)", stage="demo_scheduled", assigned_to_id=ae.user_id)
    await add_activity(db_session, type="email", deal_id=old, created_at=NOW - timedelta(days=5), source="personal_email_sync")
    await add_activity(db_session, type="note", deal_id=newer, created_at=NOW - timedelta(hours=3), source="manual")
    await db_session.commit()
    _, linked = await _book(db_session, company)
    assert linked == newer  # not "no deal at all", as before


async def test_with_several_real_threads_the_invite_decides(db_session):
    ae, company = await _account(db_session)
    main = await make_deal(db_session, company, name="HireVue - Beacon", stage="demo_done", assigned_to_id=ae.user_id)
    pilot = await make_deal(db_session, company, name="HireVue - Pilot", stage="poc_wip", assigned_to_id=ae.user_id, separate_label="Pilot")
    await add_activity(db_session, type="note", deal_id=main, created_at=NOW - timedelta(hours=1), source="manual")  # the main deal is the more recently worked
    await db_session.commit()
    _, by_title = await _book(db_session, company, title="HireVue pilot kickoff")
    assert by_title == pilot
    person_on_main = await make_prospect(db_session, company, first_name="Mo", last_name="Rae", email="mo@hirevue.example")
    await db_session.execute(text("INSERT INTO deal_contacts (deal_id, contact_id, role) VALUES (:d, :c, 'champion')"), {"d": main, "c": person_on_main})
    await db_session.commit()
    _, by_people = await _book(db_session, company, title="Catch up", attendees=[{"email": "mo@hirevue.example", "name": "Mo"}])
    assert by_people == main


async def test_when_it_is_not_clear_the_sales_owner_is_asked_once_and_the_meeting_waits(db_session):
    ae, company = await _account(db_session)
    await make_deal(db_session, company, name="HireVue - Beacon", stage="demo_done", assigned_to_id=ae.user_id)
    await make_deal(db_session, company, name="HireVue - Pilot", stage="poc_wip", assigned_to_id=ae.user_id, separate_label="Pilot")
    await db_session.commit()
    meeting_id, linked = await _book(db_session, company, title="Catch up")
    assert linked is None
    await meetings.scan_booked(db_session, NOW + timedelta(minutes=1))  # looked at again: not asked twice
    asked = (await db_session.execute(text("SELECT title, action_payload FROM notifications WHERE user_id = :id AND title LIKE 'Which deal%'"), {"id": ae.user_id})).all()
    assert len(asked) == 1 and "HireVue" in asked[0].title


async def test_john_is_told_once_a_week_of_an_account_with_two_open_deals_and_only_then(db_session):
    ae, company = await _account(db_session)
    first = await make_deal(db_session, company, name="HireVue - Beacon", stage="demo_scheduled", assigned_to_id=ae.user_id)
    await make_deal(db_session, company, name="HireVue (Sam)", stage="demo_scheduled", assigned_to_id=ae.user_id)
    other = await make_account(db_session, name="Pilotco", domain="pilotco.example", assigned_to_id=ae.user_id)
    await make_deal(db_session, other, name="Pilotco - Beacon", stage="demo_done", assigned_to_id=ae.user_id)
    await make_deal(db_session, other, name="Pilotco - Pilot", stage="poc_wip", assigned_to_id=ae.user_id, separate_label="Pilot")  # labelled: a thread, not a double
    john = await person(db_session, "sales_head", "John")
    (await store.settings_of(db_session)).john_email = john.email.lower()
    await db_session.commit()
    morning = datetime(2026, 11, 3, 15, 1)
    assert await duplicates.tick(db_session, morning - timedelta(hours=1)) == 0  # not the hour
    assert await duplicates.tick(db_session, morning) == 1
    assert await duplicates.tick(db_session, morning + timedelta(minutes=2)) == 0  # told already this week
    told = (await db_session.execute(text("SELECT body, action_payload FROM notifications WHERE user_id = :id"), {"id": john.user_id})).all()
    assert len(told) == 1 and "HireVue - Beacon" in told[0].body and "HireVue (Sam)" in told[0].body and "Pilotco" not in told[0].body and told[0].action_payload["deal_id"] == str(first)
    assert await duplicates.tick(db_session, morning + timedelta(days=7)) == 1  # the next week, while still so
    assert (await db_session.scalar(select(DealRecord.id).where(DealRecord.id == first))) == first
