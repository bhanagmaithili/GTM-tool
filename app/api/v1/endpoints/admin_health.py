"""Admin-only scheduled-job health endpoint.

Surfaces every beat-scheduled Celery job with its last run, status, and a
computed staleness verdict (ok / stale / failing / unknown) so admins can spot
a silently-dead scheduler in the UI instead of finding out from a colleague.
"""
from __future__ import annotations

from datetime import datetime, timezone

from celery.schedules import crontab
from fastapi import APIRouter
from sqlalchemy import select

from app.celery_app import celery_app
from app.core.dependencies import AdminUser, DBSession
from app.models.job_health import JobHealth

router = APIRouter(prefix="/admin", tags=["admin"])


def utc_iso(value: datetime | None) -> str | None:
    """A stored time as ISO text that says it is UTC. The database keeps naive UTC; without the offset a browser reads it as
    the viewer's own time, so in India every job looked like it last ran about six hours ago."""
    if value is None:
        return None
    return (value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)).isoformat()


def _expected_gap_seconds(sched) -> float:
    """Rough max-expected gap between runs, used only for staleness."""
    if isinstance(sched, (int, float)):
        return float(sched)
    if isinstance(sched, crontab):
        # Specific hour set → runs at most daily; otherwise it's sub-hourly.
        hour = getattr(sched, "_orig_hour", "*")
        return 86400.0 if hour not in ("*", "*/1", None, "") else 3600.0
    return 3600.0


def _schedule_label(sched) -> str:
    if isinstance(sched, (int, float)):
        minutes = int(sched) // 60
        return f"every {minutes} min" if minutes else f"every {int(sched)}s"
    if isinstance(sched, crontab):
        return f"cron(min={sched._orig_minute} hour={sched._orig_hour})"
    return str(sched)


@router.get("/job-health")
async def get_job_health(session: DBSession, _admin: AdminUser) -> dict:
    rows = {
        r.task_name: r
        for r in (await session.execute(select(JobHealth))).scalars().all()
    }
    now = datetime.now(timezone.utc)
    jobs = []
    for beat_name, entry in (celery_app.conf.beat_schedule or {}).items():
        task = entry.get("task")
        sched = entry.get("schedule")
        gap = _expected_gap_seconds(sched)
        # Rows are keyed by beat entry for tasks that several entries run (see
        # job_health_signals._job_key), by task name otherwise. The task-name
        # row is also the fallback while a newly split entry has not run yet.
        r = rows.get(beat_name) or rows.get(task)
        last_run = r.last_run_at if r else None
        last_run_aware = (
            last_run.replace(tzinfo=timezone.utc)
            if last_run is not None and last_run.tzinfo is None
            else last_run
        )

        if r is None or last_run is None:
            staleness = "unknown"
        elif r.last_status == "failure":
            staleness = "failing"
        elif (now - last_run_aware).total_seconds() > (2 * gap + 300):
            staleness = "stale"
        elif r.last_status == "skipped":
            # Running fine, doing nothing. Its own category rather than "ok",
            # because the previous behaviour — reporting these as ok — is what
            # kept tl;dv (nothing imported since April), pre-meeting briefs
            # (none sent all month) and personal inbox sync (off since the
            # previous evening) showing green while reps chased the symptoms.
            staleness = "idle"
        else:
            staleness = "ok"

        jobs.append({
            "beat_name": beat_name,
            "task": task,
            "schedule": _schedule_label(sched),
            "last_run_at": utc_iso(last_run),
            "last_success_at": utc_iso(r.last_success_at) if r else None,
            # When the job last did real work, as opposed to merely running.
            "last_effective_at": utc_iso(r.last_effective_at) if r else None,
            "last_skip_reason": r.last_skip_reason if r else None,
            "last_status": r.last_status if r else None,
            "last_error": r.last_error if r else None,
            "last_duration_ms": r.last_duration_ms if r else None,
            "runs_total": r.runs_total if r else 0,
            "failures_total": r.failures_total if r else 0,
            "skips_total": r.skips_total if r else 0,
            "staleness": staleness,
        })

    order = {"failing": 0, "stale": 1, "idle": 2, "unknown": 3, "ok": 4}
    jobs.sort(key=lambda j: order.get(j["staleness"], 9))
    return {"jobs": jobs, "as_of": utc_iso(now)}
