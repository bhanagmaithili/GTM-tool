"""Engagement rules: who did what (our side or theirs), and how it's going, from the touches alone."""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta
from types import SimpleNamespace

import pytest

from gtm.modules.engagement.rules import Event, Upcoming, from_activities, from_meetings, merge
from gtm.modules.engagement.summary import Thresholds, summarize
from gtm.modules.engagement.text import topic
from gtm.modules.reports.calls import Dispositions
from gtm.platform.domains import is_bulk, is_ours

NOW = datetime(2026, 10, 28, 12, 0)
KINDS = Dispositions(flags={}, labels=[])
REP, BUYER = uuid.uuid4(), uuid.uuid4()


def row(kind: str, *, days: float = 1, **values) -> SimpleNamespace:
    base = dict(id=uuid.uuid4(), type=kind, created_at=NOW - timedelta(days=days), created_by_id=REP, contact_id=BUYER, email_from=None,
                email_to=None, email_cc=None, email_bcc=None, call_id=None, call_outcome=None, call_duration=None, metadata=None, content=None,
                source=None, medium=None)  # fmt: skip
    return SimpleNamespace(**{**base, **values})


def meeting(*, days: float, status: str | None = "scheduled", internal: bool = False, attendees=None) -> SimpleNamespace:
    return SimpleNamespace(id=uuid.uuid4(), title="Demo", scheduled_at=NOW - timedelta(days=days), status=status, is_internal=internal,
                           attendees=attendees, owner_user_id=REP, external_source="google_calendar", external_source_id=None)  # fmt: skip


def sides(events: list[Event]) -> list[tuple[str, str]]:
    return [(event.side, event.kind) for event in events]


def test_our_domains_include_the_outreach_domains_and_nothing_that_merely_looks_like_them():
    assert all(is_ours(a) for a in ("rep@beacon.li", "Rep <rep@BEACONLI.COM>", "sdr@beaconli.co", "sdr@beaconli.io"))
    assert not any(is_ours(a) for a in ("ana@acme.com", "x@beaconlimited.com", "x@notbeacon.li", None, ""))
    assert is_bulk("news@email.vendor.example") and is_bulk("noreply@acme.com") and not is_bulk("ana@acme.com")


def test_emails_are_ours_when_we_send_them_to_the_client_theirs_when_they_write():
    events = from_activities([
        row("email", email_from="rep@beacon.li", email_to="ana@acme.com"),
        row("email", email_from="sdr@beaconli.com", email_to="Ana <ana@acme.com>"),  # an Instantly send is outreach, not a reply
        row("email", email_from="ana@acme.com", email_to="rep@beacon.li"),
        row("email", email_from="rep@beacon.li", email_to="ae@beacon.li", email_cc="sdr@beaconli.com"),  # between teammates
        row("email", email_from="news@email.vendor.example", email_to="rep@beacon.li"),  # bulk mail
        row("email", email_from=None),
    ], KINDS)  # fmt: skip
    assert sides(events) == [("rep", "email_sent"), ("rep", "email_sent"), ("client", "reply")]
    assert events[2].rep_id == REP  # whose inbox the reply reached


def test_a_call_is_ours_and_a_conversation_only_when_someone_picked_up():
    events = from_activities([
        # Aircall writes several rows for one call: one call, connected by its longest leg.
        row("call", call_id="ac-1", call_duration=0, days=2),
        row("call", call_id="ac-1", call_duration=240, days=2),
        row("call", call_id="ac-2", call_outcome="no_answer", days=1),
        row("call", call_outcome="voicemail"),
    ], KINDS)  # fmt: skip
    assert sorted(sides(events)) == [("client", "conversation"), ("rep", "call"), ("rep", "call"), ("rep", "call")]


def test_messages_follow_their_direction_and_notes_or_field_changes_are_never_engagement():
    events = from_activities([
        row("linkedin"), row("whatsapp", metadata={"direction": "inbound"}), row("note"), row("stage_change"), row("comment"),
    ], KINDS)  # fmt: skip
    assert sides(events) == [("rep", "linkedin"), ("client", "whatsapp")]


def test_held_meetings_count_on_both_sides_a_no_show_is_shown_but_never_counted():
    attendee = uuid.uuid4()
    rows = [
        meeting(days=3, attendees=[{"email": "rep@beacon.li"}, {"email": "ana@acme.com", "contact_id": str(attendee)}]),
        meeting(days=2, status="cancelled"), meeting(days=2, status="rescheduled"), meeting(days=1, internal=True),
        meeting(days=4, status="no_show"), meeting(days=-2), meeting(days=-1, status="cancelled"),
    ]  # fmt: skip
    events, upcoming = from_meetings(rows, NOW)
    assert sorted(sides(events)) == [("client", "meeting"), ("client", "no_show"), ("rep", "meeting")]
    assert all(e.persons == (attendee,) for e in events if e.kind == "meeting") and [m.at for m in upcoming] == [rows[5].scheduled_at]
    assert [e.counts for e in events if e.kind == "no_show"] == [False]


def test_a_meeting_logged_beside_the_calendar_counts_once():
    held, _ = from_meetings([meeting(days=3)], NOW)
    logged = from_activities([row("meeting", days=3.2), row("meeting", days=10)], KINDS)
    merged = merge(logged, held)
    assert len([e for e in merged if e.kind == "meeting"]) == 4  # the calendar's (both sides) and the one ten days ago
    assert [e.at for e in merged] == sorted((e.at for e in merged), reverse=True)


def ours(days: float, channel: str = "email", kind: str = "email_sent", contact_id: uuid.UUID = BUYER) -> Event:
    return Event(NOW - timedelta(days=days), "rep", channel, kind, contact_id, uuid.uuid4(), rep_id=REP)


def theirs(days: float, channel: str = "email", kind: str = "reply", contact_id: uuid.UUID = BUYER) -> Event:
    return Event(NOW - timedelta(days=days), "client", channel, kind, contact_id, uuid.uuid4())


@pytest.mark.parametrize(
    ("events", "upcoming", "state", "reason"),
    [
        ([], [], "not_started", "No touches yet on either side"),
        ([], [Upcoming(uuid.uuid4(), "Kickoff", NOW + timedelta(days=2))], "engaged", "A meeting is booked"),
        ([ours(5), theirs(3)], [], "waiting_on_us", "They reached out 3 days ago; nobody on our side has since"),
        ([ours(5), theirs(0.5)], [], "engaged", "Last heard from them today"),  # not yet a day: give us time to answer
        ([theirs(6), ours(2)], [], "engaged", "Last heard from them 6 days ago"),
        ([theirs(30), ours(20), ours(10)], [], "cooling", "Last heard from them 4 weeks ago · 2 touches from us since"),
        ([ours(9), ours(2)], [], "chasing", "No response yet · 2 touches from us"),
        ([theirs(80), ours(3)], [], "chasing", "No response in 2 months · 1 touch from us since"),
        ([theirs(80), ours(60)], [], "gone_quiet", "Nothing from either side in 2 months"),
        ([theirs(200)], [], "gone_quiet", "Nothing from either side in 6 months"),  # an old reply isn't one we still owe
    ],
)
def test_the_state_reads_both_sides(events, upcoming, state, reason):
    summary = summarize(events, now=NOW, thresholds=Thresholds(), upcoming=upcoming)
    assert (summary.state, summary.reason) == (state, reason)


def test_a_no_show_or_a_future_touch_never_makes_it_look_engaged():
    summary = summarize([theirs(1, channel="meeting", kind="no_show"), theirs(-3), ours(4)], now=NOW, thresholds=Thresholds())
    assert summary.state == "chasing" and summary.last_client is None and summary.since_reply == 1


def test_the_workspace_thresholds_move_the_states():
    events = [theirs(20), ours(18)]
    assert summarize(events, now=NOW, thresholds=Thresholds()).state == "cooling"
    assert summarize(events, now=NOW, thresholds=Thresholds(engaged_days=21, cooling_days=60)).state == "engaged"
    assert summarize([ours(5), theirs(0.5)], now=NOW, thresholds=Thresholds(reply_hours=4)).state == "waiting_on_us"
    assert summarize([ours(20)], now=NOW, thresholds=Thresholds(rep_days=30)).state == "chasing"


def test_bad_thresholds_fall_back_and_cooling_always_outlasts_engaged():
    assert Thresholds.from_settings({"engaged_days": 0, "cooling_days": "x", "rep_days": True, "reply_hours": 999}) == Thresholds()
    assert Thresholds.from_settings({"engaged_days": 30, "cooling_days": 20}).cooling_days == 31
    assert Thresholds.from_settings(None) == Thresholds()


def test_the_counts_trend_and_response_rate():
    other = uuid.uuid4()
    events = [ours(d) for d in (1, 8, 15, 40, 70)] + [theirs(2), theirs(9), theirs(45, contact_id=other), theirs(100)]
    summary = summarize(events, now=NOW, thresholds=Thresholds())
    assert (summary.rep_30d, summary.client_30d, summary.rep_90d, summary.client_90d) == (3, 2, 5, 3)
    assert summary.response_rate_90d == 0.6 and summary.people_engaged_90d == 2 and summary.momentum == "up"
    assert len(summary.weeks) == 12 and sum(w.rep for w in summary.weeks) == 5 and summary.weeks[-1].start <= NOW.date()
    assert summary.channels == {"email": (5, 3)}
    assert summarize([theirs(40), theirs(35), theirs(3)], now=NOW, thresholds=Thresholds()).momentum == "down"


def test_the_topic_reads_whole_words_and_plurals():
    def said(text: str, days: float = 1):
        return SimpleNamespace(created_at=NOW - timedelta(days=days), ai_summary=None, content=text, email_subject=None, metadata=None)

    assert topic([said("Sent the pricing proposal")]) == "Pricing" and topic([said("Two quotes attached")]) == "Pricing"
    assert topic([said("They agreed to start the pilot next week")]) == "POC moving forward"
    assert topic([said("Running on autopilot"), said("It's in my pocket")]) is None
    assert topic([said("Infosec questionnaire attached")]) == "Security or legal" and topic([]) is None


# Rows shaped the way the live writers store them (Instantly's webhook and poller, Aircall, tl;dv, the calendar).


def test_opens_clicks_and_bounces_are_nobodys_touch_and_a_backfilled_reply_is_theirs():
    ours = {"email_from": "rep@beaconli.com", "email_to": "ana@acme.com", "source": "instantly"}
    events = from_activities([
        row("email", days=20, **ours, metadata={"event_type": "email_sent"}),
        row("email", days=19, **ours, metadata={"event_type": "email_opened"}),
        row("email", days=18, **ours, metadata={"event_type": "email_link_clicked"}),
        row("email", days=17, **ours, metadata={"event_type": "email_bounced"}),
        row("email", days=3, **ours, metadata={"event_type": "reply_received"}),  # the poller writes our sender on their reply
        row("email", days=2, email_from="ana@acme.com", source="email_reply"),
        row("email", days=1, **ours, metadata={"event_type": "manual_email_logged", "email_status": "draft"}),
    ], KINDS)  # fmt: skip
    assert sides(events) == [("rep", "email_sent"), ("client", "reply"), ("client", "reply")]
    state = summarize(events, now=NOW, thresholds=Thresholds())
    assert state.state == "waiting_on_us" and state.since_reply == 0


def test_a_call_with_its_transcript_is_one_call_and_never_a_meeting():
    events = from_activities([
        row("call", call_id="ac-9", call_outcome="no_answer", days=2),
        row("transcript", call_id="ac-9", source="aircall", days=2, medium="call"),
    ], KINDS)  # fmt: skip
    assert sorted(sides(events)) == [("client", "conversation"), ("rep", "call")]  # somebody spoke: it was picked up


def test_tldv_and_booking_rows_dont_add_meetings_and_a_calendar_copy_counts_once():
    attendee = str(uuid.uuid4())
    calendar = meeting(days=3, attendees=[{"contact_id": attendee}])
    copy = SimpleNamespace(**{**calendar.__dict__, "id": uuid.uuid4(), "scheduled_at": calendar.scheduled_at + timedelta(minutes=2),
                              "external_source": "tldv", "external_source_id": "tl-1", "status": "completed"})  # fmt: skip
    cancelled = SimpleNamespace(**{**calendar.__dict__, "id": uuid.uuid4(), "status": "cancelled"})
    held, _ = from_meetings([cancelled, copy, calendar], NOW)
    assert sorted(sides(held)) == [("client", "meeting"), ("rep", "meeting")]
    logged = from_activities([
        row("meeting", source="tldv", metadata={"meeting_id": "tl-1"}, days=0.1),  # synced late: still that meeting
        row("transcript", source="tldv", days=0.1),
        row("meeting", source="instantly", metadata={"event_type": "lead_meeting_booked"}, days=0.5),
    ], KINDS, tldv_meetings=frozenset({"tl-1"}))  # fmt: skip
    assert logged == []


def test_a_call_from_them_is_theirs_and_a_booked_meeting_doesnt_answer_their_email():
    events = from_activities([row("call", call_outcome="missed", metadata={"data_direction": "inbound"}, days=1)], KINDS)
    assert sides(events) == [("client", "call")]
    booked = [Upcoming(uuid.uuid4(), "Demo", NOW + timedelta(days=20))]
    summary = summarize([ours(5), theirs(3)], now=NOW, thresholds=Thresholds(), upcoming=booked)
    assert summary.state == "waiting_on_us" and summary.next_meeting is not None


def test_a_calendar_change_our_side_made_is_our_move_and_ends_waiting_on_us():
    # OneTrust proposed a new time (Google's notice arrives as their email); the rep accepted it in the calendar a day later.
    proposal = from_activities([row("email", email_from="ana@onetrust.example", email_to="rep@beacon.li", days=2)], KINDS)
    accepted = meeting(days=-5)
    accepted.rep_moved_at = NOW - timedelta(days=1)
    held, coming = from_meetings([accepted], NOW)
    assert sides(held) == [("rep", "calendar")]
    after = summarize(merge(proposal, held), now=NOW, thresholds=Thresholds(), upcoming=coming)
    assert after.state == "engaged" and after.last_rep is not None and after.last_rep.channel == "calendar"
    # Without our move it waits on us, and a cancelled meeting's or a future-dated change counts for nothing.
    assert summarize(proposal, now=NOW, thresholds=Thresholds()).state == "waiting_on_us"
    cancelled, later = meeting(days=-5, status="cancelled"), meeting(days=-5)
    cancelled.rep_moved_at, later.rep_moved_at = NOW - timedelta(days=1), NOW + timedelta(hours=1)
    assert from_meetings([cancelled, later], NOW)[0] == []


def _state_of(*rows) -> str:
    events = from_activities(list(rows), KINDS)
    return summarize(events, now=NOW, thresholds=Thresholds()).state


def test_a_thank_you_or_a_calendar_notice_never_leaves_them_waiting_on_us_but_a_question_does():
    ours = row("email", days=3, email_from="rep@beacon.li", email_to="ana@acme.com")
    # Leadoo: our recap, then "Looks good, thank you!" two minutes later.
    assert _state_of(ours, row("email", days=2.9, email_from="ana@acme.com", email_to="rep@beacon.li", email_subject="Re: Recap", content="Looks good, thank you!")) != "waiting_on_us"
    # OneTrust: the only newer thing is Google Calendar's "new time proposed" notice (and the acceptance, in the calendar).
    assert _state_of(ours, row("email", days=2.9, email_from="ana@acme.com", email_to="rep@beacon.li", email_subject="New Time Proposed: Acme X Beacon - Introduction", content="Ana proposed a new time")) != "waiting_on_us"
    assert _state_of(ours, row("email", days=2.9, email_from="ana@acme.com", email_to="rep@beacon.li", email_subject="Accepted: Acme X Beacon", content="")) != "waiting_on_us"
    # A real question, an action word, or a longer message still does, and so does an old row we have no words for.
    for body in ("Can you send the revised pricing by Friday?", "Please sign and return the NDA.", " ".join(["We have been reviewing the proposal internally and have several points"] * 3)):
        assert _state_of(ours, row("email", days=2.9, email_from="ana@acme.com", email_to="rep@beacon.li", email_subject="Re: Recap", content=body)) == "waiting_on_us", body
    assert _state_of(ours, row("email", days=2.9, email_from="ana@acme.com", email_to="rep@beacon.li")) == "waiting_on_us"


def test_the_thank_you_still_counts_as_their_touch_and_an_earlier_question_we_answered_stays_answered():
    ask = row("email", days=4, email_from="ana@acme.com", email_to="rep@beacon.li", content="Could you send the deck?")
    answered = row("email", days=3.5, email_from="rep@beacon.li", email_to="ana@acme.com")
    thanks = row("email", days=2, email_from="ana@acme.com", email_to="rep@beacon.li", content="Perfect, thanks!")
    summary = summarize(from_activities([ask, answered, thanks], KINDS), now=NOW, thresholds=Thresholds())
    assert summary.state != "waiting_on_us" and summary.last_client is not None and summary.last_client.at == thanks.created_at
    # Their question, our answer, their thank-you, and then another question: waiting again.
    again = row("email", days=1.5, email_from="ana@acme.com", email_to="rep@beacon.li", content="One more thing: what does it cost?")
    assert summarize(from_activities([ask, answered, thanks, again], KINDS), now=NOW, thresholds=Thresholds()).state == "waiting_on_us"


def test_a_stored_read_of_whether_an_email_needs_an_answer_decides_waiting_on_us():
    ours = row("email", days=3, email_from="rep@beacon.li", email_to="ana@acme.com")
    thanks = dict(email_from="ana@acme.com", email_to="rep@beacon.li", email_subject="Re: Recap", days=2.9)
    stored = lambda needs: {"needs_answer": {"v": 1, "answer": needs}}  # noqa: E731
    assert _state_of(ours, row("email", content="Can you send the deck?", metadata=stored(False), **thanks)) != "waiting_on_us"   # read: nothing needed
    assert _state_of(ours, row("email", content="We have a few changes to the contract and would like to talk them through", metadata=stored(True), **thanks)) == "waiting_on_us"                      # read: an answer is needed
    assert _state_of(ours, row("email", content="Looks good, thank you!", **thanks)) != "waiting_on_us"                         # not read: the plain reading


def test_a_thank_you_filed_as_a_reply_is_read_like_any_other_client_email():
    """Leadoo, 6 Nov: the CRM filed "Looks good, thank you!" as a reply (event_type reply_received), a branch that never asked."""
    ours = row("email", days=3, email_from="rep@beacon.li", email_to="ana@acme.com")
    quoted = "Looks good, thank you!\r\n\r\nHelen\r\n\r\nOn Fri, 6 Nov 2026 at 12:26, Sam <sam@beacon.li> wrote:\r\n\r\n> Can you confirm the Friday walkthrough?"
    for filed in ({"metadata": {"event_type": "reply_received"}}, {"source": "email_reply"}):
        thanks = row("email", days=2.9, email_from="ana@acme.com", email_to="rep@beacon.li", email_subject="Re: Recap", content=quoted, **filed)
        assert _state_of(ours, thanks) != "waiting_on_us", filed
        asked = row("email", days=2.9, email_from="ana@acme.com", email_to="rep@beacon.li", email_subject="Re: Recap", content="Can you send the pricing?", **filed)
        assert _state_of(ours, asked) == "waiting_on_us", filed
        read = row("email", days=2.9, email_from="ana@acme.com", email_to="rep@beacon.li", email_subject="Re: Recap", content="We have a few changes to the contract and would like to talk them through", **{**filed, "metadata": {**filed.get("metadata", {}), "needs_answer": {"v": 1, "answer": True}}})
        assert _state_of(ours, read) == "waiting_on_us", filed   # the model's read decides here too


def test_the_leadoo_thank_you_is_not_waiting_once_it_is_read_as_needing_nothing_in_its_real_shape():
    """The real shape (10 Nov): filed as a reply, a quoted thread whose subject talks of questions."""
    ours = row("email", days=3, email_from="rep@beacon.li", email_to="ana@acme.com")
    quoted = "Looks good, thank you!\r\n\r\nHelen\r\n\r\nOn Fri, 6 Nov 2026 at 12:26, Sam <sam@beacon.li> wrote:\r\n\r\n> 3 quick questions"
    kwargs = dict(days=2.9, email_from="ana@acme.com", email_to="rep@beacon.li", email_subject="Re: Recap and 3 quick questions", content=quoted)
    assert _state_of(ours, row("email", metadata={"event_type": "reply_received", "needs_answer": {"v": 1, "answer": False}}, **kwargs)) != "waiting_on_us"
    assert _state_of(ours, row("email", metadata={"event_type": "reply_received"}, **kwargs)) != "waiting_on_us"  # not read: the plain reading
    assert _state_of(ours, row("email", metadata={"event_type": "reply_received", "needs_answer": {"v": 1, "answer": True}}, **kwargs)) == "waiting_on_us"  # a read of yes still counts

