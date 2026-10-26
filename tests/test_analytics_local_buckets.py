"""Sales Analytics chart buckets use the workspace calendar, like the window.

The window was already cut at workspace-local midnights, but every bar was
keyed by the UTC date: for an IST workspace, activity between 00:00 and 05:30
IST landed on the previous day's bar, and the last day of an explicit range
had no bar at all (its rows were silently dropped from the chart).
"""
from datetime import date, datetime, timedelta
from types import SimpleNamespace
from zoneinfo import ZoneInfo

from app.api.v1.endpoints.analytics import (
    _build_monthly_unique_funnel_rows,
    _local_date,
    _resolve_analytics_window,
    _rolling_period_starts,
    _start_of_week,
)

IST = ZoneInfo("Asia/Kolkata")


def test_early_ist_activity_belongs_to_the_ist_day():
    # 01:00 IST on Oct 21 is 19:30 UTC on Oct 20.
    assert _local_date(datetime(2026, 10, 20, 19, 30), IST) == date(2026, 10, 21)
    assert _local_date(datetime(2026, 10, 20, 19, 30)) == date(2026, 10, 20)  # no zone: unchanged


def test_explicit_range_gets_a_bar_for_every_local_day_including_the_last():
    start, end = _resolve_analytics_window(7, "2026-10-19", "2026-10-25", tz=IST)
    bucket_end = _local_date(end - timedelta(microseconds=1), IST)  # end is exclusive
    days = _rolling_period_starts(start, end, daily=True, bucket_end_date=bucket_end, tz=IST)
    assert days[0] == date(2026, 10, 19)
    assert days[-1] == date(2026, 10, 25)
    assert len(days) == 7


def test_week_buckets_start_on_the_local_monday():
    # Monday 01:00 IST is still Sunday in UTC.
    assert _start_of_week(datetime(2026, 10, 18, 19, 30), IST) == date(2026, 10, 19)


def test_monthly_funnel_counts_a_milestone_in_its_local_month():
    # 01:30 IST on Sep 1 is still Aug 31 in UTC.
    row = SimpleNamespace(milestone_key="demo_done", first_reached_at=datetime(2026, 8, 31, 20, 0))
    rows = _build_monthly_unique_funnel_rows([row], months=24, tz=IST)
    by_month = {r.month_key: r.demo_done for r in rows}
    assert by_month.get("2026-09") == 1
    assert by_month.get("2026-08") == 0
