"""Where the by-hand touches are counted (Rakesh, 14 Nov 2026): WhatsApp, iMessage and video pitch each in their own column of the Analytics
activity view and the Team activity report, and a call left as a voicemail counted as a voicemail left. Never added into calls, emails or LinkedIn."""
from __future__ import annotations

from datetime import timedelta

from gtm.modules.accounts import engagement as account_engagement
from gtm.modules.calls.vocabulary import OUTCOMES
from gtm.modules.engagement import rules as engagement_rules
from gtm.modules.reports import activity_report
from gtm.platform.types import utc_now_naive
from tests.gtm.factories import add_activity, make_account, make_prospect, token_for
from tests.gtm.test_analytics_journey import RECENT, _get, _team


async def test_the_activity_view_shows_each_by_hand_touch_on_its_own_and_voicemails_left(api, db_session):
    team = await _team(db_session)
    now = utc_now_naive()
    person = await make_prospect(db_session, await make_account(db_session, name="Touch Co", sdr_id=team["sdr"]), sdr_id=team["sdr"], email="p@touch.example")
    mine = dict(created_at=now - RECENT, contact_id=person, created_by_id=team["sdr"])
    await add_activity(db_session, type="whatsapp", medium="whatsapp", source="campaign", metadata={"marked_by_hand": True}, **mine)
    for _ in range(2):
        await add_activity(db_session, type="imessage", medium="imessage", source="campaign", metadata={"marked_by_hand": True}, **mine)
    await add_activity(db_session, type="video_pitch", medium="video_pitch", source="campaign", metadata={"marked_by_hand": True}, **mine)
    await add_activity(db_session, type="call", medium="call", source="manual", call_outcome="voicemail", **mine)
    await add_activity(db_session, type="call", medium="call", source="manual", call_outcome="connected", **mine)

    body = await _get(api, token_for(team["admin"], role="admin"), "activity", window_days=7)

    sam = next(row for row in body["sdrs"] if row["name"] == "Sam SDR")
    assert (sam["whatsapp"], sam["imessage"], sam["video_pitch"], sam["voicemails"]) == (1, 2, 1, 1)
    # A voicemail left is still a call, once; the by-hand touches are in no other column.
    assert (sam["calls"], sam["connected"], sam["linkedin"], sam["emails"]) == (2, 1, 0, 0)
    quiet = next(row for row in body["sdrs"] if row["name"] == "Quiet SDR")
    assert (quiet["whatsapp"], quiet["imessage"], quiet["video_pitch"], quiet["voicemails"]) == (0, 0, 0, 0)


async def test_the_team_report_counts_imessage_and_video_pitch_beside_whatsapp(db_session):
    team = await _team(db_session)
    now = utc_now_naive()
    person = await make_prospect(db_session, await make_account(db_session, name="Hand Co", sdr_id=team["sdr"]), email="p@hand.example")
    for kind in ("linkedin", "whatsapp", "imessage", "imessage", "video_pitch"):
        await add_activity(db_session, type=kind, medium=kind, source="campaign", created_by_id=team["sdr"], contact_id=person, created_at=now - timedelta(hours=1))
    counted = await activity_report.touches(db_session, now - timedelta(days=1), now, activity_report.HAND_LOGGED)
    assert [counted[(team["sdr"], kind)] for kind in activity_report.HAND_LOGGED] == [1, 1, 2, 1]
    # The lists behind a rep's LinkedIn and WhatsApp numbers are unchanged: they ask for those two alone.
    assert set(kind for _rep, kind in await activity_report.touches(db_session, now - timedelta(days=1), now)) == {"linkedin", "whatsapp"}


def test_every_list_of_what_a_touch_is_knows_the_new_kinds_and_the_call_outcome_says_left_a_voicemail():
    for kinds in (engagement_rules.TOUCH_TYPES, account_engagement.TOUCHES):
        assert {"whatsapp", "imessage", "video_pitch"} <= set(kinds)
    voicemail = next(option for option in OUTCOMES if option.value == "voicemail")
    assert voicemail.label == "Left a voicemail"


async def test_people_reached_counts_any_kind_of_touch_and_not_what_came_back_or_what_the_crm_wrote(api, db_session):
    """Rakesh, 15 Nov: a person reached only on WhatsApp, iMessage or by video pitch is reached. The per-channel columns don't move."""
    team = await _team(db_session)
    now = utc_now_naive()
    account = await make_account(db_session, name="Reach Co", sdr_id=team["sdr"])
    people = [await make_prospect(db_session, account, sdr_id=team["sdr"], email=f"p{n}@reach.example") for n in range(5)]
    mine = dict(created_at=now - RECENT, created_by_id=team["sdr"], source="campaign")
    for person, kind in zip(people[:3], ("whatsapp", "imessage", "video_pitch"), strict=True):
        await add_activity(db_session, type=kind, medium=kind, contact_id=person, **mine)
    await add_activity(db_session, type="whatsapp", medium="whatsapp", contact_id=people[3], metadata={"event": "reply_received"}, **mine)  # they wrote: not our touch
    await add_activity(db_session, type="field_change", contact_id=people[4], **mine)  # the CRM wrote it

    body = await _get(api, token_for(team["admin"], role="admin"), "activity", window_days=7)

    sam = next(row for row in body["sdrs"] if row["name"] == "Sam SDR")
    assert sam["reached"] == 3 and (sam["linkedin"], sam["calls"], sam["emails"]) == (0, 0, 0)
