"""A warning LinkedIn showed one rep pauses only that rep, and Annie hears (5 Nov 2026: "Watchtower paused for everyone" was five
reps each paused on their own, four by one Watchtower selector issue). The same report sent twice in a few seconds counts once."""
from __future__ import annotations

from datetime import timedelta

from sqlalchemy import func, select

from gtm.modules.linkedin_send import health, queue, settings as send_settings
from gtm.modules.linkedin_send.models import LinkedInSendHealthRecord
from tests.gtm.test_gtm_linkedin_send import WORKING, _approved, reachable  # noqa: F401
from tests.gtm.test_gtm_outreach import rep_actor


async def test_sandeeps_warning_pauses_only_sandeep_and_annie_hears(db_session, monkeypatch):
    told = []

    async def notice(session, rep_id, rep, reason, until, now):
        told.append((rep_id, reason))
        return 1

    monkeypatch.setattr(health.notification_events, "linkedin_paused", notice)
    sandeep, other = await rep_actor(db_session), await rep_actor(db_session)
    await _approved(db_session, sandeep, "Dana")
    await _approved(db_session, other, "Mo")
    await health.report(db_session, sandeep.user_id, "warning", "invite dialog did not open", WORKING, WORKING)
    paused = await send_settings.rep_of(db_session, sandeep.user_id)
    still = await send_settings.rep_of(db_session, other.user_id)
    assert paused.paused_until == WORKING + timedelta(hours=24) and "invite dialog did not open" in paused.pause_reason
    assert still.paused_until is None
    # Sandeep's queue waits; everyone else's goes on.
    assert await queue.next_items(db_session, sandeep.user_id, 10, WORKING) == []
    assert len(await queue.next_items(db_session, other.user_id, 10, WORKING)) == 1
    assert told == [(sandeep.user_id, paused.pause_reason)]  # The notice that reaches Annie.


async def test_the_same_report_twice_in_a_few_seconds_counts_once(db_session, monkeypatch):
    told = []

    async def notice(session, rep_id, rep, reason, until, now):
        told.append(rep_id)
        return 1

    monkeypatch.setattr(health.notification_events, "linkedin_paused", notice)
    rep = await rep_actor(db_session)
    for seconds in (0, 3):
        await health.report(db_session, rep.user_id, "warning", "invite dialog did not open", WORKING + timedelta(seconds=seconds), WORKING + timedelta(seconds=seconds))
    # Different words, or a minute later, is a report of its own.
    await health.report(db_session, rep.user_id, "warning", "captcha shown", WORKING + timedelta(seconds=4), WORKING + timedelta(seconds=4))
    await health.report(db_session, rep.user_id, "warning", "invite dialog did not open", WORKING + timedelta(minutes=1), WORKING + timedelta(minutes=1))
    _h = LinkedInSendHealthRecord
    stored = await db_session.scalar(select(func.count()).select_from(_h).where(_h.rep_user_id == rep.user_id))
    assert stored == 3 and len(told) == 3


async def test_a_read_only_watchtower_is_never_paused_by_a_warning_but_the_report_is_kept_and_annie_hears(db_session, monkeypatch):
    """13 Nov: a CAPTCHA seen by a Watchtower that only reads paused Sandeep's LinkedIn for 24 hours and stopped his Mark sent checks being served."""
    told = []

    async def notice(session, rep_id, rep, reason, until, now):
        told.append(reason)
        return 1

    monkeypatch.setattr(health.notification_events, "linkedin_paused", notice)
    rep = await rep_actor(db_session)
    await health.report(db_session, rep.user_id, "captcha", "/messaging/thread/x/", WORKING, WORKING, version="0.4.10")
    row = await send_settings.rep_of(db_session, rep.user_id)
    assert row.paused_until is None and row.pause_reason is None
    assert len(told) == 1 and "CAPTCHA" in told[0] and "only reads" in told[0]
    assert await db_session.scalar(select(func.count()).select_from(LinkedInSendHealthRecord).where(LinkedInSendHealthRecord.rep_user_id == rep.user_id)) == 1


async def test_a_pause_already_on_a_read_only_rep_is_ignored_everywhere(db_session):
    from gtm.modules.linkedin_send import verify
    from tests.gtm.test_gtm_linkedin_verify_mark_sent import _marked, _on

    await _on(db_session)
    rep = await rep_actor(db_session)
    await _marked(db_session, rep, 2)
    row = await send_settings.rep_of(db_session, rep.user_id)
    row.watchtower_version, row.paused_until, row.pause_reason = "0.4.10", WORKING + timedelta(hours=20), "LinkedIn asked for a CAPTCHA."
    await db_session.commit()
    assert send_settings.active_pause(row, WORKING) is None
    row.watchtower_version = "0.3.6"
    assert send_settings.active_pause(row, WORKING) == WORKING + timedelta(hours=20)
    assert len((await verify.checks_for(db_session, rep.user_id, "watchtower/0.4.10", WORKING)).items) == 2  # the pause does not stop a read-only rep's checks
