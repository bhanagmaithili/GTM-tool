"""A record's meetings: each call once (a tl;dv recording shows as the calendar meeting it recorded), who was there and who
spoke, tl;dv's notes and the result; the meeting page and the timelines show a recorded call once too."""
from __future__ import annotations

import uuid
from datetime import timedelta
from types import SimpleNamespace

from gtm.modules.meetings import recordings
from gtm.modules.research.models import ResearchBrief
from gtm.platform.types import utc_now_naive
from tests.gtm.factories import add_activity, bearer, insert_row, make_account, make_deal, make_prospect, make_user, token_for

TLDV_PAGE = "https://tldv.io/app/meetings/abc"


def row(**kw):
    base = dict(id=uuid.uuid4(), external_source="google_calendar", company_id=None, scheduled_at=utc_now_naive(), attendees=[])
    return SimpleNamespace(**{**base, **kw})


def test_a_recording_pairs_with_the_closest_calendar_meeting_of_the_same_call():
    now, account = utc_now_naive(), uuid.uuid4()
    booked = row(company_id=account, scheduled_at=now)
    later = row(company_id=account, scheduled_at=now + timedelta(minutes=20))
    recorded = row(external_source="tldv", company_id=account, scheduled_at=now + timedelta(minutes=3))
    too_far = row(external_source="tldv", company_id=account, scheduled_at=now + timedelta(minutes=55))
    # No account on the calendar copy: someone from their side on both invites is enough.
    unlinked = row(scheduled_at=now - timedelta(days=1), attendees=[{"email": "Dana@Appian.com"}, {"email": "riley@beacon.li"}])
    recorded_unlinked = row(external_source="tldv", scheduled_at=now - timedelta(days=1), attendees=[{"email": "dana@appian.com"}])
    ours_only = row(external_source="tldv", scheduled_at=now - timedelta(days=1), attendees=[{"email": "riley@beacon.li"}])

    paired = recordings.pair([booked, later, recorded, too_far, unlinked, recorded_unlinked, ours_only], {"beacon.li"})
    assert paired[recorded.id] == booked.id and paired[booked.id] == recorded.id
    assert paired[recorded_unlinked.id] == unlinked.id
    assert too_far.id not in paired and later.id not in paired and ours_only.id not in paired  # sharing only our people isn't the same call


def test_notes_are_tldvs_own_with_its_highlights_for_older_calls():
    assert recordings.notes({"notes": {"markdownContent": "## Summary\nPilot agreed."}}) == "## Summary\nPilot agreed."
    older = {"highlights": {"data": [{"topic": {"title": "Pricing", "summary": "Wants per-project pricing."}}, {"text": "Send the deck"}]}}
    assert recordings.notes(older) == "- **Pricing**: Wants per-project pricing.\n- Send the deck"
    assert recordings.notes(None) is None and recordings.minutes({"meeting": {"duration": 2700}}) == 45


async def _call(db_session):
    """Appian: a demo on the calendar and tl;dv's recording of it, an unpaired recording, a prepared meeting ahead, and
    an internal meeting and a board meeting that stay off the record."""
    now = utc_now_naive()
    admin = await make_user(db_session, role="admin", name="Riley Chen", email="riley@beacon.li")
    account = await make_account(db_session, name="Appian", domain="appian.com")
    dana = await make_prospect(db_session, account, first_name="Dana", last_name="Whitfield", email="dana@appian.com", title="VP Professional Services")
    deal = await make_deal(db_session, account, name="Appian - Beacon")
    invite = [{"email": "dana@appian.com", "name": "Dana Whitfield", "contact_id": str(dana)}, {"email": "riley@beacon.li", "name": "Riley Chen", "role": "organizer"}]
    booked = await insert_row(db_session, "meetings", title="Appian demo", company_id=account, deal_id=deal, scheduled_at=now - timedelta(days=2),
                              status="scheduled", external_source="google_calendar", attendees=invite, manually_linked=False)
    transcript = [{"speaker": "Dana Whitfield", "startTime": 0, "endTime": 60, "text": "Requirements take weeks."},
                  {"speaker": "Riley Chen", "startTime": 60, "endTime": 90, "text": "Let's fix that."},
                  {"speaker": "Priya", "startTime": 90, "endTime": 120, "text": "And UAT."}]
    recorded = await insert_row(
        db_session, "meetings", title="Appian <> Beacon", company_id=account, deal_id=deal, scheduled_at=now - timedelta(days=2, minutes=-3),
        status="completed", external_source="tldv", external_source_id="abc", meeting_url=TLDV_PAGE, manually_linked=False,
        ai_summary="Dana wants a pilot.", next_steps="Send the HighRadius case study\nBook the pilot kickoff",
        attendees=[{"email": "dana@appian.com", "name": "Dana Whitfield"}, {"email": "priya@appian.com", "name": "Priya Raman"},
                   {"email": "riley@beacon.li", "name": "Riley Chen", "role": "organizer"}],
        research_data={"tldv": {"meeting": {"duration": 2700}, "transcript": {"data": transcript}, "notes": {"markdownContent": "## Summary\nPilot agreed."}}},
    )  # fmt: skip
    for kind in ("meeting", "transcript"):
        await add_activity(db_session, type=kind, contact_id=dana, deal_id=deal, external_source_id=f"tldv:{kind}:abc", content="tl;dv", created_at=now - timedelta(days=2))
    alone = await insert_row(db_session, "meetings", title="Appian check-in", company_id=account, scheduled_at=now - timedelta(days=9), status="completed",
                             external_source="tldv", manually_linked=False, ai_summary="Appian check-in", attendees=[{"email": "dana@appian.com"}])  # fmt: skip
    ahead = await insert_row(db_session, "meetings", title="Pilot kickoff", company_id=account, scheduled_at=now + timedelta(days=3), status="scheduled",
                             external_source="google_calendar", manually_linked=False, attendees=invite)  # fmt: skip
    db_session.add(ResearchBrief(kind="meeting", status="ready", meeting_id=ahead, sources=[]))
    await insert_row(db_session, "meetings", title="Team sync", company_id=account, scheduled_at=now - timedelta(days=1), is_internal=True, manually_linked=False)
    await insert_row(db_session, "meetings", title="Board meeting", company_id=account, scheduled_at=now - timedelta(days=5), manually_linked=False,
                     attendees=[{"email": "a@fund-one.com"}, {"email": "b@fund-two.com"}, {"email": "c@lawfirm.com"}])  # fmt: skip
    await db_session.commit()
    return SimpleNamespace(token=token_for(admin, "admin"), account=account, deal=deal, dana=dana, booked=booked, recorded=recorded, alone=alone, ahead=ahead)


async def test_an_account_shows_each_call_once_with_what_the_recording_says(api, db_session):
    c = await _call(db_session)
    body = (await api.get(f"/api/v2/accounts/{c.account}/meetings", headers=bearer(c.token))).json()

    assert [m["id"] for m in body["upcoming"]] == [str(c.ahead)] and body["upcoming"][0]["prepared"] is True
    assert [m["id"] for m in body["past"]] == [str(c.booked), str(c.alone)]  # no second copy, no internal or board meeting
    demo = body["past"][0]
    assert (demo["recording_id"], demo["status"], demo["recording_page"], demo["duration_minutes"]) == (str(c.recorded), "completed", TLDV_PAGE, 45)
    assert demo["summary"] == "Dana wants a pilot." and demo["notes"] == "## Summary\nPilot agreed."
    assert demo["next_steps"] == ["Send the HighRadius case study", "Book the pilot kickoff"]
    assert sorted(a["email"] for a in demo["attendees"]) == ["dana@appian.com", "priya@appian.com", "riley@beacon.li"]
    spoke = {s["name"]: (s["internal"], s["share"], s["prospect_id"]) for s in demo["speakers"]}
    assert spoke == {"Dana Whitfield": (False, 0.5, str(c.dana)), "Riley Chen": (True, 0.25, None), "Priya": (False, 0.25, None)}
    alone = body["past"][1]
    assert alone["recording_id"] == str(c.alone) and alone["summary"] is None  # the sync's title fallback isn't a summary

    deal = (await api.get(f"/api/v2/deals/{c.deal}/meetings", headers=bearer(c.token))).json()
    assert [m["id"] for m in deal["past"]] == [str(c.booked)] and deal["past"][0]["recording_id"] == str(c.recorded)
    theirs = (await api.get(f"/api/v2/prospects/{c.dana}/meetings", headers=bearer(c.token))).json()
    assert [m["id"] for m in theirs["past"]] == [str(c.booked), str(c.alone)] and [m["id"] for m in theirs["upcoming"]] == [str(c.ahead)]
    assert (await api.get(f"/api/v2/accounts/{uuid.uuid4()}/meetings", headers=bearer(c.token))).status_code == 404


async def test_the_meeting_page_and_timelines_show_a_recorded_call_once(api, db_session):
    c = await _call(db_session)
    page = (await api.get(f"/api/v2/meetings/{c.booked}", headers=bearer(c.token))).json()
    assert (page["recording_id"], page["twin_id"], page["recording_page"], page["has_recording"]) == (str(c.recorded), str(c.recorded), TLDV_PAGE, True)
    assert page["notes"] == "## Summary\nPilot agreed." and len(page["speakers"]) == 3 and page["outcome"]["summary"] == "Dana wants a pilot."
    assert "priya@appian.com" in [a["email"] for a in page["attendees"]]
    recording = (await api.get(f"/api/v2/meetings/{c.recorded}", headers=bearer(c.token))).json()
    assert recording["twin_id"] == str(c.booked) and recording["recording_id"] == str(c.recorded)

    timeline = (await api.get(f"/api/v2/timeline/accounts/{c.account}", headers=bearer(c.token))).json()["items"]
    meetings = [e for e in timeline if e["kind"] == "meeting"]
    # tl;dv's activities and its copy of the demo are gone, and so are the internal and the board meeting.
    assert [e["id"] for e in meetings] == [f"meeting:{c.ahead}", f"meeting:{c.booked}", f"meeting:{c.alone}"]
    assert meetings[1]["details"]["recorded"] is True and meetings[1]["body"] == "Dana wants a pilot."
    prospect = (await api.get(f"/api/v2/timeline/prospects/{c.dana}", headers=bearer(c.token))).json()["items"]
    assert [e["id"] for e in prospect if e["kind"] == "meeting"] == [f"meeting:{c.ahead}", f"meeting:{c.booked}", f"meeting:{c.alone}"]
    assert not [e for e in prospect if e["id"].startswith("activity:")]
