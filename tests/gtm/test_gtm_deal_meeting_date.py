"""A deal's Date of meeting follows its calendar, and only when something really changes on it."""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

from sqlalchemy import column, func, select, table, update

from app.clients.google_calendar import CalendarEvent
from app.services import calendar_sync
from gtm.modules.deals.models import DealRecord
from gtm.modules.meetings import deal_date
from tests.gtm.factories import insert_row, make_account, make_deal, make_prospect, make_user

NOW = datetime(2026, 11, 3, 16, 0)
BUYER = "dana@acme.example"


async def _meeting(session, deal_id, company_id, *, at, status="scheduled", **columns):
    return await insert_row(session, "meetings", **{"title": "Call", "deal_id": deal_id, "company_id": company_id, "scheduled_at": at, "status": status, "manually_linked": False, "is_internal": False, "meeting_type": "discovery", "updated_at": NOW, **columns})


async def _date_of(session, deal_id) -> date | None:
    return await session.scalar(select(DealRecord.close_date_est).where(DealRecord.id == deal_id))


async def _scene(session, **columns):
    company = await make_account(session, name="Acme", domain="acme.example")
    return company, await make_deal(session, company, stage="demo_done", **columns)


async def test_it_takes_the_next_meeting_or_else_the_last_one_held(db_session):
    company, deal = await _scene(db_session, close_date_est=date(2026, 1, 1))
    await _meeting(db_session, deal, company, at=NOW - timedelta(days=20))
    await _meeting(db_session, deal, company, at=NOW - timedelta(days=4))
    await _meeting(db_session, deal, company, at=NOW + timedelta(days=9))
    await _meeting(db_session, deal, company, at=NOW + timedelta(days=2))

    assert await deal_date.refresh(db_session, [deal], NOW) == 1
    assert await _date_of(db_session, deal) == date(2026, 11, 5)

    # Nothing to change: no write.
    assert await deal_date.refresh(db_session, [deal], NOW) == 0

    await db_session.execute(calendar_sync.Meeting.__table__.update().where(calendar_sync.Meeting.__table__.c.scheduled_at > NOW).values(status="cancelled"))
    await deal_date.refresh(db_session, [deal], NOW)
    assert await _date_of(db_session, deal) == date(2026, 10, 30)  # the last one held


async def test_following_the_calendar_logs_no_date_change_so_analytics_never_reads_it_as_a_push(db_session):
    company, deal = await _scene(db_session, close_date_est=date(2026, 11, 4))
    await _meeting(db_session, deal, company, at=NOW + timedelta(days=9))
    assert await deal_date.refresh(db_session, [deal], NOW) == 1
    assert await _date_of(db_session, deal) == date(2026, 11, 12)  # later than it was, which a logged change would count as pushed
    logged = await db_session.scalar(select(func.count()).select_from(table("activities", column("deal_id"), column("type"))).where(column("deal_id") == deal, column("type") == "field_change"))
    assert logged == 0


async def test_what_was_not_held_and_what_is_not_the_deals_own_meeting_do_not_count(db_session):
    company, deal = await _scene(db_session)
    await _meeting(db_session, deal, company, at=NOW + timedelta(days=1), status="cancelled")
    await _meeting(db_session, deal, company, at=NOW + timedelta(days=2), status="rescheduled")
    await _meeting(db_session, deal, company, at=NOW - timedelta(days=1), status="no_show")
    await _meeting(db_session, deal, company, at=NOW + timedelta(days=3), is_internal=True)
    await deal_date.refresh(db_session, [deal], NOW)
    assert await _date_of(db_session, deal) is None


async def test_a_date_that_was_a_cancelled_meetings_is_cleared_when_nothing_else_is_booked(db_session):
    company, deal = await _scene(db_session, close_date_est=date(2026, 11, 5))
    await _meeting(db_session, deal, company, at=datetime(2026, 11, 5, 16, 0), status="cancelled")
    assert await deal_date.refresh(db_session, [deal], NOW) == 1
    assert await _date_of(db_session, deal) is None

    typed = await make_deal(db_session, company, name="Typed", stage="demo_done", close_date_est=date(2026, 12, 1))
    await _meeting(db_session, typed, company, at=datetime(2026, 11, 5, 16, 0), status="cancelled")
    assert await deal_date.refresh(db_session, [typed], NOW) == 0
    assert await _date_of(db_session, typed) == date(2026, 12, 1)


async def test_a_closed_deal_and_a_typed_date_with_no_meeting_to_go_by_are_left_alone(db_session):
    company = await make_account(db_session, name="Acme", domain="acme.example")
    closed = await make_deal(db_session, company, stage="closed_won", close_date_est=date(2026, 6, 1))
    await _meeting(db_session, closed, company, at=NOW + timedelta(days=2))
    typed = await make_deal(db_session, company, stage="demo_done", close_date_est=date(2026, 12, 1))
    assert await deal_date.refresh(db_session, [closed, typed, None], NOW) == 0
    assert await _date_of(db_session, closed) == date(2026, 6, 1)
    assert await _date_of(db_session, typed) == date(2026, 12, 1)


async def test_the_day_is_the_one_on_the_meetings_own_clock(db_session):
    company, deal = await _scene(db_session)
    # 02:00 UTC on the 6th is still the evening of the 5th in Los Angeles.
    await _meeting(db_session, deal, company, at=datetime(2026, 11, 6, 2, 0), time_zone="America/Los_Angeles")
    await deal_date.refresh(db_session, [deal], NOW)
    assert await _date_of(db_session, deal) == date(2026, 11, 5)


def _event(start: datetime, *, status="confirmed") -> CalendarEvent:
    return CalendarEvent(event_id="e1", title="Acme demo", start_dt=start.replace(tzinfo=timezone.utc), end_dt=(start + timedelta(hours=1)).replace(tzinfo=timezone.utc), attendee_emails=[BUYER], status=status)


async def test_the_calendar_writes_it_on_a_new_or_moved_meeting_and_leaves_an_unchanged_one_alone(db_session):
    ae = await make_user(db_session, role="ae", name="Ada", email="ada@beacon.li")
    company, deal = await _scene(db_session, assigned_to_id=ae)
    await make_prospect(db_session, company, email=BUYER)
    await db_session.commit()
    first = datetime.utcnow().replace(microsecond=0) + timedelta(days=3)

    await calendar_sync.sync_calendar_events(db_session, [_event(first)], "ada@beacon.li", owner_user_id=ae)
    assert await _date_of(db_session, deal) == first.date()

    # Someone types over it, and the next sync finds nothing changed: their date stays.
    await db_session.execute(update(DealRecord).where(DealRecord.id == deal).values(close_date_est=date(2030, 1, 1)))
    await calendar_sync.sync_calendar_events(db_session, [_event(first)], "ada@beacon.li", owner_user_id=ae)
    assert await _date_of(db_session, deal) == date(2030, 1, 1)

    # The meeting moves: the calendar wins again.
    later = first + timedelta(days=4)
    await calendar_sync.sync_calendar_events(db_session, [_event(later)], "ada@beacon.li", owner_user_id=ae)
    assert await _date_of(db_session, deal) == later.date()
