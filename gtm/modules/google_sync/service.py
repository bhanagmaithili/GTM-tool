"""The weekly Google sync: fetch a Mon-Sun week from Search Console and GA4, and write it into the metric store (asset_metrics per page, mp_metric_value per site).

Rules (approved plan): off by default; read-only calls; a number someone uploaded or typed is never overwritten (manual wins, reported as skipped); a rerun of a
week changes only this job's own rows; a failure is a run row and one task for a person; nothing is written outside the two metric tables, the two sync tables and that task.
"""

from __future__ import annotations

import logging
import uuid
from datetime import UTC, date, datetime, timedelta
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.integrations.google_reporting import GoogleReportError, ReportingClient, parse_key
from gtm.modules.google_sync.models import GoogleSyncRun, GoogleSyncSettings
from gtm.modules.google_sync.schemas import (
    GoogleSyncBackfillResult,
    GoogleSyncRereadResult,
    GoogleSyncRunView,
    GoogleSyncStatus,
    GoogleSyncTestResult,
    GoogleSyncWeek,
)
from gtm.modules.tasks.repo import tasks
from gtm.platform import workspace
from gtm.platform.config import get_settings
from gtm.platform.errors import Unprocessable
from gtm.platform.identity import ADMIN_ROLES, UserRecord
from gtm.platform.secrets import seal, unseal
from gtm.platform.types import utc_now_naive

logger = logging.getLogger(__name__)
LOOKBACK_WEEKS = 4
RE_READ_WEEKS = 2  # the last finished weeks are read again every run: Google and GA4 settle for days, so the first read of a week can be short
FAILURE_KEY = "google_sync_failed"
BACKFILL_CHUNK = 3  # weeks per press, so a request stays well under a minute
TASK_SOURCE = "google_sync"


# ---- settings and the key ----------------------------------------------------------------------------------------------------------------------------


async def settings_row(session: AsyncSession) -> GoogleSyncSettings:
    row = await session.get(GoogleSyncSettings, 1)
    if row is None:
        row = GoogleSyncSettings(id=1, enabled=False)
        session.add(row)
        await session.flush()
    return row


async def save_key(session: AsyncSession, text: str) -> str:
    """Keep the service account key sealed. Refuses when the CRM has no encryption key (it would be stored as plain text). Returns the account's email, never the key."""
    if not (get_settings().token_encryption_key or "").strip():
        raise Unprocessable(
            "The CRM has no encryption key set (TOKEN_ENCRYPTION_KEY), so the key cannot be saved safely. Ask whoever deploys to set it."
        )
    try:
        key = parse_key(text)
    except ValueError as error:
        raise Unprocessable(str(error)) from error
    row = await settings_row(session)
    row.service_account_key, row.service_account_email = seal(text), str(key["client_email"])
    return row.service_account_email


async def stored_key(session: AsyncSession) -> dict[str, Any] | None:
    plain = unseal((await settings_row(session)).service_account_key)
    if not plain:
        return None
    try:
        return parse_key(plain)
    except ValueError:
        return None


from gtm.modules.google_sync import sync
from gtm.modules.google_sync.indexing import check_indexing  # noqa: E402
from gtm.modules.google_sync.sync import GA4_TEXT, SC_TEXT, SYNC_NOTE, _as_of, _end, last_full_week  # noqa: E402,F401


async def sync_week(session: AsyncSession, client: ReportingClient, week: date, *, dry_run: bool) -> GoogleSyncWeek:
    """One Mon-Sun week with the saved site and property. A dry run does the same reading and matching, then undoes the writes."""
    config = await settings_row(session)
    return await sync.sync_week(
        session,
        client,
        week,
        dry_run=dry_run,
        site=config.gsc_site,
        prop=config.ga4_property,
        calculator_event=config.calculator_event,
    )


# ---- runs, the schedule and failures --------------------------------------------------------------------------------------------------------------


async def _admin_fallback(session: AsyncSession) -> uuid.UUID | None:
    """The first active Marketing head, else the first active admin (same rule as the Measure tasks)."""
    for roles in (("marketing_head",), tuple(ADMIN_ROLES)):
        found = await session.scalar(
            select(UserRecord.id)
            .where(UserRecord.is_active.is_(True), UserRecord.role.in_(roles))
            .order_by(UserRecord.id)
            .limit(1)
        )
        if found:
            return found
    return None


async def _failure_task(session: AsyncSession, week: date, message: str, now: datetime) -> None:
    """ONE open task for a person, however many weeks fail: a later failure updates its title and text."""
    key = FAILURE_KEY
    title = f"Google sync failed for the week of {week:%d %b %Y}"[:500]
    existing = await session.scalar(
        select(tasks.c.id).where(tasks.c.system_key == key, tasks.c.status == "open").limit(1)
    )
    if existing:
        await session.execute(
            tasks.update().where(tasks.c.id == existing).values(title=title, description=message, updated_at=now)
        )
        return
    task_id = uuid.uuid4()
    await session.execute(tasks.insert().values(
        id=task_id, entity_type="marketing", entity_id=task_id, task_type="manual", title=title, description=message, status="open",
        priority="medium", source=TASK_SOURCE, system_key=key, due_at=now + timedelta(days=2), assigned_to_id=await _admin_fallback(session), created_at=now, updated_at=now, workspace=workspace.MARKETING,
    ))  # fmt: skip


async def _record(
    session: AsyncSession,
    week: date,
    kind: str,
    status: str,
    started: datetime,
    counts: dict[str, Any] | None = None,
    error: str | None = None,
) -> None:
    now = datetime.now(UTC)
    session.add(
        GoogleSyncRun(
            id=uuid.uuid4(),
            week_start=week,
            kind=kind,
            status=status,
            counts=counts or {},
            error=error,
            started_at=started,
            finished_at=now,
        )
    )
    config = await settings_row(session)
    if status != "skipped":
        config.last_synced_at, config.last_week_start, config.last_status, config.last_error = now, week, status, error
    await session.flush()


async def run_week(session: AsyncSession, client: ReportingClient, week: date, *, kind: str) -> str:
    """A real run of one week, recorded. A failure is recorded with a plain message and a task, and does not raise."""
    started = datetime.now(UTC)
    try:
        result = await sync_week(session, client, week, dry_run=False)
        try:  # a refused inspection must not cost the week's other numbers
            indexing_counts = await check_indexing(
                session, client, (await settings_row(session)).gsc_site, week, dry_run=False
            )
        except GoogleReportError as error:
            indexing_counts = {"error": str(error)}
    except GoogleReportError as error:
        await session.rollback()
        message = str(error)
    except Exception:  # noqa: BLE001 - recorded and handed to a person, not hidden
        logger.exception("Google sync failed for the week of %s", week)
        await session.rollback()
        message = "The sync hit an unexpected error. It is in the server log."
    else:
        await _record(
            session,
            week,
            kind,
            "ok",
            started,
            result.model_dump(mode="json", exclude={"unmatched", "site"})
            | {"unmatched": len(result.unmatched), "indexing": indexing_counts},
        )
        now = utc_now_naive()  # a run succeeded: the one open failure task is done
        await session.execute(
            update(tasks)
            .where(tasks.c.system_key == FAILURE_KEY, tasks.c.status == "open")
            .values(status="completed", completed_at=now, updated_at=now)
        )
        await session.commit()
        return "ok"
    await _record(session, week, kind, "failed", started, error=message)
    await _failure_task(session, week, message, utc_now_naive())
    await session.commit()
    return "failed"


async def _done_weeks(session: AsyncSession, since: date) -> set[date]:
    return set(
        (
            await session.scalars(
                select(GoogleSyncRun.week_start).where(GoogleSyncRun.status == "ok", GoogleSyncRun.week_start >= since)
            )
        ).all()
    )


async def scheduled(session: AsyncSession, make_client: Any, today: date) -> dict[str, Any]:
    """The Tuesday job: the last full week and the one before it (read again, as the first read can be short), plus any of the 4 weeks before that which never succeeded. Does nothing and records nothing while the switch is off. Stops at the first failure."""
    config = await settings_row(session)
    last = last_full_week(today)
    if not config.enabled:
        return {"status": "off"}  # nothing is recorded and nothing is called while it is off
    key = await stored_key(session)
    if key is None:
        await _record(session, last, "weekly", "failed", datetime.now(UTC), error="No service account key is saved.")
        await _failure_task(
            session,
            last,
            "The Google sync is on but no service account key is saved. An admin pastes it on the Control panel Google screen.",
            utc_now_naive(),
        )
        await session.commit()
        return {"status": "failed"}
    client = make_client(key)
    done = await _done_weeks(session, last - timedelta(weeks=LOOKBACK_WEEKS))
    ran: list[str] = []
    again = {
        last - timedelta(weeks=i) for i in range(RE_READ_WEEKS)
    }  # read again even if done: the rows are this job's own, replaced in place
    for week in sorted(last - timedelta(weeks=i) for i in range(LOOKBACK_WEEKS + 1)):
        if week in done and week not in again:
            continue
        outcome = await run_week(session, client, week, kind="weekly")
        ran.append(f"{week.isoformat()}:{outcome}")
        if outcome != "ok":
            return {"status": "failed", "weeks": ran}
    return {"status": "ok", "weeks": ran}


async def reread(session: AsyncSession) -> GoogleSyncRereadResult:
    """One press = the Tuesday job's own read of the last 2 finished weeks (the same ``run_week``: its own rows are replaced in place, typed or uploaded numbers are never touched). Needs a saved key, not the switch."""
    client, last = await _need_client(session), last_full_week(datetime.now(UTC).date())
    out = GoogleSyncRereadResult(weeks=[], site_rows_written=0, site_rows_skipped_manual=0, page_rows_written=0, page_rows_skipped_manual=0)
    for week in sorted(last - timedelta(weeks=i) for i in range(RE_READ_WEEKS)):
        if await run_week(session, client, week, kind="manual") != "ok":
            out.failed = (await settings_row(session)).last_error or "Google did not answer."
            break
        run = await session.scalar(select(GoogleSyncRun).where(GoogleSyncRun.week_start == week, GoogleSyncRun.kind == "manual").order_by(GoogleSyncRun.finished_at.desc()).limit(1))
        counts = run.counts if run else {}
        out.weeks.append(week)
        out.site_rows_written += int(counts.get("site_rows_written", 0))
        out.site_rows_skipped_manual += int(counts.get("site_rows_skipped_manual", 0))
        out.page_rows_written += int(counts.get("page_rows_written", 0))
        out.page_rows_skipped_manual += int(counts.get("page_rows_skipped_manual", 0))
    return out


# ---- what the Control panel screen uses -----------------------------------------------------------------------------------------------------------------


def make_client(key: dict[str, Any]) -> ReportingClient:
    from gtm.integrations.google_reporting import GoogleReporting

    return GoogleReporting(key)


async def status(session: AsyncSession) -> GoogleSyncStatus:
    row = await settings_row(session)
    runs = (await session.scalars(select(GoogleSyncRun).order_by(GoogleSyncRun.finished_at.desc()).limit(8))).all()
    return GoogleSyncStatus(
        enabled=row.enabled, gsc_site=row.gsc_site, ga4_property=row.ga4_property, has_key=bool(row.service_account_key), service_account_email=row.service_account_email,
        calculator_event=row.calculator_event,
        can_save_key=bool((get_settings().token_encryption_key or "").strip()), last_synced_at=row.last_synced_at, last_week_start=row.last_week_start, last_status=row.last_status,
        last_error=row.last_error, recent=[GoogleSyncRunView(week_start=r.week_start, kind=r.kind, status=r.status, error=r.error, finished_at=r.finished_at) for r in runs],
    )  # fmt: skip


async def set_calculator_event(session: AsyncSession, name: str | None) -> None:
    (await settings_row(session)).calculator_event = (name or "").strip() or None


async def set_enabled(session: AsyncSession, enabled: bool) -> None:
    row = await settings_row(session)
    if enabled and not row.service_account_key:
        raise Unprocessable("Save the service account key first.")
    row.enabled = enabled


async def _need_client(session: AsyncSession) -> ReportingClient:
    key = await stored_key(session)
    if key is None:
        raise Unprocessable("Save the service account key first.")
    return make_client(key)


async def test_connection(session: AsyncSession) -> GoogleSyncTestResult:
    """One small read-only report from each Google API. Writes nothing."""
    client, config, week = (
        await _need_client(session),
        await settings_row(session),
        last_full_week(datetime.now(UTC).date()),
    )
    out = {}
    for name, call in (
        ("search_console", lambda: client.search_analytics(config.gsc_site, week, _end(week), dimensions=[])),
        ("ga4", lambda: client.ga4_report(config.ga4_property, week, _end(week), dimensions=[], metrics=["sessions"])),
    ):
        try:
            await call()
            out[name] = "ok"
        except GoogleReportError as error:
            out[name] = str(error)
    return GoogleSyncTestResult(**out)


async def dry_run(session: AsyncSession, week: date | None) -> GoogleSyncWeek:
    """The same read and matching as a real run for one finished week; nothing is kept."""
    today, chosen = datetime.now(UTC).date(), week or last_full_week(datetime.now(UTC).date())
    if chosen.weekday() != 0 or _end(chosen) >= today:
        raise Unprocessable("Pick the Monday of a week that has finished.")
    return await sync_week(session, await _need_client(session), chosen, dry_run=True)


async def _missing(session: AsyncSession, weeks: int) -> list[date]:
    """Finished weeks in the range with no successful run, oldest first."""
    last = last_full_week(datetime.now(UTC).date())
    wanted = [last - timedelta(weeks=i) for i in range(weeks - 1, -1, -1)]
    done = await _done_weeks(session, wanted[0])
    return [w for w in wanted if w not in done]


async def backfill(session: AsyncSession, weeks: int, *, dry_run: bool) -> GoogleSyncBackfillResult:
    """Fill in past weeks, a few at a time, oldest first. A dry run reads the next few and keeps nothing; a real run syncs them and can be pressed again until nothing remains. Safe to repeat."""
    todo = await _missing(session, weeks)
    chunk = todo[:BACKFILL_CHUNK]
    if not chunk:
        return GoogleSyncBackfillResult(dry_run=dry_run, missing=0, remaining=0, previews=[], done=[])
    client = await _need_client(session)
    if dry_run:
        previews = [await sync_week(session, client, week, dry_run=True) for week in chunk]
        await session.rollback()
        return GoogleSyncBackfillResult(
            dry_run=True, missing=len(todo), remaining=len(todo), previews=previews, done=[]
        )
    done: list[date] = []
    failed = None
    for week in chunk:
        if await run_week(session, client, week, kind="backfill") != "ok":
            failed = (await settings_row(session)).last_error or "Google did not answer."
            break
        done.append(week)
    return GoogleSyncBackfillResult(
        dry_run=False, missing=len(todo), remaining=len(todo) - len(done), previews=[], done=done, failed=failed
    )
