"""Celery task for periodic tl;dv meeting synchronization.

Runs every few minutes via Celery beat, but self-throttles using the
``tldv_sync_interval_minutes`` setting stored in WorkspaceSettings.
Default interval is 5 minutes.  Each successful run records its cursor
(``sync_schedule_settings["tldv_sync"]["last_synced_at"]``) so the next run
only pulls meetings newer than that timestamp (incremental mode).
"""

from __future__ import annotations

import logging
from datetime import datetime, timedelta

from app.celery_app import celery_app
from app.tasks._runner import run_async_task as _run_async_task

logger = logging.getLogger(__name__)

# How far behind the stored cursor each run re-scans. Covers tl;dv's own
# recording upload + processing delay, during which a finished meeting exists
# but is not yet returned by the API. Deliberately much wider than the 5-minute
# sync interval: the cost of overlap is a few deduped rows, the cost of a gap is
# a permanently missing meeting.
CURSOR_OVERLAP = timedelta(hours=6)

# A run stops starting new meetings after this long and records where it got
# to; the next tick resumes there. Without a page budget a first run or a
# post-outage catch-up can be hundreds of meetings, each with two Claude calls.
TLDV_TIME_LIMIT = 1800
TLDV_RUN_BUDGET_SECONDS = 1500
# Overlapping runs (beat ticks every 5 minutes) would race the same meetings.
TLDV_LOCK = "tldv_sync"
TLDV_LOCK_TTL = TLDV_TIME_LIMIT + 100

# Where the cursor lives inside workspace_settings.sync_schedule_settings. It
# used to be the top-level "tldv_last_synced_at" key, written by rewriting the
# whole JSON blob; merge_sync_settings_block only touches this block.
CURSOR_BLOCK = "tldv_sync"
LEGACY_CURSOR_KEY = "tldv_last_synced_at"


def _parse_iso(value) -> datetime | None:
    try:
        return datetime.fromisoformat(str(value)) if value else None
    except ValueError:
        return None


def read_cursor(cfg: dict) -> datetime | None:
    """The stored cursor — the block written now, else the legacy key."""
    block = cfg.get(CURSOR_BLOCK)
    if isinstance(block, dict) and block.get("last_synced_at"):
        return _parse_iso(block.get("last_synced_at"))
    return _parse_iso(cfg.get(LEGACY_CURSOR_KEY))


def cursor_target(result: dict, previous: datetime | None) -> datetime | None:
    """How far the cursor may advance after a run — only past work that happened.

    Base target is when the scan STARTED (a meeting appearing mid-scan was
    never seen). Caps pull it back:
     * resume_from / stopped_early: the run's time budget ran out; meetings
       from here on were never processed.
     * truncated: a page cap stopped listing with older meetings still unseen
       inside the window — advancing past oldest_seen_at would skip them.
     * failed: a poisoned meeting was skipped this run; keep it inside the
       next run's window so it gets retried.
    """
    target = _parse_iso(result.get("sync_started_at")) or datetime.utcnow()
    resume_from = _parse_iso(result.get("resume_from"))
    if resume_from is not None:
        target = min(target, resume_from)
    elif result.get("stopped_early"):
        # Stopped on a meeting with no timestamp: we can't tell how far we got.
        return previous
    if result.get("truncated"):
        oldest_seen = _parse_iso(result.get("oldest_seen_at"))
        if oldest_seen is not None:
            target = min(target, oldest_seen)
    first_failed = _parse_iso(result.get("first_failed_at"))
    if first_failed is not None:
        target = min(target, first_failed)
    return target


@celery_app.task(
    name="app.tasks.tldv_sync.sync_tldv_meetings",
    time_limit=TLDV_TIME_LIMIT,
    soft_time_limit=TLDV_TIME_LIMIT - 60,
)
def sync_tldv_meetings() -> dict:
    """Sync recent tl;dv meetings into Beacon CRM (incremental, self-throttled)."""
    from app.core.locks import single_run_lock

    with single_run_lock(TLDV_LOCK, TLDV_LOCK_TTL) as acquired:
        if not acquired:
            return {"status": "skipped", "reason": "previous tl;dv sync still running"}
        return _run_async_task(_async_sync())


async def _async_sync() -> dict:
    from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
    from sqlalchemy.orm import sessionmaker
    from sqlalchemy import select
    from app.clients.tldv import TldvClient
    from app.config import settings
    from app.models.settings import WorkspaceSettings
    from app.services.sync_settings import merge_sync_settings_block
    from app.services.tldv_sync import sync_tldv_history

    engine = create_async_engine(settings.DATABASE_URL, echo=False)
    SessionLocal = sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

    try:
        async with SessionLocal() as session:
            try:
                row = (await session.execute(select(WorkspaceSettings).where(WorkspaceSettings.id == 1))).scalar_one_or_none()
                cfg: dict = row.sync_schedule_settings if row and isinstance(row.sync_schedule_settings, dict) else {}

                if not cfg.get("tldv_sync_enabled", True):
                    logger.info("tl;dv sync is disabled in settings, skipping")
                    return {"status": "disabled"}

                # Missing credentials is a configuration state, not a failure —
                # report it as a skip so it shows as "Idle: tl;dv API key not
                # configured" rather than a permanent red badge an operator
                # learns to ignore. sync_tldv_history raises ValueError for this
                # (TldvClient.mock), which is indistinguishable from a real
                # error once it reaches the except below, so check it up front.
                if TldvClient().mock:
                    logger.info("tl;dv sync skipped — API key not configured")
                    return {"status": "skipped", "reason": "tl;dv API key not configured"}

                # ── Self-throttle: skip if not enough time has passed ─────────────
                interval_minutes: int = int(cfg.get("tldv_sync_interval_minutes") or 5)
                last_synced_at = read_cursor(cfg)

                if last_synced_at and datetime.utcnow() - last_synced_at < timedelta(minutes=interval_minutes):
                    logger.debug(
                        "tl;dv sync skipped — last ran %s, interval %d min",
                        last_synced_at.isoformat(), interval_minutes,
                    )
                    return {"status": "throttled", "next_run_in_minutes": interval_minutes}

                page_size: int = int(cfg.get("tldv_page_size") or 10)

                # Re-scan a window behind the cursor rather than starting exactly
                # where the last run stopped. A tl;dv meeting becomes visible to
                # the API only after the recording finishes uploading and
                # processing, so its own timestamp can already be older than the
                # cursor by the time we could have seen it. With an exact cursor
                # that meeting is skipped once and then never looked at again —
                # a silently lost call recording, with the task still reporting
                # success. Re-scanning is free: sync_tldv_history dedupes on
                # external_source_id, so a re-seen meeting is a no-op update.
                scan_from = (
                    last_synced_at - CURSOR_OVERLAP if last_synced_at else None
                )

                # No page budget: the window is bounded by time (the cursor),
                # and the run by TLDV_RUN_BUDGET_SECONDS. The tldv_max_pages
                # setting used to cap this at 2 pages (20 meetings), so older
                # meetings were never reached after an outage or on a first run.
                result = await sync_tldv_history(
                    session,
                    page_size=page_size,
                    max_pages=None,
                    since=scan_from,  # None on first run → full lookback
                    time_budget_seconds=TLDV_RUN_BUDGET_SECONDS,
                )

                # ── Advance the cursor only past work that actually happened ──
                target = cursor_target(result, last_synced_at)

                # ── Write the cursor back WITHOUT clobbering concurrent edits ──
                # A single jsonb_set on our own block (see sync_settings): this
                # sync runs for minutes, and writing back the whole settings
                # snapshot it read at the start erased whatever was committed in
                # between — report send-keys (duplicate report sends) and admin
                # settings edits (silently reverted).
                if row and target is not None:
                    await merge_sync_settings_block(
                        session, CURSOR_BLOCK, {"last_synced_at": target.isoformat()}
                    )
                    await session.commit()

                logger.info("tl;dv sync completed: %s", result)
                return result if isinstance(result, dict) else {"status": "ok"}
            except Exception:
                # Re-raise rather than returning {"error": ...}. Swallowing the
                # exception into a return value makes Celery mark the task
                # SUCCESS, which is what job_health records — so a tl;dv sync
                # that has been failing for weeks shows a green badge on the
                # System Health panel. Note the cursor is NOT advanced on this
                # path, so the next run retries the same window.
                logger.exception("tl;dv sync failed")
                raise
    finally:
        await engine.dispose()
