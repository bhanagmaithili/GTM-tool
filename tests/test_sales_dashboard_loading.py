"""Sales Analytics dashboard: attribution must not depend on the rep filter,
and the page must not load whole tables or activity payloads.

* Owner maps were built from the rep-filtered rows, so with the page filtered
  to rep A an activity on rep B's deal fell through to the contact owner (A)
  and A was credited with B's work.
* Every request loaded every activity body and webhook payload in the window
  (twice, with the previous window), every contact twice and every deal twice.

The endpoint runs end to end against a session double that answers each query
by what it selects; anything unrecognised returns no rows.
"""
from __future__ import annotations

import asyncio
from datetime import datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from sqlalchemy.dialects import postgresql

from app.api.v1.endpoints import analytics
from app.core.analytics_defaults import build_default_analytics_settings
from app.services.deal_stages import DEFAULT_DEAL_STAGE_SETTINGS

REP_A, REP_B = uuid4(), uuid4()
DEAL_B, CONTACT_A, COMPANY = uuid4(), uuid4(), uuid4()


def _sql(stmt) -> str:
    return str(stmt.compile(dialect=postgresql.dialect())).lower()


class _Result:
    def __init__(self, rows):
        self._rows = rows

    def all(self):
        return self._rows

    def scalars(self):
        return self

    def scalar_one_or_none(self):
        return None

    def first(self):
        return self._rows[0] if self._rows else None


class _DashboardSession:
    def __init__(self, activity_rows):
        self.activity_rows = activity_rows
        self.statements: list[str] = []
        self.info: dict = {}

    async def execute(self, stmt, *_args, **_kwargs):
        sql = _sql(stmt)
        self.statements.append(sql)
        select_list = sql.split(" from ", 1)[0]
        if "users.role" in select_list:
            return _Result([
                SimpleNamespace(id=REP_A, name="Rep A", email="a@beacon.li", role="sdr", is_active=True),
                SimpleNamespace(id=REP_B, name="Rep B", email="b@beacon.li", role="sdr", is_active=True),
            ])
        if "user_aliases" in sql:
            return _Result([])
        # Who owns what now (the current-owner rule): the contact's account is rep B's.
        if "from companies" in sql and "companies.sdr_id" in select_list:
            return _Result([SimpleNamespace(id=COMPANY, assigned_to_id=REP_B, sdr_id=None)])
        if "from contacts" in sql and "contacts.company_id" in select_list and "assigned_to_id" not in select_list and "region" not in select_list:
            return _Result([SimpleNamespace(id=CONTACT_A, company_id=COMPANY)])
        if "activities.call_id" in select_list and "from activities" in sql:
            return _Result(self.activity_rows)
        if "from deals" in sql and "deals.id in" in sql and "deals.assigned_to_id" in select_list:
            return _Result([SimpleNamespace(id=DEAL_B, assigned_to_id=REP_B, stage="demo_scheduled", company_id=None,
                                            geography="US", pipeline_type="deal", deleted_at=None)])
        if "from contacts" in sql and "contacts.assigned_to_id" in select_list and "group by" not in sql:
            return _Result([SimpleNamespace(id=CONTACT_A, assigned_to_id=REP_A, company_id=None, company_region=None,
                                            created_at=None, outreach_lane=None, sequence_status=None,
                                            instantly_status=None)])
        return _Result([])

    async def commit(self):
        return None


def _aircall_call():
    """A call on rep B's deal, to a contact rep A owns — no creator, no agent."""
    return SimpleNamespace(
        deal_id=DEAL_B, contact_id=CONTACT_A, type="call", source="aircall", external_source="aircall",
        medium="call", event_metadata={}, created_at=datetime.utcnow() - timedelta(hours=1),
        created_by_id=None, aircall_user_name=None, call_id="c1", call_outcome="answered", call_duration=120,
        content=None, email_from=None, email_to=None, email_cc=None, email_bcc=None,
        email_message_id=None, email_subject=None,
    )


@pytest.fixture(autouse=True)
def _stub_settings(monkeypatch):
    monkeypatch.setattr(analytics, "get_analytics_settings", AsyncMock(return_value=build_default_analytics_settings()))
    monkeypatch.setattr(
        analytics, "get_configured_deal_stages", AsyncMock(return_value=[dict(s) for s in DEFAULT_DEAL_STAGE_SETTINGS])
    )
    monkeypatch.setattr(analytics, "backfill_company_stage_milestones", AsyncMock())
    analytics._dashboard_cache_clear()


async def _dashboard(session, **params):
    return await analytics.sales_dashboard(
        session, None, window_days=params.get("window_days", 7), rep_id=params.get("rep_id", []),
        geography=params.get("geography", []), from_date=params.get("from_date"), to_date=params.get("to_date"),
        forecast_granularity="month", force_refresh=True,
    )


async def test_filtering_to_one_rep_does_not_hand_them_a_teammates_activity():
    unfiltered = await _dashboard(_DashboardSession([_aircall_call()]))
    calls = {row.user_id: row.calls for row in unfiltered.rep_activity}
    assert calls.get(REP_B) == 1 and calls.get(REP_A, 0) == 0

    filtered = await _dashboard(_DashboardSession([_aircall_call()]), rep_id=[REP_A])
    assert {row.user_id: row.calls for row in filtered.rep_activity}.get(REP_A, 0) == 0


async def test_dashboard_reads_no_activity_bodies_payloads_or_whole_tables():
    session = _DashboardSession([_aircall_call()])
    await _dashboard(session, window_days=36500)

    activity_reads = [sql for sql in session.statements if "activities.call_id" in sql.split(" from ", 1)[0]]
    assert activity_reads, "the window activity query ran"
    for sql in activity_reads:
        select_list = sql.split(" from ", 1)[0]
        # The payload column only inside the key extraction, the body only as
        # a short prefix of manual logs.
        assert select_list.count("activities.metadata") == select_list.count(
            "jsonb_extract_path_text(activities.metadata"
        )
        assert select_list.count("activities.content") == select_list.count("left(activities.content")
    unscoped = [
        sql for sql in session.statements
        if sql.startswith("select deals.id, deals.stage, deals.company_id \nfrom deals")
        and "where" not in sql
    ]
    assert unscoped == []
    # The current-owner reader (touch_credit) reads who owns what once per request: one pass over contacts, never one per activity.
    assert sum(sql.startswith("select contacts.id, contacts.company_id \nfrom contacts") for sql in session.statements) <= 1


async def test_geography_and_explicit_range_paths_run():
    result = await _dashboard(
        _DashboardSession([_aircall_call()]), rep_id=[REP_A], geography=["America"],
        from_date="2026-10-01", to_date="2026-10-07",
    )
    assert result.from_date == "2026-10-01" and result.to_date == "2026-10-07"


def test_all_time_window_is_capped_at_three_years():
    start, end = analytics._resolve_analytics_window(36500, None, None)
    assert (end - start).days <= analytics.MAX_ANALYTICS_WINDOW_DAYS
    start, end = analytics._resolve_analytics_window(7, "2015-01-01", "2026-10-25")
    assert (end - start).days <= analytics.MAX_ANALYTICS_WINDOW_DAYS


async def test_concurrent_identical_requests_share_one_computation():
    calls = 0
    release = asyncio.Event()

    async def compute():
        nonlocal calls
        calls += 1
        await release.wait()
        return "snapshot"

    first = asyncio.create_task(analytics._coalesced(("k",), compute))
    second = asyncio.create_task(analytics._coalesced(("k",), compute))
    await asyncio.sleep(0)
    release.set()

    assert await first == "snapshot" and await second == "snapshot"
    assert calls == 1
    assert ("k",) not in analytics._DASHBOARD_INFLIGHT


async def test_a_failed_computation_fails_its_followers_and_is_not_kept():
    async def boom():
        await asyncio.sleep(0)
        raise RuntimeError("db down")

    first = asyncio.create_task(analytics._coalesced(("e",), boom))
    second = asyncio.create_task(analytics._coalesced(("e",), boom))
    for task in (first, second):
        with pytest.raises(RuntimeError):
            await task
    assert ("e",) not in analytics._DASHBOARD_INFLIGHT


async def test_rows_for_ids_skips_the_query_when_there_is_nothing_to_look_up():
    session = _DashboardSession([])
    assert await analytics._rows_for_ids(session, analytics.select(analytics.Deal.id), analytics.Deal.id, set()) == []
    assert session.statements == []
    await analytics._rows_for_ids(session, analytics.select(analytics.Deal.id), analytics.Deal.id, {DEAL_B})
    assert "deals.id in" in session.statements[-1]
