"""Ignore or snooze a Deal cycle card (Rakesh, 10 Nov 2026): Ignore asks why and takes it off for good; Snooze takes it off to a day, with an optional remark."""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta

import pytest
from sqlalchemy import func, select, text

from gtm.modules.dealcycle import intake, ladder, set_aside, views
from gtm.modules.dealcycle.models import DealDraftRecord, ReminderRecord
from gtm.modules.dealcycle.vocabulary import DRAFT, SKIPPED
from gtm.platform.errors import Unprocessable
from tests.gtm.test_gtm_deal_cycle import NOW, _email, scene


async def _draft(session, deal, sender) -> DealDraftRecord:
    row = DealDraftRecord(
        id=uuid.uuid4(), deal_id=deal.id, prompt_key="deal.mom", channel="email", sender_id=sender, to_emails=["dana@acme.example"], cc_emails=[], subject="Thanks", body="Hi Dana,\n\nThanks.\n\nBest,\nAda",
        status=DRAFT, attachments=[], ae_checklist=[], flags=[], created_at=NOW, updated_at=NOW,
    )  # fmt: skip
    session.add(row)
    await session.commit()
    return row


async def _ids(session, actor, now) -> set[uuid.UUID]:
    return {card.id for card in (await views.page(session, actor, rep_id=None, now=now)).cards}


async def test_ignore_needs_a_reason_and_takes_the_card_off_for_good(db_session):
    ae, _, _, deal = await scene(db_session)
    row = await _draft(db_session, deal, ae.user_id)
    with pytest.raises(Unprocessable, match="why"):
        await set_aside.ignore_draft(db_session, ae, row.id, set_aside.IgnoreBody(reason="   "), NOW)
    await set_aside.ignore_draft(db_session, ae, row.id, set_aside.IgnoreBody(reason=" Deal is dead "), NOW)
    await db_session.refresh(row)
    assert (row.status, row.ignore_reason, row.ignored_by_id) == (SKIPPED, "Deal is dead", ae.user_id)
    assert row.id not in await _ids(db_session, ae, NOW + timedelta(days=30))
    assert await views.count_for(db_session, ae, NOW) == (0, 0)


async def test_snooze_hides_the_card_until_the_day_then_it_is_back(db_session):
    ae, _, _, deal = await scene(db_session)
    row = await _draft(db_session, deal, ae.user_id)
    assert await views.count_for(db_session, ae, NOW) == (1, 0)
    until = NOW + timedelta(days=3)
    await set_aside.snooze_draft(db_session, ae, row.id, set_aside.SnoozeBody(until=until, note=" after their board "), NOW)
    await db_session.refresh(row)
    assert (row.status, row.snoozed_until, row.snooze_note) == (DRAFT, until, "after their board")
    assert row.id not in await _ids(db_session, ae, NOW + timedelta(days=1))
    assert await views.count_for(db_session, ae, NOW + timedelta(days=1)) == (0, 0)
    assert row.id in await _ids(db_session, ae, until + timedelta(minutes=1))
    assert await views.count_for(db_session, ae, until + timedelta(minutes=1)) == (1, 0)


async def test_snooze_needs_a_day_in_the_future_and_the_remark_is_optional(db_session):
    ae, _, _, deal = await scene(db_session)
    row = await _draft(db_session, deal, ae.user_id)
    with pytest.raises(Unprocessable, match="future"):
        await set_aside.snooze_draft(db_session, ae, row.id, set_aside.SnoozeBody(until=NOW - timedelta(days=1)), NOW)
    await set_aside.snooze_draft(db_session, ae, row.id, set_aside.SnoozeBody(until=NOW + timedelta(days=1)), NOW)
    await db_session.refresh(row)
    assert row.snooze_note is None


# The reminder ladder (CRM Agent, 10 Nov 2026): a snoozed or ignored card must not bring back the churn cleaned up in rev 426.
START = datetime(2026, 11, 2, 16, 0)  # a Monday


async def _waiting(session, deal):
    row = await intake.save_draft(session, None, deal, {"prompt_key": "deal.mom", "to": ["dana@acme.example"], "subject": "Hi", "body": "Hello"}, START)
    await _email(session, deal, 2, now=START)
    await _email(session, deal, 1, ours=True, now=START)
    await session.commit()
    return row


async def _rows(session, only_open=False) -> int:
    query = select(func.count()).select_from(ReminderRecord)
    return await session.scalar(query.where(ReminderRecord.resolved_at.is_(None)) if only_open else query)


async def _bells(session, user) -> int:
    return (await session.execute(text("SELECT count(*) FROM notifications WHERE user_id = :id AND type = 'deal_cycle_reminder'"), {"id": user})).scalar()


async def test_a_snoozed_card_gets_no_reminder_while_it_sleeps_and_one_after_it_wakes(db_session):
    ae, _, _, deal = await scene(db_session)
    row = await _waiting(db_session, deal)
    wake = START + timedelta(days=10)
    await set_aside.snooze_draft(db_session, ae, row.id, set_aside.SnoozeBody(until=wake), START)
    for minute in range(5):  # Days after it went in: it would have fired by now, awake.
        await ladder.sync(db_session, START + timedelta(days=4, minutes=minute))
        await ladder.fire(db_session, START + timedelta(days=4, minutes=minute))
    assert await _rows(db_session) == 0 and await _bells(db_session, ae.user_id) == 0
    await ladder.sync(db_session, wake)  # The day it wakes: a fresh clock, nothing due yet.
    await ladder.fire(db_session, wake)
    assert await _rows(db_session, only_open=True) == 1 and await _bells(db_session, ae.user_id) == 0
    for minute in range(5):  # A day on: the first step, once, however often the pass runs.
        await ladder.sync(db_session, wake + timedelta(days=2, minutes=minute))
        await ladder.fire(db_session, wake + timedelta(days=2, minutes=minute))
    assert await _rows(db_session) == 1 and await _bells(db_session, ae.user_id) == 1


async def test_snoozing_a_card_that_already_has_a_reminder_closes_it_and_nothing_fires_until_it_wakes(db_session):
    ae, _, _, deal = await scene(db_session)
    row = await _waiting(db_session, deal)
    await ladder.sync(db_session, START)
    assert await _rows(db_session, only_open=True) == 1
    wake = START + timedelta(days=10)
    await set_aside.snooze_draft(db_session, ae, row.id, set_aside.SnoozeBody(until=wake), START)
    await ladder.sync(db_session, START + timedelta(days=1))
    await ladder.fire(db_session, START + timedelta(days=6))
    assert await _rows(db_session, only_open=True) == 0 and await _bells(db_session, ae.user_id) == 0


async def test_an_ignored_card_has_no_reminder_and_a_later_run_does_not_bring_it_back(db_session):
    ae, _, _, deal = await scene(db_session)
    row = await _waiting(db_session, deal)
    await ladder.sync(db_session, START)
    await set_aside.ignore_draft(db_session, ae, row.id, set_aside.IgnoreBody(reason="Not a real deal"), START)
    for minute in range(5):
        await ladder.sync(db_session, START + timedelta(days=4, minutes=minute))
        await ladder.fire(db_session, START + timedelta(days=4, minutes=minute))
    assert await _rows(db_session, only_open=True) == 0 and await _bells(db_session, ae.user_id) == 0
    again = await intake.save_draft(db_session, None, deal, {"prompt_key": "deal.mom", "to": ["dana@acme.example"], "subject": "Hi", "body": "Hello again"}, START + timedelta(days=5))
    assert again is None
    assert await db_session.scalar(select(func.count()).select_from(DealDraftRecord).where(DealDraftRecord.deal_id == deal.id, DealDraftRecord.status == DRAFT)) == 0
