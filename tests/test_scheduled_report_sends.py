"""Scheduled report sends go out exactly once per send key.

Production sent duplicate reports through three separate holes, all fixed by
app.services.report_delivery.run_scheduled_send:

* The pod report's daily and weekly passes shared ONE partial-send slot, and a
  clean pass cleared it — so on the weekly day a weekly success wiped the
  daily's record of who already had it, and the next tick re-sent the daily to
  everyone. Progress is now kept per send key.
* Nothing was claimed before sending, so two overlapping ticks both sent.
* Progress was saved only after the whole loop, so a run that died half way
  re-sent to everyone on retry.

No database: the sync-settings helpers are replaced by an in-memory store that
implements the same compare-and-set rules as their SQL.
"""
from __future__ import annotations

import copy
from contextlib import asynccontextmanager, contextmanager
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from app.services import report_delivery, sync_settings
from app.services.sync_settings import (
    PROGRESS_FIELD,
    REPORT_CLAIM_LEASE_SECONDS,
    covered_recipients,
    progress_with,
    report_slot_fields,
)

NOW = datetime(2026, 10, 24, 2, 0, tzinfo=timezone.utc)  # Sat 07:30 IST


class FakeSyncStore:
    """In-memory stand-in for workspace_settings.sync_schedule_settings."""

    def __init__(self, blob: dict | None = None):
        self.blob = copy.deepcopy(blob or {})

    async def read_block(self, _session, block_key):
        return copy.deepcopy(self.blob.get(block_key) or {})

    async def merge_block(self, _session, block_key, fields):
        self.blob.setdefault(block_key, {}).update(copy.deepcopy(fields))

    async def claim(self, _session, block_key, *, slot, send_key, now, lease_seconds=REPORT_CLAIM_LEASE_SECONDS):
        fields = report_slot_fields(slot)
        block = self.blob.setdefault(block_key, {})
        if (block.get(fields["done"]) or "") == send_key:
            return False
        stale_before = sync_settings._iso(now - timedelta(seconds=lease_seconds))
        if (block.get(fields["claim"]) or "") == send_key and (block.get(fields["claim_at"]) or "") >= stale_before:
            return False
        block[fields["claim"]] = send_key
        block[fields["claim_at"]] = sync_settings._iso(now)
        return True


@pytest.fixture
def store(monkeypatch):
    fake = FakeSyncStore()
    monkeypatch.setattr(report_delivery, "read_sync_settings_block", fake.read_block)
    monkeypatch.setattr(report_delivery, "merge_sync_settings_block", fake.merge_block)
    monkeypatch.setattr(report_delivery, "claim_report_send", fake.claim)
    return fake


def _session():
    return SimpleNamespace(commit=AsyncMock())


def _sender(fail: set[str] | None = None, invalid: set[str] | None = None, crash_after: int | None = None):
    """A fake report send: calls on_result per recipient, like deliver_report."""
    calls: list[list[str]] = []

    async def send(pending, on_result):
        calls.append(list(pending))
        results = []
        for index, recipient in enumerate(pending):
            if crash_after is not None and index == crash_after:
                raise RuntimeError("worker died")
            if recipient in (invalid or set()):
                entry = {"to": recipient, "status": report_delivery.INVALID_RECIPIENT_STATUS}
            elif recipient in (fail or set()):
                entry = {"to": recipient, "status": "failed", "error": "quota"}
            else:
                entry = {"to": recipient, "status": "sent"}
            results.append(entry)
            await on_result(entry)
        return results

    send.calls = calls
    return send


async def _run(store, send, *, key="2026-10-24", slot="", recipients=("a@x.com", "b@x.com", "c@x.com"), now=NOW):
    return await report_delivery.run_scheduled_send(
        _session(),
        block_key="weekly_digest",
        slot=slot,
        send_key=key,
        now=now,
        intended_recipients=list(recipients),
        send=send,
    )


async def test_clean_send_marks_the_key_complete(store):
    send = _sender()
    result = await _run(store, send)

    assert result["status"] == "completed"
    block = store.blob["weekly_digest"]
    assert block["last_scheduled_send_key"] == "2026-10-24"
    assert block[PROGRESS_FIELD] == {}

    again = await _run(store, send)
    assert again == {"status": "skipped", "reason": "already_sent", "send_key": "2026-10-24"}
    assert len(send.calls) == 1


async def test_partial_failure_retries_only_the_missing_recipient(store):
    first = await _run(store, _sender(fail={"b@x.com"}))
    assert first["status"] == "partial_failure"
    assert first["failed_recipients"] == ["b@x.com"]
    block = store.blob["weekly_digest"]
    assert block.get("last_scheduled_send_key") is None
    assert block["claimed_send_key"] is None  # released for the next tick
    assert block[PROGRESS_FIELD] == {"2026-10-24": ["a@x.com", "c@x.com"]}

    retry = _sender()
    second = await _run(store, retry, now=NOW + timedelta(minutes=15))
    assert retry.calls == [["b@x.com"]]
    assert second["status"] == "completed"
    assert store.blob["weekly_digest"]["last_scheduled_send_key"] == "2026-10-24"


async def test_progress_is_saved_per_recipient_so_a_crash_resumes(store):
    with pytest.raises(RuntimeError):
        await _run(store, _sender(crash_after=1))
    block = store.blob["weekly_digest"]
    assert block[PROGRESS_FIELD] == {"2026-10-24": ["a@x.com"]}
    assert block["claimed_send_key"] is None

    retry = _sender()
    await _run(store, retry)
    assert retry.calls == [["b@x.com", "c@x.com"]]


async def test_a_live_claim_stops_an_overlapping_run(store):
    store.blob["weekly_digest"] = {"claimed_send_key": "2026-10-24", "claimed_at": sync_settings._iso(NOW)}
    send = _sender()

    result = await _run(store, send, now=NOW + timedelta(minutes=5))

    assert result["reason"] == "already_claimed"
    assert send.calls == []


async def test_an_abandoned_claim_is_taken_over_and_resumes_from_progress(store):
    # The previous run died mid-send: claim never released, one recipient done.
    store.blob["weekly_digest"] = {
        "claimed_send_key": "2026-10-24",
        "claimed_at": sync_settings._iso(NOW - timedelta(hours=2)),
        PROGRESS_FIELD: {"2026-10-24": ["a@x.com"]},
    }
    send = _sender()

    result = await _run(store, send)

    assert result["status"] == "completed"
    assert send.calls == [["b@x.com", "c@x.com"]]


async def test_malformed_address_is_skipped_not_retried(store):
    send = _sender(invalid={"b@x.com"})

    result = await _run(store, send)

    assert result["status"] == "completed"
    assert result["skipped_invalid_recipients"] == ["b@x.com"]
    assert store.blob["weekly_digest"]["last_scheduled_send_key"] == "2026-10-24"


async def test_legacy_single_slot_progress_is_honoured_and_retired(store):
    store.blob["weekly_digest"] = {"partial_send_key": "2026-10-24", "partial_sent_recipients": ["a@x.com"]}
    send = _sender()

    await _run(store, send)

    assert send.calls == [["b@x.com", "c@x.com"]]
    assert store.blob["weekly_digest"]["partial_send_key"] is None


async def test_daily_and_weekly_slots_never_clear_each_others_progress(store):
    daily_key = "2026-10-24:daily:Asia/Kolkata:07:00"
    weekly_key = "2026-10-24:weekly:Asia/Kolkata:07:00"

    await _run(store, _sender(fail={"b@x.com"}), key=daily_key, slot="daily")
    await _run(store, _sender(), key=weekly_key, slot="weekly")

    block = store.blob["weekly_digest"]
    assert block["last_scheduled_weekly_send_key"] == weekly_key
    assert block[PROGRESS_FIELD] == {daily_key: ["a@x.com", "c@x.com"]}

    retry = _sender()
    await _run(store, retry, key=daily_key, slot="daily", now=NOW + timedelta(minutes=15))
    assert retry.calls == [["b@x.com"]]


def test_progress_map_drops_other_days_and_keeps_same_day_keys():
    block = {
        PROGRESS_FIELD: {
            "2026-10-23:daily:Asia/Kolkata:07:00": ["old@x.com"],
            "2026-10-24:weekly:Asia/Kolkata:07:00": ["w@x.com"],
        }
    }
    progress = progress_with(block, "2026-10-24:daily:Asia/Kolkata:07:00", {"d@x.com"})
    assert progress == {
        "2026-10-24:weekly:Asia/Kolkata:07:00": ["w@x.com"],
        "2026-10-24:daily:Asia/Kolkata:07:00": ["d@x.com"],
    }
    assert covered_recipients(block, "2026-10-24:weekly:Asia/Kolkata:07:00") == {"w@x.com"}


# ── The pod report task end to end (weekly day: daily + weekly) ──────────────


def _pod_settings(store: FakeSyncStore) -> dict:
    from app.services.us_pod_call_report import normalize_sales_report_settings

    return normalize_sales_report_settings(
        {**(store.blob.get("sales_report") or {}), "recipients": ["a@x.com", "b@x.com", "c@x.com"]}
    )


async def test_pod_weekly_day_retry_resends_the_daily_only_to_the_failed_recipient(store, monkeypatch):
    import app.database
    from app.services import us_pod_call_report
    from app.tasks import sales_reports

    @asynccontextmanager
    async def fake_task_session():
        yield _session()

    sent: list[tuple[str, str]] = []
    failing = {("daily", "b@x.com")}

    async def fake_send(_session, _date, *, report_type, recipients, on_result=None, **_kw):
        results = []
        for recipient in recipients:
            ok = (report_type, recipient) not in failing
            entry = {"to": recipient, "status": "sent" if ok else "failed", "error": None if ok else "quota"}
            if ok:
                sent.append((report_type, recipient))
            results.append(entry)
            await on_result(entry)
        return {"report_date": "2026-10-23", "send_results": results}

    monkeypatch.setattr(app.database, "task_session", fake_task_session)
    monkeypatch.setattr(us_pod_call_report, "is_production_environment", lambda: True)
    monkeypatch.setattr(us_pod_call_report, "send_us_pod_call_report_email", fake_send)
    monkeypatch.setattr(
        us_pod_call_report, "load_sales_report_settings", AsyncMock(side_effect=lambda *a, **k: _pod_settings(store))
    )

    first = await sales_reports._async_send_us_pod_call_report(now=NOW)
    assert [r["report_type"] for r in first["results"]] == ["daily", "weekly"]
    assert first["status"] == "partial_failure"  # job health must see the daily miss
    assert sorted(sent) == [("daily", "a@x.com"), ("daily", "c@x.com"),
                            ("weekly", "a@x.com"), ("weekly", "b@x.com"), ("weekly", "c@x.com")]

    sent.clear()
    failing.clear()
    second = await sales_reports._async_send_us_pod_call_report(now=NOW + timedelta(minutes=15))

    assert sent == [("daily", "b@x.com")]
    assert [r.get("reason") for r in second["results"]] == [None, "already_sent"]
    assert second["status"] == "completed"


def test_scheduled_tick_skips_while_another_run_holds_the_lock(monkeypatch):
    from app.tasks import report_runner

    @contextmanager
    def held(*_args, **_kwargs):
        yield False

    monkeypatch.setattr(report_runner, "single_run_lock", held)

    async def never_run():  # pragma: no cover - must not execute
        raise AssertionError("ran despite the lock")

    coro = never_run()
    assert report_runner.run_report_task("report:x", True, coro) == {"status": "skipped", "reason": "already_running"}
    assert coro.cr_frame is None  # closed, not left dangling
