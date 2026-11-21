"""S-1.9: the pure parts of the first-meetings-from-outreach rule: who a meeting counts for, and which number each meeting is behind."""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta

from gtm.modules.analytics.meeting_schemas import OutreachMeetingCounts
from gtm.modules.analytics.outreach_meetings import Found, counts, in_kind, mine, team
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
    assert out == OutreachMeetingCounts(booked=2, booked_in_period=1, booked_future=1, in_period=4, in_period_booked=1, in_period_earlier=3, held=1, no_show=1, rescheduled=1, goal_per_week=4.0, goal_target=4.0, goal_percent=50.0)
    assert [in_kind(f, WINDOW, "held") for f in rows] == [False, True, False, False, False]


def test_an_ae_is_credited_by_the_account_an_sdr_by_the_outreach_and_anyone_else_by_either():
    other_ae, other_sdr = uuid.uuid4(), uuid.uuid4()
    one = found(START, START, ae=AE, sdr=other_sdr)
    two = found(START, START, ae=other_ae, sdr=SDR)
    assert mine([one, two], WINDOW, AE, "ae") == [one] and mine([one, two], WINDOW, SDR, "sdr") == [two]
    assert mine([one, two], WINDOW, AE, "admin") == [one] and mine([one, two], WINDOW, SDR, "admin") == [two]


def test_goal_percent_scales_with_the_weeks_in_the_period_and_differs_by_role():
    from gtm.modules.analytics.outreach_meetings import goal

    week = Window(START, START + timedelta(days=7))
    month = Window(START, START + timedelta(days=28))
    assert goal(2, week, "ae") == (4.0, 4.0, 50.0) and goal(3, week, "sdr") == (3.0, 3.0, 100.0)
    assert goal(8, month, "ae") == (4.0, 16.0, 50.0)  # four weeks: target 16
    assert goal(1, month, "sdr")[1:] == (12.0, 8.3)
    assert goal(5, week, "admin") == (None, None, None)
    assert goal(1, Window(START, START + timedelta(hours=5)), "ae")[1] == 0.57  # a part day counts as a day over seven


def test_the_team_line_counts_a_meeting_credited_to_an_ae_and_an_sdr_once_and_its_list_is_the_same_set():
    both = found(START + timedelta(days=1), START + timedelta(days=2))  # AE and SDR both hold it
    ae_only = found(START + timedelta(days=1), START + timedelta(days=3), sdr=None)
    other_sdr = uuid.uuid4()
    third = found(START + timedelta(days=2), START + timedelta(days=4), ae=AE, sdr=other_sdr)
    rows = [both, ae_only, third, both]  # the same meeting reached twice must not count twice either
    ae_row, sdr_row = counts(rows, WINDOW, AE, "ae").booked, counts(rows, WINDOW, SDR, "sdr").booked
    assert ae_row + sdr_row > len(team(rows, WINDOW))  # summing the rows would double-count `both`
    assert {f.meeting_id for f in team(rows, WINDOW)} == {both.meeting_id, ae_only.meeting_id, third.meeting_id}
    assert len(team(rows, WINDOW)) == 3
    assert [f.meeting_id for f in team(rows, WINDOW, "held")] == []
