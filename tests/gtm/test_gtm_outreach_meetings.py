"""S-1.9: the pure parts of the first-meetings-from-outreach rule: who a meeting counts for, and which number each meeting is behind."""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta

from gtm.modules.analytics.meeting_schemas import OutreachMeetingCounts
from gtm.modules.analytics.outreach_meetings import Found, counts, in_kind, mine
from gtm.modules.analytics.window import Window

START = datetime(2026, 11, 9)
WINDOW = Window(START, START + timedelta(days=7))
AE, SDR = uuid.uuid4(), uuid.uuid4()


def found(booked: datetime, at: datetime, status: str | None = "scheduled", ae=AE, sdr=SDR) -> Found:
    return Found(uuid.uuid4(), uuid.uuid4(), None, booked, at, "discovery", status, "t", ae, sdr, booked - timedelta(days=3), "email", sdr)


def test_each_meeting_is_behind_the_right_numbers():
    before, inside, after = START - timedelta(days=5), START + timedelta(days=2), START + timedelta(days=10)
    rows = [
        found(inside, after),  # booked in the period, meeting after it (future)
        found(inside, inside, "completed"),  # booked and held in the period
        found(before, inside, "no_show"),  # booked earlier, meeting in the period: no-show
        found(before, inside, "rescheduled"),
        found(before, inside, "scheduled"),  # still ahead / unmarked: none of held, no-show, rescheduled
    ]
    out = counts(rows, WINDOW, AE, "ae")
    assert out == OutreachMeetingCounts(booked=2, booked_in_period=1, booked_future=1, in_period=4, in_period_booked=1, in_period_earlier=3, held=1, no_show=1, rescheduled=1)
    assert [in_kind(f, WINDOW, "held") for f in rows] == [False, True, False, False, False]


def test_an_ae_is_credited_by_the_account_an_sdr_by_the_outreach_and_anyone_else_by_either():
    other_ae, other_sdr = uuid.uuid4(), uuid.uuid4()
    one = found(START, START, ae=AE, sdr=other_sdr)
    two = found(START, START, ae=other_ae, sdr=SDR)
    assert mine([one, two], WINDOW, AE, "ae") == [one] and mine([one, two], WINDOW, SDR, "sdr") == [two]
    assert mine([one, two], WINDOW, AE, "admin") == [one] and mine([one, two], WINDOW, SDR, "admin") == [two]
