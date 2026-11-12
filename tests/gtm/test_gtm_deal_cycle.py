"""The deal cycle (spec 33), against a fake Studio, Google and Gmail. Everything it writes is a draft, and only a rep's click sends anything."""
from __future__ import annotations

import json
import uuid
from datetime import datetime, timedelta
from types import SimpleNamespace

import pytest
from sqlalchemy import func, select, text

from app.services.calendar_sync import reopen_if_moved_ahead
from gtm.integrations.google_workspace import GoogleError
from gtm.modules.dealcycle import calendar, commitments, dayreview, documents, drafts, guards, intake, ladder, meetings, mermaid, momentum, notes, payload, stages, store, views
from gtm.modules.dealcycle.models import CommitmentRecord, DealDocumentRecord, DealDraftRecord, DealStateRecord, MeetingStateRecord, ReminderRecord
from gtm.modules.dealcycle.vocabulary import (
    APPROVED, BOOKED, DOC_APPROVED, DOC_READY, DRAFT, ENDED, FAILED, FOUND, INVITE, ITEM_NOTES, MISSING, NEEDS_PRICING, NO_SHOW, PASTED, ROI, SENT, SINGLE_SLOT, SKIPPED, SLOT, SLOWING, STALLED,
)  # fmt: skip
from gtm.modules.deals.models import DealRecord, StageHistoryRecord
from gtm.modules.deals.stage_notes import StageNoteRecord
from gtm.modules.deals import files as deal_files
from gtm.modules.notifications.models import NotificationSendRecord
from gtm.modules.outreach.models import OutreachInboxRecord
from gtm.modules.prompts import versions
from gtm.modules.dealcycle import replies
from gtm.modules.deals.models import DealContactRecord
from gtm.modules.meetings import work
from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.sales_library import sync as library_sync
from gtm.modules.sourcing.models import StudioJobSlotRecord, StudioRunRecord
from gtm.platform import account_check
from gtm.platform.auth import Actor
from gtm.platform.config import get_settings
from gtm.platform.errors import Conflict, Forbidden, Unprocessable
from gtm.platform.identity import UserRecord
from tests.gtm.deal_cycle_helpers import FakeTokens, FakeWorkspace, full_google
from gtm.modules.mailboxes import privacy
from tests.gtm.factories import add_activity, insert_row, link_stakeholder, make_account, make_deal, make_prospect, make_user
from tests.gtm.test_gtm_outreach_sending import FakeGmail

NOW = datetime(2026, 11, 3, 16, 0)  # Tuesday, 08:00 in Los Angeles.
_d = DealDraftRecord
_doc = DealDocumentRecord


async def person(session, role="ae", name="Ada") -> Actor:
    address = f"{name.lower()}{uuid.uuid4().hex[:6]}@beacon.li"
    user = await make_user(session, role=role, name=name, email=address)
    return Actor(user_id=user, email=address, name=name, role=role)


async def wired(session) -> None:
    slot = await session.get(StudioJobSlotRecord, SLOT)
    slot.webhook_sealed, slot.enabled = "sealed", True
    single = await session.get(StudioJobSlotRecord, SINGLE_SLOT)
    single.studio_id, single.enabled = "agent-single", True
    await session.flush()


async def unwired(session) -> None:
    slot = await session.get(StudioJobSlotRecord, SLOT)
    slot.webhook_sealed = None
    single = await session.get(StudioJobSlotRecord, SINGLE_SLOT)
    single.studio_id = None
    await session.flush()


async def scene(session, *, stage="demo_scheduled", with_sdr=True, wire=True):
    ae = await person(session, "ae", "Ada")
    sdr = await person(session, "sdr", "Sam") if with_sdr else None
    company = await make_account(session, name=f"Acme {uuid.uuid4().hex[:5]}", domain=f"{uuid.uuid4().hex[:6]}.example", assigned_to_id=ae.user_id)
    await session.execute(text("UPDATE companies SET additional_domains = CAST(:d AS jsonb) WHERE id = :id"), {"d": '["acme.example"]', "id": company})  # the invites and mail in these tests are Acme's
    deal_id = await make_deal(session, company, name="Acme - Beacon", stage=stage, assigned_to_id=ae.user_id, sdr_id=sdr.user_id if sdr else None)
    await (wired if wire else unwired)(session)
    await session.commit()
    return ae, sdr, company, await session.get(DealRecord, deal_id)


async def _meeting_row(session, **columns):
    return await insert_row(session, "meetings", **{"manually_linked": False, "is_internal": False, "meeting_type": "discovery", "updated_at": NOW, **columns})


async def meeting(session, deal, *, when=None, attendees=None, status="scheduled", title="Acme and Beacon", source="google_calendar", is_internal=False):
    return await _meeting_row(
        session, title=title, company_id=deal.company_id if deal else None, deal_id=deal.id if deal else None, scheduled_at=when or NOW + timedelta(days=2), status=status, external_source=source, external_source_id=f"gcal:{uuid.uuid4().hex[:8]}", attendees=json.dumps(attendees or [{"email": "dana@acme.example", "name": "Dana"}]), is_internal=is_internal, created_at=NOW,
    )  # fmt: skip


async def run_of(session, event=None):
    query = select(StudioRunRecord).where(StudioRunRecord.job_slot == SLOT).order_by(StudioRunRecord.queued_at.desc())
    rows = (await session.scalars(query)).all()
    return next((row for row in rows if event is None or (row.request or {}).get("event") == event), None)


async def fake_run(session, deal, event=BOOKED, **request):
    run = StudioRunRecord(id=uuid.uuid4(), job_slot=SLOT, status="running", is_test=False, queued_at=NOW, counts={}, skipped=[], request={"event": event, "deal_id": str(deal.id), "prompt_versions": {"deal.mom": 3}, **request})
    session.add(run)
    await session.flush()
    return run


async def picture(code: str) -> bytes:
    return b"png-bytes"


async def no_picture(code: str) -> bytes:
    raise mermaid.MermaidError("It wouldn't draw.")


# Booked.


async def _ask_ended(session, deal, status="no_result"):
    """A meeting four days out whose brief was asked for at NOW, and how that run ended."""
    meeting_id = await meeting(session, deal, when=NOW + timedelta(days=4))
    await meetings.scan_booked(session, NOW)
    (await run_of(session, BOOKED)).status = status
    await session.flush()
    return meeting_id


async def _booked_runs(session) -> int:
    return len([row for row in (await session.scalars(select(StudioRunRecord).where(StudioRunRecord.job_slot == SLOT))).all() if (row.request or {}).get("event") == BOOKED])


@pytest.mark.parametrize("status", ["no_result", "failed"])
async def test_a_brief_ask_that_ended_with_nothing_is_asked_again_after_six_hours(db_session, status):
    _, _, _, deal = await scene(db_session)
    meeting_id = await _ask_ended(db_session, deal, status)
    assert (await meetings.before_meetings(db_session, NOW + timedelta(hours=5, minutes=59)))["briefs"] == 0
    later = NOW + timedelta(hours=6)
    assert (await meetings.before_meetings(db_session, later))["briefs"] == 1
    run = await run_of(db_session, BOOKED)
    assert run.status == "queued" and run.request["meeting_id"] == str(meeting_id)
    assert (await db_session.get(MeetingStateRecord, meeting_id)).brief_requested_at == later


async def test_a_broken_workflow_gets_three_retries_six_hours_apart_and_no_more(db_session):
    _, _, _, deal = await scene(db_session)
    await _ask_ended(db_session, deal)
    for hours in (6, 12, 18):
        assert (await meetings.before_meetings(db_session, NOW + timedelta(hours=hours)))["briefs"] == 1
        # Not again straight away, whatever the run does.
        (await run_of(db_session, BOOKED)).status = "no_result"
        await db_session.flush()
        assert (await meetings.before_meetings(db_session, NOW + timedelta(hours=hours, minutes=1)))["briefs"] == 0
    assert (await meetings.before_meetings(db_session, NOW + timedelta(hours=24)))["briefs"] == 0
    assert (await meetings.before_meetings(db_session, NOW + timedelta(hours=48)))["briefs"] == 0
    assert await _booked_runs(db_session) == 4


@pytest.mark.parametrize("status", ["queued", "running", "succeeded"])
async def test_a_brief_ask_still_going_or_that_worked_isnt_repeated(db_session, status):
    _, _, _, deal = await scene(db_session)
    await _ask_ended(db_session, deal, status)
    assert (await meetings.before_meetings(db_session, NOW + timedelta(hours=7)))["briefs"] == 0
    assert await _booked_runs(db_session) == 1


@pytest.mark.parametrize(("written", "asked_again"), [(timedelta(hours=1), 0), (-timedelta(days=1), 1)])
async def test_only_a_brief_written_since_the_ask_stops_the_retry(db_session, written, asked_again):
    _, _, _, deal = await scene(db_session)
    await _ask_ended(db_session, deal)
    (await store.state_of(db_session, deal.id)).brief_at = NOW + written
    await db_session.flush()
    assert (await meetings.before_meetings(db_session, NOW + timedelta(hours=7)))["briefs"] == asked_again


@pytest.mark.parametrize("stage", ["closed_won", "closed_lost", "cold", "not_a_fit"])
async def test_a_closed_deal_isnt_asked_again(db_session, stage):
    _, _, _, deal = await scene(db_session)
    await _ask_ended(db_session, deal)
    deal.stage = stage
    await db_session.flush()
    assert (await meetings.before_meetings(db_session, NOW + timedelta(hours=7)))["briefs"] == 0
    assert await _booked_runs(db_session) == 1


async def test_a_customers_open_deal_isnt_asked_again_so_it_gets_no_intro(db_session):
    """A deal opened by mistake beside the account's won one: a retry would draft the customer an intro."""
    ae, _, company, deal = await scene(db_session)
    await _ask_ended(db_session, deal)
    await make_deal(db_session, company, name="Acme", stage="closed_won", assigned_to_id=ae.user_id)
    await db_session.flush()
    assert (await meetings.before_meetings(db_session, NOW + timedelta(hours=7)))["briefs"] == 0
    assert await _booked_runs(db_session) == 1 and await db_session.scalar(select(_d.id).where(_d.deal_id == deal.id)) is None


async def test_a_repeating_invite_retries_only_its_earliest_meeting(db_session):
    _, _, _, deal = await scene(db_session)
    ids = await _repeating(db_session, deal, "Daily standup", "abc123", (3, 4))
    for days, meeting_id in zip((3, 4), ids, strict=True):
        when = NOW + timedelta(days=days)
        db_session.add(MeetingStateRecord(meeting_id=meeting_id, deal_id=deal.id, scheduled_at=when, ends_at=when + timedelta(hours=1), is_first=False, brief_requested_at=NOW, notes_state="waiting", created_at=NOW))
        (await fake_run(db_session, deal, BOOKED, meeting_id=str(meeting_id))).status = "no_result"
    await db_session.flush()
    assert (await meetings.before_meetings(db_session, NOW + timedelta(hours=7)))["briefs"] == 1
    assert (await run_of(db_session, BOOKED)).request["meeting_id"] == str(ids[0])
    (await run_of(db_session, BOOKED)).status = "no_result"
    await db_session.flush()
    # The later meeting is still in step for its own day, and is never asked for itself.
    assert (await meetings.before_meetings(db_session, NOW + timedelta(hours=8)))["briefs"] == 0
    assert (await db_session.get(MeetingStateRecord, ids[1])).brief_requested_at == NOW


async def test_a_new_meeting_on_a_deal_asks_for_the_brief_once(db_session):
    _, _, _, deal = await scene(db_session)
    meeting_id = await meeting(db_session, deal)
    assert await meetings.scan_booked(db_session, NOW) == 1
    state = await db_session.get(MeetingStateRecord, meeting_id)
    assert state.is_first is True and state.brief_requested_at == NOW and state.ends_at == state.scheduled_at + timedelta(hours=1)
    run = await run_of(db_session, BOOKED)
    assert run.request["meeting_id"] == str(meeting_id) and run.status == "queued"
    assert await meetings.scan_booked(db_session, NOW + timedelta(minutes=1)) == 0


async def test_an_ae_owned_account_with_no_deal_gets_one_in_demo_scheduled_and_the_ae_is_told(db_session):
    ae = await person(db_session)
    company = await make_account(db_session, name="Globex Payroll", domain="globexpay.example", assigned_to_id=ae.user_id)
    await wired(db_session)
    meeting_id = await _meeting_row(db_session, title="Intro", company_id=company, scheduled_at=NOW + timedelta(days=1), status="scheduled", external_source="google_calendar", external_source_id="gcal:1", attendees="[]", created_at=NOW, meeting_type="demo")
    await meetings.scan_booked(db_session, NOW)
    deal = await db_session.scalar(select(DealRecord).where(DealRecord.company_id == company))
    assert deal.stage == "demo_scheduled" and deal.assigned_to_id == ae.user_id
    linked = (await db_session.execute(text("SELECT deal_id FROM meetings WHERE id = :id"), {"id": meeting_id})).scalar()
    assert linked == deal.id
    told = (await db_session.execute(text("SELECT title FROM notifications WHERE user_id = :id"), {"id": ae.user_id})).scalars().all()
    assert any("New deal" in title for title in told)


async def test_the_events_title_can_name_the_account_but_a_short_or_tied_name_doesnt_count(db_session):
    ae = await person(db_session)
    company = await make_account(db_session, name="Initech Systems", domain="initech.example", assigned_to_id=ae.user_id)
    await make_account(db_session, name="Ace", domain="ace.example", assigned_to_id=ae.user_id)
    await wired(db_session)
    first = await _meeting_row(db_session, title="Beacon <> Initech Systems: intro", scheduled_at=NOW + timedelta(days=1), status="scheduled", external_source="google_calendar", external_source_id="gcal:2", attendees="[]", created_at=NOW)
    second = await _meeting_row(db_session, title="Ace intro", scheduled_at=NOW + timedelta(days=1), status="scheduled", external_source="google_calendar", external_source_id="gcal:3", attendees="[]", created_at=NOW)
    await meetings.scan_booked(db_session, NOW)
    assert (await db_session.execute(text("SELECT company_id FROM meetings WHERE id = :id"), {"id": first})).scalar() == company
    assert await db_session.get(MeetingStateRecord, second) is None


async def _no_deal_to_be_had(session, count: int) -> None:
    for number in range(count):
        await _meeting_row(session, title=f"Coffee {number}", scheduled_at=NOW + timedelta(hours=1, minutes=number), status="scheduled", external_source="google_calendar", external_source_id=f"gcal:none{number}", attendees="[]", created_at=NOW)


async def test_meetings_that_cant_get_a_deal_dont_hold_up_one_that_can(db_session):
    _, _, _, deal = await scene(db_session)
    older = await _meeting_row(db_session, title="Acme and Beacon", company_id=deal.company_id, deal_id=deal.id, scheduled_at=NOW + timedelta(days=2), status="scheduled", external_source="google_calendar", external_source_id="gcal:older", attendees="[]", created_at=NOW - timedelta(days=3))
    await _no_deal_to_be_had(db_session, meetings.BATCH + 5)  # All newer than it, and all sooner.
    assert await meetings.scan_booked(db_session, NOW) == 1
    assert (await db_session.get(MeetingStateRecord, older)).brief_requested_at == NOW


async def test_a_big_sync_is_taken_a_batch_at_a_time_soonest_first(db_session):
    _, _, _, deal = await scene(db_session)
    await _no_deal_to_be_had(db_session, 3)
    ids = [await _meeting_row(db_session, title="Acme and Beacon", company_id=deal.company_id, deal_id=deal.id, scheduled_at=NOW + timedelta(hours=number + 1), status="scheduled", external_source="google_calendar", external_source_id=f"gcal:big{number}", attendees="[]", created_at=NOW + timedelta(seconds=number)) for number in range(meetings.BATCH + 2)]
    assert await meetings.scan_booked(db_session, NOW) == meetings.BATCH
    assert await db_session.get(MeetingStateRecord, ids[0]) is not None and await db_session.get(MeetingStateRecord, ids[-1]) is None
    assert await meetings.scan_booked(db_session, NOW + timedelta(minutes=1)) == 2


async def _repeating(session, deal, title: str, series: str, days: tuple[int, ...]) -> list[uuid.UUID]:
    """As Google hands them over: one row per meeting, named after the series."""
    found = []
    for day in days:
        when = NOW + timedelta(days=day)
        found.append(await _meeting_row(session, title=title, company_id=deal.company_id, deal_id=deal.id, scheduled_at=when, status="scheduled", external_source="google_calendar", external_source_id=f"gcal:{series}_{when:%Y%m%dT%H%M%S}Z"))
    return found


async def test_a_repeating_invite_is_one_booking_however_many_meetings_it_has(db_session):
    _, _, _, deal = await scene(db_session)
    ids = await _repeating(db_session, deal, "Daily standup", "abc123", (3, 1, 2, 4))
    assert await meetings.scan_booked(db_session, NOW) == 1
    # The earliest is the one that counts.
    first = await db_session.get(MeetingStateRecord, ids[1])
    assert first.brief_requested_at == NOW and first.notes_state == "waiting" and (await run_of(db_session, BOOKED)).request["meeting_id"] == str(ids[1])
    for other in (ids[0], ids[2], ids[3]):
        state = await db_session.get(MeetingStateRecord, other)
        assert state.notes_state == "skipped" and state.brief_requested_at is None
    # Later meetings of the same invite, turning up in a later sync, don't start it again. Nor does the first run ending.
    (await run_of(db_session, BOOKED)).status = "no_result"
    await db_session.flush()
    await _repeating(db_session, deal, "Daily standup", "abc123", (5,))
    assert await meetings.scan_booked(db_session, NOW + timedelta(minutes=1)) == 0
    assert (await meetings.before_meetings(db_session, NOW + timedelta(minutes=2)))["briefs"] == 0
    # A different invite is its own booking.
    await _repeating(db_session, deal, "Weekly sync", "def456", (6, 13))
    assert await meetings.scan_booked(db_session, NOW + timedelta(minutes=3)) == 1


async def test_meetings_already_waiting_for_a_brief_stop_once_their_series_has_one(db_session):
    """What was already in the table on production: every meeting of a series with its own row, each retried as the last run timed out."""
    _, _, _, deal = await scene(db_session)
    ids = await _repeating(db_session, deal, "Daily standup", "abc123", (1, 2))
    for number, meeting_id in enumerate(ids):
        when = NOW + timedelta(days=number + 1)
        db_session.add(MeetingStateRecord(meeting_id=meeting_id, deal_id=deal.id, scheduled_at=when, ends_at=when + timedelta(hours=1), is_first=False, brief_requested_at=NOW if number == 0 else None, notes_state="waiting", created_at=NOW))
    await db_session.flush()
    assert (await meetings.before_meetings(db_session, NOW + timedelta(minutes=2)))["briefs"] == 0
    assert (await db_session.get(MeetingStateRecord, ids[1])).notes_state == "skipped" and await run_of(db_session, BOOKED) is None


async def test_a_customers_meetings_open_no_deal_and_ask_for_no_brief(db_session):
    ae = await person(db_session)
    company = await make_account(db_session, name="Globex Payroll", domain="globexpay.example", assigned_to_id=ae.user_id)
    await wired(db_session)
    won = await make_deal(db_session, company, name="Globex", stage="closed_won", assigned_to_id=ae.user_id)
    await _meeting_row(db_session, title="Delivery standup", company_id=company, scheduled_at=NOW + timedelta(days=1), status="scheduled", external_source="google_calendar", external_source_id="gcal:cust1")
    await _meeting_row(db_session, title="Delivery check", company_id=company, deal_id=won, scheduled_at=NOW + timedelta(days=2), status="scheduled", external_source="google_calendar", external_source_id="gcal:cust2")
    assert await meetings.scan_booked(db_session, NOW) == 0
    assert await run_of(db_session) is None
    assert (await db_session.scalars(select(DealRecord.id).where(DealRecord.company_id == company))).all() == [won]


async def test_a_real_upsell_beside_a_won_deal_still_gets_its_brief(db_session):
    ae = await person(db_session)
    company = await make_account(db_session, name="Globex Payroll", domain="globexpay.example", assigned_to_id=ae.user_id)
    await wired(db_session)
    await make_deal(db_session, company, name="Globex", stage="closed_won", assigned_to_id=ae.user_id)
    upsell = await make_deal(db_session, company, name="Globex upsell", stage="demo_scheduled", assigned_to_id=ae.user_id)
    meeting_id = await _meeting_row(db_session, title="Upsell demo", company_id=company, scheduled_at=NOW + timedelta(days=1), status="scheduled", external_source="google_calendar", external_source_id="gcal:up1")
    assert await meetings.scan_booked(db_session, NOW) == 1
    assert (await db_session.get(MeetingStateRecord, meeting_id)).deal_id == upsell


async def test_a_meeting_after_a_lost_deal_is_a_new_conversation(db_session):
    ae = await person(db_session)
    company = await make_account(db_session, name="Globex Payroll", domain="globexpay.example", assigned_to_id=ae.user_id)
    await wired(db_session)
    lost = await make_deal(db_session, company, name="Globex", stage="closed_lost", assigned_to_id=ae.user_id)
    meeting_id = await _meeting_row(db_session, title="Back in touch", company_id=company, deal_id=lost, scheduled_at=NOW + timedelta(days=1), status="scheduled", external_source="google_calendar", external_source_id="gcal:back1")
    assert await meetings.scan_booked(db_session, NOW) == 1
    state = await db_session.get(MeetingStateRecord, meeting_id)
    assert state.deal_id != lost and (await db_session.get(DealRecord, state.deal_id)).stage == "discovery_scheduled"  # these test meetings are discovery meetings


async def test_nothing_more_is_asked_for_a_meeting_on_a_deal_thats_closed_since(db_session):
    _, _, _, deal = await scene(db_session, wire=False)
    await meeting(db_session, deal)
    await meetings.scan_booked(db_session, NOW)
    await wired(db_session)
    (await db_session.get(DealRecord, deal.id)).stage = "closed_won"
    await db_session.flush()
    assert (await meetings.before_meetings(db_session, NOW + timedelta(minutes=5)))["briefs"] == 0 and await run_of(db_session) is None


async def test_internal_tldv_and_past_meetings_are_left_alone(db_session):
    _, _, _, deal = await scene(db_session)
    await meeting(db_session, deal, is_internal=True)
    await meeting(db_session, deal, source="tldv")
    await meeting(db_session, deal, when=NOW - timedelta(days=1))
    assert await meetings.scan_booked(db_session, NOW) == 0


async def test_without_a_webhook_nothing_starts_and_its_tried_again_once_there_is_one(db_session):
    _, _, _, deal = await scene(db_session, wire=False)
    meeting_id = await meeting(db_session, deal)
    await meetings.scan_booked(db_session, NOW)
    assert await run_of(db_session) is None and (await db_session.get(MeetingStateRecord, meeting_id)).brief_requested_at is None
    await wired(db_session)
    done = await meetings.before_meetings(db_session, NOW + timedelta(minutes=5))
    assert done["briefs"] == 1 and await run_of(db_session, BOOKED) is not None


async def test_one_run_per_deal_at_a_time(db_session):
    _, _, _, deal = await scene(db_session)
    assert await store.queue_run(db_session, deal, BOOKED, NOW) is not None
    assert await store.queue_run(db_session, deal, ENDED, NOW) is None


# The payload.


async def test_the_payload_carries_what_studios_connectors_cant_read(db_session):
    ae, sdr, company, deal = await scene(db_session)
    await make_prospect(db_session, company, first_name="Dana", last_name="Lee", email="dana@acme.example")  # the prospect on the invite and the mail
    google = full_google()
    annie = await person(db_session, "admin", "Annie")
    await library_sync.sync(db_session, google, NOW, by_id=annie.user_id)
    meeting_id = await meeting(db_session, deal)
    await meetings.scan_booked(db_session, NOW)
    state = await db_session.get(MeetingStateRecord, meeting_id)
    state.notes_text, state.notes_source = "They walked us through inbound data.", "gemini"
    await add_activity(db_session, deal_id=deal.id, type="email", email_from="dana@acme.example", email_to=ae.email, content="Thanks!", email_subject="Hi", metadata={"gmail_thread_id": "t1"} if False else None)
    deal.close_date, deal.close_date_est = (NOW + timedelta(days=60)).date(), (NOW - timedelta(days=3)).date()
    run = await run_of(db_session, BOOKED)
    built = await payload.build(db_session, run, NOW)
    data = json.loads(built["data"])
    assert data["event"] == BOOKED and data["deal"]["owner"]["email"] == ae.email and data["deal"]["sdr"]["email"] == sdr.email
    assert data["deal"]["close_date"] == (NOW + timedelta(days=60)).date().isoformat() and data["deal"]["date_of_meeting"] == (NOW - timedelta(days=3)).date().isoformat()
    assert data["meetings"][0]["notes"] == "They walked us through inbound data." and data["emails"][0]["text"] == "Thanks!"
    assert set(data["prompts"]) == {"deal.deal_note", "deal.brief", "deal.brief_highlights", "deal.intro_email"} and data["prompts"]["deal.brief"]["version"] == 1
    # Who writes each one: the SDR sends the intro, the AE everything else.
    assert data["prompts"]["deal.intro_email"]["sender"]["email"] == sdr.email and data["prompts"]["deal.intro_email"]["sender"]["role"] == "SDR"
    assert data["prompts"]["deal.brief"]["sender"]["email"] == ae.email and data["prompts"]["deal.brief"]["sender"]["role"] == "AE"
    assert data["fx"]["GBP_USD"] == 1.34 and "SOC 2 Type II" in {fact["claim"] for fact in data["beacon_facts"]} and data["proof_points"][0]["client"] == "Darwinbox"
    assert {item["role_on_deal"] for item in data["beacon_team"]} == {"AE", "SDR"}
    assert run.request["prompt_versions"]["deal.brief"] == 1 and run.entity_id == deal.id


async def test_editing_a_prompt_changes_the_next_runs_prompt_and_its_recorded_on_the_draft(db_session):
    _, _, _, deal = await scene(db_session)
    annie = await person(db_session, "admin", "Annie")
    await versions.save_version(db_session, annie, "deal.intro_email", versions.NewVersion(text="New intro words", change_note="Warmer"), NOW)
    run = await store.queue_run(db_session, deal, BOOKED, NOW)
    data = json.loads((await payload.build(db_session, run, NOW))["data"])
    assert {key: data["prompts"]["deal.intro_email"][key] for key in ("version", "text")} == {"version": 2, "text": "New intro words"}
    await intake.finish(db_session, run, status="succeeded", output={"drafts": [{"prompt_key": "deal.intro_email", "to": ["dana@acme.example"], "subject": "Tuesday", "body": "Hi Dana"}]}, error=None, now=NOW)
    draft = await db_session.scalar(select(_d).where(_d.deal_id == deal.id))
    assert draft.prompt_key == "deal.intro_email" and draft.prompt_version == 2


# What a run returns.


async def test_a_run_writes_the_read_of_the_deal_and_nothing_goes_anywhere(db_session):
    ae, sdr, _, deal = await scene(db_session)
    run = await fake_run(db_session, deal)
    output = {
        "assessment": {"meeting_type": "discovery", "meddpicc": {"metrics": {"score": 2, "evidence": "\"100 hours\"", "gap": "Who owns it"}}},
        "suggested_updates": [{"field": "next_step", "value": "Send the ROI", "reason": "They asked"}],
        "deal_note": {"stands": "Demo done.", "blocking": "No buyer", "next_action": "Book a deep dive"},
        "momentum": {"status": "slowing", "reason": "No next meeting"},
        "commitments": [{"owner_side": "beacon", "text": "We'll send the ROI by Friday", "due_at": "2026-11-06T17:00:00Z"}, {"owner_side": "prospect", "text": "Remind me in two weeks", "due_at": "2026-11-17T17:00:00Z", "owner_email": "dana@acme.example"}],
        "drafts": [{"prompt_key": "deal.intro_email", "to": ["dana@acme.example"], "subject": "Tuesday", "body": "Looking forward to it.", "ae_checklist": ["Check the date"]}],
        "documents": [{"prompt_key": "deal.custom_onepager", "title": "Acme one-pager", "content_markdown": "# Acme\nWords"}],
        "prep": {"objective": "Agree a pilot"},
        "alerts": ["A competitor came up"],
    }  # fmt: skip
    await intake.finish(db_session, run, status="succeeded", output=output, error=None, now=NOW)
    state = await db_session.get(DealStateRecord, deal.id)
    assert state.assessment["meeting_type"] == "discovery" and state.deal_note["next_action"] == "Book a deep dive" and state.momentum == SLOWING and state.momentum_reason == "No next meeting"
    assert state.suggested_updates[0]["status"] == "open" and state.prep["objective"] == "Agree a pilot" and state.alerts[0]["text"] == "A competitor came up"
    draft = await db_session.scalar(select(_d).where(_d.deal_id == deal.id))
    assert draft.status == DRAFT and draft.sender_id == sdr.user_id and draft.cc_emails == [ae.email.lower()] and draft.ae_checklist == ["Check the date"] and draft.why and draft.prompt_version is None
    document = await db_session.scalar(select(_doc).where(_doc.deal_id == deal.id))
    assert document.status == "pending" and document.owner_id == ae.user_id
    assert run.counts["drafts"] == 1 and run.counts["documents"] == 1 and run.counts["commitments"] == 2
    tasks = (await db_session.execute(text("SELECT title, assigned_to_id FROM tasks WHERE entity_id = :id"), {"id": deal.id})).all()
    assert [(row.title, row.assigned_to_id) for row in tasks] == [("We'll send the ROI by Friday", ae.user_id)]


async def test_what_a_rep_changed_isnt_overwritten_by_a_later_run(db_session):
    ae, _, _, deal = await scene(db_session)
    item = {"prompt_key": "deal.mom", "to": ["dana@acme.example"], "subject": "Today", "body": "First words"}
    first = await intake.save_draft(db_session, None, deal, item, NOW)
    await drafts.edit(db_session, ae, first.id, drafts.CycleDraftEdit(body="My words"), NOW)
    second = await intake.save_draft(db_session, None, deal, {**item, "body": "Later words"}, NOW)
    assert second.id == first.id and second.body == "My words" and second.edited is True
    assert len((await db_session.scalars(select(_d).where(_d.deal_id == deal.id))).all()) == 1


async def test_a_failed_run_leaves_nothing_half_done(db_session):
    _, _, _, deal = await scene(db_session)
    run = await fake_run(db_session, deal)
    await intake.finish(db_session, run, status="failed", output=None, error="Studio broke", now=NOW)
    assert run.status == "failed" and (await db_session.scalars(select(_d).where(_d.deal_id == deal.id))).all() == []


async def test_highlights_go_to_the_ae_and_the_briefing_space_and_the_brief_stays_on_the_deal(db_session):
    ae, _, _, deal = await scene(db_session)
    meeting_id = await meeting(db_session, deal)
    await meetings.scan_booked(db_session, NOW)
    run = await run_of(db_session, BOOKED)
    await intake.finish(db_session, run, status="succeeded", output={"brief": {"brief_markdown": "## Company snapshot\nLong brief", "highlights_text": "Tue 10:00. VP and CEO joining: lead with business outcomes."}}, error=None, now=NOW)
    state = await db_session.get(DealStateRecord, deal.id)
    assert state.brief.startswith("## Company snapshot") and "VP and CEO" in state.highlights
    assert (await db_session.get(MeetingStateRecord, meeting_id)).highlights_sent_at == NOW
    sends = (await db_session.scalars(select(NotificationSendRecord).where(NotificationSendRecord.event == "deal.highlights"))).all()
    assert {row.channel for row in sends} == {"chat", "email"}
    assert all("Long brief" not in row.body and "VP and CEO" in row.body for row in sends)
    # Both go straight to the meeting's page, where the full brief is, not the deal.
    assert all(f"/meetings/{meeting_id}" in row.body and f"/deals/{deal.id}" not in row.body for row in sends)
    bell = (await db_session.execute(text("SELECT action_payload FROM notifications WHERE user_id = :id AND type = 'deal_brief_ready'"), {"id": ae.user_id})).scalar()
    assert bell == {"deal_id": str(deal.id), "meeting_id": str(meeting_id)}
    email = next(row for row in sends if row.channel == "email")
    assert email.recipients == [ae.email.lower()]


# Guards.


async def test_links_must_match_the_library_exactly(db_session):
    _, _, _, deal = await scene(db_session)
    annie = await person(db_session, "admin", "Annie")
    await library_sync.sync(db_session, full_google(), NOW, by_id=annie.user_id)
    item = {"prompt_key": "deal.mom", "to": ["dana@acme.example"], "subject": "S", "body": "Words https://docs.google.com/forms/d/e/1FAIpWRONG/viewform", "attachments": [
        {"name": "Beacon explainer video", "url": "https://www.youtube.com/watch?v=abc", "reason": "They asked"},
        {"name": "Corporate deck", "url": "https://docs.google.com/presentation/d/deck2/edit", "reason": "One character off"},
        {"name": "Something invented", "url": "https://example.com/made-up", "reason": "Hmm"},
        {"name": "Battlecard", "url": "https://docs.google.com/document/d/battle1/edit", "reason": "Internal"},
        {"name": "Darwinbox - Config", "url": "https://www.youtube.com/watch?v=darwin", "reason": "HRMS proof"},
    ]}  # fmt: skip
    draft = await intake.save_draft(db_session, None, deal, item, NOW)
    assert [(entry["name"], entry["url"]) for entry in draft.attachments] == [("Beacon explainer video", "https://www.youtube.com/watch?v=abc"), ("Corporate deck", "https://docs.google.com/presentation/d/deck1/edit"), ("Darwinbox - Config", "https://www.youtube.com/watch?v=darwin")]
    text_of_flags = " ".join(draft.flags)
    assert "Something invented" in text_of_flags and "Battlecard" in text_of_flags and "replaced" in text_of_flags and "isn't in the Sales Library" in text_of_flags


def test_pricing_is_spotted():
    assert guards.mentions_pricing("It's $40,000 a year") and guards.mentions_pricing("a 20% discount") and guards.mentions_pricing("Pricing Sheet") and guards.mentions_pricing("commercial terms")
    assert not guards.mentions_pricing("Looking forward to Tuesday", None, "We reduced setup time by 92%")


@pytest.mark.parametrize("line", ["3) Projects per year: a) under 20 b) 20–50 c) 50–100 d) 100+", "3) Implementation projects per year: a) under 20, b) 20–50", "How many do you run per year?"])
def test_a_question_about_projects_per_year_isnt_pricing(line):
    assert not guards.mentions_pricing(line)


@pytest.mark.parametrize("line", ["It's 40,000 per year", "about 40k per year", "the fee per year", "what you'd pay per year", "$40,000 per year", "120 per annum", "per seat"])
def test_money_per_year_still_is(line):
    assert guards.mentions_pricing(line)


async def test_the_agent_gets_meeting_times_on_the_invites_clock(db_session):
    _, _, company, deal = await scene(db_session)
    await make_prospect(db_session, company, first_name="Dana", last_name="Lee", email="dana@acme.example")  # the prospect on the invite and the mail
    dana = json.dumps([{"email": "dana@acme.example"}])
    await _meeting_row(db_session, title="Acme", deal_id=deal.id, scheduled_at=datetime(2026, 11, 2, 10, 30), ends_at=datetime(2026, 11, 2, 11, 15), time_zone="Asia/Kolkata", status="scheduled", attendees=dana, created_at=NOW)
    await _meeting_row(db_session, title="No zone", deal_id=deal.id, scheduled_at=datetime(2026, 11, 1, 10, 30), ends_at=None, status="scheduled", attendees=dana, created_at=NOW)
    india, no_zone = await payload._meetings(db_session, deal, (await account_check.load(db_session, [deal.id]))[deal.id], privacy.NOBODY)
    assert india["start"] == "2026-11-02T10:30:00Z" and india["end"] == "2026-11-02T11:15:00Z" and india["time_zone"] == "Asia/Kolkata"
    assert india["start_local"] == "2026-11-02T16:00:00+05:30" and india["end_local"] == "2026-11-02T16:45:00+05:30"
    assert no_zone["start"] == "2026-11-01T10:30:00Z" and no_zone["end"] is None and no_zone["start_local"] is None and no_zone["end_local"] is None


async def test_everything_timed_in_the_payload_says_its_utc(db_session):
    _, _, company, deal = await scene(db_session)
    await make_prospect(db_session, company, first_name="Dana", last_name="Lee", email="dana@acme.example")  # the prospect on the invite and the mail
    await _meeting_row(db_session, title="Acme", company_id=company, deal_id=deal.id, scheduled_at=NOW + timedelta(days=2), ends_at=NOW + timedelta(days=2, hours=1), time_zone="Europe/London", status="scheduled", attendees=json.dumps([{"email": "dana@acme.example"}]), created_at=NOW)
    await add_activity(db_session, deal_id=deal.id, type="email", email_from="dana@acme.example", content="Hello", created_at=NOW)
    await add_activity(db_session, deal_id=deal.id, type="note", content="A note", created_at=NOW)
    db_session.add(CommitmentRecord(id=uuid.uuid4(), deal_id=deal.id, owner_side="prospect", text="Send the deck", due_at=NOW, status="open", created_at=NOW, updated_at=NOW))
    deal.close_date = NOW.date()
    await db_session.flush()
    data = json.loads((await payload.build(db_session, await fake_run(db_session, deal), NOW))["data"])
    assert data["meetings"][0]["start"].endswith("Z") and data["meetings"][0]["start_local"].endswith("+00:00")
    assert data["emails"][0]["date"].endswith("Z") and data["activities"][0]["at"].endswith("Z") and data["commitments"][0]["due_at"].endswith("Z")
    assert data["deal"]["close_date"] == NOW.date().isoformat()


# Pricing that was only ever "Projects per year".


INTRO_BODY = "Before we speak:\n3) Projects per year: a) under 20 b) 20-50"


async def _held(session, deal, *, body=INTRO_BODY, output=None, run=True, **fields):
    found = await fake_run(session, deal) if run else None
    if found is not None:
        found.output = output if output is not None else {"output": json.dumps({"intro": {"drafts": [{"prompt_key": "deal.intro_email", "body": body}]}})}
    row = _d(id=uuid.uuid4(), deal_id=deal.id, run_id=found.id if found is not None else None, prompt_key="deal.intro_email", channel="email", to_emails=["dana@acme.example"], cc_emails=[], subject="Hello", body=body, status=NEEDS_PRICING, pricing_required=True, attachments=[], ae_checklist=[], flags=[], created_at=NOW, updated_at=NOW, **fields)
    session.add(row)
    await session.flush()
    return row


async def test_an_intro_held_only_by_the_old_rule_goes_back_to_the_rep(db_session):
    ae, _, _, deal = await scene(db_session)
    row = await _held(db_session, deal)
    bell = await insert_row(db_session, "notifications", user_id=ae.user_id, type="deal_pricing_approval", title="Pricing to approve", body="x", dedup_key=f"pricing:{row.id}:{ae.user_id}", created_at=NOW, updated_at=NOW)
    other = await insert_row(db_session, "notifications", user_id=ae.user_id, type="deal_pricing_approval", title="Pricing to approve", body="x", dedup_key=f"pricing:{uuid.uuid4()}:{ae.user_id}", created_at=NOW, updated_at=NOW)
    assert await drafts.release_false_pricing(db_session, NOW) == 1
    await db_session.refresh(row)
    assert row.status == DRAFT and row.pricing_required is False
    assert (await db_session.execute(text("select dismissed_at from notifications where id = :i"), {"i": bell})).scalar() == NOW
    assert (await db_session.execute(text("select dismissed_at from notifications where id = :i"), {"i": other})).scalar() is None
    assert await drafts.release_false_pricing(db_session, NOW) == 0


@pytest.mark.parametrize("body", ["That's $40,000 a year.", "It's 40,000 per year.", "Our pricing is simple.", "A 20% discount."])
async def test_what_really_mentions_a_price_stays_held(db_session, body):
    _, _, _, deal = await scene(db_session)
    row = await _held(db_session, deal, body=body)
    assert await drafts.release_false_pricing(db_session, NOW) == 0
    await db_session.refresh(row)
    assert row.status == NEEDS_PRICING and row.pricing_required is True


async def test_what_the_agent_said_has_a_price_stays_held(db_session):
    _, _, _, deal = await scene(db_session)
    said = json.dumps({"intro": {"drafts": [{"prompt_key": "deal.intro_email", "body": INTRO_BODY, "contains_pricing": True}]}})
    row = await _held(db_session, deal, output={"output": said})
    assert await drafts.release_false_pricing(db_session, NOW) == 0
    await db_session.refresh(row)
    assert row.status == NEEDS_PRICING


async def test_nothing_to_check_or_someone_already_looking_stays_held(db_session):
    ae, _, _, deal = await scene(db_session)
    no_run = await _held(db_session, deal, run=False)
    passed = await _held(db_session, deal, pricing_first_by_id=ae.user_id, pricing_first_at=NOW)
    assert await drafts.release_false_pricing(db_session, NOW) == 0
    await db_session.refresh(no_run)
    await db_session.refresh(passed)
    assert no_run.status == NEEDS_PRICING and passed.status == NEEDS_PRICING


async def test_a_new_intro_asking_about_projects_per_year_is_never_held(db_session):
    _, _, _, deal = await scene(db_session)
    run = await fake_run(db_session, deal)
    await intake.finish(db_session, run, status="succeeded", output={"intro": {"drafts": [{"prompt_key": "deal.intro_email", "channel": "email", "to": ["dana@acme.example"], "subject": "Hello", "body": INTRO_BODY}]}}, error=None, now=NOW)
    row = await db_session.scalar(select(_d).where(_d.deal_id == deal.id))
    assert row.status == DRAFT and row.pricing_required is False


async def test_a_pricing_draft_waits_for_john_or_rakesh_whoever_else_tries(db_session):
    ae, _, _, deal = await scene(db_session, with_sdr=False)
    john = await person(db_session, "sales_head", "John")
    settings = await store.settings_of(db_session)
    settings.pricing_approvers, settings.john_email = [john.email.lower()], john.email.lower()
    draft = await intake.save_draft(db_session, None, deal, {"prompt_key": "deal.mom", "to": ["dana@acme.example"], "subject": "Next steps", "body": "The platform fee is $40,000 a year."}, NOW)
    assert draft.status == NEEDS_PRICING and draft.pricing_required is True
    told = (await db_session.execute(text("SELECT type FROM notifications WHERE user_id = :id"), {"id": john.user_id})).scalars().all()
    assert told == ["deal_pricing_approval"]
    with pytest.raises(Conflict):
        await drafts.approve(db_session, ae, draft.id, NOW)
    with pytest.raises(Forbidden):
        await drafts.approve_pricing(db_session, ae, draft.id, NOW)
    await drafts.approve_pricing(db_session, john, draft.id, NOW)
    assert draft.status == DRAFT and draft.pricing_approved_by_id == john.user_id
    # Changing the words afterwards needs a fresh look.
    await drafts.edit(db_session, ae, draft.id, drafts.CycleDraftEdit(body="The platform fee is $20,000 a year."), NOW)
    assert draft.status == NEEDS_PRICING and draft.pricing_approved_at is None
    await drafts.approve_pricing(db_session, john, draft.id, NOW)
    await drafts.approve(db_session, ae, draft.id, NOW)
    assert draft.status == APPROVED


async def test_adding_a_price_while_editing_sends_it_for_approval_too(db_session):
    ae, _, _, deal = await scene(db_session)
    draft = await intake.save_draft(db_session, None, deal, {"prompt_key": "deal.mom", "to": ["dana@acme.example"], "subject": "Hi", "body": "Nice to meet you."}, NOW)
    assert draft.status == DRAFT
    await drafts.edit(db_session, ae, draft.id, drafts.CycleDraftEdit(body="We could do a 20% discount."), NOW)
    assert draft.status == NEEDS_PRICING


async def test_someone_who_asked_not_to_be_contacted_is_left_off(db_session):
    ae, _, company, deal = await scene(db_session)
    await make_prospect(db_session, company, email="gone@acme.example", do_not_contact=True)
    draft = await intake.save_draft(db_session, None, deal, {"prompt_key": "deal.mom", "to": ["gone@acme.example", "dana@acme.example"], "subject": "Hi", "body": "Hello"}, NOW)
    assert draft.to_emails == ["dana@acme.example"] and "gone@acme.example" in " ".join(draft.flags)
    empty = await intake.save_draft(db_session, None, deal, {"prompt_key": "deal.no_show", "to": ["gone@acme.example"], "subject": "Hi", "body": "Hello"}, NOW)
    with pytest.raises(Unprocessable):
        await drafts.approve(db_session, ae, empty.id, NOW)


# Sending.


async def connected(session, actor: Actor) -> None:
    await insert_row(session, "user_email_connections", user_id=actor.user_id, email_address=actor.email, token_data=json.dumps({"token": "x"}), is_active=True, connected_at=NOW, updated_at=NOW)


async def allow(monkeypatch, *addresses):
    settings = get_settings()
    monkeypatch.setattr(settings, "outreach_nonprod_recipients", ",".join(addresses))


async def test_nothing_sends_until_a_rep_approves_then_its_from_their_own_inbox_in_the_thread(db_session, monkeypatch):
    ae, sdr, _, deal = await scene(db_session)
    await connected(db_session, sdr)
    await allow(monkeypatch, "dana@acme.example", ae.email.lower())
    gmail, google = FakeGmail(), FakeWorkspace()
    draft = await intake.save_draft(db_session, None, deal, {"prompt_key": "deal.intro_email", "to": ["dana@acme.example"], "subject": "Tuesday", "body": "Hi Dana", "thread_id": "thread-9", "attachments": []}, NOW)
    assert await drafts.run_sends(db_session, gmail, google, FakeTokens(), NOW) == {"sent": 0, "failed": 0} and gmail.sent == []
    await drafts.approve(db_session, sdr, draft.id, NOW)
    assert await drafts.run_sends(db_session, gmail, google, FakeTokens(), NOW) == {"sent": 1, "failed": 0}
    assert draft.status == SENT and draft.sent_at == NOW and len(gmail.sent) == 1 and gmail.sent[0]["thread_id"] == "thread-9"
    activity = (await db_session.execute(text("SELECT source, email_from FROM activities WHERE deal_id = :id"), {"id": deal.id})).first()
    assert activity.source == "deal_cycle" and activity.email_from == sdr.email


async def test_an_approved_draft_links_the_words_and_the_deal_keeps_text_a_person_can_read(db_session, monkeypatch):
    ae, sdr, _, deal = await scene(db_session)
    await connected(db_session, sdr)
    await allow(monkeypatch, "dana@acme.example", ae.email.lower())
    gmail = FakeGmail()
    draft = await intake.save_draft(db_session, None, deal, {"prompt_key": "deal.intro_email", "to": ["dana@acme.example"], "subject": "Tuesday", "body": "See our [explainer video](https://x.example/v).", "attachments": []}, NOW)
    await drafts.approve(db_session, sdr, draft.id, NOW)
    await drafts.run_sends(db_session, gmail, FakeWorkspace(), FakeTokens(), NOW)
    sent = gmail.sent[0]["message"]
    assert '<a href="https://x.example/v">explainer video</a>' in sent.get_body(preferencelist=("html",)).get_content()
    assert "explainer video (https://x.example/v)" in sent.get_body(preferencelist=("plain",)).get_content()
    content = await db_session.scalar(text("SELECT content FROM activities WHERE deal_id = :id"), {"id": deal.id})
    assert "See our explainer video (https://x.example/v)." in content


async def test_outside_production_only_allowlisted_people_get_anything(db_session, monkeypatch):
    ae, _, _, deal = await scene(db_session, with_sdr=False)
    await connected(db_session, ae)
    await allow(monkeypatch)
    gmail = FakeGmail()
    draft = await intake.save_draft(db_session, None, deal, {"prompt_key": "deal.mom", "to": ["dana@acme.example"], "subject": "Hi", "body": "Hello"}, NOW)
    await drafts.approve(db_session, ae, draft.id, NOW)
    assert (await drafts.run_sends(db_session, gmail, FakeWorkspace(), FakeTokens(), NOW))["failed"] == 1
    assert gmail.sent == [] and draft.status == FAILED and "OUTREACH_NONPROD_RECIPIENTS" in draft.error


async def test_only_the_deals_people_can_act_on_a_draft(db_session):
    _, _, _, deal = await scene(db_session)
    other = await person(db_session, "ae", "Bo")
    draft = await intake.save_draft(db_session, None, deal, {"prompt_key": "deal.mom", "to": ["dana@acme.example"], "subject": "Hi", "body": "Hello"}, NOW)
    for action in (drafts.approve, drafts.skip):
        with pytest.raises(Forbidden):
            await action(db_session, other, draft.id, NOW)


async def test_an_invite_goes_through_the_calendar_when_approved(db_session, monkeypatch):
    ae, _, _, deal = await scene(db_session, with_sdr=False)
    await allow(monkeypatch, "dana@acme.example", ae.email.lower())
    google = FakeWorkspace()
    row = _d(id=uuid.uuid4(), deal_id=deal.id, prompt_key="deal.next_meeting_prep", channel=INVITE, sender_id=ae.user_id, to_emails=["dana@acme.example"], cc_emails=[], subject="Next", status=DRAFT, attachments=[], ae_checklist=[], flags=[], invite={"title": "Next", "start": "2026-11-05T17:00:00Z", "end": "2026-11-05T17:30:00Z", "attendees": ["dana@acme.example"], "event_id": "evt1"}, created_at=NOW, updated_at=NOW)
    db_session.add(row)
    await db_session.flush()
    await drafts.approve(db_session, ae, row.id, NOW)
    assert (await drafts.run_sends(db_session, FakeGmail(), google, FakeTokens(), NOW))["sent"] == 1
    assert google.events[0]["event_id"] == "evt1" and google.events[0]["attendees"] == [{"email": "dana@acme.example"}]


async def test_a_calendar_it_cant_write_to_says_to_reconnect(db_session, monkeypatch):
    ae, _, _, deal = await scene(db_session, with_sdr=False)
    await allow(monkeypatch, "dana@acme.example", ae.email.lower())
    google = FakeWorkspace()

    async def refuse(user_id, event_id, body):
        raise GoogleError("No", status=403)

    google.save_event = refuse
    row = _d(id=uuid.uuid4(), deal_id=deal.id, prompt_key="deal.next_meeting_prep", channel=INVITE, sender_id=ae.user_id, to_emails=["dana@acme.example"], cc_emails=[], subject="Next", status=DRAFT, attachments=[], ae_checklist=[], flags=[], invite={"title": "Next", "start": "2026-11-05T17:00:00Z", "end": "2026-11-05T17:30:00Z", "attendees": ["dana@acme.example"], "event_id": None}, created_at=NOW, updated_at=NOW)
    db_session.add(row)
    await db_session.flush()
    await drafts.approve(db_session, ae, row.id, NOW)
    assert (await drafts.run_sends(db_session, FakeGmail(), google, FakeTokens(), NOW))["failed"] == 1
    assert row.status == FAILED and "Reconnect Google" in row.error


# After a meeting.


async def held_meeting(session, deal, **fields):
    meeting_id = await meeting(session, deal, when=NOW - timedelta(hours=3), **fields)
    state = MeetingStateRecord(meeting_id=meeting_id, deal_id=deal.id, scheduled_at=NOW - timedelta(hours=3), ends_at=NOW - timedelta(hours=2, minutes=30), is_first=True, created_at=NOW - timedelta(days=2))
    session.add(state)
    await session.flush()
    return meeting_id, state


async def test_notes_found_move_the_first_meeting_to_demo_done_as_the_agent_and_ask_for_the_pack(db_session):
    ae, _, _, deal = await scene(db_session)
    meeting_id, state = await held_meeting(db_session, deal, attendees=[{"email": "dana@acme.example", "name": "Dana Lee"}, {"email": "new@acme.example", "name": "New Person", "title": "VP"}])
    await insert_row(db_session, "meeting_notes", client_joined="yes", meeting_id=meeting_id, user_id=ae.user_id, provider="gemini", message_id="m1", subject="Notes", sender="gemini-notes@google.com", received_at=NOW, text="They want a pilot.", doc_url="https://docs.google.com/document/d/notes1/edit", matched_by="title", created_at=NOW)
    google = FakeWorkspace()
    google.exports["notes1"] = "Full notes from the doc: they want a pilot in Q1."
    found = await notes.check(db_session, google, NOW)
    assert found["notes_found"] == 1
    assert state.notes_state == FOUND and state.notes_source == "gemini" and state.notes_text.startswith("Full notes")
    assert deal.stage == "demo_done"
    moved = await db_session.scalar(select(StageNoteRecord).where(StageNoteRecord.deal_id == deal.id))
    assert moved.moved_by == "agent" and moved.note.startswith("Full notes") and moved.to_stage == "demo_done"
    history = await db_session.scalar(select(StageHistoryRecord).where(StageHistoryRecord.deal_id == deal.id))
    assert history.source == "deal_cycle"
    assert (await run_of(db_session, ENDED)).request["meeting_id"] == str(meeting_id)
    activity = (await db_session.execute(text("SELECT type, content FROM activities WHERE deal_id = :id"), {"id": deal.id})).first()
    assert activity.type == "transcript" and "Q1" in activity.content
    assert await db_session.scalar(select(ProspectRecord).where(ProspectRecord.email == "new@acme.example")) is not None
    assert (await db_session.get(DealStateRecord, deal.id)).qualified_status == "pending"


async def test_only_demo_scheduled_moves_by_itself(db_session):
    _, _, _, deal = await scene(db_session, stage="poc_wip")
    _, state = await held_meeting(db_session, deal)
    await notes.take(db_session, state, deal, "Good call", "gemini", None, NOW)
    assert deal.stage == "poc_wip"


async def test_a_tldv_transcript_counts(db_session):
    _, _, _, deal = await scene(db_session)
    _, state = await held_meeting(db_session, deal)
    await _meeting_row(db_session, title="tl;dv copy", deal_id=deal.id, company_id=deal.company_id, research_data=json.dumps({"tldv": {"transcript": {"data": [{"speaker": "Dana Lee", "startTime": 0, "endTime": 20, "text": "Hello."}]}}}), scheduled_at=state.scheduled_at, status="scheduled", external_source="tldv", external_source_id="t1", raw_notes="The transcript words", created_at=NOW)
    await notes.check(db_session, FakeWorkspace(), NOW)
    assert state.notes_state == FOUND and state.notes_source == "tldv"


async def test_no_notes_after_two_hours_asks_the_ae_then_pasting_counts_as_a_transcript(db_session):
    ae, _, _, deal = await scene(db_session)
    meeting_id, state = await held_meeting(db_session, deal)
    state.ends_at = NOW - timedelta(minutes=90)
    assert (await notes.check(db_session, FakeWorkspace(), NOW))["notes_asked"] == 0 and state.notes_state == "waiting"
    assert (await notes.check(db_session, FakeWorkspace(), NOW + timedelta(minutes=10)))["notes_asked"] == 0  # Checked every 30 minutes.
    assert (await notes.check(db_session, FakeWorkspace(), NOW + timedelta(minutes=31)))["notes_asked"] == 1
    assert state.notes_state == MISSING
    told = (await db_session.execute(text("SELECT title FROM notifications WHERE user_id = :id AND type = 'deal_notes_missing'"), {"id": ae.user_id})).scalars().all()
    assert len(told) == 1 and told[0].startswith("No transcript found for")
    with pytest.raises(Unprocessable):
        await notes.paste(db_session, ae, meeting_id, "too short", NOW)
    await notes.paste(db_session, ae, meeting_id, "It went well. They want the ROI model next week.", NOW)
    assert state.notes_state == PASTED and state.notes_source == "pasted" and deal.stage == "demo_done"
    with pytest.raises(Conflict):
        await notes.paste(db_session, ae, meeting_id, "Trying again with something else.", NOW)


async def test_a_spoken_account_goes_through_when_its_been_written_out(db_session):
    ae, _, _, deal = await scene(db_session)
    meeting_id, state = await held_meeting(db_session, deal)
    audio = uuid.uuid4()
    await notes.dictated(db_session, ae, meeting_id, audio)
    assert await notes.audio_waiting(db_session) == [audio]
    assert await notes.finish_transcript(db_session, audio, "It went well and they want a pilot.", NOW) == 1
    assert state.notes_source == "voice" and state.pending_audio_id is None and deal.stage == "demo_done"


async def test_a_no_show_asks_for_new_times_with_a_draft(db_session):
    ae, _, _, deal = await scene(db_session)
    meeting_id, state = await held_meeting(db_session, deal)
    await notes.no_show(db_session, ae, meeting_id, NOW)
    assert state.notes_state == NO_SHOW and deal.stage == "demo_scheduled"
    google = FakeWorkspace()
    assert await calendar.process_pending(db_session, google, NOW) == 1
    single = await db_session.scalar(select(StudioRunRecord).where(StudioRunRecord.job_slot == SINGLE_SLOT))
    assert single.request["prompt_key"] == "deal.no_show" and len(single.request["slots"]) == 3 and single.request["to"] == ["dana@acme.example"]


async def test_a_cancelled_meeting_stops_waiting(db_session):
    _, _, _, deal = await scene(db_session)
    meeting_id, state = await held_meeting(db_session, deal)
    await db_session.execute(text("UPDATE meetings SET status = 'cancelled' WHERE id = :id"), {"id": meeting_id})
    await notes.check(db_session, FakeWorkspace(), NOW)
    assert state.notes_state == "skipped"


# What a rep records on the meeting page.

TYPED = "They want a pilot and the ROI model next week."


async def logged(session, meeting_id, at=NOW, **columns):
    """What saving on the meeting page leaves behind."""
    changes = ", ".join(f"{name} = :{name}" for name in columns)
    await session.execute(text(f"UPDATE meetings SET {changes}, updated_at = :at WHERE id = :id"), {**columns, "at": at, "id": meeting_id})


async def asked_for_a_transcript(session, ae):
    return (await session.execute(text("SELECT title FROM notifications WHERE user_id = :id AND type = 'deal_notes_missing'"), {"id": ae.user_id})).scalars().all()


async def test_notes_typed_on_the_meeting_page_count_and_nobody_is_asked_for_a_transcript(db_session):
    ae, _, _, deal = await scene(db_session)
    meeting_id, state = await held_meeting(db_session, deal)
    await logged(db_session, meeting_id, raw_notes=f"  {TYPED}\n")
    found = await notes.check(db_session, FakeWorkspace(), NOW)
    assert found["notes_found"] == 1 and found["notes_asked"] == 0
    assert state.notes_state == PASTED and state.notes_source == "typed" and state.notes_text == TYPED and deal.stage == "demo_done"
    assert (await run_of(db_session, ENDED)).request["meeting_id"] == str(meeting_id)
    assert await asked_for_a_transcript(db_session, ae) == []


async def test_a_transcript_gets_its_chance_before_what_was_typed_is_taken(db_session):
    ae, _, _, deal = await scene(db_session)
    meeting_id, state = await held_meeting(db_session, deal)
    state.ends_at = NOW - timedelta(minutes=20)
    await logged(db_session, meeting_id, raw_notes=TYPED)
    assert (await notes.check(db_session, FakeWorkspace(), NOW))["notes_found"] == 0 and state.notes_state == "waiting"
    await insert_row(db_session, "meeting_notes", client_joined="yes", meeting_id=meeting_id, user_id=ae.user_id, provider="gemini", message_id="m1", subject="Notes", sender="gemini-notes@google.com", received_at=NOW, text="The whole call, as Gemini heard it.", matched_by="title", created_at=NOW)
    assert (await notes.check(db_session, FakeWorkspace(), NOW + timedelta(minutes=31)))["notes_found"] == 1
    assert state.notes_source == "gemini" and state.notes_text == "The whole call, as Gemini heard it."


@pytest.mark.parametrize("typed, saved", [(TYPED, NOW - timedelta(days=1)), ("ok", NOW), ("   ", NOW)], ids=["prep before it began", "a word", "blank"])
async def test_prep_or_a_word_or_two_isnt_notes_from_the_meeting(db_session, typed, saved):
    ae, _, _, deal = await scene(db_session)
    meeting_id, state = await held_meeting(db_session, deal)
    await logged(db_session, meeting_id, at=saved, raw_notes=typed)
    assert (await notes.check(db_session, FakeWorkspace(), NOW))["notes_asked"] == 1
    assert state.notes_state == MISSING and deal.stage == "demo_scheduled" and len(await asked_for_a_transcript(db_session, ae)) == 1


async def test_a_no_show_logged_on_the_meeting_page_is_the_same_as_saying_so_on_the_deal(db_session):
    ae, _, _, deal = await scene(db_session)
    meeting_id, state = await held_meeting(db_session, deal)
    await logged(db_session, meeting_id, status="no_show", raw_notes=TYPED)
    found = await notes.check(db_session, FakeWorkspace(), NOW)
    assert found["no_shows"] == 1 and found["notes_found"] == 0 and found["notes_asked"] == 0
    assert state.notes_state == NO_SHOW and deal.stage == "demo_scheduled" and await asked_for_a_transcript(db_session, ae) == []
    google = FakeWorkspace()
    assert await calendar.process_pending(db_session, google, NOW) == 1
    single = await db_session.scalar(select(StudioRunRecord).where(StudioRunRecord.job_slot == SINGLE_SLOT))
    assert single.request["prompt_key"] == "deal.no_show" and len(single.request["slots"]) == 3 and single.request["to"] == ["dana@acme.example"]
    # Said again, on either page, it's still one ask.
    await notes.no_show(db_session, ae, meeting_id, NOW)
    assert (await notes.check(db_session, google, NOW + timedelta(hours=1)))["no_shows"] == 0
    assert await calendar.process_pending(db_session, google, NOW + timedelta(hours=1)) == 0
    # What the agent writes waits for the rep.
    await intake.finish(db_session, single, status="succeeded", output={"subject": "New times", "body": "Sorry we missed you."}, error=None, now=NOW)
    draft = await db_session.scalar(select(_d).where(_d.deal_id == deal.id, _d.prompt_key == "deal.no_show"))
    gmail = FakeGmail()
    await drafts.run_sends(db_session, gmail, google, FakeTokens(), NOW)
    assert draft.status == DRAFT and gmail.sent == []


@pytest.mark.parametrize("record, then", [({"status": "no_show"}, NO_SHOW), ({"raw_notes": TYPED}, PASTED), ({"status": "cancelled"}, "skipped"), ({"status": "rescheduled"}, "waiting")], ids=["no-show", "notes", "cancelled", "rescheduled"])
async def test_what_a_rep_records_after_the_first_day_ends_the_chasing(db_session, record, then):
    _, _, _, deal = await scene(db_session)
    meeting_id, state = await held_meeting(db_session, deal)
    state.notes_state, state.ends_at = MISSING, NOW - timedelta(days=3)
    await ladder.sync(db_session, NOW)
    reminder = await db_session.scalar(select(ReminderRecord).where(ReminderRecord.item_id == str(meeting_id)))
    await notes.check(db_session, FakeWorkspace(), NOW)
    assert state.notes_checked_at is None and reminder.resolved_at is None  # Past the day of looking, and nothing's been said.
    await logged(db_session, meeting_id, **record)
    await notes.check(db_session, FakeWorkspace(), NOW)
    await ladder.sync(db_session, NOW)
    assert state.notes_state == then and reminder.resolved_at == NOW


async def test_a_logged_reschedule_stops_the_asking_and_whats_typed_isnt_the_meeting(db_session):
    ae, _, _, deal = await scene(db_session)
    meeting_id, state = await held_meeting(db_session, deal)
    await logged(db_session, meeting_id, status="rescheduled", raw_notes="They asked to move it to next Tuesday.")
    found = await notes.check(db_session, FakeWorkspace(), NOW)
    assert found["notes_found"] == 0 and found["notes_asked"] == 0
    assert state.notes_state == "waiting" and deal.stage == "demo_scheduled" and await asked_for_a_transcript(db_session, ae) == []


async def test_a_transcript_on_a_rescheduled_meeting_means_it_happened(db_session):
    ae, _, _, deal = await scene(db_session)
    meeting_id, state = await held_meeting(db_session, deal)
    await logged(db_session, meeting_id, status="rescheduled")
    await insert_row(db_session, "meeting_notes", client_joined="yes", meeting_id=meeting_id, user_id=ae.user_id, provider="gemini", message_id="m1", subject="Notes", sender="gemini-notes@google.com", received_at=NOW, text="The whole call, as Gemini heard it.", matched_by="title", created_at=NOW)
    assert (await notes.check(db_session, FakeWorkspace(), NOW))["notes_found"] == 1
    assert state.notes_state == FOUND and state.notes_source == "gemini"


@pytest.mark.parametrize("chased_first", [False, True], ids=["logged as rescheduled", "chased for notes"])
async def test_a_meeting_whose_invite_moves_starts_over_at_the_new_time_however_late(db_session, chased_first):
    ae, _, _, deal = await scene(db_session)
    meeting_id, state = await held_meeting(db_session, deal)
    if not chased_first:
        await logged(db_session, meeting_id, status="rescheduled")
    assert (await notes.check(db_session, FakeWorkspace(), NOW))["notes_asked"] == (1 if chased_first else 0)
    await ladder.sync(db_session, NOW)
    # Three days on the invite moves, which leaves the row like this: see calendar_sync.reopen_if_moved_ahead.
    later = NOW + timedelta(days=3)
    new_time = later + timedelta(days=2)
    await logged(db_session, meeting_id, at=later, status="scheduled", scheduled_at=new_time, ends_at=new_time + timedelta(minutes=30))
    assert await meetings.keep_in_step(db_session, later) == 1
    await ladder.sync(db_session, later)
    assert state.notes_state == "waiting" and state.scheduled_at == new_time and state.missing_told_at is None
    assert await db_session.scalar(select(ReminderRecord).where(ReminderRecord.item_id == str(meeting_id), ReminderRecord.resolved_at.is_(None))) is None
    # Nothing's come in from the new time, so that's what the rep's asked about.
    assert (await notes.check(db_session, FakeWorkspace(), new_time + timedelta(hours=3)))["notes_asked"] == 1
    assert state.notes_state == MISSING and len(await asked_for_a_transcript(db_session, ae)) == (2 if chased_first else 1)


# A no-show whose invite then moves: the deal.no_show draft offers times, they pick one, and deal.reschedule_confirm moves the same event.

MOVED_AT = datetime(2026, 11, 4, 20, 0)
NEW_TIME = datetime(2026, 11, 9, 18, 0)  # Monday, 10:00 in Los Angeles.
EITHER_PAGE = pytest.mark.parametrize("on_the_meeting_page", [False, True], ids=["on the deal page", "on the meeting page"])


async def said_no_show(session, ae, meeting_id, on_the_meeting_page, at=NOW):
    """The deal page's button leaves the meeting row as it was. The meeting page logs it there, and the tick reads it."""
    if on_the_meeting_page:
        await logged(session, meeting_id, at=at, status="no_show", outcome_source="manual")
        assert (await notes.check(session, FakeWorkspace(), at))["no_shows"] == 1
    else:
        await notes.no_show(session, ae, meeting_id, at)


async def invite_moved(session, meeting_id, at=MOVED_AT, when=NEW_TIME):
    """What the calendar sync leaves on the row when it sees the event at a new time."""
    row = (await session.execute(text("SELECT status, outcome_source FROM meetings WHERE id = :id"), {"id": meeting_id})).one()
    seen = SimpleNamespace(status=row.status, outcome_source=row.outcome_source)
    reopen_if_moved_ahead(seen, when, at)
    await logged(session, meeting_id, at=at, status=seen.status, outcome_source=seen.outcome_source, scheduled_at=when, ends_at=when + timedelta(minutes=30))


async def asks_for_new_times(session, meeting_id):
    runs = (await session.scalars(select(StudioRunRecord).where(StudioRunRecord.job_slot == SINGLE_SLOT))).all()
    return [run for run in runs if run.request["prompt_key"] == "deal.no_show" and run.request["meeting_id"] == str(meeting_id)]


async def no_show_then_moved(session, on_the_meeting_page):
    ae, _, _, deal = await scene(session)
    meeting_id, state = await held_meeting(session, deal)
    await said_no_show(session, ae, meeting_id, on_the_meeting_page)
    assert state.notes_state == NO_SHOW and await calendar.process_pending(session, FakeWorkspace(), NOW) == 1
    await invite_moved(session, meeting_id)
    assert await meetings.keep_in_step(session, MOVED_AT) == 1
    return ae, deal, meeting_id, state


@EITHER_PAGE
async def test_a_no_show_whose_invite_moves_is_back_on_track_at_the_new_time(db_session, on_the_meeting_page):
    ae, _, _, deal = await scene(db_session)
    meeting_id, state = await held_meeting(db_session, deal)
    # The old time had its refresh and follow-up, and the rep was asked for its notes before saying it didn't happen.
    state.brief_requested_at, state.evening_refresh_at, state.day_before_at = NOW - timedelta(days=2), NOW - timedelta(days=1), NOW - timedelta(days=1)
    assert (await notes.check(db_session, FakeWorkspace(), NOW))["notes_asked"] == 1
    await ladder.sync(db_session, NOW)
    said = NOW + timedelta(hours=1)
    await said_no_show(db_session, ae, meeting_id, on_the_meeting_page, at=said)
    assert state.notes_state == NO_SHOW and await calendar.process_pending(db_session, FakeWorkspace(), said) == 1
    assert len(await asks_for_new_times(db_session, meeting_id)) == 1
    await db_session.execute(text("UPDATE studio_run_log SET status = 'succeeded'"))

    await invite_moved(db_session, meeting_id)
    assert await meetings.keep_in_step(db_session, MOVED_AT) == 1
    assert await meetings.keep_in_step(db_session, MOVED_AT) == 0
    assert state.notes_state == "waiting" and state.scheduled_at == NEW_TIME and state.ends_at == NEW_TIME + timedelta(minutes=30)
    assert state.evening_refresh_at is None and state.day_before_at is None and state.missing_told_at is None
    assert await db_session.scalar(text("SELECT status FROM meetings WHERE id = :id"), {"id": meeting_id}) == "scheduled"

    # The follow-up and the refresh, on the new time's clock.
    assert (await meetings.before_meetings(db_session, datetime(2026, 11, 6, 15, 0)))["followups"] == 0  # 07:00 PT on the Friday before.
    assert (await meetings.before_meetings(db_session, datetime(2026, 11, 6, 17, 0)))["followups"] == 1  # 09:00 PT.
    assert (await run_of(db_session, "day_before")).request["meeting_id"] == str(meeting_id)
    await db_session.execute(text("UPDATE studio_run_log SET status = 'succeeded'"))
    assert (await meetings.before_meetings(db_session, datetime(2026, 11, 7, 1, 30)))["refreshes"] == 1  # 17:30 PT that evening.
    assert (await run_of(db_session, "brief_refresh")).request["meeting_id"] == str(meeting_id)
    await db_session.execute(text("UPDATE studio_run_log SET status = 'succeeded'"))

    # After the new time, it's asked about like any other meeting, and not as a second no-show.
    after = NEW_TIME + timedelta(hours=3)
    assert await notes.check(db_session, FakeWorkspace(), after) == {"notes_found": 0, "notes_asked": 1, "no_shows": 0}
    assert state.notes_state == MISSING and len(await asked_for_a_transcript(db_session, ae)) == 2 and deal.stage == "demo_scheduled"
    await ladder.sync(db_session, after)
    assert await db_session.scalar(select(ReminderRecord).where(ReminderRecord.item_id == str(meeting_id), ReminderRecord.resolved_at.is_(None))) is not None
    assert await calendar.process_pending(db_session, FakeWorkspace(), after) == 0
    assert len(await asks_for_new_times(db_session, meeting_id)) == 1


@EITHER_PAGE
async def test_only_what_came_in_after_the_new_time_began_is_its_notes(db_session, on_the_meeting_page):
    ae, _, _, deal = await scene(db_session)
    meeting_id, state = await held_meeting(db_session, deal)

    async def emailed(message_id, received_at, body):
        await insert_row(db_session, "meeting_notes", client_joined="yes", meeting_id=meeting_id, user_id=ae.user_id, provider="gemini", message_id=message_id, subject="Notes", sender="gemini-notes@google.com", received_at=received_at, text=body, matched_by="title", created_at=received_at)

    # The notetaker sat in the empty call, and the rep wrote down why.
    await emailed("empty-call", NOW - timedelta(hours=2), "Nobody else joined the call.")
    await logged(db_session, meeting_id, raw_notes="They didn't turn up, so new times are going out.")
    await said_no_show(db_session, ae, meeting_id, on_the_meeting_page)
    await invite_moved(db_session, meeting_id)
    await meetings.keep_in_step(db_session, MOVED_AT)
    after = NEW_TIME + timedelta(hours=3)
    assert (await notes.check(db_session, FakeWorkspace(), after))["notes_found"] == 0
    assert state.notes_state == MISSING and deal.stage == "demo_scheduled"
    await emailed("real-call", NEW_TIME + timedelta(hours=1), "The whole call, as Gemini heard it.")
    assert (await notes.check(db_session, FakeWorkspace(), after + timedelta(minutes=31)))["notes_found"] == 1
    assert state.notes_text == "The whole call, as Gemini heard it." and deal.stage == "demo_done"


@EITHER_PAGE
async def test_another_no_show_at_the_new_time_asks_for_new_times_once_more(db_session, on_the_meeting_page):
    ae, _, meeting_id, state = await no_show_then_moved(db_session, on_the_meeting_page)
    missed_again = NEW_TIME + timedelta(hours=1)
    await said_no_show(db_session, ae, meeting_id, on_the_meeting_page, at=missed_again)
    await notes.no_show(db_session, ae, meeting_id, missed_again)
    assert state.notes_state == NO_SHOW and await calendar.process_pending(db_session, FakeWorkspace(), missed_again) == 1
    later = missed_again + timedelta(hours=1)
    assert (await notes.check(db_session, FakeWorkspace(), later))["no_shows"] == 0 and await meetings.keep_in_step(db_session, later) == 0
    assert await calendar.process_pending(db_session, FakeWorkspace(), later) == 0
    assert len(await asks_for_new_times(db_session, meeting_id)) == 2


@EITHER_PAGE
async def test_a_moved_no_show_whose_new_time_is_cancelled_needs_nothing_more(db_session, on_the_meeting_page):
    _, _, meeting_id, state = await no_show_then_moved(db_session, on_the_meeting_page)
    await logged(db_session, meeting_id, at=MOVED_AT, status="cancelled")
    assert await meetings.keep_in_step(db_session, MOVED_AT) == 1
    assert state.notes_state == "skipped"
    assert await meetings.before_meetings(db_session, datetime(2026, 11, 7, 1, 30)) == {"briefs": 0, "refreshes": 0, "followups": 0}


@EITHER_PAGE
async def test_a_no_show_moved_before_its_new_times_were_looked_for_doesnt_ask_for_them(db_session, on_the_meeting_page):
    ae, _, _, deal = await scene(db_session)
    meeting_id, _ = await held_meeting(db_session, deal)
    await said_no_show(db_session, ae, meeting_id, on_the_meeting_page)
    cycle = await db_session.get(DealStateRecord, deal.id)
    other = {"kind": "reschedule", "meeting_id": str(uuid.uuid4()), "proposed": []}
    cycle.pending_calendar = [*cycle.pending_calendar, other]
    await invite_moved(db_session, meeting_id)
    assert await meetings.keep_in_step(db_session, MOVED_AT) == 1
    assert cycle.pending_calendar == [other]


@pytest.mark.parametrize("moved_to, by_the_calendar", [(None, False), (NOW - timedelta(hours=1), True), (NEW_TIME, False)], ids=["not moved", "moved to a time already gone", "moved with the row still saying no-show"])
async def test_a_no_show_stands_unless_the_invite_moves_ahead_and_the_row_agrees(db_session, moved_to, by_the_calendar):
    ae, _, _, deal = await scene(db_session)
    meeting_id, state = await held_meeting(db_session, deal)
    await said_no_show(db_session, ae, meeting_id, True)
    assert await calendar.process_pending(db_session, FakeWorkspace(), NOW) == 1
    if by_the_calendar:
        await invite_moved(db_session, meeting_id, when=moved_to)
    elif moved_to is not None:
        await logged(db_session, meeting_id, at=MOVED_AT, scheduled_at=moved_to, ends_at=moved_to + timedelta(minutes=30))
    assert await meetings.keep_in_step(db_session, MOVED_AT) == 0
    assert state.notes_state == NO_SHOW and state.scheduled_at == NOW - timedelta(hours=3)
    assert await db_session.scalar(text("SELECT status FROM meetings WHERE id = :id"), {"id": meeting_id}) == "no_show"
    assert (await notes.check(db_session, FakeWorkspace(), NEW_TIME + timedelta(hours=3)))["no_shows"] == 0
    assert await calendar.process_pending(db_session, FakeWorkspace(), NEW_TIME + timedelta(hours=3)) == 0
    assert len(await asks_for_new_times(db_session, meeting_id)) == 1


async def test_a_moved_meetings_refresh_tells_the_rep_again(db_session):
    ae, _, _, deal = await scene(db_session)
    meeting_id = await meeting(db_session, deal, when=datetime(2026, 11, 5, 17, 0))
    await meetings.scan_booked(db_session, NOW)
    state = await db_session.get(MeetingStateRecord, meeting_id)
    state.answered_at = NOW
    await db_session.execute(text("UPDATE studio_run_log SET status = 'succeeded'"))

    async def refreshed(at):
        assert (await meetings.before_meetings(db_session, at))["refreshes"] == 1
        await intake.finish(db_session, await run_of(db_session, "brief_refresh"), status="succeeded", output={"brief": {"brief_markdown": "Long brief", "highlights_text": "Short card"}}, error=None, now=at)
        told = await db_session.execute(text("SELECT title FROM notifications WHERE user_id = :id AND type = 'deal_brief_ready'"), {"id": ae.user_id})
        sent = await db_session.scalars(select(NotificationSendRecord).where(NotificationSendRecord.event == "deal.highlights", NotificationSendRecord.channel == "email"))
        return len(told.all()), len(sent.all())

    assert await refreshed(datetime(2026, 11, 5, 1, 30)) == (1, 1)
    new_time = datetime(2026, 11, 12, 17, 0)
    await logged(db_session, meeting_id, at=datetime(2026, 11, 5, 2, 0), scheduled_at=new_time, ends_at=new_time + timedelta(minutes=30))
    assert await meetings.keep_in_step(db_session, datetime(2026, 11, 5, 2, 0)) == 1
    assert await refreshed(datetime(2026, 11, 12, 1, 30)) == (2, 2)


# Replies.


async def inbound(session, deal, reply, *, meeting_id=None):
    run = await fake_run(session, deal, event="reply_received", **({"meeting_id": str(meeting_id)} if meeting_id else {}))
    await intake.finish(session, run, status="succeeded", output={"reply": reply}, error=None, now=NOW)


async def test_answers_are_kept_and_a_thank_you_is_drafted(db_session):
    _, _, _, deal = await scene(db_session)
    meeting_id = await meeting(db_session, deal)
    await meetings.scan_booked(db_session, NOW)
    await db_session.execute(text("UPDATE studio_run_log SET status = 'succeeded'"))
    await inbound(db_session, deal, {"classification": "answered_questions", "answers": [{"question": "Team size?", "answer": "40"}]}, meeting_id=meeting_id)
    state = await db_session.get(DealStateRecord, deal.id)
    assert state.answers == [{"question": "Team size?", "answer": "40"}] and (await db_session.get(MeetingStateRecord, meeting_id)).answered_at == NOW
    single = await db_session.scalar(select(StudioRunRecord).where(StudioRunRecord.job_slot == SINGLE_SLOT))
    assert single.request["prompt_key"] == "deal.thanks_answers"
    assert (await meetings.before_meetings(db_session, NOW + timedelta(days=1, hours=1)))["followups"] == 0


async def test_a_proposed_time_that_works_for_everyone_gets_a_confirmation_and_an_invite(db_session):
    ae, _, _, deal = await scene(db_session, with_sdr=False)
    meeting_id = await meeting(db_session, deal, attendees=[{"email": "dana@acme.example"}, {"email": ae.email.lower()}])
    await meetings.scan_booked(db_session, NOW)
    await db_session.execute(text("UPDATE studio_run_log SET status = 'succeeded'"))
    await inbound(db_session, deal, {"classification": "reschedule", "proposed_slots": ["2026-11-06T18:00:00Z"]}, meeting_id=meeting_id)
    google = FakeWorkspace()
    await calendar.process_pending(db_session, google, NOW)
    invite = await db_session.scalar(select(_d).where(_d.deal_id == deal.id, _d.channel == INVITE))
    assert invite.prompt_key == "deal.reschedule_confirm" and invite.invite["start"] == "2026-11-06T18:00:00Z" and invite.status == DRAFT and "dana@acme.example" in invite.invite["attendees"]
    single = await db_session.scalar(select(StudioRunRecord).where(StudioRunRecord.job_slot == SINGLE_SLOT))
    assert single.request["prompt_key"] == "deal.reschedule_confirm" and single.request["to"] == ["dana@acme.example"]


async def test_a_time_someone_at_beacon_cant_do_gets_other_slots(db_session):
    ae, _, _, deal = await scene(db_session, with_sdr=False)
    meeting_id = await meeting(db_session, deal)
    await meetings.scan_booked(db_session, NOW)
    await db_session.execute(text("UPDATE studio_run_log SET status = 'succeeded'"))
    await inbound(db_session, deal, {"classification": "reschedule", "proposed_slots": ["2026-11-06T18:00:00Z"]}, meeting_id=meeting_id)
    google = FakeWorkspace()
    google.busy[ae.email.lower()] = [(datetime(2026, 11, 6, 17, 0), datetime(2026, 11, 6, 19, 0))]
    await calendar.process_pending(db_session, google, NOW)
    assert await db_session.scalar(select(_d).where(_d.deal_id == deal.id, _d.channel == INVITE)) is None
    single = await db_session.scalar(select(StudioRunRecord).where(StudioRunRecord.job_slot == SINGLE_SLOT))
    assert single.request["prompt_key"] == "deal.reschedule_options" and len(single.request["slots"]) == 3


def test_free_slots_are_working_hours_on_different_days_around_whats_busy():
    busy = {"a@x": [(datetime(2026, 11, 4, 17, 0), datetime(2026, 11, 4, 18, 0))]}
    slots = calendar.free_slots(busy, datetime(2026, 11, 4, 16, 30))
    assert len(slots) == 3 and len({slot.date() for slot in slots}) == 3
    assert not (datetime(2026, 11, 4, 17, 0) <= slots[0] < datetime(2026, 11, 4, 18, 0))
    assert all(slot.weekday() < 5 for slot in slots)


async def test_a_calendar_that_keeps_failing_ends_up_with_the_ae(db_session):
    ae, _, _, deal = await scene(db_session)
    state = await store.state_of(db_session, deal.id)
    state.pending_calendar = [{"kind": "cancelled"}]
    google = FakeWorkspace()
    google.fail = "free_busy"
    for _ in range(5):
        await calendar.process_pending(db_session, google, NOW)
    assert state.pending_calendar == []
    told = (await db_session.execute(text("SELECT title FROM notifications WHERE user_id = :id"), {"id": ae.user_id})).scalars().all()
    assert any("Couldn't check calendars" in title for title in told)


async def test_colleagues_become_contacts_once_and_out_of_office_past_the_meeting_tells_the_ae(db_session):
    ae, _, company, deal = await scene(db_session)
    meeting_id = await meeting(db_session, deal)
    await meetings.scan_booked(db_session, NOW)
    await db_session.execute(text("UPDATE studio_run_log SET status = 'succeeded'"))
    await inbound(db_session, deal, {"classification": "added_colleagues", "new_attendees": [{"name": "Pat Kim", "email": "pat@acme.example", "title": "CFO"}]}, meeting_id=meeting_id)
    await db_session.execute(text("UPDATE studio_run_log SET status = 'succeeded'"))
    await inbound(db_session, deal, {"classification": "added_colleagues", "new_attendees": [{"name": "Pat Kim", "email": "pat@acme.example"}]}, meeting_id=meeting_id)
    rows = (await db_session.scalars(select(ProspectRecord).where(ProspectRecord.email == "pat@acme.example"))).all()
    assert len(rows) == 1 and rows[0].source == "deal_cycle"
    await inbound(db_session, deal, {"classification": "out_of_office", "return_date": "2026-12-01"}, meeting_id=meeting_id)
    assert (await db_session.get(MeetingStateRecord, meeting_id)).out_of_office_until.isoformat() == "2026-12-01"
    told = (await db_session.execute(text("SELECT title FROM notifications WHERE user_id = :id"), {"id": ae.user_id})).scalars().all()
    assert any("Out of office past the meeting" in title for title in told)


async def test_the_morning_before_it_chases_if_the_questions_are_unanswered_saying_which_way(db_session):
    _, _, _, deal = await scene(db_session)
    meeting_id = await meeting(db_session, deal, when=datetime(2026, 11, 5, 17, 0), attendees=[{"email": "dana@acme.example", "response": "accepted"}])
    await meetings.scan_booked(db_session, NOW)
    await db_session.execute(text("UPDATE studio_run_log SET status = 'succeeded'"))
    too_early = await meetings.before_meetings(db_session, datetime(2026, 11, 4, 14, 0))  # 06:00 PT.
    assert too_early["followups"] == 0
    done = await meetings.before_meetings(db_session, datetime(2026, 11, 4, 17, 0))  # 09:00 PT, the day before.
    assert done["followups"] == 1
    run = await run_of(db_session, "day_before")
    assert run.request["needed"] == ["deal.followup_accepted"] and run.request["invite_accepted"] is True
    assert (await db_session.get(MeetingStateRecord, meeting_id)).day_before_at is not None


async def test_the_evening_before_refreshes_the_brief(db_session):
    _, _, _, deal = await scene(db_session)
    meeting_id = await meeting(db_session, deal, when=datetime(2026, 11, 5, 17, 0))
    await meetings.scan_booked(db_session, NOW)
    state = await db_session.get(MeetingStateRecord, meeting_id)
    state.answered_at = NOW
    await db_session.execute(text("UPDATE studio_run_log SET status = 'succeeded'"))
    done = await meetings.before_meetings(db_session, datetime(2026, 11, 5, 1, 30))  # 17:30 PT on the 4th.
    assert done["refreshes"] == 1 and state.evening_refresh_at is not None
    await db_session.execute(text("UPDATE studio_run_log SET status = 'succeeded'"))
    assert (await meetings.before_meetings(db_session, datetime(2026, 11, 5, 2, 30)))["refreshes"] == 0


async def _monday_meeting(session):
    """Monday 2 November, 16:00 in Kolkata, on an invite set in Kolkata."""
    _, _, _, deal = await scene(session)
    meeting_id = await meeting(session, deal, when=datetime(2026, 11, 2, 10, 30))
    await session.execute(text("UPDATE meetings SET time_zone = 'Asia/Kolkata' WHERE id = :i"), {"i": meeting_id})
    await meetings.scan_booked(session, datetime(2026, 10, 30, 2, 0))
    state = await session.get(MeetingStateRecord, meeting_id)
    state.answered_at = NOW
    await session.execute(text("UPDATE studio_run_log SET status = 'succeeded'"))
    return state


async def test_a_monday_meeting_that_missed_its_friday_catches_up_at_once_and_only_once(db_session):
    state = await _monday_meeting(db_session)
    done = await meetings.before_meetings(db_session, datetime(2026, 11, 1, 10, 0))  # 15:30 on Sunday there.
    assert done["refreshes"] == 1 and state.evening_refresh_at is not None
    await db_session.execute(text("UPDATE studio_run_log SET status = 'succeeded'"))
    assert (await meetings.before_meetings(db_session, datetime(2026, 11, 1, 13, 0)))["refreshes"] == 0


async def test_a_meeting_that_missed_every_evening_still_catches_up_on_its_own_morning(db_session):
    state = await _monday_meeting(db_session)
    done = await meetings.before_meetings(db_session, datetime(2026, 11, 1, 18, 43))  # 00:13 on Monday there, with no evening left before it starts.
    assert done["refreshes"] == 1 and state.evening_refresh_at is not None


async def test_a_monday_meeting_refreshed_on_friday_isnt_refreshed_again(db_session):
    state = await _monday_meeting(db_session)
    assert (await meetings.before_meetings(db_session, datetime(2026, 10, 30, 11, 45)))["refreshes"] == 1  # 17:15 on Friday there.
    await db_session.execute(text("UPDATE studio_run_log SET status = 'succeeded'"))
    assert (await meetings.before_meetings(db_session, datetime(2026, 11, 1, 11, 45)))["refreshes"] == 0 and state.evening_refresh_at is not None


async def test_nothing_refreshes_before_the_day_before_or_once_the_meeting_has_started(db_session):
    state = await _monday_meeting(db_session)
    assert (await meetings.before_meetings(db_session, datetime(2026, 10, 29, 12, 0)))["refreshes"] == 0  # Thursday evening there.
    assert (await meetings.before_meetings(db_session, datetime(2026, 11, 2, 11, 0)))["refreshes"] == 0  # It started half an hour ago.
    assert state.evening_refresh_at is None


@pytest.mark.parametrize("sender", ["rakesh@beaconli.com", "Sam <sam@beaconai.co>", "ada@trybeacon.co"])
async def test_mail_from_any_alias_of_ours_doesnt_start_a_reply_run(db_session, sender):
    _, _, _, deal = await scene(db_session)
    rep = await db_session.scalar(select(UserRecord.id).limit(1))
    now = NOW
    db_session.add(OutreachInboxRecord(id=uuid.uuid4(), user_id=rep, email="ada@trybeacon.co", domain="trybeacon.co", status="active", warmup_started_at=now, created_at=now, updated_at=now))
    await add_activity(db_session, deal_id=deal.id, type="email", email_from=sender, content="Ours", created_at=now)
    assert await meetings.scan_inbound(db_session, now - timedelta(hours=1), now) == 0


async def test_a_reply_goes_with_the_next_meeting_thats_still_on(db_session):
    _, _, _, deal = await scene(db_session)
    cancelled, live = uuid.uuid4(), uuid.uuid4()
    for meeting_id, status, days in ((cancelled, "cancelled", 2), (live, "scheduled", 5)):
        await insert_row(db_session, "meetings", id=meeting_id, title="Intro", deal_id=deal.id, scheduled_at=NOW + timedelta(days=days), status=status, meeting_type="discovery", is_internal=False, manually_linked=False)
        db_session.add(MeetingStateRecord(meeting_id=meeting_id, deal_id=deal.id, scheduled_at=NOW + timedelta(days=days), ends_at=NOW + timedelta(days=days, hours=1)))
    await add_activity(db_session, deal_id=deal.id, type="email", email_from="dana@acme.example", content="Answers", created_at=NOW)
    assert await meetings.scan_inbound(db_session, NOW - timedelta(hours=1), NOW) == 1
    run = await db_session.scalar(select(StudioRunRecord).where(StudioRunRecord.request["event"].astext == "reply_received").order_by(StudioRunRecord.queued_at.desc()).limit(1))
    assert run.request["meeting_id"] == str(live)


async def test_what_the_deal_cycle_sent_shows_on_the_deals_emails_tab_and_their_record(db_session):
    ae, _, _, deal = await scene(db_session)
    person = await make_prospect(db_session, deal.company_id, first_name="Dana", last_name="Tab", email="Dana.Tab@acme.example")
    row = DealDraftRecord(id=uuid.uuid4(), deal_id=deal.id, prompt_key="deal.intro_email", to_emails=["dana.tab@acme.example"], cc_emails=[], subject="Your intro", body="Hello [there](https://x.example)", sender_id=ae.user_id)
    await drafts._record(db_session, row, ae.email, "<sent-1@beacon.li>", "thread-1", NOW)
    assert await db_session.scalar(text("SELECT contact_id FROM activities WHERE email_message_id = '<sent-1@beacon.li>'")) == person
    threads = await deal_files.email_threads(db_session, deal.id)
    assert [(thread.thread_id, thread.subject, [message.preview for message in thread.messages]) for thread in threads] == [("thread-1", "Your intro", ["Hello there (https://x.example)"])]


async def test_a_new_email_from_outside_starts_a_run_and_our_own_doesnt(db_session):
    ae, _, _, deal = await scene(db_session)
    started = NOW - timedelta(hours=1)
    await add_activity(db_session, deal_id=deal.id, type="email", email_from=ae.email, content="Our own", created_at=NOW)
    assert await meetings.scan_inbound(db_session, started, NOW) == 0
    await add_activity(db_session, deal_id=deal.id, type="email", email_from="Dana@acme.example", content="Theirs", created_at=NOW)
    assert await meetings.scan_inbound(db_session, started, NOW) == 1
    await db_session.execute(text("UPDATE studio_run_log SET status = 'succeeded'"))
    assert await meetings.scan_inbound(db_session, started, NOW + timedelta(minutes=5)) == 0


# Commitments.


async def test_a_prospects_remind_me_gets_a_draft_on_the_day(db_session):
    _, _, company, deal = await scene(db_session)
    contact = await make_prospect(db_session, company, email="dana@acme.example")
    run = await fake_run(db_session, deal, event=ENDED)
    await intake.finish(db_session, run, status="succeeded", output={"commitments": [{"owner_side": "prospect", "text": "Remind me in two weeks", "due_at": "2026-11-17T17:00:00", "owner_contact_id": str(contact)}]}, error=None, now=NOW)
    assert await commitments.write_due_reminders(db_session, NOW) == 0
    later = datetime(2026, 11, 17, 10, 0)
    assert await commitments.write_due_reminders(db_session, later) == 1
    assert await commitments.write_due_reminders(db_session, later) == 0  # It's being written.
    single = await db_session.scalar(select(StudioRunRecord).where(StudioRunRecord.job_slot == SINGLE_SLOT))
    assert single.request["prompt_key"] == "deal.reminder_prospect" and single.request["to"] == ["dana@acme.example"]
    await intake.finish(db_session, single, status="succeeded", output={"subject": "Checking back", "body": "You asked me to check back."}, error=None, now=later)
    row = await db_session.scalar(select(CommitmentRecord).where(CommitmentRecord.deal_id == deal.id))
    draft = await db_session.get(_d, row.reminder_draft_id)
    assert draft.to_emails == ["dana@acme.example"] and draft.status == DRAFT and draft.commitment_id == row.id
    assert await commitments.write_due_reminders(db_session, later + timedelta(days=1)) == 0


async def test_the_same_commitment_isnt_recorded_twice_and_finishing_it_closes_the_task(db_session):
    _, _, _, deal = await scene(db_session)
    raw = [{"owner_side": "beacon", "text": "Send the ROI", "due_at": "2026-11-06T17:00:00"}]
    assert await commitments.take_in(db_session, deal, raw, {}, NOW) == 1 and await commitments.take_in(db_session, deal, raw, {}, NOW) == 0
    row = await db_session.scalar(select(CommitmentRecord).where(CommitmentRecord.deal_id == deal.id))
    await commitments.set_status(db_session, row.id, "done", NOW)
    status = (await db_session.execute(text("SELECT status FROM tasks WHERE id = :id"), {"id": row.task_id})).scalar()
    assert status == "completed"


# The ladder.


async def test_each_step_fires_on_time_to_the_right_person_and_stops_when_acted_on(db_session):
    ae, sdr, _, deal = await scene(db_session)
    john, rakesh = await person(db_session, "sales_head", "John"), await person(db_session, "admin", "Rakesh")
    settings = await store.settings_of(db_session)
    settings.john_email, settings.rakesh_email = john.email.lower(), rakesh.email.lower()
    start = datetime(2026, 11, 2, 16, 0)  # Monday.
    draft = await intake.save_draft(db_session, None, deal, {"prompt_key": "deal.intro_email", "to": ["dana@acme.example"], "subject": "Hi", "body": "Hello"}, start)
    await _email(db_session, deal, 2, now=start)
    await _email(db_session, deal, 1, ours=True, now=start)
    await ladder.sync(db_session, start)
    assert await ladder.fire(db_session, start + timedelta(hours=23)) == 0
    assert await ladder.fire(db_session, start + timedelta(hours=25)) == 1  # 24 hours.
    assert await ladder.fire(db_session, start + timedelta(hours=26)) == 0
    bells = lambda user: db_session.execute(text("SELECT count(*) FROM notifications WHERE user_id = :id AND type = 'deal_cycle_reminder'"), {"id": user})  # noqa: E731
    assert (await bells(ae.user_id)).scalar() == 1 and (await bells(sdr.user_id)).scalar() == 1  # A pre-meeting item tells the SDR too.
    assert await ladder.fire(db_session, datetime(2026, 11, 5, 17, 0)) == 1  # Day 3.
    assert await ladder.fire(db_session, datetime(2026, 11, 9, 17, 0)) == 1  # Day 5.
    assert (await bells(john.user_id)).scalar() == 0
    assert await ladder.fire(db_session, datetime(2026, 11, 11, 17, 0)) == 1  # Day 7, to John.
    assert (await bells(john.user_id)).scalar() == 1
    escalation = (await db_session.scalars(select(NotificationSendRecord).where(NotificationSendRecord.event == "deal.escalation"))).all()
    assert escalation[0].recipients == [john.email.lower()] and "Last activity" in escalation[0].body and "Reminders so far" in escalation[0].body
    assert await ladder.fire(db_session, datetime(2026, 11, 16, 17, 0)) == 1  # Day 10, to Rakesh.
    rakesh_mail = next(row for row in (await db_session.scalars(select(NotificationSendRecord).where(NotificationSendRecord.event == "deal.escalation"))).all() if row.recipients == [rakesh.email.lower()])
    assert "John was told" in rakesh_mail.body
    assert await ladder.fire(db_session, datetime(2026, 11, 30, 17, 0)) == 0
    await drafts.skip(db_session, sdr, draft.id, datetime(2026, 11, 30, 17, 0))  # The SDR's intro is theirs to skip (spec 52).
    assert (await db_session.scalar(select(ReminderRecord).where(ReminderRecord.item_id == str(draft.id)))).resolved_at is not None


async def test_any_action_resets_the_clock(db_session):
    ae, _, _, deal = await scene(db_session, with_sdr=False)
    start = datetime(2026, 11, 2, 16, 0)
    draft = await intake.save_draft(db_session, None, deal, {"prompt_key": "deal.mom", "to": ["dana@acme.example"], "subject": "Hi", "body": "Hello"}, start)
    await ladder.sync(db_session, start)
    await ladder.fire(db_session, start + timedelta(days=1, hours=1))
    later = start + timedelta(days=2)
    await drafts.edit(db_session, ae, draft.id, drafts.CycleDraftEdit(body="Changed"), later)
    row = await db_session.scalar(select(ReminderRecord).where(ReminderRecord.item_id == str(draft.id)))
    assert row.clock_from == later and row.steps_sent == []
    assert await ladder.fire(db_session, later + timedelta(hours=2)) == 0


async def test_coming_back_from_a_long_gap_doesnt_send_every_step_at_once(db_session):
    _, _, _, deal = await scene(db_session)
    start = datetime(2026, 11, 2, 16, 0)
    await intake.save_draft(db_session, None, deal, {"prompt_key": "deal.mom", "to": ["dana@acme.example"], "subject": "Hi", "body": "Hello"}, start)
    await _email(db_session, deal, 2, now=start)
    await _email(db_session, deal, 1, ours=True, now=start)
    await ladder.sync(db_session, start)
    assert await ladder.fire(db_session, datetime(2026, 11, 10, 17, 0)) == 1
    row = await db_session.scalar(select(ReminderRecord))
    assert [step["who"] for step in row.steps_sent] == ["skipped", "skipped", "AE"]


async def test_missing_notes_commitments_decisions_and_deals_nobody_acts_on_each_get_a_clock_and_stop_when_gone(db_session):
    _, _, _, deal = await scene(db_session)
    _, state = await held_meeting(db_session, deal)
    state.notes_state = MISSING
    await commitments.take_in(db_session, deal, [{"owner_side": "beacon", "text": "Send it", "due_at": "2026-11-01T00:00:00"}], {}, NOW)
    cycle = await store.state_of(db_session, deal.id)
    cycle.qualified_status = "pending"
    _, _, _, quiet = await scene(db_session, stage="demo_done")
    await _email(db_session, quiet, 100, ours=True)
    await db_session.flush()
    await ladder.sync(db_session, NOW)
    kinds = {row.item_type for row in (await db_session.scalars(select(ReminderRecord).where(ReminderRecord.resolved_at.is_(None)))).all()}
    assert kinds == {"missing_notes", "commitment", "qualified", "stalled"}
    state.notes_state, cycle.qualified_status = FOUND, "qualified"
    for touched in (deal, quiet):
        await _email(db_session, touched, 1, ours=True)
    await db_session.flush()
    await ladder.sync(db_session, NOW)
    kinds = {row.item_type for row in (await db_session.scalars(select(ReminderRecord).where(ReminderRecord.resolved_at.is_(None)))).all()}
    assert kinds == {"commitment"}


# Decisions.


async def test_qualified_or_not(db_session):
    ae, _, _, deal = await scene(db_session, stage="demo_done")
    await stages.start_qualifying(db_session, deal, NOW)
    state = await store.state_of(db_session, deal.id)
    assert state.qualified_due_at == datetime(2026, 11, 10, 16, 0)  # Five business days.
    with pytest.raises(Unprocessable):
        await stages.decide_qualified(db_session, ae, deal.id, qualified=False, reason="no", stage="nurture", now=NOW)
    with pytest.raises(Unprocessable):
        await stages.decide_qualified(db_session, ae, deal.id, qualified=False, reason="No budget this year at all", stage="closed_lost", now=NOW)
    with pytest.raises(Forbidden):
        await stages.decide_qualified(db_session, await person(db_session, "ae", "Bo"), deal.id, qualified=True, reason=None, stage=None, now=NOW)
    await stages.decide_qualified(db_session, ae, deal.id, qualified=False, reason="No budget this year at all", stage="nurture", now=NOW)
    assert deal.stage == "nurture" and state.qualified_status == "not_qualified" and deal.keep_watching == "yes"
    with pytest.raises(Conflict):
        await stages.decide_qualified(db_session, ae, deal.id, qualified=True, reason=None, stage=None, now=NOW)


async def test_a_rep_moving_it_to_demo_done_starts_the_same_clock_but_old_deals_arent_asked_about(db_session):
    _, _, _, deal = await scene(db_session, stage="demo_done")
    deal.stage_entered_at = NOW - timedelta(days=30)
    _, _, _, fresh = await scene(db_session, stage="demo_done")
    fresh.stage_entered_at = NOW
    assert await stages.scan_held_by_hand(db_session, NOW - timedelta(days=1), NOW) == 1
    assert await db_session.get(DealStateRecord, deal.id) is None
    assert (await db_session.get(DealStateRecord, fresh.id)).qualified_status == "pending"


async def test_closed_lost_gets_a_review_to_confirm_and_it_reaches_the_intent_agents_note(db_session):
    ae, _, _, deal = await scene(db_session, stage="closed_lost")
    deal.stage_entered_at = NOW
    db_session.add(StageNoteRecord(id=uuid.uuid4(), deal_id=deal.id, from_stage="demo_done", to_stage="closed_lost", author_id=ae.user_id, note="Went with a competitor.", reason_category="budget", keep_watching="yes", created_at=NOW))
    await db_session.flush()
    assert await stages.scan_lost(db_session, NOW - timedelta(days=1), NOW) == 1
    assert await stages.scan_lost(db_session, NOW - timedelta(days=1), NOW) == 0
    run = await run_of(db_session, "closed_lost")
    await intake.finish(db_session, run, status="succeeded", output={"loss_review": "They chose a cheaper tool. Reopen if the renewal is unhappy."}, error=None, now=NOW)
    state = await db_session.get(DealStateRecord, deal.id)
    assert state.loss_review.startswith("They chose") and state.loss_review_confirmed_at is None
    await stages.confirm_loss_review(db_session, ae, deal.id, "They chose a cheaper tool. Reopen if the renewal is unhappy.", NOW)
    note = await db_session.scalar(select(StageNoteRecord).where(StageNoteRecord.deal_id == deal.id))
    assert "Loss review: They chose" in note.note and state.loss_review_confirmed_at == NOW


async def test_accepting_a_suggestion_changes_the_deal(db_session):
    _, _, _, deal = await scene(db_session)
    await stages.apply_update(deal, {"field": "close_date", "value": "2027-01-15"}, NOW)
    await stages.apply_update(deal, {"field": "amount", "value": "$48,000"}, NOW)
    await stages.apply_update(deal, {"field": "next_step", "value": "Send the ROI"}, NOW)
    assert deal.close_date.isoformat() == "2027-01-15" and deal.close_date_est is None and float(deal.value) == 48000 and deal.next_step == "Send the ROI"
    with pytest.raises(Unprocessable):
        await stages.apply_update(deal, {"field": "amount", "value": "lots"}, NOW)


# Momentum and the day review.


def _read(**fields):
    base = {"last_activity": NOW, "created_at": NOW - timedelta(days=30), "stage": "demo_done", "stage_since": NOW, "close_date": None, "next_step_due": None, "next_meeting": True, "first_meeting": None, "has_buyer": True, "overdue_commitments": 0, "competitor": False, "now": NOW}
    return momentum.rules(**{**base, **fields})


def test_the_watch_rules():
    assert _read() == ([], "on_track")
    flags, status = _read(last_activity=NOW - timedelta(days=8))
    assert status == SLOWING and "No activity for 8 days" in flags
    assert _read(last_activity=NOW - timedelta(days=15), next_meeting=False)[1] == STALLED
    # Something's booked, so it's slowing, not stalled, however many warnings pile up.
    assert _read(last_activity=NOW - timedelta(days=15))[1] == SLOWING
    assert _read(last_activity=NOW - timedelta(days=8), next_meeting=False, close_date=(NOW - timedelta(days=1)).date(), next_step_due=NOW - timedelta(days=1), competitor=True)[1] == SLOWING
    assert "No next meeting booked" in _read(next_meeting=False)[0]
    assert any("economic buyer" in flag for flag in _read(first_meeting=NOW - timedelta(days=22), has_buyer=False)[0])
    assert not any("economic buyer" in flag for flag in _read(first_meeting=NOW - timedelta(days=5), has_buyer=False)[0])
    assert "A competitor was mentioned" in _read(competitor=True)[0]
    assert any("Legal" in flag for flag in _read(stage="msa_review", stage_since=NOW - timedelta(days=20))[0])
    assert "The next step is overdue" in _read(next_step_due=NOW - timedelta(days=1))[0]
    assert "The close date has passed" in _read(close_date=(NOW - timedelta(days=1)).date())[0]
    assert "1 overdue commitment" in _read(overdue_commitments=1)[0] and _read(overdue_commitments=1)[1] == SLOWING


async def test_the_daily_watch_runs_once_from_six_and_a_read_with_a_reason_stands_for_the_day(db_session):
    _, _, _, deal = await scene(db_session, stage="demo_done")
    deal.last_activity_at = NOW - timedelta(days=20)
    five_am = datetime(2026, 11, 3, 13, 0)
    assert (await momentum.daily_watch(db_session, five_am))["watched"] == 0
    done = await momentum.daily_watch(db_session, datetime(2026, 11, 3, 14, 5))
    assert done["watched"] >= 1 and done["runs"] >= 1
    state = await db_session.get(DealStateRecord, deal.id)
    assert state.momentum == STALLED and any("No activity" in flag for flag in state.watch_flags)
    assert (await momentum.daily_watch(db_session, datetime(2026, 11, 3, 15, 0)))["watched"] == 0
    state.momentum, state.momentum_reason, state.momentum_at = "on_track", "They told us they're on holiday", datetime(2026, 11, 4, 13, 0)
    await momentum.daily_watch(db_session, datetime(2026, 11, 4, 14, 5))
    assert state.momentum == "on_track"


# The marker, worked out when it's asked for.


async def _marker(session, deal, now=NOW) -> str:
    return (await momentum.live(session, now, [deal]))[deal.id].momentum


async def test_the_marker_changes_the_moment_something_happens_with_no_job_in_between(db_session):
    _, _, company, deal = await scene(db_session, stage="demo_done")
    deal.last_activity_at, deal.created_at = None, NOW - timedelta(days=60)
    await db_session.flush()
    assert await _marker(db_session, deal) == STALLED
    # A touch logged against the contact, which the deal's own date never hears about.
    contact = await make_prospect(db_session, company, first_name="Dana", last_name="Lee", email="dana@marker.example")
    await db_session.execute(text("INSERT INTO deal_contacts (deal_id, contact_id) VALUES (:d, :c)"), {"d": deal.id, "c": contact})
    await add_activity(db_session, contact_id=contact, type="email", email_from="dana@marker.example", created_at=NOW - timedelta(days=1))
    await db_session.flush()
    assert deal.last_activity_at is None and await _marker(db_session, deal) != STALLED
    assert not any("No activity" in flag for flag in (await momentum.live(db_session, NOW, [deal]))[deal.id].flags)


async def test_a_meeting_having_happened_isnt_a_close_date_that_passed(db_session):
    _, _, _, deal = await scene(db_session, stage="demo_done")
    deal.last_activity_at, deal.close_date_est, deal.close_date = NOW, (NOW - timedelta(days=5)).date(), None
    await db_session.flush()
    assert "The close date has passed" not in (await momentum.live(db_session, NOW, [deal]))[deal.id].flags
    deal.close_date = (NOW - timedelta(days=1)).date()
    await db_session.flush()
    assert "The close date has passed" in (await momentum.live(db_session, NOW, [deal]))[deal.id].flags


async def test_a_booked_meeting_counts_whether_or_not_the_deal_cycle_tracked_it(db_session):
    _, _, _, deal = await scene(db_session, stage="demo_done")
    deal.last_activity_at, deal.created_at = NOW - timedelta(days=20), NOW - timedelta(days=60)
    await db_session.flush()
    assert await _marker(db_session, deal) == STALLED
    await _meeting_row(db_session, title="Next", company_id=deal.company_id, deal_id=deal.id, scheduled_at=NOW + timedelta(days=3), status="scheduled", external_source="google_calendar", external_source_id="gcal:next1")
    await db_session.flush()
    reading = (await momentum.live(db_session, NOW, [deal]))[deal.id]
    assert reading.momentum == SLOWING and "No next meeting booked" not in reading.flags


@pytest.mark.parametrize("stage", ["reprospect", "new_stage_18", "closed_won", "closed_lost"])
async def test_parked_and_closed_deals_have_no_marker(db_session, stage):
    _, _, _, deal = await scene(db_session, stage=stage)
    deal.last_activity_at, deal.created_at = NOW - timedelta(days=200), NOW - timedelta(days=300)
    await db_session.flush()
    reading = (await momentum.live(db_session, NOW, [deal]))[deal.id]
    assert reading.momentum == "on_track" and reading.flags == [] and reading.engagement is None


async def _email(session, deal, days, *, ours=False, now=NOW):
    """An email on the deal, from our side or theirs, some days ago."""
    await add_activity(session, deal_id=deal.id, type="email", source="gmail", email_from="ada@beacon.li" if ours else "dana@buyer.example", email_to="dana@buyer.example" if ours else "ada@beacon.li", created_at=now - timedelta(days=days))


async def test_my_day_day_review_and_the_ladder_each_read_their_tags(db_session):
    ae, _, company, engaged = await scene(db_session, stage="demo_done")

    async def another(name, stage="demo_done"):
        return await db_session.get(DealRecord, await make_deal(db_session, company, name=name, stage=stage, assigned_to_id=ae.user_id))

    cooling, chasing, quiet, waiting, not_started, parked = [await another(name, stage) for name, stage in (("Cools", "demo_done"), ("Chased", "demo_done"), ("Silent", "qualified_lead"), ("Waits", "demo_done"), ("Fresh", "demo_done"), ("Parked", "reprospect"))]
    await _email(db_session, engaged, 3)
    await _email(db_session, engaged, 2, ours=True)
    await _email(db_session, cooling, 30)
    await _email(db_session, cooling, 29, ours=True)
    await _email(db_session, chasing, 2, ours=True)
    await _email(db_session, quiet, 100, ours=True)
    await _email(db_session, waiting, 2)
    await _email(db_session, parked, 100, ours=True)
    (await store.state_of(db_session, quiet.id)).deal_note = {"next_action": "Call Dana"}
    await db_session.flush()
    mine = (await views.mine(db_session, ae, NOW)).deals
    assert [(row.deal_name, row.engagement.state) for row in mine] == [("Silent", "gone_quiet"), ("Chased", "chasing"), ("Cools", "cooling")] and mine[0].next_action == "Call Dana"
    review = await dayreview.build(db_session, NOW)
    assert [(row.deal_name, row.engagement.state) for row in review.deals] == [("Waits", "waiting_on_us"), ("Silent", "gone_quiet"), ("Chased", "chasing"), ("Cools", "cooling"), ("Fresh", "not_started")]
    _, body = dayreview.digest(review)
    assert "Waiting on us:\n- Waits" in body and "Gone quiet:\n- Silent" in body and "Chasing:\n- Chased" in body and "Cooling:\n- Cools" in body and "Not started:\n- Fresh" in body
    assert "Stalled" not in body and "Slowing" not in body and "Engaged" not in body
    assert not hasattr(await views.deal_view(db_session, ae, quiet.id, NOW), "momentum")
    await ladder.sync(db_session, NOW)
    reminders = dict((await db_session.execute(select(DealRecord.name, ReminderRecord.label).join(ReminderRecord, ReminderRecord.deal_id == DealRecord.id).where(ReminderRecord.item_type == "stalled", ReminderRecord.resolved_at.is_(None)))).tuples().all())
    assert reminders == {"Waits": "A buyer is waiting on us", "Silent": "The buyer has gone quiet", "Fresh": "Nobody has started on this deal"}
    # A touch from us changes the tag, which stops the clock.
    await _email(db_session, quiet, 1, ours=True)
    await db_session.flush()
    await ladder.sync(db_session, NOW)
    assert await db_session.scalar(select(ReminderRecord.id).where(ReminderRecord.item_id == str(quiet.id), ReminderRecord.resolved_at.is_(None))) is None
    assert not_started.id in {row.deal_id for row in review.deals} and parked.id not in {row.deal_id for row in review.deals}


async def test_a_reminder_from_the_old_rule_takes_the_new_words_or_ends_and_stored_momentum_stays(db_session):
    _, _, _, deal = await scene(db_session, stage="demo_done")
    state = await store.state_of(db_session, deal.id)
    state.momentum, state.momentum_reason, state.momentum_at = STALLED, "From an earlier run", NOW - timedelta(days=3)
    db_session.add(ReminderRecord(deal_id=deal.id, item_type="stalled", item_id=str(deal.id), label="The deal has stalled", pre_meeting=False, clock_from=NOW - timedelta(days=4), steps_sent=[], created_at=NOW - timedelta(days=4)))
    await db_session.flush()

    async def open_reminder():
        return await db_session.scalar(select(ReminderRecord).where(ReminderRecord.item_id == str(deal.id), ReminderRecord.item_type == "stalled", ReminderRecord.resolved_at.is_(None)))

    await ladder.sync(db_session, NOW)
    row = await open_reminder()
    assert row.label == "Nobody has started on this deal" and row.clock_from == NOW - timedelta(days=4)
    assert (state.momentum, state.momentum_reason) == (STALLED, "From an earlier run")
    await _email(db_session, deal, 1)
    await _email(db_session, deal, 0.5, ours=True)
    await db_session.flush()
    await ladder.sync(db_session, NOW)
    assert await open_reminder() is None


async def test_an_agents_read_with_a_reason_stands_for_a_day_then_the_rules_take_over(db_session):
    _, _, _, deal = await scene(db_session, stage="demo_done")
    deal.last_activity_at, deal.created_at = NOW - timedelta(days=20), NOW - timedelta(days=60)
    state = await store.state_of(db_session, deal.id)
    state.momentum, state.momentum_reason, state.momentum_at = "on_track", "They told us they're on holiday", NOW - timedelta(hours=2)
    await db_session.flush()
    reading = (await momentum.live(db_session, NOW, [deal]))[deal.id]
    assert reading.momentum == "on_track" and reading.reason == "They told us they're on holiday"
    assert await _marker(db_session, deal, NOW + timedelta(days=2)) == STALLED


async def test_the_day_review_lists_it_all_and_asking_for_an_update_tells_the_ae(db_session):
    ae, _, _, deal = await scene(db_session, stage="demo_done")
    john = await person(db_session, "sales_head", "John")
    settings = await store.settings_of(db_session)
    settings.john_email = john.email.lower()
    state = await store.state_of(db_session, deal.id)
    deal.last_activity_at, deal.created_at = NOW - timedelta(days=15), NOW - timedelta(days=30)
    state.deal_note, state.qualified_status, state.qualified_due_at = {"stands": "Quiet", "next_action": "Call Dana"}, "pending", NOW - timedelta(days=1)
    await _email(db_session, deal, 30)
    await _email(db_session, deal, 29, ours=True)
    await commitments.take_in(db_session, deal, [{"owner_side": "beacon", "text": "Send the ROI", "due_at": "2026-11-01T00:00:00"}], {}, NOW)
    draft = await intake.save_draft(db_session, None, deal, {"prompt_key": "deal.mom", "to": ["dana@acme.example"], "subject": "Old draft", "body": "Hello"}, NOW - timedelta(days=3))
    review = await dayreview.build(db_session, NOW)
    row = next(item for item in review.deals if item.deal_id == deal.id)
    assert row.engagement.state == "cooling" and row.note["next_action"] == "Call Dana" and row.owner.name == "Ada"
    assert row.last_activity_at.replace(tzinfo=None) == NOW - timedelta(days=29)  # The touch the tag read, not an older date on the deal.
    assert any(item.text == "Send the ROI" for item in review.commitments) and any(item.deal_id == deal.id for item in review.decisions) and any(item.text == "Old draft" for item in review.drafts)
    count, body = dayreview.digest(review)
    assert count >= 4 and "Cooling:" in body and "Send the ROI" in body
    assert await dayreview.can_view(db_session, john) is True and await dayreview.can_view(db_session, ae) is False
    with pytest.raises(Forbidden):
        await dayreview.ask_for_update(db_session, ae, deal.id, NOW)
    await dayreview.ask_for_update(db_session, john, deal.id, NOW)
    told = (await db_session.execute(text("SELECT title FROM notifications WHERE user_id = :id AND type = 'deal_update_asked'"), {"id": ae.user_id})).scalars().all()
    assert told == [f"John asked for an update on {deal.name}"] and state.update_asked_at == NOW
    assert draft.status == DRAFT


async def _asked(session):
    ae, _, _, deal = await scene(session, stage="demo_done")
    john = await person(session, "sales_head", "John")
    (await store.settings_of(session)).john_email = john.email.lower()
    await dayreview.ask_for_update(session, john, deal.id, NOW)
    return ae, john, deal


async def _wrote(session, deal, kind, content, who, *, hours=1):
    await insert_row(session, "activities", deal_id=deal.id, type=kind, source="manual", content=content, created_by_id=who, created_at=NOW + timedelta(hours=hours))


async def _bells(session, user_id, kind):
    return (await session.execute(text("SELECT title FROM notifications WHERE user_id = :id AND type = :kind"), {"id": user_id, "kind": kind})).scalars().all()


async def test_the_owners_note_tells_only_whoever_asked_and_their_own_ask_stops_waiting(db_session):
    ae, john, deal = await _asked(db_session)
    rakesh = await person(db_session, "admin", "Rakesh")
    await _wrote(db_session, deal, "comment", "Sent the  pricing\nbreakdown", ae.user_id)
    later = NOW + timedelta(hours=2)
    assert await dayreview.scan_answers(db_session, later) == 1
    assert await _bells(db_session, john.user_id, "deal_update_answered") == [f"Ada answered on {deal.name}: Sent the pricing breakdown"]
    assert await _bells(db_session, rakesh.user_id, "deal_update_answered") == [] and await _bells(db_session, ae.user_id, "deal_update_answered") == []
    open_asks = await db_session.scalar(text("SELECT count(*) FROM notifications WHERE user_id = :id AND type = 'deal_update_asked' AND dismissed_at IS NULL"), {"id": ae.user_id})
    assert open_asks == 0
    state = await store.state_of(db_session, deal.id)
    assert state.update_answer == "Sent the pricing breakdown" and state.update_answered_at == NOW + timedelta(hours=1)
    # Once.
    assert await dayreview.scan_answers(db_session, later) == 0
    assert len(await _bells(db_session, john.user_id, "deal_update_answered")) == 1


async def test_the_owners_next_step_answers_it_in_full_though_the_log_keeps_a_preview(db_session):
    ae, john, deal = await _asked(db_session)
    full = "Send the pricing breakdown " + "with every line item " * 10
    deal.next_step, deal.next_step_updated_at = full, NOW + timedelta(hours=1)
    await _wrote(db_session, deal, "field_change", f"Priority changed to high; {dayreview.NEXT_STEP_SAVED}: {full[:117]}...", ae.user_id)
    await _wrote(db_session, deal, "comment", "Also left a note", ae.user_id, hours=2)
    assert await dayreview.scan_answers(db_session, NOW + timedelta(hours=3)) == 1
    state = await store.state_of(db_session, deal.id)
    assert state.update_answer == " ".join(full.split())[:dayreview.ANSWER_CHARS] and state.update_answered_at == NOW + timedelta(hours=1)


async def test_only_what_the_owner_wrote_after_the_ask_answers_it(db_session):
    ae, john, deal = await _asked(db_session)
    await _wrote(db_session, deal, "comment", "From before the ask", ae.user_id, hours=-1)
    await _wrote(db_session, deal, "comment", "John's own note", john.user_id)
    deal.next_step, deal.next_step_updated_at = "John's own next step", NOW + timedelta(hours=1)
    await _wrote(db_session, deal, "field_change", f"{dayreview.NEXT_STEP_SAVED}: John's own next step", john.user_id)
    await _wrote(db_session, deal, "field_change", "Next step cleared", ae.user_id)
    await _wrote(db_session, deal, "field_change", "Priority changed to high", ae.user_id)
    assert await dayreview.scan_answers(db_session, NOW + timedelta(hours=2)) == 0
    assert (await store.state_of(db_session, deal.id)).update_answered_at is None
    assert await _bells(db_session, john.user_id, "deal_update_answered") == []


async def test_a_next_step_accepted_from_a_suggestion_answers_it_and_goes_in_the_log(db_session):
    ae, john, deal = await _asked(db_session)
    later = NOW + timedelta(hours=1)
    await stages.apply_update(deal, {"field": "next_step", "value": "Book the workshop"}, later)
    await dayreview.log_next_step(db_session, deal, ae.user_id, later)
    assert await dayreview.scan_answers(db_session, later + timedelta(minutes=1)) == 1
    assert await _bells(db_session, john.user_id, "deal_update_answered") == [f"Ada answered on {deal.name}: Book the workshop"]


async def test_asking_again_clears_the_answer_and_the_next_one_tells_them_again(db_session):
    ae, john, deal = await _asked(db_session)
    await _wrote(db_session, deal, "comment", "First answer", ae.user_id)
    await dayreview.scan_answers(db_session, NOW + timedelta(hours=2))
    again = NOW + timedelta(hours=3)
    await dayreview.ask_for_update(db_session, john, deal.id, again)
    state = await store.state_of(db_session, deal.id)
    assert state.update_answer is None and state.update_answered_at is None and state.update_asked_at == again
    assert await dayreview.scan_answers(db_session, again) == 0
    await _wrote(db_session, deal, "comment", "Second answer", ae.user_id, hours=4)
    assert await dayreview.scan_answers(db_session, NOW + timedelta(hours=5)) == 1
    assert await _bells(db_session, john.user_id, "deal_update_answered") == [f"Ada answered on {deal.name}: First answer", f"Ada answered on {deal.name}: Second answer"]


async def test_an_ask_from_before_we_kept_who_asked_has_no_one_to_tell(db_session):
    ae, john, deal = await _asked(db_session)
    (await store.state_of(db_session, deal.id)).update_asked_by_id = None
    await _wrote(db_session, deal, "comment", "An answer", ae.user_id)
    assert await dayreview.scan_answers(db_session, NOW + timedelta(hours=2)) == 0


async def test_an_owner_who_asks_themselves_gets_no_bell_but_the_row_still_shows_it(db_session):
    ae, _, deal = await _asked(db_session)
    (await store.state_of(db_session, deal.id)).update_asked_by_id = ae.user_id
    await _wrote(db_session, deal, "comment", "A note to self", ae.user_id)
    assert await dayreview.scan_answers(db_session, NOW + timedelta(hours=2)) == 1
    assert await _bells(db_session, ae.user_id, "deal_update_answered") == []
    assert (await store.state_of(db_session, deal.id)).update_answer == "A note to self"


# Documents.


async def test_a_document_is_made_in_the_deals_folder_with_its_charts_as_pictures(db_session):
    _, _, _, deal = await scene(db_session)
    run = await fake_run(db_session, deal, event=ENDED)
    content = "# Before and after\n\n## Today\n```mermaid\nflowchart LR\n A-->B\n```\n\n| Step | Type |\n|---|---|\n| One | Beacon executes |\n"
    await intake.finish(db_session, run, status="succeeded", output={"documents": {"documents": [{"prompt_key": "deal.before_after", "title": "Acme before and after", "content_markdown": content, "ae_checklist": ["Check step 3"]}]}}, error=None, now=NOW)
    google = FakeWorkspace()
    assert await documents.make_pending(db_session, google, picture, NOW) == 1
    row = await db_session.scalar(select(_doc).where(_doc.deal_id == deal.id))
    made = next(iter(google.docs.values()))
    assert row.status == DOC_READY and row.url and row.ae_checklist == ["Check step 3"] and google.folders == [deal.name]
    assert "data:image/png;base64," in made["html"] and "mermaid" not in made["html"] and "<table>" in made["html"] and "Beacon + your sign-off" in made["html"] and made["parent"]
    state = await db_session.get(DealStateRecord, deal.id)
    assert state.drive_folder_id == made["parent"]
    # The second document goes in the same folder.
    db_session.add(_doc(id=uuid.uuid4(), deal_id=deal.id, prompt_key="deal.tech_answers", title="Answers", content_markdown="Words", owner_id=row.owner_id, status="pending", created_at=NOW, updated_at=NOW))
    await db_session.flush()
    await documents.make_pending(db_session, google, picture, NOW)
    assert google.folders == [deal.name]


async def test_a_chart_that_wont_draw_stays_as_code_and_the_ae_is_told(db_session):
    text_out, flags = await mermaid.with_pictures("A\n```mermaid\nnot a chart\n```\nB", no_picture)
    assert "```mermaid" in text_out and "Chart 1 couldn't be drawn" in flags[0]


async def test_the_roi_copy_fills_inputs_notes_sources_and_the_company_never_touching_formulas(db_session):
    ae, _, company, deal = await scene(db_session)
    annie = await person(db_session, "admin", "Annie")
    google = full_google()
    await library_sync.sync(db_session, google, NOW, by_id=annie.user_id)
    run = await fake_run(db_session, deal, event=ENDED, prompt_versions={"deal.roi_model": 2})
    roi = {
        "template_link": "https://docs.google.com/spreadsheets/d/roitemplate/edit", "currency": "USD",
        "inputs": [{"label": "Implementation team size", "value": "110", "unit": "FTEs", "source": "Dana, call 12 Oct"}, {"label": "TOTAL TIMELINE WEEKS", "value": 99, "source": "Nope"}, {"label": "Made up", "value": 1}],
        "assumptions": ["52 weeks"], "gaps": ["Blended cost per FTE"],
    }  # fmt: skip
    await intake.finish(db_session, run, status="succeeded", output={"documents": {"documents": [], "roi_model": roi}}, error=None, now=NOW)
    row = await db_session.scalar(select(_doc).where(_doc.deal_id == deal.id, _doc.kind == ROI))
    assert row.prompt_version == 2
    assert await documents.make_pending(db_session, google, picture, NOW) == 1
    assert row.status == DOC_READY and row.title.endswith("× Beacon | ROI model (draft)") and "Blended cost per FTE" in row.ae_checklist
    copy = google.copies[0]
    assert copy["from"] == "roitemplate" and copy["name"] == row.title
    cells = google.written[copy["id"]]
    assert cells["'1. Inputs & Assumptions'!C6"] == 110
    assert not any("B13" in where or "TOTAL" in where for where in cells)
    company_name = (await db_session.execute(text("SELECT name FROM companies WHERE id = :id"), {"id": company})).scalar()
    assert cells["'1. Inputs & Assumptions'!A1"].startswith(company_name) and cells["'Executive Summary'!A1"].startswith(company_name)
    notes_on = google.notes[copy["id"]]
    assert [(note.cell, note.note) for note in notes_on] == [("C6", "Dana, call 12 Oct")]
    assert sum("no input cell" in flag for flag in row.flags) == 2


async def test_a_template_the_library_doesnt_have_isnt_copied(db_session):
    _, _, _, deal = await scene(db_session)
    run = await fake_run(db_session, deal, event=ENDED)
    await intake.finish(db_session, run, status="succeeded", output={"documents": {"roi_model": {"template_link": "https://docs.google.com/spreadsheets/d/evil/edit", "inputs": []}}}, error=None, now=NOW)
    google = FakeWorkspace()
    await documents.make_pending(db_session, google, picture, NOW)
    row = await db_session.scalar(select(_doc).where(_doc.deal_id == deal.id))
    assert row.status == "failed" and google.copies == [] and "no ROI template" in row.error


async def test_edited_shows_once_someone_changes_it_in_docs_and_approving_adds_it_to_the_follow_up(db_session):
    ae, _, _, deal = await scene(db_session)
    db_session.add(_doc(id=uuid.uuid4(), deal_id=deal.id, prompt_key="deal.custom_onepager", title="One-pager", content_markdown="Words", owner_id=ae.user_id, status="pending", created_at=NOW, updated_at=NOW))
    await db_session.flush()
    google = FakeWorkspace()
    await documents.make_pending(db_session, google, picture, NOW)
    row = await db_session.scalar(select(_doc).where(_doc.deal_id == deal.id))
    assert await documents.check_edited(db_session, google, NOW) == 0
    google.modified[row.drive_file_id] = "2026-11-03T09:00:00Z"
    assert await documents.check_edited(db_session, google, NOW + timedelta(minutes=5)) == 0  # Not again so soon.
    assert await documents.check_edited(db_session, google, NOW + timedelta(minutes=16)) == 1 and row.edited is True
    follow_up = await intake.save_draft(db_session, None, deal, {"prompt_key": "deal.mom", "to": ["dana@acme.example"], "subject": "Hi", "body": "Hello"}, NOW)
    await drafts.approve_document(db_session, ae, row.id, NOW)
    assert row.status == DOC_APPROVED and follow_up.attachments[0]["url"] == row.url


async def test_a_document_with_pricing_waits_too(db_session):
    ae, _, _, deal = await scene(db_session)
    john = await person(db_session, "sales_head", "John")
    (await store.settings_of(db_session)).pricing_approvers = [john.email.lower()]
    run = await fake_run(db_session, deal, event=ENDED)
    await intake.finish(db_session, run, status="succeeded", output={"documents": [{"prompt_key": "deal.pilot_proposal", "title": "Pilot", "content_markdown": "The pilot costs $20,000."}]}, error=None, now=NOW)
    await documents.make_pending(db_session, FakeWorkspace(), picture, NOW)
    row = await db_session.scalar(select(_doc).where(_doc.deal_id == deal.id))
    with pytest.raises(Conflict):
        await drafts.approve_document(db_session, ae, row.id, NOW)
    await drafts.approve_document_pricing(db_session, john, row.id, NOW)
    await drafts.approve_document(db_session, ae, row.id, NOW)
    assert row.status == DOC_APPROVED


async def test_google_failing_leaves_it_retryable_with_a_reason(db_session):
    ae, _, _, deal = await scene(db_session)
    db_session.add(_doc(id=uuid.uuid4(), deal_id=deal.id, prompt_key="deal.custom_onepager", title="One-pager", content_markdown="Words", owner_id=ae.user_id, status="pending", created_at=NOW, updated_at=NOW))
    await db_session.flush()
    google = FakeWorkspace()
    google.fail = "upload_doc"
    await documents.make_pending(db_session, google, picture, NOW)
    row = await db_session.scalar(select(_doc).where(_doc.deal_id == deal.id))
    assert row.status == "failed" and "Reconnect Google" in row.error
    assert isinstance(GoogleError("x"), Exception)


# The pages.


async def test_the_tab_shows_each_card_with_why_it_exists(db_session):
    ae, sdr, _, deal = await scene(db_session)
    await intake.save_draft(db_session, None, deal, {"prompt_key": "deal.intro_email", "to": ["dana@acme.example"], "subject": "Tuesday", "body": "Hi", "ae_checklist": ["Check the time"]}, NOW)
    db_session.add(_doc(id=uuid.uuid4(), deal_id=deal.id, prompt_key="deal.custom_onepager", title="One-pager", owner_id=ae.user_id, status=DOC_READY, url="https://docs.google.com/document/d/x/edit", created_at=NOW, updated_at=NOW))
    await db_session.flush()
    view = await views.page(db_session, sdr, rep_id=None, now=NOW)
    assert view.count == 2
    card = next(item for item in view.cards if item.type == "email")
    assert card.deal_name == "Acme - Beacon" and card.stage_label and card.why and card.prompt_title == "SDR intro email" and card.ae_checklist == ["Check the time"] and card.can_act is True
    assert next(item for item in view.cards if item.type == "doc").url
    assert await views.count_for(db_session, ae) == (1, 1)  # The doc to act on, and the SDR's intro to acknowledge (spec 52).
    stranger = await person(db_session, "ae", "Bo")
    assert (await views.page(db_session, stranger, rep_id=None, now=NOW)).count == 0


async def test_an_approver_sees_whats_waiting_on_them(db_session):
    _, _, _, deal = await scene(db_session)
    john = await person(db_session, "ae", "John")
    (await store.settings_of(db_session)).pricing_approvers = [john.email.lower()]
    await intake.save_draft(db_session, None, deal, {"prompt_key": "deal.mom", "to": ["dana@acme.example"], "subject": "Hi", "body": "It's $40,000."}, NOW)
    view = await views.page(db_session, john, rep_id=None, now=NOW)
    assert view.count == 1 and view.cards[0].can_approve_pricing is True and view.cards[0].can_act is False


async def test_the_deal_page_and_my_day_read_it_all(db_session):
    ae, _, _, deal = await scene(db_session)
    _, state = await held_meeting(db_session, deal)
    state.notes_state = MISSING
    upcoming = await meeting(db_session, deal)
    db_session.add(MeetingStateRecord(meeting_id=upcoming, deal_id=deal.id, scheduled_at=NOW + timedelta(days=2), ends_at=NOW + timedelta(days=2, hours=1), created_at=NOW))
    cycle = await store.state_of(db_session, deal.id)
    cycle.momentum_reason = "The agent says it's slowing"
    cycle.brief, cycle.highlights, cycle.momentum, cycle.momentum_at, cycle.deal_note, cycle.qualified_status, cycle.qualified_due_at = "Brief", "Short", SLOWING, NOW, {"next_action": "Call"}, "pending", NOW - timedelta(days=1)
    cycle.suggested_updates = [{"id": "u1", "field": "next_step", "value": "Call", "reason": "Why", "status": "open"}, {"id": "u2", "field": "amount", "value": 1, "status": "dismissed"}]
    await db_session.flush()
    view = await views.deal_view(db_session, ae, deal.id, NOW)
    assert view.brief == "Brief" and [item.id for item in view.suggested_updates] == ["u1"] and len(view.meetings) == 2 and view.can_refresh is True and view.studio_ready is True
    assert any(item.can_add_notes for item in view.meetings)
    mine = await views.mine(db_session, ae, NOW)
    assert mine.briefs[0].highlights == "Short" and mine.missing_notes[0].deal_id == deal.id and mine.decisions[0].overdue is True
    # A booked meeting makes them Engaged, so it isn't a buyer to re-engage.
    assert mine.deals == []


async def test_regenerating_needs_the_agent_and_marks_it_being_rewritten(db_session):
    ae, _, _, deal = await scene(db_session, wire=False)
    draft = await intake.save_draft(db_session, None, deal, {"prompt_key": "deal.mom", "to": ["dana@acme.example"], "subject": "Hi", "body": "Hello"}, NOW)
    with pytest.raises(Conflict):
        await drafts.regenerate(db_session, ae, draft.id, drafts.CycleRegenerate(), NOW)
    await wired(db_session)
    await drafts.regenerate(db_session, ae, draft.id, drafts.CycleRegenerate(instruction="Shorter"), NOW)
    assert draft.drafting_run_id is not None
    with pytest.raises(Conflict):
        await drafts.regenerate(db_session, ae, draft.id, drafts.CycleRegenerate(), NOW)
    run = await db_session.get(StudioRunRecord, draft.drafting_run_id)
    assert run.job_slot == SINGLE_SLOT and run.request["instruction"] == "Shorter"
    await intake.finish(db_session, run, status="succeeded", output={"subject": "Hi again", "body": "Shorter words"}, error=None, now=NOW)
    assert "Shorter words" in draft.body and draft.drafting_run_id is None and draft.edited is False and draft.status == DRAFT


async def test_skipped_drafts_are_final_and_cant_be_sent(db_session):
    ae, _, _, deal = await scene(db_session)
    draft = await intake.save_draft(db_session, None, deal, {"prompt_key": "deal.mom", "to": ["dana@acme.example"], "subject": "Hi", "body": "Hello"}, NOW)
    await drafts.skip(db_session, ae, draft.id, NOW)
    assert draft.status == SKIPPED
    with pytest.raises(Conflict):
        await drafts.approve(db_session, ae, draft.id, NOW)


# End to end, with Studio faked: queued, started by the tick, answered at the results endpoint.


class FakeStudio:
    def __init__(self) -> None:
        self.workflows: list[dict] = []
        self.agents: list[dict] = []

    async def trigger_workflow(self, url, body):
        self.workflows.append({"url": url, "body": body})

    async def run_agent(self, access, *, agent_id, query, metadata):
        self.agents.append({"agent_id": agent_id, "query": query, "metadata": metadata})


async def test_a_run_goes_out_through_its_webhook_and_comes_back_through_results(db_session, monkeypatch):
    from gtm.modules.sourcing import connection, results, runs
    from gtm.platform.secrets import seal

    _, _, _, deal = await scene(db_session)
    slot = await db_session.get(StudioJobSlotRecord, SLOT)
    slot.webhook_sealed = seal("https://studio.example/webhook/abc")
    run = await store.queue_run(db_session, deal, BOOKED, NOW)
    await db_session.commit()
    studio = FakeStudio()
    await runs._start(db_session, run, studio, NOW)
    assert run.status == "running" and run.entity_type == "deal" and run.entity_id == deal.id
    sent = json.loads(studio.workflows[0]["body"]["data"])
    assert sent["crm_run_id"] == str(run.id) and sent["deal"]["id"] == str(deal.id) and sent["event"] == BOOKED
    await db_session.commit()
    answer = await results.receive(db_session, {"crm_run_id": str(run.id), "status": "succeeded", "output": {"deal_note": {"stands": "Booked."}, "drafts": [{"prompt_key": "deal.intro_email", "to": ["dana@acme.example"], "subject": "Tue", "body": "Hi"}]}}, NOW)
    assert answer
    state = await db_session.get(DealStateRecord, deal.id)
    assert run.status == "succeeded" and state.deal_note == {"stands": "Booked."}
    draft = await db_session.scalar(select(_d).where(_d.deal_id == deal.id))
    assert draft.prompt_version == 1 and draft.status == DRAFT and draft.run_id == run.id
    # Delivered twice, it counts once.
    await results.receive(db_session, {"crm_run_id": str(run.id), "status": "succeeded", "output": {"drafts": [{"prompt_key": "deal.no_show", "to": ["x@acme.example"], "body": "Again"}]}}, NOW)
    assert len((await db_session.scalars(select(_d).where(_d.deal_id == deal.id))).all()) == 1
    assert connection is not None


async def test_a_single_item_goes_out_through_run_agent(db_session, monkeypatch):
    from gtm.modules.sourcing import connection, runs

    ae, _, _, deal = await scene(db_session)

    async def access(session):
        return {"key": "k"}

    monkeypatch.setattr(connection, "agent_access", access)
    draft = await intake.save_draft(db_session, None, deal, {"prompt_key": "deal.mom", "to": ["dana@acme.example"], "subject": "Hi", "body": "Hello"}, NOW)
    await drafts.regenerate(db_session, ae, draft.id, drafts.CycleRegenerate(instruction="Shorter"), NOW)
    run = await db_session.get(StudioRunRecord, draft.drafting_run_id)
    studio = FakeStudio()
    await runs._start(db_session, run, studio, NOW)
    assert run.status == "running" and studio.agents[0]["agent_id"] == "agent-single"
    data = json.loads(studio.agents[0]["query"])
    assert data["prompt_key"] == "deal.mom" and data["instruction"] == "Shorter" and "deal.mom" in data["prompts"]


async def test_the_api_serves_each_page_and_checks_whos_asking(db_session, api):
    from tests.gtm.factories import bearer, token_for

    ae, _, _, deal = await scene(db_session)
    other = await person(db_session, "ae", "Bo")
    draft = await intake.save_draft(db_session, None, deal, {"prompt_key": "deal.mom", "to": ["dana@acme.example"], "subject": "Hi", "body": "Hello"}, NOW)
    await db_session.commit()
    mine, theirs = bearer(token_for(ae.user_id)), bearer(token_for(other.user_id))
    assert (await api.get("/api/v2/deal-cycle/review", headers=mine)).json()["count"] == 1
    assert (await api.get("/api/v2/deal-cycle/review/count", headers=mine)).json() == {"count": 1, "to_acknowledge": 0}
    assert (await api.get(f"/api/v2/deal-cycle/deals/{deal.id}", headers=mine)).json()["open_cards"] == 1
    assert (await api.post(f"/api/v2/deal-cycle/drafts/{draft.id}/approve", headers=theirs)).status_code == 403
    assert (await api.post(f"/api/v2/deal-cycle/deals/{deal.id}/refresh", headers=theirs)).status_code == 403
    assert (await api.get("/api/v2/deal-cycle/day-review", headers=mine)).status_code == 403
    assert (await api.put("/api/v2/deal-cycle/settings", headers=mine, json={"ladder": [1, 3, 5, 7, 10], "pricing_approvers": []})).status_code == 403
    assert (await api.patch(f"/api/v2/deal-cycle/drafts/{draft.id}", headers=mine, json={"body": "Changed"})).status_code == 204
    assert (await api.post(f"/api/v2/deal-cycle/drafts/{draft.id}/approve", headers=mine)).status_code == 204
    assert (await api.get("/api/v2/deal-cycle/mine", headers=mine)).status_code == 200
    assert (await api.get("/api/v2/sales-library", headers=mine)).json()["can_edit"] is False
    assert (await api.get("/api/v2/beacon-facts", headers=mine)).status_code == 200
    assert (await api.get("/api/v2/prompts/library", headers=mine)).status_code == 200


async def test_the_ladders_days_are_editable_and_must_go_up(db_session, api):
    from tests.gtm.factories import bearer, token_for

    admin = await person(db_session, "admin", "Rakesh")
    await db_session.commit()
    headers = bearer(token_for(admin.user_id))
    saved = await api.put("/api/v2/deal-cycle/settings", headers=headers, json={"ladder": [2, 4, 6, 8, 12], "john_email": "john@beacon.li", "rakesh_email": "rakesh@beacon.li", "pricing_approvers": ["john@beacon.li"]})
    assert saved.status_code == 200 and saved.json()["ladder"] == [2, 4, 6, 8, 12]
    assert (await api.put("/api/v2/deal-cycle/settings", headers=headers, json={"ladder": [5, 3, 1, 7, 10], "pricing_approvers": []})).status_code == 422


async def test_the_tick_keeps_going_when_a_step_fails_and_only_the_library_runs_where_its_not_allowed(db_session, monkeypatch):
    from gtm.modules.dealcycle import tick

    google = full_google()
    annie = await person(db_session, "admin", "Annie")
    await library_sync.sync(db_session, google, NOW, by_id=annie.user_id)
    before = (await store.settings_of(db_session)).started_at
    result = await tick.run(db_session, google, FakeGmail(), FakeTokens(), NOW, allowed=False, render=picture)
    assert set(result) == {"library", "templates"} and before is None and (await store.settings_of(db_session)).started_at is None

    async def boom(*args, **kwargs):
        raise RuntimeError("Something broke")

    monkeypatch.setattr(meetings, "scan_booked", boom)
    result = await tick.run(db_session, google, FakeGmail(), FakeTokens(), NOW, allowed=True, render=picture)
    assert result["booked"] == "failed" and result["sends"] == {"sent": 0, "failed": 0} and (await store.settings_of(db_session)).started_at == NOW


async def test_my_day_stops_asking_about_a_meeting_the_rule_has_hidden(db_session):
    ae, _sdr, _company, deal = await scene(db_session)
    meeting_id = await meeting(db_session, deal)
    await meetings.scan_booked(db_session, NOW)
    assert [row.meeting_id for row in (await views.mine(db_session, ae, NOW)).briefs] == [meeting_id]

    state = await db_session.get(MeetingStateRecord, meeting_id)
    await work.ignore(db_session, meeting_id, ae.user_id, "one", NOW)
    assert (await views.mine(db_session, ae, NOW)).briefs == []
    state.notes_state, state.scheduled_at = MISSING, NOW - timedelta(days=1)
    await db_session.flush()
    assert (await views.mine(db_session, ae, NOW)).missing_notes == []


async def test_a_slot_only_held_on_the_calendar_asks_nobody_for_notes(db_session):
    ae, _, _, deal = await scene(db_session)
    meeting_id, state = await held_meeting(db_session, deal, title="Temp Blocker: Acme and Beacon")
    assert (await notes.check(db_session, FakeWorkspace(), NOW))["notes_asked"] == 0 and state.notes_state == "waiting"

    # One asked about before this rule stops being listed and its clock stops.
    state.notes_state = MISSING
    await db_session.flush()
    assert (await views.mine(db_session, ae, NOW)).missing_notes == []
    assert (ITEM_NOTES, str(meeting_id)) not in await ladder._open_items(db_session)

    await db_session.execute(text("UPDATE meetings SET title = 'Acme kickoff' WHERE id = :id"), {"id": meeting_id})
    await db_session.flush()
    assert [row.meeting_id for row in (await views.mine(db_session, ae, NOW)).missing_notes] == [meeting_id]
    assert (ITEM_NOTES, str(meeting_id)) in await ladder._open_items(db_session)


async def test_my_day_chases_the_deals_ae_and_only_briefs_someone_whos_its_sdr(db_session):
    ae, sdr, _, deal = await scene(db_session, stage="demo_done")
    upcoming = await meeting(db_session, deal)
    await meetings.scan_booked(db_session, NOW)
    _, state = await held_meeting(db_session, deal)
    state.notes_state = MISSING
    cycle = await db_session.get(DealStateRecord, deal.id)
    cycle.qualified_status = "pending"
    await db_session.flush()

    theirs, mine = await views.mine(db_session, sdr, NOW), await views.mine(db_session, ae, NOW)
    assert upcoming in [row.meeting_id for row in theirs.briefs]
    assert theirs.missing_notes == [] and theirs.decisions == [] and theirs.deals == []
    assert [row.deal_id for row in mine.missing_notes] == [deal.id] and [row.deal_id for row in mine.decisions] == [deal.id]


async def test_the_agent_sees_the_contacts_history_from_before_the_deal_and_on_other_deals(db_session):
    _ae, _sdr, company, deal = await scene(db_session)
    buyer = await make_prospect(db_session, company, email="dana@acme.example", first_name="Dana", last_name="Lee")
    await link_stakeholder(db_session, deal.id, buyer)
    stranger = await make_prospect(db_session, company, email="sam@acme.example", first_name="Sam", last_name="Roe")
    await add_activity(db_session, deal_id=None, contact_id=buyer, type="call", source="manual", content="Spoke about onboarding", created_at=NOW - timedelta(days=20))
    await add_activity(db_session, deal_id=None, contact_id=buyer, type="email", source="manual", email_from="sdr@beacon.li", email_to="dana@acme.example", content="First note", created_at=NOW - timedelta(days=30))
    await add_activity(db_session, deal_id=None, contact_id=buyer, type="call", source="manual", content="Too long ago", created_at=NOW - timedelta(days=120))
    await add_activity(db_session, deal_id=None, contact_id=stranger, type="call", source="manual", content="Not on this deal", created_at=NOW - timedelta(days=5))
    past = await _meeting_row(db_session, title="Booth chat", company_id=company, deal_id=None, scheduled_at=NOW - timedelta(days=40), status="completed", attendees=json.dumps([{"email": "dana@acme.example"}]), external_source="google_calendar")
    await meeting(db_session, deal)
    await meetings.scan_booked(db_session, NOW)
    data = json.loads((await payload.build(db_session, await run_of(db_session, BOOKED), NOW))["data"])
    told = {row["summary"] for row in data["activities"]}
    assert "Spoke about onboarding" in told and "Too long ago" not in told and "Not on this deal" not in told
    assert "First note" in {row["text"] for row in data["emails"]}
    assert str(past) in {row["id"] for row in data["meetings"]}


async def test_the_agent_is_told_times_and_who_is_who_plainly(db_session):
    ae, _sdr, company, deal = await scene(db_session)
    await make_prospect(db_session, company, first_name="Dana", last_name="Lee", email="dana@acme.example")  # the prospect on the invite and the mail
    deal.sdr_id = deal.assigned_to_id
    await _meeting_row(db_session, title="Acme and Beacon", company_id=deal.company_id, deal_id=deal.id, scheduled_at=NOW + timedelta(days=2), status="scheduled", attendees=json.dumps([{"email": "dana@acme.example"}]), external_source="google_calendar", time_zone="Asia/Kolkata", synced_by_user_id=ae.user_id)
    await meetings.scan_booked(db_session, NOW)
    data = json.loads((await payload.build(db_session, await run_of(db_session, BOOKED), NOW))["data"])
    me = next(item for item in data["beacon_team"] if item["name"] == ae.name)
    assert me["role_on_deal"] == "AE" and me["timezone"] == "Asia/Kolkata"
    assert data["deal"]["owner_timezone"] == "Asia/Kolkata"
    assert data["meetings"][0]["start"].endswith("Z")


async def test_someone_with_a_second_address_isnt_added_as_a_second_person(db_session):
    _ae, _sdr, company, deal = await scene(db_session)
    known = await make_prospect(db_session, company, email="d.lee@acme.example", first_name="Dana", last_name="Lee", linkedin_url="https://www.linkedin.com/in/dana-lee-1")
    await replies.add_attendees(db_session, deal, [{"email": "dana.lee@acme.example", "name": "Dana Lee", "linkedin_url": "https://linkedin.com/in/dana-lee-1"}], NOW)
    assert await db_session.scalar(select(func.count()).select_from(ProspectRecord).where(ProspectRecord.company_id == company, ProspectRecord.last_name == "Lee")) == 1
    links = (await db_session.scalars(select(DealContactRecord.contact_id).where(DealContactRecord.deal_id == deal.id))).all()
    assert known in links
