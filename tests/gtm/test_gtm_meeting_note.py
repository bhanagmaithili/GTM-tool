"""A campaign card notes a meeting booked with someone else at the account, or one they just missed. It never pauses anything."""
from __future__ import annotations

from datetime import timedelta

from sqlalchemy import select

from gtm.modules.outreach import page
from gtm.modules.outreach.models import OutreachDraftRecord
from gtm.modules.sequences.models import EnrollmentRecord
from gtm.platform.types import utc_now_naive
from tests.gtm.factories import insert_row
from tests.gtm.test_gtm_outreach import company_for, enrolled, person, rep_actor, sequence_with
from tests.gtm.test_gtm_outreach_sending import new_step


async def _scene(session):
    rep = await rep_actor(session)
    account = await company_for(session, rep, name="Kyriba")
    dana = await person(session, rep, account, "Dana", email="dana@kyriba.example")
    await enrolled(session, rep, await sequence_with(session, rep, [new_step()]), dana)
    return rep, account, dana


async def _meeting(session, account, at, status="scheduled", *people):
    attendees = [{"email": "ada@beacon.li", "name": "Ada Rep", "role": "organizer"}, *({"email": email, "name": name} for name, email in people)]
    await insert_row(session, "meetings", title="Intro", company_id=account, scheduled_at=at, status=status, is_internal=False, attendees=attendees, manually_linked=False)


async def _note(session, rep, dana):
    built = await page.build(session, rep, None, "UTC", utc_now_naive())
    cards = [card for group in (built.due_today, built.overdue, built.upcoming, built.approved, built.needs_you) for card in group if card.contact.id == dana]
    assert cards
    return cards[0].meeting_note


async def test_another_persons_booked_meeting_shows_on_the_card_the_soonest_first(db_session):
    rep, account, dana = await _scene(db_session)
    now = utc_now_naive()
    await _meeting(db_session, account, now + timedelta(days=5), "scheduled", ("Raj Patel", "raj@kyriba.example"))
    await _meeting(db_session, account, now + timedelta(days=2), "scheduled", ("Mia Chen", "mia@kyriba.example"))
    note = await _note(db_session, rep, dana)
    assert (note.kind, note.account, note.with_name, note.more) == ("booked", "Kyriba", "Mia Chen", 1)
    assert abs(note.at.replace(tzinfo=None) - (now + timedelta(days=2))) < timedelta(seconds=1)


async def test_no_note_for_their_own_meeting_or_one_already_held(db_session):
    rep, account, dana = await _scene(db_session)
    now = utc_now_naive()
    await _meeting(db_session, account, now + timedelta(days=1), "scheduled", ("Dana Lee", "DANA@kyriba.example"))
    await _meeting(db_session, account, now - timedelta(days=1), "completed", ("Mia Chen", "mia@kyriba.example"))
    await _meeting(db_session, account, now + timedelta(days=3), "scheduled")  # Only our side on it: nobody there to name.
    assert await _note(db_session, rep, dana) is None


async def test_a_recent_no_show_or_cancellation_shows_and_an_older_one_doesnt(db_session):
    rep, account, dana = await _scene(db_session)
    now = utc_now_naive()
    await _meeting(db_session, account, now - timedelta(days=10), "cancelled", ("Old Timer", "old@kyriba.example"))
    assert await _note(db_session, rep, dana) is None
    await _meeting(db_session, account, now - timedelta(days=2), "no_show", ("Mia Chen", "mia@kyriba.example"))
    note = await _note(db_session, rep, dana)
    assert (note.kind, note.with_name, note.more) == ("no_show", "Mia Chen", 0)


async def test_the_note_pauses_nothing(db_session):
    rep, account, dana = await _scene(db_session)
    await _meeting(db_session, account, utc_now_naive() + timedelta(days=1), "scheduled", ("Mia Chen", "mia@kyriba.example"))
    before = await db_session.scalar(select(OutreachDraftRecord.status).where(OutreachDraftRecord.contact_id == dana))
    assert (await _note(db_session, rep, dana)).kind == "booked"
    assert await db_session.scalar(select(EnrollmentRecord.status).where(EnrollmentRecord.contact_id == dana)) == "active"
    assert await db_session.scalar(select(OutreachDraftRecord.status).where(OutreachDraftRecord.contact_id == dana)) == before
