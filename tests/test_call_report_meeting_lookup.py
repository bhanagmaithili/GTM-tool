"""A booked call with no deal behind it showed Pending in the daily call report although its meeting was on the calendar (prod, 25 Nov: 8 of 13 in three weeks, mostly night-shift bookings
whose deal came later). The report now looks the meeting up from the prospect and the account. Only reads."""
from datetime import datetime, timedelta
from types import SimpleNamespace

from app.services.us_pod_call_report import meeting_after_call

CALL = datetime(2026, 11, 20, 18, 0)


def _m(days: float, *emails: str):
    return SimpleNamespace(scheduled_at=CALL + timedelta(days=days), attendees=[{"name": "x", "email": e} for e in emails])


def test_it_prefers_the_meeting_the_prospect_is_invited_to():
    meetings = [_m(1, "someone.else@acme.com"), _m(4, "Dana@Acme.com", "rep@beacon.li")]
    assert meeting_after_call(CALL, "dana@acme.com", meetings) == CALL + timedelta(days=4)


def test_without_an_invite_it_takes_the_first_meeting_on_the_account_after_the_call():
    assert meeting_after_call(CALL, "dana@acme.com", [_m(-3, "dana@acme.com"), _m(2, "other@acme.com"), _m(5, "x@acme.com")]) == CALL + timedelta(days=2)


def test_a_meeting_before_the_call_is_never_the_one_it_booked():
    assert meeting_after_call(CALL, "dana@acme.com", [_m(-1, "dana@acme.com"), _m(-10)]) is None


def test_it_copes_with_no_meetings_no_email_and_odd_attendee_data():
    assert meeting_after_call(CALL, None, []) is None
    odd = SimpleNamespace(scheduled_at=CALL + timedelta(days=1), attendees=None)
    assert meeting_after_call(CALL, None, [odd]) == CALL + timedelta(days=1)
    junk = SimpleNamespace(scheduled_at=CALL + timedelta(days=2), attendees=["not a dict", None, {"email": None}])
    assert meeting_after_call(CALL, "dana@acme.com", [junk]) == CALL + timedelta(days=2)
