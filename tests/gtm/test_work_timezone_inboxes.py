"""A rep's work time zone also moves the day their inboxes' send counts roll over, and the day of the overdue reminder (R3 follow-up, 14 Nov)."""
from __future__ import annotations

from datetime import date, datetime, timedelta

from sqlalchemy import text

from gtm.modules.outreach import inbox_limits as limits
from gtm.modules.outreach import inboxes, overdue_reminder
from gtm.modules.outreach.models import OutreachInboxRecord
from gtm.modules.sequences import engine
from tests.gtm.test_gtm_outreach import make_inbox, rep_actor
from tests.gtm.test_gtm_outreach_followup_room import open_titles, reminders, scene, step
from tests.gtm.test_gtm_outreach_sending import (  # noqa: F401  (fixtures)
    FakeGmail, approved, fresh, gmail, inboxes_of, moment, reachable, scene as send_scene, tick, workspace_in_utc,
)

CHICAGO, KOLKATA, KIRITIMATI, LOS_ANGELES = "America/Chicago", "Asia/Kolkata", "Pacific/Kiritimati", "America/Los_Angeles"
CONF = {"workspace_timezone": CHICAGO}
# 19:00 UTC on 7 Jan: 13:00 in Chicago (7 Jan), 00:30 in Kolkata (8 Jan), 11:00 in Los Angeles (7 Jan).
EVENING = datetime(2030, 1, 7, 19, 0)
JAN7, JAN8 = date(2030, 1, 7), date(2030, 1, 8)


async def set_zone(session, rep, name: str | None) -> None:
    await session.execute(text("UPDATE users SET work_timezone = :name WHERE id = :id"), {"name": name, "id": rep.user_id})


async def counted(session, rep, email: str, sent: int = 3, manual: int = 1, on: date = JAN7) -> OutreachInboxRecord:
    inbox = await make_inbox(session, rep, email)
    inbox.sent_today, inbox.sent_today_manual, inbox.counted_on = sent, manual, on
    await session.flush()
    return inbox


async def test_the_counter_rolls_at_the_reps_midnight_not_the_workspaces(db_session):
    rep = await rep_actor(db_session, inboxes=0)
    inbox = await counted(db_session, rep, "kay@trybeacon.co")
    await set_zone(db_session, rep, KOLKATA)
    days = await limits.days_for(db_session, CONF, EVENING, [rep.user_id])

    assert days.of(inbox) == JAN8 and limits.today_of(CONF, EVENING) == JAN7  # Kolkata is on the 8th while Chicago is still on the 7th
    assert limits.sent_on(inbox, days) == (0, 0)  # the 7th's count no longer shows
    assert limits.sent_on(inbox, limits.today_of(CONF, EVENING)) == (3, 1)  # the workspace's day would still carry it
    limits.roll(inbox, days)
    assert (inbox.sent_today, inbox.sent_today_manual, inbox.counted_on) == (0, 0, JAN8)


async def test_a_rep_with_no_zone_counts_by_the_workspaces_day_exactly_as_before(db_session):
    rep = await rep_actor(db_session, inboxes=0)
    inbox = await counted(db_session, rep, "una@trybeacon.co")
    days = await limits.days_for(db_session, CONF, EVENING, [rep.user_id])
    assert days.of(inbox) == JAN7 == limits.today_of(CONF, EVENING)
    assert limits.sent_on(inbox, days) == limits.sent_on(inbox, JAN7) == (3, 1)
    limits.roll(inbox, days)
    assert (inbox.sent_today, inbox.sent_today_manual, inbox.counted_on) == (3, 1, JAN7)
    limits.roll(inbox, EVENING.date() + timedelta(days=1))  # a plain date still works for older callers
    assert (inbox.sent_today, inbox.counted_on) == (0, JAN8)


async def test_two_inboxes_of_two_reps_in_two_zones_each_count_their_own_day(db_session):
    kay, lou = await rep_actor(db_session, inboxes=0), await rep_actor(db_session, inboxes=0)
    a, b = await counted(db_session, kay, "kay@trybeacon.co"), await counted(db_session, lou, "lou@trybeacon.co")
    await set_zone(db_session, kay, KOLKATA)
    await set_zone(db_session, lou, LOS_ANGELES)
    days = await limits.days_for(db_session, CONF, EVENING, [kay.user_id, lou.user_id])
    assert (days.of(a), days.of(b)) == (JAN8, JAN7)
    assert limits.sent_on(a, days) == (0, 0) and limits.sent_on(b, days) == (3, 1)
    assert limits.room(a, {"inbox_cap": 10, "ramp_week_1": 10, "ramp_week_2": 10}, EVENING, days) == 10
    assert limits.room(b, {"inbox_cap": 10, "ramp_week_1": 10, "ramp_week_2": 10}, EVENING, days) == 6
    assert days.tomorrow_starts(EVENING, kay.user_id) == datetime(2030, 1, 8, 18, 30) and days.tomorrow_starts(EVENING, lou.user_id) == datetime(2030, 1, 8, 8, 0)


async def test_the_shared_mailbox_cap_counts_the_aliases_on_the_owners_day(db_session):
    rep = await rep_actor(db_session, inboxes=0)
    main = await make_inbox(db_session, rep, "main@trybeacon.co")
    aliases = []
    for number in range(2):
        alias = await counted(db_session, rep, f"alias{number}@trybeacon.co", sent=2, manual=0)
        alias.kind, alias.send_via_inbox_id = "alias", main.id
        aliases.append(alias)
    await db_session.flush()
    everyone = [main, *aliases]
    outreach = {"inbox_cap": 10, "ramp_week_1": 10, "ramp_week_2": 10, "alias_mailbox_cap": 6}
    before = await limits.days_for(db_session, CONF, EVENING, [rep.user_id])
    assert limits.mailbox_used(everyone, main.id, before) == 4 and limits.room_with_mailbox(aliases[0], everyone, outreach, EVENING, before) == 2

    await set_zone(db_session, rep, KOLKATA)  # their 8th began: the 7th's count of the aliases is no longer today's
    after = await limits.days_for(db_session, CONF, EVENING, [rep.user_id])
    assert limits.mailbox_used(everyone, main.id, after) == 0 and limits.room_with_mailbox(aliases[0], everyone, outreach, EVENING, after) == 6
    assert limits.shared_cap(aliases[0], everyone, outreach, EVENING) == 6  # the cap itself has no day in it


async def test_changing_zone_mid_day_allows_at_most_one_extra_window_and_loses_none(db_session):
    rep = await rep_actor(db_session, inboxes=0)
    inbox = await counted(db_session, rep, "kay@trybeacon.co", sent=5, manual=0)
    morning = datetime(2030, 1, 7, 10, 0)  # Chicago 04:00 on the 7th
    limits.roll(inbox, await limits.days_for(db_session, CONF, morning, [rep.user_id]))
    assert inbox.sent_today == 5  # same day: kept
    await set_zone(db_session, rep, KOLKATA)  # Kolkata is already on the 7th at 15:30 and stays there until 18:30 UTC
    same = await limits.days_for(db_session, CONF, morning, [rep.user_id])
    limits.roll(inbox, same)
    assert inbox.sent_today == 5 and inbox.counted_on == JAN7
    later = await limits.days_for(db_session, CONF, EVENING, [rep.user_id])  # past Kolkata's midnight
    limits.roll(inbox, later)
    assert (inbox.sent_today, inbox.counted_on) == (0, JAN8)
    inbox.sent_today = 2
    limits.roll(inbox, later)  # rolling again the same local day never clears it a second time
    assert inbox.sent_today == 2
    await set_zone(db_session, rep, LOS_ANGELES)  # back to the 7th: one more fresh window, then it holds
    back = await limits.days_for(db_session, CONF, EVENING, [rep.user_id])
    limits.roll(inbox, back)
    assert (inbox.sent_today, inbox.counted_on) == (0, JAN7)
    inbox.sent_today = 4
    limits.roll(inbox, back)
    assert inbox.sent_today == 4


async def test_the_inbox_list_shows_each_reps_count_on_their_own_day(db_session):
    rep = await rep_actor(db_session, inboxes=0)
    await counted(db_session, rep, "kay@trybeacon.co")
    assert (await inboxes.overview(db_session, rep, EVENING)).inboxes[0].sent_today == 3
    await set_zone(db_session, rep, KOLKATA)
    assert (await inboxes.overview(db_session, rep, EVENING)).inboxes[0].sent_today == 0


async def test_the_sender_counts_by_the_reps_day_and_an_unset_rep_is_unchanged(db_session, gmail):  # noqa: F811
    # 14:00 UTC on a Tuesday is already Wednesday at Kiritimati (UTC+14). Each inbox has sent its one for Tuesday.
    day = moment().date()
    sent_for = {}
    for name, zone in (("far", KIRITIMATI), ("plain", None)):
        rep, contact, _ = await send_scene(db_session, first=name.title())
        await set_zone(db_session, rep, zone)
        sent_for[name] = (rep, await approved(db_session, rep, contact, moment()))
    for rep, _draft in sent_for.values():
        for inbox in await inboxes_of(db_session, rep):
            inbox.daily_cap, inbox.sent_today, inbox.counted_on = 1, 1, day
    await db_session.flush()
    await tick(db_session, gmail, moment())
    sent_from = {item["message"]["From"] for item in gmail.sent}
    far_emails = {i.email for i in await inboxes_of(db_session, sent_for["far"][0])}
    plain_emails = {i.email for i in await inboxes_of(db_session, sent_for["plain"][0])}
    assert any(email in sender for sender in sent_from for email in far_emails) and not any(email in sender for sender in sent_from for email in plain_emails)  # only the rep whose day has turned sends
    for inbox in await inboxes_of(db_session, sent_for["far"][0]):
        assert inbox.counted_on == day + timedelta(days=1)
    for inbox in await inboxes_of(db_session, sent_for["plain"][0]):
        assert (inbox.sent_today, inbox.counted_on) == (1, day)


# The overdue reminder


async def test_the_overdue_reminder_follows_each_reps_day_and_comes_once_per_local_day(db_session):
    rep, people, _conf, start = await scene(db_session, ("One", "Two"))
    other, theirs, _c, _s = await scene(db_session, ("Solo",))
    for contact in (*people.values(), *theirs.values()):
        await step(db_session, contact, "waiting", start - timedelta(days=3, hours=1))  # lapses when the day's start passes 3 days after its due
    now = start + timedelta(hours=12)
    await set_zone(db_session, rep, "Pacific/Kiritimati")  # their day began 10 hours before the workspace's: UTC+14 against UTC
    conf = await engine.settings(db_session)
    rep_start = (await _start_of(db_session, rep, conf, now))
    assert rep_start == start + timedelta(hours=10)  # at 12:00 UTC it is 02:00 the next day there: their day began at 10:00 UTC

    assert await overdue_reminder.sweep(db_session, now) == 2
    assert len(await open_titles(db_session, rep)) == 1 and len(await open_titles(db_session, other)) == 1
    assert await overdue_reminder.sweep(db_session, now) == 0  # one per rep, nothing doubled

    await db_session.execute(text("UPDATE tasks SET status = 'dismissed', completed_at = :at WHERE status = 'open' AND system_key LIKE 'overdue_followups:%'"), {"at": now})
    assert await overdue_reminder.sweep(db_session, now + timedelta(minutes=5)) == 0  # both answers stand for their day
    # Past the workspace's midnight (hours before this rep's own): the unset rep's reminder is back, the zoned rep's is not.
    assert await overdue_reminder.sweep(db_session, start + timedelta(hours=25)) == 1
    assert len(await open_titles(db_session, other)) == 1 and await open_titles(db_session, rep) == []
    assert await overdue_reminder.sweep(db_session, start + timedelta(hours=35)) == 1  # past theirs
    assert len(await open_titles(db_session, rep)) == 1
    assert len([row for row in await reminders(db_session, rep) if row.status == "open"]) == 1 and await overdue_reminder.sweep(db_session, start + timedelta(hours=36)) == 0


async def _start_of(session, rep, conf, now):
    from gtm.modules.outreach import capacity
    from gtm.modules.me import work_zone

    return capacity.day_bounds(conf, now, await work_zone.of_rep(session, rep.user_id))[0]


async def test_the_overdue_reminder_for_an_unset_rep_keeps_the_workspace_day(db_session):
    rep, people, _conf, start = await scene(db_session, ("One",))
    await step(db_session, people["One"], "waiting", start - timedelta(days=6))
    assert await overdue_reminder.sweep(db_session, start + timedelta(hours=5)) == 1
    await db_session.execute(text("UPDATE tasks SET status = 'dismissed', completed_at = :at WHERE status = 'open'"), {"at": start + timedelta(hours=5)})
    assert await overdue_reminder.sweep(db_session, start + timedelta(hours=23)) == 0  # the same workspace day
    assert await overdue_reminder.sweep(db_session, start + timedelta(days=1, hours=1)) == 1  # the next
