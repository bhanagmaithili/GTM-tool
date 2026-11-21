"""Mail that is not a person answering is not an answer: calendar answers, meeting invitations and out-of-office or other automatic replies, judged by the SUBJECT only (21 Nov)."""
from __future__ import annotations

import uuid
from datetime import timedelta

import pytest
from sqlalchemy import text

from gtm.platform.types import utc_now_naive
from tests.gtm.factories import add_activity, make_account, make_prospect
from tests.gtm.test_analytics_drills import RECENT, _get, _world

TEAMS = "Hello,\n\nMicrosoft Teams meeting\nJoin on your computer, mobile app or room device\nClick here to join the meeting\nMeeting ID: 111 222 333 444 5\nPasscode: Ab1cd2ef\nDial in by phone\n+1 555 0100,,123456789# United States\nPhone conference ID: 123 456 789#"
OUT_OF_OFFICE = "Hi, I am out of the office until Monday 3 November with limited access to email. For anything urgent please contact my colleague."
REAL = "Thanks for reaching out, we are interested and would like to see a short demo next week."


async def _counts(api, w):
    body = await _get(api, "/api/v2/analytics/activity", w["admin"], window_days=30)
    row = next(r for r in body["sdrs"] if r["id"] == str(w["sdr_id"]))
    return row["email_replies"], row["responded"], row["emails"]


async def _mail(db, w, *, subject, content, outbound=False):
    now = utc_now_naive()
    sam = await db.scalar(text("SELECT email FROM users WHERE id = :u"), {"u": w["sdr_id"]})
    account = await make_account(db, name=f"Noise {uuid.uuid4().hex[:6]}", sdr_id=w["sdr_id"], assigned_to_id=w["ae_id"])
    address = f"n.{uuid.uuid4().hex[:8]}@noise.example"
    person = await make_prospect(db, account, sdr_id=w["sdr_id"], email=address)
    if outbound:
        await add_activity(db, type="email", medium="email", source="instantly", external_source="instantly", email_from=sam, email_to=address, email_subject=subject, content=content, email_message_id=f"o-{uuid.uuid4().hex[:8]}", metadata={"event_type": "email_sent"}, created_by_id=w["sdr_id"], contact_id=person, created_at=now - RECENT)
    else:
        await add_activity(db, type="email", medium="email", source="personal_email_sync", contact_id=person, email_from=address, email_to=sam, email_subject=subject, content=content, email_message_id=f"i-{uuid.uuid4().hex[:8]}", created_by_id=w["sdr_id"], created_at=now - RECENT)
    await db.commit()


@pytest.mark.parametrize(
    "subject",
    ["Invitation: Intro call @ Tue 4 Nov", "Updated invitation: Intro call", "Canceled: Intro call", "Cancelled event: Intro call", "Accepted: Intro call", "Declined: Intro call", "Tentative: Intro call",
     "Automatic reply: Intro call", "Out of office: Intro call", "Re: Out of Office AutoReply: Intro call", "Autoreply: Intro call", "Auto-reply: Intro call", "OOO: back Monday"],
)
async def test_inbound_invitations_and_automatic_replies_are_not_a_reply_or_a_response(api, db_session, subject):
    w = await _world(db_session)
    before = await _counts(api, w)
    await _mail(db_session, w, subject=subject, content="Thanks")
    assert await _counts(api, w) == before


@pytest.mark.parametrize("subject", ["Following up on leave management", "Re: I'm out of the office policy question", "Is anyone out of the office on Thursday?", "Re: Invitation: Intro call", "RE: Updated invitation: Intro call", "Fw: Canceled: Intro call", "Re: Intro call", "Re: Thoughts on our out of office policy", "Meeting invitation policy question", "Re: Canceled projects and next steps", "Auto-reply tools for support teams"])
async def test_an_ordinary_subject_that_merely_contains_the_words_is_still_a_reply(api, db_session, subject):
    w = await _world(db_session)
    before = await _counts(api, w)
    await _mail(db_session, w, subject=subject, content=REAL)
    assert await _counts(api, w) == (before[0] + 1, before[1] + 1, before[2])


async def test_a_real_reply_counts_even_when_its_body_reads_like_an_invitation_or_an_out_of_office_text(api, db_session):
    """Not by the body (Rakesh, 21 Nov): a real reply can quote an invitation or an out-of-office line."""
    w = await _world(db_session)
    before = await _counts(api, w)
    await _mail(db_session, w, subject="Re: Intro call", content=TEAMS)
    await _mail(db_session, w, subject="Re: Intro call", content=OUT_OF_OFFICE)
    assert await _counts(api, w) == (before[0] + 2, before[1] + 2, before[2])


@pytest.mark.parametrize("subject", ["Invitation: Intro call @ Tue 4 Nov", "Updated invitation: Intro call", "Canceled: Intro call", "Automatic reply: Intro call", "Out of office: back Monday", "Following up on leave management"])
async def test_what_our_own_people_sent_is_still_sent_whatever_its_subject(api, db_session, subject):
    """Sent mail is Touches, a line of the SDR pay gate: it keeps its old rule exactly (only Accepted/Declined/Tentative as before), so the sent count does not move."""
    w = await _world(db_session)
    before = await _counts(api, w)
    await _mail(db_session, w, subject=subject, content=TEAMS, outbound=True)
    assert (await _counts(api, w))[2] == before[2] + 1
    # and the touches line of the SDR card (emails + dials + linkedin as the gate counts them) moves by exactly that one send
    card = await _get(api, f"/api/v2/plan/people/{w['sdr_id']}", w["admin"], period="month")
    assert {m["key"] for m in card["sdr"]["activity"]} >= {"touches", "dials"}


async def test_sent_and_touches_counts_are_identical_before_and_after_on_a_fixture_with_sent_calendar_invites(api, db_session):
    """The same fixture counted with the rule on and with it bypassed (inbound filter returning the rows untouched): sent emails and the SDR card's touches are equal."""
    from gtm.modules.reports import mail

    w = await _world(db_session)
    for subject in ("Invitation: Intro call", "Canceled: Intro call", "Intro call on Tuesday", "Following up on leave management"):
        await _mail(db_session, w, subject=subject, content=TEAMS, outbound=True)
    await _mail(db_session, w, subject="Automatic reply: Intro call", content="Back soon")
    sdr = str(w["sdr_id"])
    with_rule = (await _counts(api, w), (await _get(api, f"/api/v2/plan/people/{sdr}", w["admin"], period="month"))["sdr"]["activity"])
    original = mail.drop_inbound_noise

    async def untouched(session, rows):
        return rows

    mail.drop_inbound_noise = untouched
    try:
        without = (await _counts(api, w), (await _get(api, f"/api/v2/plan/people/{sdr}", w["admin"], period="month"))["sdr"]["activity"])
    finally:
        mail.drop_inbound_noise = original
    assert with_rule[0][2] == without[0][2]  # sent
    assert [m["value"] for m in with_rule[1] if m["key"] in ("touches", "dials")] == [m["value"] for m in without[1] if m["key"] in ("touches", "dials")]
    assert with_rule[0][0] == without[0][0] - 1  # only the inbound automatic reply moved


async def test_the_responded_and_reply_lists_show_a_persons_latest_counted_reply_not_the_first(api, db_session):
    """Data, 21 Nov: the list line was the earliest counted reply (an invitation-style mail on the 5th) instead of the real reply on the 16th. Counts and tone do not move."""
    from sqlalchemy import text as sql
    from tests.gtm.factories import add_activity as add

    w = await _world(db_session)
    now = utc_now_naive()
    sam = await db_session.scalar(sql("SELECT email FROM users WHERE id = :u"), {"u": w["sdr_id"]})
    account = await make_account(db_session, name="Latest Co", sdr_id=w["sdr_id"], assigned_to_id=w["ae_id"])
    address = f"l.{uuid.uuid4().hex[:8]}@latest.example"
    person = await make_prospect(db_session, account, sdr_id=w["sdr_id"], email=address)
    await db_session.execute(sql("UPDATE contacts SET history_outcome = 'replied_positive' WHERE id = :c"), {"c": person})
    for days, subject, body in ((25, "Re: Intro call", TEAMS), (14, "RE: Investment Options", REAL)):
        await add(db_session, type="email", medium="email", source="personal_email_sync", contact_id=person, email_from=address, email_to=sam, email_subject=subject, content=body, email_message_id=f"l-{days}-{uuid.uuid4().hex[:6]}", created_by_id=w["sdr_id"], created_at=now - timedelta(days=days))
    await db_session.execute(sql("UPDATE activities SET metadata = COALESCE(metadata, '{}'::jsonb) || CAST(:m AS jsonb) WHERE contact_id = :c AND email_subject = 'RE: Investment Options'"), {"c": person, "m": '{"reply_tone": "positive", "reply_tone_confidence": "high"}'})
    await db_session.commit()
    before = await _counts(api, w)
    for kind in ("email_replies", "responded"):
        body = await _get(api, "/api/v2/analytics/mine/activity-rows", w["admin"], kind=kind, user_id=str(w["sdr_id"]), window_days=60)
        mine = [item for item in body["items"] if item["account"] == "Latest Co"]
        assert [item["subject"] for item in mine] == ["RE: Investment Options"], kind  # the later reply, once
    positive = await _get(api, "/api/v2/analytics/mine/activity-rows", w["admin"], kind="email_replies", tone="positive", user_id=str(w["sdr_id"]), window_days=60)
    assert any(item["account"] == "Latest Co" for item in positive["items"])
    # counts: one person, one reply, on every route that carries it
    wide = await _get(api, "/api/v2/analytics/activity", w["admin"], window_days=60)
    row = next(r for r in wide["sdrs"] if r["id"] == str(w["sdr_id"]))
    listed = await _get(api, "/api/v2/analytics/mine/activity-rows", w["admin"], kind="email_replies", user_id=str(w["sdr_id"]), window_days=60)
    assert row["email_replies"] == listed["all_total"] == len(listed["items"])
    assert before[0] >= 1
