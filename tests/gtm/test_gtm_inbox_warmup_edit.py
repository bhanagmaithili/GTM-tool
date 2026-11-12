"""What an admin's edit of an inbox's warm-up date does to what it can send today, with and without a waiver (Settings > Inboxes).

The edit only writes the warm-up date and, between warming and active, the status. A waiver is never touched: the inbox sends from
the waiver or from 21 days after the warm-up date, whichever is earlier, and the ramp (week 1, week 2, then the cap) counts from there.
"""
from __future__ import annotations

from datetime import datetime, time, timedelta

import pytest

from gtm.modules.outreach import inbox_limits, inboxes
from gtm.modules.outreach.models import OutreachInboxRecord
from gtm.modules.outreach.schemas import InboxChange, InboxView
from gtm.modules.sequences import engine
from gtm.modules.sequences.vocabulary import outreach_settings
from gtm.platform.auth import Actor
from gtm.platform.errors import Unprocessable
from tests.gtm.test_gtm_outreach import admin_actor, make_inbox, rep_actor
from tests.gtm.test_gtm_outreach_sending import FakeGmail, moment, tick


async def limits_now(session) -> tuple[int, int, int]:
    """Week one, week two and the full cap, as this workspace has them set."""
    outreach = outreach_settings(await engine.settings(session))
    return int(outreach["ramp_week_1"]), int(outreach["ramp_week_2"]), int(outreach["inbox_cap"])


def naive(when: datetime) -> datetime:
    """The screen is given times marked as UTC; the rows hold them bare."""
    return when.replace(tzinfo=None)


async def skipped_inbox(session, rep: Actor, days_ago: int) -> OutreachInboxRecord:
    """Connected on an already warmed domain: warm-up skipped at the moment it was connected, as nearly every inbox in use is."""
    connected = moment() - timedelta(days=days_ago)
    inbox = await make_inbox(session, rep, "ada@trybeacon.co", started=connected, created=connected)
    inbox.warmup_waived_at = connected
    await session.flush()
    return inbox


async def move_date(session, admin: Actor, inbox: OutreachInboxRecord, days_ago: int, now: datetime | None = None) -> InboxView:
    """The admin picks a date on the inbox's card. What the screen is given back for that inbox."""
    now = now or moment()
    answer = await inboxes.change(session, admin, inbox.id, InboxChange(warmup_started_on=(now - timedelta(days=days_ago)).date()), now)
    return next(view for view in answer.inboxes if view.id == inbox.id)


async def test_an_older_warm_up_date_lifts_what_an_inbox_with_its_warm_up_skipped_sends_today(db_session):
    week_1, week_2, full = await limits_now(db_session)
    rep, admin = await rep_actor(db_session, inboxes=0), await admin_actor(db_session)
    inbox = await skipped_inbox(db_session, rep, days_ago=3)
    skipped_at = inbox.warmup_waived_at
    conf = outreach_settings(await engine.settings(db_session))
    assert inbox_limits.cap_today(inbox, conf, moment()) == week_1

    # Warm-up ended 9 days ago by the new date, before the skip: it's in its second week.
    view = await move_date(db_session, admin, inbox, days_ago=30)
    assert view.cap_today == week_2 and view.status == "active" and naive(view.can_send_from) < skipped_at

    # Old enough that both ramp weeks are behind it: the full cap, today.
    view = await move_date(db_session, admin, inbox, days_ago=60)
    assert view.cap_today == full and view.status == "active"
    # The skip itself is left as it was.
    assert inbox.warmup_waived_at == skipped_at and view.warmup_waived is True


async def test_a_warm_up_date_that_ends_after_the_skip_is_saved_and_changes_nothing_it_sends(db_session):
    week_1, _, _ = await limits_now(db_session)
    rep, admin = await rep_actor(db_session, inboxes=0), await admin_actor(db_session)
    inbox = await skipped_inbox(db_session, rep, days_ago=3)
    skipped_at = inbox.warmup_waived_at

    # 21 days from any of these dates is after the skip, so the skip still decides: same day it could send from, same place on the ramp.
    for days_ago in (20, 10, 0):
        view = await move_date(db_session, admin, inbox, days_ago=days_ago)
        assert view.warmup_started_at.date() == (moment() - timedelta(days=days_ago)).date()
        assert naive(view.can_send_from) == skipped_at and view.cap_today == week_1 and view.status == "active"
    assert inbox.warmup_waived_at == skipped_at


async def test_a_warming_inbox_sends_the_same_day_its_date_is_moved_21_days_back(db_session):
    week_1, _, full = await limits_now(db_session)
    rep, admin = await rep_actor(db_session, inboxes=0), await admin_actor(db_session)
    inbox = await make_inbox(db_session, rep, "ada@trybeacon.co", status="warming", started=moment(), created=moment())

    # Still inside its 21 days: saved, and it stays warming with nothing to send.
    view = await move_date(db_session, admin, inbox, days_ago=10)
    assert view.status == "warming" and view.cap_today == 0

    # Nothing else has to run for it to start: the edit itself turns it on, at the first week of the ramp.
    view = await move_date(db_session, admin, inbox, days_ago=21)
    assert view.status == "active" and view.cap_today == week_1 and inbox.warmup_waived_at is None

    view = await move_date(db_session, admin, inbox, days_ago=60)
    assert view.status == "active" and view.cap_today == full


async def test_a_later_date_stops_an_inbox_that_was_never_skipped_until_its_21_days_are_up(db_session):
    week_1, _, full = await limits_now(db_session)
    rep, admin = await rep_actor(db_session, inboxes=0), await admin_actor(db_session)
    inbox = await make_inbox(db_session, rep, "ada@trybeacon.co")
    conf = outreach_settings(await engine.settings(db_session))
    assert inbox_limits.cap_today(inbox, conf, moment()) == full

    view = await move_date(db_session, admin, inbox, days_ago=5)
    assert view.status == "warming" and view.cap_today == 0 and naive(view.can_send_from) > moment()

    # The sender's own minute turns it back on once the 21 days are up, and it climbs the ramp again from there.
    await tick(db_session, FakeGmail(), moment(days=15))
    await db_session.refresh(inbox)
    assert inbox.status == "warming"
    await tick(db_session, FakeGmail(), moment(days=17))
    await db_session.refresh(inbox)
    assert inbox.status == "active" and inbox_limits.cap_today(inbox, conf, moment(days=17)) == week_1


async def test_a_date_in_the_future_is_refused_and_nothing_about_the_inbox_changes(db_session):
    _, _, full = await limits_now(db_session)
    rep, admin = await rep_actor(db_session, inboxes=0), await admin_actor(db_session)
    inbox = await make_inbox(db_session, rep, "ada@trybeacon.co")
    started = inbox.warmup_started_at

    # Two days on hasn't started anywhere on earth. (Tomorrow by UTC has, east of here, so the server takes it and the screen's date field holds an admin to their own today.)
    with pytest.raises(Unprocessable, match="future"):
        await move_date(db_session, admin, inbox, days_ago=-2)
    await db_session.refresh(inbox)
    conf = outreach_settings(await engine.settings(db_session))
    assert inbox.warmup_started_at == started and inbox.status == "active" and inbox_limits.cap_today(inbox, conf, moment()) == full


async def test_a_new_date_never_lifts_a_pause(db_session):
    rep, admin = await rep_actor(db_session, inboxes=0), await admin_actor(db_session)
    inbox = await make_inbox(db_session, rep, "ada@trybeacon.co", status="paused")
    inbox.paused_reason = "Too many bounces this week."
    await db_session.flush()

    view = await move_date(db_session, admin, inbox, days_ago=60)
    assert view.status == "paused" and view.cap_today == 0 and view.paused_reason == "Too many bounces this week."


def india_clock(hour: int, minute: int) -> tuple[datetime, datetime]:
    """The UTC instant when it's that time in India (UTC+5:30) on a day soon, and that Indian day's midnight."""
    india_day = datetime.combine(moment().date(), time(0))
    return india_day + timedelta(hours=hour, minutes=minute) - timedelta(hours=5, minutes=30), india_day


@pytest.mark.parametrize("hour,minute", [(0, 30), (2, 0), (5, 29)])
async def test_an_admin_in_india_before_half_past_five_can_pick_their_own_today_and_not_their_tomorrow(db_session, hour, minute):
    now, india_day = india_clock(hour, minute)
    assert now.date() < india_day.date()  # It's still yesterday in UTC.
    rep, admin = await rep_actor(db_session, inboxes=0), await admin_actor(db_session)
    inbox = await make_inbox(db_session, rep, "ada@trybeacon.co", status="warming", started=now, created=now)

    with pytest.raises(Unprocessable, match="future"):
        await inboxes.change(db_session, admin, inbox.id, InboxChange(warmup_started_on=(india_day + timedelta(days=1)).date()), now)
    answer = await inboxes.change(db_session, admin, inbox.id, InboxChange(warmup_started_on=india_day.date()), now)
    view = next(item for item in answer.inboxes if item.id == inbox.id)
    # Nothing odd about a day UTC hasn't reached: it warms for 21 days from it.
    assert inbox.warmup_started_at == india_day and view.status == "warming" and view.cap_today == 0 and naive(view.can_send_from) == india_day + timedelta(days=21)


async def test_a_day_utc_hasnt_reached_stops_an_inbox_never_skipped_and_leaves_a_skipped_one_as_it_was(db_session):
    week_1, _, _ = await limits_now(db_session)
    now, india_day = india_clock(2, 0)
    rep, admin = await rep_actor(db_session, inboxes=0), await admin_actor(db_session)
    plain = await make_inbox(db_session, rep, "plain@trybeacon.co")
    skipped = await make_inbox(db_session, rep, "skipped@trybeacon.co", started=now - timedelta(days=3), created=now - timedelta(days=3))
    skipped.warmup_waived_at = now - timedelta(days=3)
    await db_session.flush()

    for inbox in (plain, skipped):
        answer = await inboxes.change(db_session, admin, inbox.id, InboxChange(warmup_started_on=india_day.date()), now)
    views = {view.id: view for view in answer.inboxes}
    assert views[plain.id].status == "warming" and views[plain.id].cap_today == 0
    assert views[skipped.id].status == "active" and views[skipped.id].cap_today == week_1 and naive(views[skipped.id].can_send_from) == skipped.warmup_waived_at
