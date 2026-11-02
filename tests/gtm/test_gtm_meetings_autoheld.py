"""Meetings marked held from what happened after them: a tl;dv recording, the deal moving on, or a follow-up email. A rep's
outcome always wins, and nothing marks a meeting from an invite, a "sorry we missed you" or a deal going backwards."""
from __future__ import annotations

import json
from datetime import timedelta
from types import SimpleNamespace

from sqlalchemy import text

from gtm.modules.meetings.autoheld import follows_up, mark_held
from gtm.platform.types import utc_now_naive
from tests.gtm.factories import add_activity, bearer, insert_row, make_account, make_deal, make_user, token_for


def test_a_follow_up_subject_names_the_meeting_or_says_recap_and_is_never_an_invite():
    meeting = SimpleNamespace(title="Beacon x Vistex - Discovery", account_name="Vistex")
    assert follows_up("Re: Beacon X Vistex - next week", meeting)
    assert follows_up("Great speaking today, Nathan", meeting) and follows_up("MOM | 14th Oct", meeting)
    assert not follows_up("TSIA 2026 - see us at booth 515", meeting)  # nothing to do with this meeting
    assert not follows_up("Updated invitation: Beacon x Vistex @ Fri", meeting)
    assert not follows_up("Sorry we missed you - Vistex", meeting) and not follows_up("Reschedule: Vistex discovery", meeting)
    assert not follows_up("Beacon meeting", meeting)  # words every title shares don't count


async def _meeting(db_session, account, deal, at, **kw):
    invite = [{"email": "dana@vistex.com", "name": "Dana"}, {"email": "riley@beacon.li", "name": "Riley"}]
    values = dict(title="Beacon x Vistex - Discovery", company_id=account, deal_id=deal, scheduled_at=at, status="scheduled",
                  external_source="google_calendar", attendees=invite, manually_linked=False, is_internal=False)  # fmt: skip
    return await insert_row(db_session, "meetings", **{**values, **kw})


async def _status(db_session, meeting_id):
    return (await db_session.execute(text("SELECT status, outcome_source FROM meetings WHERE id = :id"), {"id": meeting_id})).one()


async def test_meetings_with_nothing_logged_are_marked_held_from_a_recording_a_stage_move_or_a_follow_up(db_session):
    now = utc_now_naive()
    await make_user(db_session, role="ae", email="riley@beacon.li")
    account = await make_account(db_session, name="Vistex", domain="vistex.com")
    deal = await make_deal(db_session, account, name="Vistex - Beacon", stage="demo_done")
    recorded = await _meeting(db_session, account, None, now - timedelta(days=1))
    await insert_row(db_session, "meetings", title="Vistex recording", company_id=account, scheduled_at=now - timedelta(days=1, minutes=-4),
                     status="completed", external_source="tldv", attendees=[{"email": "dana@vistex.com"}], manually_linked=False,
                     research_data=json.dumps({"tldv": {"transcript": {"data": [{"speaker": "Dana", "startTime": 0, "endTime": 30, "text": "We want a pilot."}]}}}))  # fmt: skip
    moved = await _meeting(db_session, account, deal, now - timedelta(days=3))
    await insert_row(db_session, "deal_stage_history", deal_id=deal, from_stage="demo_scheduled", to_stage="demo_done", changed_at=now - timedelta(days=2))
    emailed = await _meeting(db_session, account, None, now - timedelta(days=5), title="Vistex pricing")
    await add_activity(db_session, type="email", source="personal_email_sync", email_from="Riley <riley@beacon.li>", email_to="dana@vistex.com",
                       email_subject="Re: Vistex pricing - next week", created_at=now - timedelta(days=5, hours=-3))  # fmt: skip

    marked = await mark_held(db_session, now)

    assert marked == {"recording": 1, "stage_move": 1, "email": 1}
    assert [tuple(await _status(db_session, m)) for m in (recorded, moved, emailed)] == [
        ("completed", "recording"), ("completed", "stage_move"), ("completed", "email")]
    assert await mark_held(db_session, now) == {}  # nothing left to mark


async def test_weak_evidence_and_a_reps_outcome_are_left_alone(db_session):
    now = utc_now_naive()
    account = await make_account(db_session, name="Vistex", domain="vistex.com")
    deal = await make_deal(db_session, account, name="Vistex - Beacon", stage="demo_scheduled")
    # The deal went backwards, and it moved before the meeting: neither says it happened.
    backwards = await _meeting(db_session, account, deal, now - timedelta(days=2))
    await insert_row(db_session, "deal_stage_history", deal_id=deal, from_stage="qualified_lead", to_stage="demo_done", changed_at=now - timedelta(days=1))
    await insert_row(db_session, "deal_stage_history", deal_id=deal, from_stage="demo_scheduled", to_stage="demo_done", changed_at=now - timedelta(days=3))
    # An invite update, a campaign email, and a follow-up from their side, not ours.
    invited = await _meeting(db_session, account, None, now - timedelta(days=4), title="Vistex pricing")
    after = now - timedelta(days=4, hours=-2)
    await add_activity(db_session, type="email", email_from="riley@beacon.li", email_to="dana@vistex.com", email_subject="Updated invitation: Vistex pricing", created_at=after)
    await add_activity(db_session, type="email", source="instantly", email_from="riley@beacon.li", email_to="dana@vistex.com", email_subject="Vistex pricing recap", created_at=after)
    await add_activity(db_session, type="email", email_from="dana@vistex.com", email_to="riley@beacon.li", email_subject="Re: Vistex pricing", created_at=after)
    # A rep cleared the outcome by hand; one hasn't ended yet; one is internal; one is older than two weeks.
    cleared = await _meeting(db_session, account, None, now - timedelta(days=1), outcome_source="manual")
    await insert_row(db_session, "meetings", title="Vistex recording", company_id=account, scheduled_at=now - timedelta(days=1),
                     status="completed", external_source="tldv", attendees=[], manually_linked=False)  # fmt: skip
    ongoing = await _meeting(db_session, account, None, now - timedelta(minutes=20))
    await insert_row(db_session, "meetings", title="Vistex recording", company_id=account, scheduled_at=now - timedelta(minutes=18),
                     status="completed", external_source="tldv", attendees=[], manually_linked=False)  # fmt: skip
    internal = await _meeting(db_session, account, deal, now - timedelta(days=2, hours=1), is_internal=True)

    assert await mark_held(db_session, now) == {}
    for meeting_id in (backwards, invited, cleared, ongoing, internal):
        assert (await _status(db_session, meeting_id)).status == "scheduled"


async def test_a_meeting_page_says_when_beacon_marked_it_held(api, db_session):
    now = utc_now_naive()
    rep = await make_user(db_session, role="ae")
    account = await make_account(db_session, name="Vistex", domain="vistex.com", assigned_to_id=rep)
    marked = await _meeting(db_session, account, None, now - timedelta(days=1), status="completed", outcome_source="recording")
    logged = await _meeting(db_session, account, None, now - timedelta(days=2), status="completed", outcome_source="manual")
    headers = bearer(token_for(rep, "ae"))

    assert (await api.get(f"/api/v2/meetings/{marked}", headers=headers)).json()["held_from"] == "recording"
    assert (await api.get(f"/api/v2/meetings/{logged}", headers=headers)).json()["held_from"] is None
