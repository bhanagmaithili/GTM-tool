"""A warning LinkedIn showed a rep is recorded for admins and does nothing else (Rakesh, 14 Nov: no LinkedIn pause for anyone, ever): no pause,
no notice to the rep or Annie, and the rep's queue and checks carry on. The same report sent twice in a few seconds is kept once."""
from __future__ import annotations

from datetime import timedelta

from sqlalchemy import func, select, text

from gtm.modules.linkedin_send import health, queue, settings as send_settings, views
from gtm.modules.linkedin_send.models import LinkedInSendHealthRecord
from tests.gtm.test_gtm_linkedin_send import WORKING, _approved, reachable  # noqa: F401
from tests.gtm.test_gtm_outreach import rep_actor


async def _sends(db_session) -> int:
    return await db_session.scalar(text("SELECT count(*) FROM notification_sends")) or 0


async def test_a_warning_is_recorded_once_and_stops_nothing_and_tells_nobody(db_session):
    sandeep, other = await rep_actor(db_session), await rep_actor(db_session)
    await _approved(db_session, sandeep, "Dana")
    await _approved(db_session, other, "Mo")
    before = await _sends(db_session)
    await health.report(db_session, sandeep.user_id, "warning", "invite dialog did not open", WORKING, WORKING)
    row = await send_settings.rep_of(db_session, sandeep.user_id)
    assert row.paused_until is None and row.pause_reason is None
    stored = (await db_session.scalars(select(LinkedInSendHealthRecord).where(LinkedInSendHealthRecord.rep_user_id == sandeep.user_id))).all()
    assert [(item.type, item.detail, item.at) for item in stored] == [("warning", "invite dialog did not open", WORKING)]
    # Both reps' queues go on, and nothing was queued to tell anyone.
    assert len(await queue.next_items(db_session, sandeep.user_id, 10, WORKING)) == 1
    assert len(await queue.next_items(db_session, other.user_id, 10, WORKING)) == 1
    assert await _sends(db_session) == before


async def test_the_same_report_twice_in_a_few_seconds_counts_once(db_session):
    rep = await rep_actor(db_session)
    for seconds in (0, 3):
        await health.report(db_session, rep.user_id, "warning", "invite dialog did not open", WORKING + timedelta(seconds=seconds), WORKING + timedelta(seconds=seconds))
    # Different words, or a minute later, is a report of its own.
    await health.report(db_session, rep.user_id, "warning", "captcha shown", WORKING + timedelta(seconds=4), WORKING + timedelta(seconds=4))
    await health.report(db_session, rep.user_id, "warning", "invite dialog did not open", WORKING + timedelta(minutes=1), WORKING + timedelta(minutes=1))
    _h = LinkedInSendHealthRecord
    assert await db_session.scalar(select(func.count()).select_from(_h).where(_h.rep_user_id == rep.user_id)) == 3


async def test_a_captcha_from_a_read_only_watchtower_is_kept_for_admins_and_nothing_else(db_session):
    rep = await rep_actor(db_session)
    before = await _sends(db_session)
    await health.report(db_session, rep.user_id, "captcha", "/messaging/thread/x/", WORKING, WORKING, version="0.4.10")
    row = await send_settings.rep_of(db_session, rep.user_id)
    assert row.paused_until is None and row.pause_reason is None and row.watchtower_version == "0.4.10"
    assert await db_session.scalar(select(func.count()).select_from(LinkedInSendHealthRecord).where(LinkedInSendHealthRecord.rep_user_id == rep.user_id)) == 1
    assert await _sends(db_session) == before
    # The admin card lists it; no pause field exists on what the CRM shows.
    overview = await views.overview(db_session, can_edit=True, now=WORKING)
    shown = next(person for person in overview.people if person.user.id == rep.user_id)
    assert [warning.type for warning in shown.warnings] == ["captcha"]
    assert "paused_until" not in type(shown).model_fields and "pause_reason" not in type(shown).model_fields


async def test_an_old_pause_left_in_the_database_is_ignored_everywhere(db_session):
    from gtm.modules.linkedin_send import verify
    from tests.gtm.test_gtm_linkedin_verify_mark_sent import _marked, _on

    await _on(db_session)
    rep = await rep_actor(db_session)
    await _marked(db_session, rep, 2)
    row = await send_settings.rep_of(db_session, rep.user_id)
    row.watchtower_version, row.paused_until, row.pause_reason = "0.3.6", WORKING + timedelta(hours=20), "LinkedIn asked for a CAPTCHA."
    await db_session.commit()
    # The columns stay until a later migration drops them, but nothing reads them: checks are served and the queue is not held.
    assert len((await verify.checks_for(db_session, rep.user_id, "watchtower/0.4.10", WORKING)).items) == 2
