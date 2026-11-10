"""A waiting draft on a deal the pass cannot see, or a deleted one, got a reminder and had it resolved in the same pass, every tick (about 14,000 rows a day)."""
from __future__ import annotations

from datetime import datetime, timedelta

from sqlalchemy import func, select, text

from gtm.modules.dealcycle import intake, ladder
from gtm.modules.dealcycle.models import ReminderRecord
from tests.gtm.test_gtm_deal_cycle import _email, scene

START = datetime(2026, 11, 2, 16, 0)   # a Monday


async def _waiting_draft(db_session, deal, now=START):
    draft = await intake.save_draft(db_session, None, deal, {"prompt_key": "deal.intro_email", "to": ["dana@acme.example"], "subject": "Hi", "body": "Hello"}, now)
    await _email(db_session, deal, 2, now=now)
    await _email(db_session, deal, 1, ours=True, now=now)
    return draft


async def _passes(db_session, times: int, start=START) -> int:
    """The tick's ladder steps, repeated; the rows ever made."""
    for minute in range(times):
        await ladder.sync(db_session, start + timedelta(days=3, minutes=minute))
        await ladder.fire(db_session, start + timedelta(days=3, minutes=minute))
    return await db_session.scalar(select(func.count()).select_from(ReminderRecord))


async def test_a_draft_on_a_partner_deal_makes_no_reminder_however_often_the_pass_runs(db_session):
    _, _, _, deal = await scene(db_session)
    await _waiting_draft(db_session, deal)
    await db_session.execute(text("UPDATE deals SET workspace = 'partner' WHERE id = :d"), {"d": deal.id})
    await db_session.commit()
    assert await _passes(db_session, 5) == 0


async def test_a_draft_on_a_deleted_sales_deal_makes_no_reminder_either(db_session):
    _, _, _, deal = await scene(db_session)
    await _waiting_draft(db_session, deal)
    await db_session.execute(text("UPDATE deals SET deleted_at = now() WHERE id = :d"), {"d": deal.id})
    await db_session.commit()
    assert await _passes(db_session, 5) == 0


async def test_a_live_sales_deals_draft_still_gets_one_reminder_and_its_nudge(db_session):
    ae, _, _, deal = await scene(db_session)
    await _waiting_draft(db_session, deal)
    await db_session.commit()
    assert await _passes(db_session, 5) == 1   # one row, however many passes
    bells = (await db_session.execute(text("SELECT count(*) FROM notifications WHERE user_id = :id AND type = 'deal_cycle_reminder'"), {"id": ae.user_id})).scalar()
    assert bells == 1


async def test_an_open_reminder_on_a_deal_that_is_deleted_later_resolves_once_with_its_reason(db_session):
    _, _, _, deal = await scene(db_session)
    await _waiting_draft(db_session, deal)
    await ladder.sync(db_session, START)
    assert await db_session.scalar(select(func.count()).select_from(ReminderRecord).where(ReminderRecord.resolved_at.is_(None))) == 1
    await db_session.execute(text("UPDATE deals SET deleted_at = now() WHERE id = :d"), {"d": deal.id})
    await db_session.commit()
    assert await _passes(db_session, 5) == 1   # still the one row: it is not made again
    row = await db_session.scalar(select(ReminderRecord))
    assert row.resolved_at is not None and row.resolved_reason == ladder.GONE
