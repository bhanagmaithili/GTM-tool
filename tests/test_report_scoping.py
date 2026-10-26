"""Two scoping bugs that inflated report numbers.

* The performance funnel snapshot counted soft-deleted deals, which every
  other pipeline surface had already dropped.
* The team activity report widened any start date to its whole ISO week, so a
  mid-week "send test" headed "Mon – Tue" counted activity through Sunday.
"""
from datetime import date, datetime

from sqlalchemy.dialects import postgresql

from app.api.v1.endpoints.performance import _funnel_snapshot_stmt
from app.services.team_activity_report import team_activity_report_window


def _sql(stmt) -> str:
    return str(stmt.compile(dialect=postgresql.dialect(), compile_kwargs={"literal_binds": True})).lower()


def test_funnel_snapshot_counts_live_deals_only():
    sql = _sql(_funnel_snapshot_stmt(None))
    assert "deals.deleted_at is null" in sql
    assert "deals.pipeline_type = 'deal'" in sql


def test_mid_week_test_window_ends_on_period_end():
    window = team_activity_report_window(date(2026, 10, 19), date(2026, 10, 20), "Asia/Kolkata")
    assert window.start == datetime(2026, 10, 18, 18, 30)  # Mon 00:00 IST
    assert window.end == datetime(2026, 10, 20, 18, 30)    # Wed 00:00 IST, not next Mon


def test_monday_send_still_covers_the_whole_previous_week():
    window = team_activity_report_window(date(2026, 10, 19), date(2026, 10, 25), "Asia/Kolkata")
    assert window.end == datetime(2026, 10, 25, 18, 30)    # Mon Oct 26 00:00 IST
