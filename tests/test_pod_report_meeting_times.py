"""The pod report's "Call details" meeting time is the right meeting, labelled.

Meeting times are stored as naive UTC and were printed as-is with no zone, so
a 10:00 AM Chicago demo read "03:00 PM". And with no upcoming meeting the
code meant to show the most recent past one but kept the oldest.
"""
from datetime import datetime
from types import SimpleNamespace
from uuid import uuid4
from zoneinfo import ZoneInfo

from app.services.us_pod_call_report import _deal_meeting_times, _meeting_time_label

NOW = datetime(2026, 10, 20, 12, 0)


def _meetings(deal_id, *times):
    return [SimpleNamespace(deal_id=deal_id, scheduled_at=t) for t in sorted(times)]


def test_most_recent_past_meeting_wins_when_nothing_is_upcoming():
    deal = uuid4()
    times = _deal_meeting_times(
        _meetings(deal, datetime(2026, 10, 1, 15), datetime(2026, 10, 14, 15), datetime(2026, 10, 7, 15)), NOW
    )
    assert times[deal] == datetime(2026, 10, 14, 15)


def test_earliest_upcoming_meeting_beats_any_past_one():
    deal = uuid4()
    times = _deal_meeting_times(
        _meetings(deal, datetime(2026, 10, 14, 15), datetime(2026, 10, 28, 15), datetime(2026, 10, 22, 15)), NOW
    )
    assert times[deal] == datetime(2026, 10, 22, 15)


def test_meeting_time_is_shown_in_the_label_zone_with_its_name():
    assert _meeting_time_label(datetime(2026, 10, 22, 15, 0), ZoneInfo("America/Chicago")) == "Oct 22, 10:00 AM CDT"
    assert _meeting_time_label(datetime(2026, 10, 22, 15, 0), ZoneInfo("Asia/Kolkata")) == "Oct 22, 08:30 PM IST"
