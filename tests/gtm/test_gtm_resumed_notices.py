"""When a pause is ended by someone, the person whose inbox or LinkedIn it is hears, with who ended it (Rakesh, 12 Nov): a bell, and the
notification rule that mirrors the pause alert's."""
from __future__ import annotations

from datetime import timedelta

from sqlalchemy import select, text

from gtm.modules.linkedin_send import health
from gtm.modules.notifications.models import NotificationRuleRecord, NotificationSendRecord
from gtm.modules.outreach import inbox_health, inboxes
from gtm.platform.auth import Actor
from tests.gtm.test_gtm_outreach import admin_actor, make_inbox, rep_actor
from tests.gtm.test_gtm_outreach_sending import moment, reachable, workspace_in_utc  # noqa: F401


async def bells(session, user_id, kind):
    return (await session.execute(text("select title, body from notifications where user_id = :u and type = :k order by created_at"), {"u": user_id, "k": kind})).all()


async def test_the_resumed_rules_start_as_copies_of_their_pause_alerts(db_session):
    rules = {row.key: row for row in (await db_session.scalars(select(NotificationRuleRecord).where(NotificationRuleRecord.key.in_(("inbox_paused", "inbox_resumed", "linkedin_paused", "linkedin_resumed"))))).all()}
    for resumed, paused in (("inbox_resumed", "inbox_paused"), ("linkedin_resumed", "linkedin_paused")):
        mine, theirs = rules[resumed], rules[paused]
        assert (mine.enabled, mine.send_email, mine.recipients, mine.chat_space_id) == (theirs.enabled, theirs.send_email, theirs.recipients, theirs.chat_space_id)
        assert "{by}" in mine.email_subject and "{by}" in mine.email_template and "{by}" in mine.chat_template
    assert rules["inbox_resumed"].event == "outreach.inbox_resumed" and rules["linkedin_resumed"].event == "linkedin.resumed"


async def test_an_admin_resuming_an_inbox_tells_its_owner_who_did(db_session):
    rep = await rep_actor(db_session, inboxes=0)
    admin = await admin_actor(db_session)
    annie = Actor(user_id=admin.user_id, email=admin.email, name="Annie", role=admin.role)
    inbox = await make_inbox(db_session, rep, "ada@trybeacon.co")
    await inbox_health.pause(db_session, inbox, "3 bounces in 60 sends this week, over the 2% line.", moment())
    assert await bells(db_session, rep.user_id, inbox_health.RESUMED_BELL) == []

    await inboxes.resume(db_session, annie, inbox.id, moment() + timedelta(hours=1))
    assert inbox.status == "active"
    (bell,) = await bells(db_session, rep.user_id, inbox_health.RESUMED_BELL)
    assert bell.title == "Your inbox ada@trybeacon.co is resumed, by Annie"
    assert await bells(db_session, annie.user_id, inbox_health.RESUMED_BELL) == []  # the owner hears, not the admin who pressed it
    sent = (await db_session.scalars(select(NotificationSendRecord).where(NotificationSendRecord.event == "outreach.inbox_resumed"))).all()
    assert sent and "ada@trybeacon.co" in sent[0].body and "Annie" in sent[0].body


async def test_ending_a_linkedin_pause_tells_the_rep_who_did_and_only_when_there_was_a_pause(db_session):
    rep = await rep_actor(db_session, inboxes=0)
    now = moment()
    await health.resume(db_session, rep.user_id, now, by="Annie")  # nothing was paused: nothing to say
    assert await bells(db_session, rep.user_id, health.RESUMED_BELL) == []
    await health.report(db_session, rep.user_id, "captcha", "Security check", now, now)
    await health.resume(db_session, rep.user_id, now + timedelta(hours=1), by="Annie")
    (bell,) = await bells(db_session, rep.user_id, health.RESUMED_BELL)
    assert bell.title == "Your LinkedIn sending is resumed, by Annie"
    sent = (await db_session.scalars(select(NotificationSendRecord).where(NotificationSendRecord.event == "linkedin.resumed"))).all()
    assert sent and "Annie" in sent[0].body
    # A pause ended with nobody named (the system's own housekeeping) says nothing.
    await health.report(db_session, rep.user_id, "captcha", "Security check", now + timedelta(hours=2), now + timedelta(hours=2))
    await health.resume(db_session, rep.user_id, now + timedelta(hours=3))
    assert len(await bells(db_session, rep.user_id, health.RESUMED_BELL)) == 1
