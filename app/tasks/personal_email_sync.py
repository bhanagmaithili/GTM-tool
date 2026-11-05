"""
Celery task: sync personal Gmail inbox for a single user.

Flow per user:
  1. Load UserEmailConnection row (token, last_sync_epoch, backfill state)
  2. Cursor: last_sync_epoch, or backfill_days ago on the first run
  3. Read the mailbox forward from the cursor in bounded windows (oldest
     first), committing each message and persisting the cursor as it goes,
     until caught up or the run's time budget is spent
  4. Refresh token if expired, write updated token back to DB
  5. Call process_personal_emails() for matching + gap-fill + task gen
  6. Mark the backfill complete only once the cursor reaches the present

Beat schedule:
  A single beat task `sync-all-personal-inboxes` fires every 10 minutes.
  It loads all active UserEmailConnection rows and enqueues one
  `sync_personal_inbox` task per user. This avoids N dynamic beat entries.
"""
from __future__ import annotations

import logging
import time
from datetime import datetime

from app.celery_app import celery_app
from app.config import settings
from app.tasks._runner import run_async_task as _run_async_task

logger = logging.getLogger(__name__)

# One window holds at most this many messages; a backlog (the 90-day backfill)
# is read as a series of windows instead of one 2,000-message list whose
# overflow was silently dropped while the backfill was marked complete.
PERSONAL_SYNC_WINDOW_CAP = 200
# Stop starting new messages after this long so a run always ends (and persists
# its cursor) well inside the 1500s soft time limit; the next fan-out tick —
# 10 minutes later — picks up where it stopped.
PERSONAL_SYNC_RUN_BUDGET_SECONDS = 900
# Persist the cursor every N messages so even a killed run keeps its progress.
PERSONAL_SYNC_CURSOR_EVERY = 25
PERSONAL_SYNC_TIME_LIMIT = 1800


def _is_invalid_grant(exc: Exception) -> bool:
    message = str(exc).lower()
    return "invalid_grant" in message or "expired or revoked" in message


@celery_app.task(
    name="app.tasks.personal_email_sync.sync_personal_inbox",
    bind=True,
    max_retries=2,
    default_retry_delay=180,
    time_limit=PERSONAL_SYNC_TIME_LIMIT,  # 30 min hard limit (backfill can be large)
    soft_time_limit=1500,
)
def sync_personal_inbox(self, connection_id: str) -> dict:
    """Sync one user's personal Gmail inbox. Called per-user."""
    from app.core.locks import single_run_lock

    # Per-connection overlap guard. The 10-minute fan-out re-enqueues every
    # connection each tick while one sync may legitimately run up to the
    # 30-minute time limit (backfills); without this, two workers sync the same
    # mailbox from the same cursor concurrently. The lock is owner-checked, so
    # a run whose lock already expired can't release a newer run's lock; its
    # TTL sits above time_limit so a killed worker's lock always expires.
    with single_run_lock(f"personal_sync:{connection_id}", PERSONAL_SYNC_TIME_LIMIT + 100) as acquired:
        if not acquired:
            logger.info(
                "Personal email sync for connection %s already in flight; skipping",
                connection_id,
            )
            return {"status": "skipped", "reason": "sync already in flight"}
        try:
            return _run_async_task(_async_sync_inbox(connection_id))
        except Exception as exc:
            if _is_invalid_grant(exc):
                logger.warning(
                    "Personal email sync needs reconnect for connection %s: %s",
                    connection_id,
                    exc,
                )
                _run_async_task(_mark_connection_reconnect_required(connection_id, str(exc)))
                return {"status": "reconnect_required", "reason": "invalid_grant"}
            logger.error("Personal email sync failed for connection %s: %s", connection_id, exc)
            raise self.retry(exc=exc)


@celery_app.task(
    name="app.tasks.personal_email_sync.sync_all_personal_inboxes",
    bind=True,
)
def sync_all_personal_inboxes(self) -> dict:
    """
    Beat-scheduled task. Loads all active UserEmailConnection rows and
    enqueues one sync_personal_inbox task per user.
    """
    try:
        return _run_async_task(_enqueue_all_inboxes())
    except Exception:
        # Re-raise instead of returning {"error": ...}: a swallowed exception
        # makes Celery record SUCCESS, job_health advances last_effective_at,
        # and the System Health panel shows green while zero inboxes sync —
        # the exact blind spot the job_health rework exists to close.
        logger.exception("Failed to enqueue personal inbox syncs")
        raise


async def _enqueue_all_inboxes() -> dict:
    from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
    from sqlalchemy.orm import sessionmaker
    from sqlmodel import select

    from app.models.user_email_connection import UserEmailConnection

    engine = create_async_engine(settings.DATABASE_URL, echo=False)
    SessionLocal = sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

    queued = 0
    try:
        async with SessionLocal() as session:
            # Every connected mailbox, always: since Zippy CC was retired
            # (2026-10-27) this is the only way email reaches the CRM, so there
            # is no workspace switch that pauses it.
            result = await session.execute(
                select(UserEmailConnection.id).where(
                    UserEmailConnection.is_active == True  # noqa: E712
                )
            )
            connection_ids = [str(row.id) for row in result.all()]

        for cid in connection_ids:
            sync_personal_inbox.delay(cid)
            queued += 1

        logger.info("Enqueued %d personal inbox syncs", queued)
        return {"queued": queued}
    finally:
        await engine.dispose()


async def _mark_connection_reconnect_required(connection_id: str, error: str) -> None:
    from app.database import task_session
    from app.models.user_email_connection import UserEmailConnection

    async with task_session() as session:
        conn = await session.get(UserEmailConnection, connection_id)
        if not conn:
            return
        conn.is_active = False
        conn.last_error = f"Reconnect Gmail: {error}"[:500]
        conn.updated_at = datetime.utcnow()
        session.add(conn)
        await session.commit()


class _WindowProgress:
    """Follows one window's pass so the cursor can be persisted mid-window.

    Messages are processed oldest first, so once message N has been attempted
    every earlier message in the window has been too; failures (triaged at the
    end of the window) can only pull the cursor back from there.
    """

    def __init__(self, session, connection, failure_tracker, start_cursor: int, failures: list) -> None:
        self.session = session
        self.connection = connection
        self.failure_tracker = failure_tracker
        self.start_cursor = start_cursor
        self.failures = failures
        self.attempted = 0

    async def on_message_done(self, msg, ok: bool) -> None:
        from app.services.inbox_cursor import next_cursor

        self.attempted += 1
        if ok:
            self.failure_tracker.clear(msg.gmail_id)
        else:
            self.failures.append((msg.gmail_id, msg.internal_date or None))
        if self.attempted % PERSONAL_SYNC_CURSOR_EVERY == 0 and msg.internal_date:
            self.connection.last_sync_epoch = next_cursor(
                window_end=msg.internal_date,
                last_epoch=self.start_cursor,
                held_failures=[d for _gid, d in self.failures],
            )
            await self.session.commit()


async def _sync_calendar(session, connection, user, stats: dict) -> None:
    """Upsert this user's upcoming calendar events. Never blocks the mail sync."""
    from app.clients.google_calendar import fetch_upcoming_events
    from app.services.calendar_sync import sync_calendar_events

    try:
        cal_events, updated_token = await fetch_upcoming_events(
            token_data=connection.token_data,
            client_id=settings.gmail_client_id,
            client_secret=settings.gmail_client_secret,
            days_ahead=60,
            max_results=100,
            # Cancellations and declines come back too, so the matching
            # meetings are marked cancelled instead of staying "scheduled".
            include_cancelled=True,
        )
        # Persist refreshed token if calendar refresh rotated it
        if updated_token is not connection.token_data:
            connection.token_data = updated_token
        if cal_events:
            cal_stats = await sync_calendar_events(
                session=session,
                events=cal_events,
                user_email=connection.email_address,
                owner_user_id=user.id,
            )
            stats["meetings_from_calendar"] = cal_stats["meetings_created"]
            stats["meetings_updated_from_calendar"] = cal_stats["meetings_updated"]
            stats["meetings_cancelled_from_calendar"] = cal_stats.get("meetings_cancelled", 0)
            logger.info(
                "calendar_sync: %s → %d new, %d updated meetings",
                connection.email_address,
                cal_stats["meetings_created"],
                cal_stats["meetings_updated"],
            )
    except Exception as cal_exc:
        if _is_invalid_grant(cal_exc):
            raise
        # Calendar failure must not block email sync
        logger.warning("calendar_sync failed for %s: %s", connection.email_address, cal_exc)


async def _async_sync_inbox(connection_id: str) -> dict:
    import redis
    from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
    from sqlalchemy.orm import sessionmaker

    from app.clients.gmail_inbox import WINDOW_OVERLAP_SECONDS, GmailInboxClient, MessageFetchError
    from app.models.user import User
    from app.models.user_email_connection import UserEmailConnection
    from app.services.inbox_cursor import MessageFailureTracker, next_cursor
    from app.services.personal_email_sync import process_personal_emails

    engine = create_async_engine(settings.DATABASE_URL, echo=False)
    SessionLocal = sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

    try:
        async with SessionLocal() as session:
            connection = await session.get(UserEmailConnection, connection_id)
            if not connection or not connection.is_active:
                return {"status": "skipped", "reason": "connection not found or inactive"}

            user = await session.get(User, connection.user_id)
            if not user or not user.is_active:
                return {"status": "skipped", "reason": "user not found or inactive"}
            # A mailbox on the not-synced list is never read, mail or calendar (Rakesh: "ignore mine completely").
            from gtm.modules.mailboxes import privacy

            if await privacy.is_unsynced(session, user.id):
                return {"status": "skipped", "reason": "mailbox not synced"}

            now = int(time.time())
            # The cursor means "everything Gmail received before this epoch is
            # handled". During a backfill it walks forward from backfill_days
            # ago, run by run, and the backfill is only complete once it
            # reaches the present.
            if connection.last_sync_epoch is not None:
                cursor = connection.last_sync_epoch
            elif not connection.backfill_completed:
                cursor = now - (connection.backfill_days * 86400)
                logger.info(
                    "personal_email_sync: starting backfill for %s (back %d days)",
                    connection.email_address, connection.backfill_days,
                )
            else:
                cursor = now - 600

            failure_tracker = MessageFailureTracker(
                redis.Redis.from_url(settings.REDIS_URL, decode_responses=True),
                f"personal_sync:failures:{connection_id}",
            )
            gmail = GmailInboxClient(
                inbox=connection.email_address,
                token_payload=connection.token_data,
            )
            started = time.monotonic()

            def out_of_time() -> bool:
                return time.monotonic() - started > PERSONAL_SYNC_RUN_BUDGET_SECONDS

            totals: dict = {
                "emails_found": 0,
                "emails_processed": 0,
                "emails_failed": 0,
                "activities_created": 0,
                "contacts_created": 0,
                "companies_created": 0,
                "tasks_created": 0,
                "documents_added": 0,
                "deal_cycle_cleared": 0,
            }
            caught_up = False
            given_up_total = 0
            while True:
                window = gmail.list_window(
                    after_epoch=max(0, cursor - WINDOW_OVERLAP_SECONDS),
                    until_epoch=now,
                    cap=PERSONAL_SYNC_WINDOW_CAP,
                )
                if window.overflow:
                    logger.error(
                        "personal_email_sync: %s received more than %d messages within the minimum "
                        "window ending %s; older messages in it were not listed",
                        connection.email_address, PERSONAL_SYNC_WINDOW_CAP, window.end_epoch,
                    )
                # Persist refreshed token if Google rotated it
                if gmail.updated_token_payload:
                    connection.token_data = gmail.updated_token_payload
                    connection.updated_at = datetime.utcnow()

                messages = []
                failures: list[tuple[str, int | None]] = []
                for gmail_id in window.message_ids:
                    try:
                        msg = gmail.fetch_message(gmail_id)
                    except MessageFetchError as exc:
                        logger.warning(
                            "personal_email_sync: fetching %s failed for %s: %s",
                            gmail_id, connection.email_address, exc.reason,
                        )
                        failures.append((gmail_id, None))
                        continue
                    if msg is not None:
                        messages.append(msg)
                # Oldest first, so the cursor can follow the work.
                messages.sort(key=lambda m: m.internal_date or 0)
                totals["emails_found"] += len(messages)
                totals["emails_failed"] += len(failures)
                window_start_cursor = cursor
                progress = _WindowProgress(session, connection, failure_tracker, window_start_cursor, failures)

                stats = await process_personal_emails(
                    session=session,
                    messages=messages,
                    connection=connection,
                    sync_user=user,
                    on_message_done=progress.on_message_done,
                    should_stop=out_of_time,
                    fetch_attachment=getattr(gmail, "fetch_attachment", None),
                )
                for key in totals:
                    if key in stats:
                        totals[key] += stats[key]

                stopped_early = bool(stats.get("stopped_early"))
                if stopped_early:
                    resume_at = messages[progress.attempted].internal_date
                    window_end = resume_at - 1 if resume_at else window_start_cursor
                else:
                    window_end = window.end_epoch
                held, given_up = failure_tracker.triage(failures)
                given_up_total += len(given_up)
                cursor = next_cursor(window_end=window_end, last_epoch=window_start_cursor, held_failures=held)
                connection.last_sync_epoch = cursor
                connection.updated_at = datetime.utcnow()
                session.add(connection)
                await session.commit()

                if stopped_early or out_of_time():
                    break
                if window.end_epoch >= now:
                    caught_up = True
                    break
                if cursor <= window_start_cursor:
                    # Every message in the window failed — no progress is
                    # possible this run; the held messages are retried next run.
                    break

            # ── Calendar sync (runs every cycle, not just backfill) ───────
            await _sync_calendar(session, connection, user, totals)

            # Update connection state
            if caught_up:
                connection.backfill_completed = True
            if totals["emails_failed"] or given_up_total:
                connection.last_error = (
                    f"{totals['emails_failed']} message(s) failed this run"
                    + (f"; {given_up_total} skipped after repeated failures" if given_up_total else "")
                )[:500]
            else:
                connection.last_error = None
            connection.updated_at = datetime.utcnow()
            session.add(connection)
            await session.commit()

            logger.info(
                "personal_email_sync: %s → %d emails, %d activities, %d contacts, "
                "%d companies, %d tasks, %d meetings (calendar), %d failed, caught_up=%s",
                connection.email_address,
                totals["emails_processed"],
                totals["activities_created"],
                totals["contacts_created"],
                totals["companies_created"],
                totals["tasks_created"],
                totals.get("meetings_from_calendar", 0),
                totals["emails_failed"],
                caught_up,
            )
            return {
                "status": "completed",
                **totals,
                "messages_given_up": given_up_total,
                "caught_up": caught_up,
                "backfill_completed": bool(connection.backfill_completed),
            }

    except Exception as exc:
        # Write error back to connection row so UI can surface it
        try:
            async with SessionLocal() as err_session:
                conn = await err_session.get(UserEmailConnection, connection_id)
                if conn:
                    if _is_invalid_grant(exc):
                        conn.is_active = False
                    conn.last_error = str(exc)[:500]
                    conn.updated_at = datetime.utcnow()
                    err_session.add(conn)
                    await err_session.commit()
        except Exception:
            pass
        raise

    finally:
        await engine.dispose()
