"""System Health must show red when a scheduled job fails without raising.

Reports returned {"status": "partial_failure"} when recipients were missed,
RecoTap returned {"status": "partial"/"error"}, and Instantly returned
{"status": "ok", "errors": N} with a revoked key. Celery recorded all of them
as successes, so the panel stayed green while nothing was working.
"""
from __future__ import annotations

from contextlib import asynccontextmanager
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from app.tasks import job_health_signals as jhs

RECOTAP = "app.tasks.recotap.sync_recotap"
SCHEDULE = {
    "sync-recotap-daily": {"task": RECOTAP},
    "sync-recotap-full-weekly": {"task": RECOTAP, "kwargs": {"full": True}},
    "send-weekly-crm-digest": {"task": "app.tasks.weekly_digest.send_weekly_digest"},
}


def _app():
    return SimpleNamespace(conf=SimpleNamespace(beat_schedule=SCHEDULE))


# ── Failure statuses ─────────────────────────────────────────────────────────


def test_report_partial_failure_is_a_failure_naming_the_recipients():
    reason = jhs._failure_reason(
        {"status": "partial_failure", "results": [{"failed_recipients": ["a@beacon.li"]}]}
    )
    assert reason.startswith("partial_failure")
    assert "a@beacon.li" in reason


def test_sync_partial_names_the_failed_step():
    reason = jhs._failure_reason({"status": "partial", "pull": {"status": "error", "error": "401"}})
    assert "pull: 401" in reason


@pytest.mark.parametrize(
    "retval", [{"status": "ok"}, {"status": "completed"}, {"status": "skipped"}, None, "ok"]
)
def test_clean_and_skipped_runs_are_not_failures(retval):
    assert jhs._failure_reason(retval) is None


def test_postrun_records_a_returned_failure_as_failure(monkeypatch):
    recorded = []

    async def fake_record(*args):
        recorded.append(args)

    monkeypatch.setattr(jhs, "_record", fake_record)
    task = SimpleNamespace(name="app.tasks.weekly_digest.send_weekly_digest", app=_app())

    jhs._on_postrun(
        task_id="t1", task=task, state="SUCCESS", args=[], kwargs={},
        retval={"status": "partial_failure", "failed_recipients": ["x@beacon.li"]},
    )

    job_key, status, error, _duration, skip = recorded[0]
    assert (job_key, status, skip) == ("app.tasks.weekly_digest.send_weekly_digest", "failure", None)
    assert "x@beacon.li" in error


# ── One row per beat entry ───────────────────────────────────────────────────


def test_tasks_run_by_two_beat_entries_get_a_row_each():
    assert jhs._job_key(_app(), RECOTAP, [], {}) == "sync-recotap-daily"
    assert jhs._job_key(_app(), RECOTAP, [], {"full": True}) == "sync-recotap-full-weekly"
    assert jhs._job_key(_app(), RECOTAP, [], {"full": False}) is None  # ad-hoc call


def test_single_entry_tasks_keep_their_task_name_row():
    name = "app.tasks.weekly_digest.send_weekly_digest"
    assert jhs._job_key(_app(), name, [], {"period_start": "2026-10-19"}) == name


# ── RecoTap / Instantly surface total failure ────────────────────────────────


@asynccontextmanager
async def _fake_session():
    yield SimpleNamespace()


def _patch_recotap(monkeypatch, failing: set[str]):
    import app.database
    from app.clients import recotap as recotap_client
    from app.services import recotap, recotap_activities, recotap_deals

    def step(name):
        async def run(_session, **_kwargs):
            if name in failing:
                raise RuntimeError(f"{name} down")
            return {"done": name}
        return run

    monkeypatch.setattr(app.database, "task_session", _fake_session)
    monkeypatch.setattr(recotap_client.RecotapClient, "configured", lambda self: True)
    for name in ("pull_into_db", "link_recotap_accounts", "sync_crm_journey", "register_deal_stages", "push_crm_status"):
        monkeypatch.setattr(recotap, name, step(name))
    monkeypatch.setattr(recotap_deals, "push_deals", step("push_deals"))
    monkeypatch.setattr(recotap_activities, "push_activities", step("push_activities"))


async def test_recotap_partial_run_reports_partial(monkeypatch):
    from app.tasks import recotap as recotap_task

    _patch_recotap(monkeypatch, failing={"push_deals"})
    out = await recotap_task._sync(full=False)
    assert out["status"] == "partial"
    assert out["push_deals"]["status"] == "error"
    assert jhs._failure_reason(out) is not None


async def test_recotap_run_where_every_step_fails_raises(monkeypatch):
    from app.tasks import recotap as recotap_task

    _patch_recotap(
        monkeypatch,
        failing={"pull_into_db", "link_recotap_accounts", "sync_crm_journey", "register_deal_stages",
                 "push_crm_status", "push_deals", "push_activities"},
    )
    with pytest.raises(recotap_task.RecotapSyncFailed):
        await recotap_task._sync(full=False)


async def test_instantly_sync_with_every_campaign_failing_raises(monkeypatch):
    from app.clients.instantly import InstantlyError
    from app.tasks import instantly_sync

    sequences = [SimpleNamespace(instantly_campaign_id=f"c{i}", contact_id=None) for i in range(3)]

    class Result:
        def scalars(self):
            return SimpleNamespace(all=lambda: sequences)

    session = SimpleNamespace(execute=AsyncMock(return_value=Result()), commit=AsyncMock())

    @asynccontextmanager
    async def fake_task_session():
        yield session

    class RevokedKeyClient:
        is_mock = False

        async def get_campaign(self, campaign_id):
            raise InstantlyError(401, "unauthorized")

        async def get_campaign_analytics(self, campaign_id=None):
            raise InstantlyError(401, "unauthorized")

    monkeypatch.setattr(instantly_sync.settings, "INSTANTLY_API_KEY", "revoked")
    monkeypatch.setattr(instantly_sync, "task_session", fake_task_session)
    monkeypatch.setattr(instantly_sync, "InstantlyClient", RevokedKeyClient)

    with pytest.raises(instantly_sync.InstantlySyncFailed):
        await instantly_sync._async_sync_active_campaigns()
