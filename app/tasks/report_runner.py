"""How a scheduled report task runs: one tick at a time per report.

Beat queues each report every 15 minutes, and a worker backlog (or a second
beat during a rollout) can hand two ticks to workers at once. The send-key
claim (app.services.report_delivery.run_scheduled_send) already stops both
from sending; this lock also stops them building the report twice and racing
for the claim at all.
"""
from __future__ import annotations

from app.core.locks import single_run_lock
from app.tasks._runner import run_async_task

# Above Celery's 3600s hard time limit, so a run that is still sending never
# loses its lock to the next tick.
REPORT_TASK_LOCK_TTL_SECONDS = 3900


def run_report_task(lock_name: str, scheduled: bool, coro) -> dict:
    """Run a report coroutine. Only scheduled ticks take the lock — an ad-hoc
    run with explicit dates/recipients touches no shared bookkeeping."""
    if not scheduled:
        return run_async_task(coro)
    with single_run_lock(lock_name, REPORT_TASK_LOCK_TTL_SECONDS) as acquired:
        if not acquired:
            coro.close()  # never awaited; close it so Python doesn't warn
            return {"status": "skipped", "reason": "already_running"}
        return run_async_task(coro)
