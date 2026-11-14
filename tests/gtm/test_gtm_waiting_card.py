"""The card about people who haven't started (Rakesh, 14 Nov 2026): End campaign and Keep waiting by the rep's own click, a start date is Upcoming and says why, nothing ends by itself."""
from __future__ import annotations

from datetime import timedelta

import pytest
from sqlalchemy import select

from gtm.modules.accounts import not_a_fit
from gtm.modules.accounts.models import AccountRecord
from gtm.modules.outreach import page, waiting, waiting_actions
from gtm.modules.outreach.waiting_actions import WaitingItem, WaitingItems
from gtm.modules.sequences import enroll
from gtm.modules.sequences.manage import _store
from gtm.modules.sequences.models import EnrollmentRecord
from gtm.modules.sequences.schemas import EnrollIn
from gtm.platform.errors import Unprocessable
from tests.gtm.test_gtm_outreach import company_for, email_step, now, person, rep_actor, sequence_with

pytestmark = pytest.mark.asyncio


async def _queue(session, rep, count: int = 5):
    """A rep whose inboxes hold 2 a day: the rest of `count` are queued, waiting for room."""
    await _store(session, rep, {"outreach": {"inboxes_per_rep": 1, "inbox_cap": 2}})
    sequence = await sequence_with(session, rep, [email_step()])
    company = await company_for(session, rep)
    people = [await person(session, rep, company, name) for name in ("One", "Two", "Three", "Four", "Five", "Six", "Seven")[:count]]
    await enroll.enroll(session, rep, sequence, EnrollIn(prospect_ids=people))
    return list((await session.scalars(select(EnrollmentRecord).where(EnrollmentRecord.status == "queued").order_by(EnrollmentRecord.id))).all()), company


def _item(held) -> WaitingItem:
    return WaitingItem(enrollment_id=held.enrollment_id, key=held.key)


async def test_a_nurture_start_says_why_and_an_old_one_is_a_plain_date(db_session):
    rep = await rep_actor(db_session, inboxes=1)
    queued, _ = await _queue(db_session, rep)
    chosen = now() - timedelta(days=1)
    queued[0].start_reason, queued[0].enrolled_at, queued[0].start_after = "nurture", chosen, chosen + timedelta(days=90)
    queued[0].enrolled_by = rep.user_id
    queued[1].start_after = now() + timedelta(days=10)  # made before the reason existed
    await db_session.flush()
    shown = await page.build(db_session, rep, None, None, now())
    notes = {one.enrollment_id: one.note for one in shown.starting_later}
    assert notes[queued[0].id] == f"Their campaign finished with no reply and you chose Nurture on {chosen:%d %b}. It starts again on {chosen + timedelta(days=90):%d %b}, 90 days later."
    assert notes[queued[1].id] == f"Starts on {now() + timedelta(days=10):%d %b}."
    assert shown.waiting_held == [] and shown.waiting_for_room == len(queued) - 2


async def test_a_not_a_fit_stays_in_the_card_with_its_kind_and_a_start_date_does_not_hide_it(db_session):
    rep = await rep_actor(db_session, inboxes=1)
    queued, company = await _queue(db_session, rep)
    await not_a_fit.mark(db_session, await db_session.get(AccountRecord, company), "Too small", rep.user_id, now())
    queued[0].start_after = now() + timedelta(days=5)
    await db_session.flush()
    shown = await page.build(db_session, rep, None, None, now())
    assert {one.kind for one in shown.waiting_held} == {"not_a_fit"} and queued[0].id in {one.enrollment_id for one in shown.waiting_held}
    assert shown.starting_later == []


async def test_end_campaign_ends_only_what_still_reads_as_shown_and_only_the_reps_own(db_session):
    rep, other = await rep_actor(db_session, inboxes=1), await rep_actor(db_session, inboxes=1)
    queued, company = await _queue(db_session, rep)
    await not_a_fit.mark(db_session, await db_session.get(AccountRecord, company), "Too small", rep.user_id, now())
    await db_session.flush()
    held = (await page.build(db_session, rep, None, None, now())).waiting_held
    assert len(held) == len(queued)
    stale = WaitingItem(enrollment_id=held[0].enrollment_id, key="not_a_fit:0000000000000000")
    result = await waiting_actions.end(db_session, rep, WaitingItems(items=[stale, *[_item(one) for one in held[1:]]]), now())
    assert (result.done, result.skipped) == (len(held) - 1, 1)
    statuses = {row.id: row.status for row in (await db_session.scalars(select(EnrollmentRecord))).all()}
    assert statuses[held[0].enrollment_id] == "queued" and all(statuses[one.enrollment_id] == "removed" for one in held[1:])
    elsewhere = await waiting_actions.end(db_session, other, WaitingItems(items=[_item(held[0])]), now())  # not their person
    assert (elsewhere.done, elsewhere.skipped) == (0, 1)
    with pytest.raises(Unprocessable):
        await waiting_actions.end(db_session, rep, WaitingItems(items=[_item(held[0]), _item(held[0])]), now())


async def test_keep_waiting_hides_a_line_until_its_reason_changes(db_session):
    rep = await rep_actor(db_session, inboxes=1)
    queued, _ = await _queue(db_session, rep)
    queued[0].start_after = now() + timedelta(days=3)
    await db_session.flush()
    first = (await page.build(db_session, rep, None, None, now())).starting_later
    assert [one.enrollment_id for one in first] == [queued[0].id]
    assert (await waiting_actions.keep(db_session, rep, WaitingItems(items=[_item_later(first[0])]), now())).done == 1
    hidden = await page.build(db_session, rep, None, None, now())
    assert hidden.starting_later == [] and hidden.waiting_for_room == len(queued) - 1  # not room either
    queued[0].start_after = now() + timedelta(days=20)  # the reason reads differently now
    await db_session.flush()
    back = (await page.build(db_session, rep, None, None, now())).starting_later
    assert [one.enrollment_id for one in back] == [queued[0].id]


def _item_later(one) -> WaitingItem:
    return WaitingItem(enrollment_id=one.enrollment_id, key=one.key)


async def test_nothing_ends_by_itself_building_the_page_changes_no_enrollment(db_session):
    rep = await rep_actor(db_session, inboxes=1)
    queued, company = await _queue(db_session, rep)
    await not_a_fit.mark(db_session, await db_session.get(AccountRecord, company), "Too small", rep.user_id, now())
    await db_session.flush()
    await page.build(db_session, rep, None, None, now())
    assert {row.status for row in (await db_session.scalars(select(EnrollmentRecord).where(EnrollmentRecord.id.in_([q.id for q in queued])))).all()} == {"queued"}


async def test_the_words_for_someone_else_reading_a_nurture_start_do_not_say_you():
    chosen = now()
    assert waiting.start_words(chosen + timedelta(days=90), "nurture", chosen, you=False).startswith("Their campaign finished with no reply and Nurture was chosen on")
    assert waiting.start_words(chosen + timedelta(days=4), None, None) == f"Starts on {chosen + timedelta(days=4):%d %b}."


async def test_neither_end_nor_keep_works_while_viewing_as_someone_else(db_session):
    import uuid
    from dataclasses import replace

    rep = await rep_actor(db_session, inboxes=1)
    queued, company = await _queue(db_session, rep)
    await not_a_fit.mark(db_session, await db_session.get(AccountRecord, company), "Too small", rep.user_id, now())
    await db_session.flush()
    held = (await page.build(db_session, rep, None, None, now())).waiting_held
    viewing = replace(rep, impersonated_by=uuid.uuid4())
    for action in (waiting_actions.end, waiting_actions.keep):
        with pytest.raises(Unprocessable, match="viewing as someone else"):
            await action(db_session, viewing, WaitingItems(items=[_item(held[0])]), now())
    assert {row.status for row in (await db_session.scalars(select(EnrollmentRecord).where(EnrollmentRecord.id.in_([q.id for q in queued])))).all()} == {"queued"}
