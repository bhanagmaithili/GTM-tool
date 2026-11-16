"""The weekly Google sync: fetch a Mon-Sun week from Search Console and GA4, and write it into the metric store (asset_metrics per page, mp_metric_value per site).

Rules (approved plan): off by default; read-only calls; a number someone uploaded or typed is never overwritten (manual wins, reported as skipped); a rerun of a
week changes only this job's own rows; a failure is a run row and one task for a person; nothing is written outside the two metric tables, the two sync tables and that task.
"""

from __future__ import annotations

import logging
import uuid
from collections import defaultdict
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.integrations.google_reporting import GoogleReportError, ReportingClient, parse_key
from gtm.modules.google_sync.matcher import page_key
from gtm.modules.google_sync.models import SITE_HOST, GoogleSyncRun, GoogleSyncSettings
from gtm.modules.google_sync.schemas import GoogleSyncUnmatched, GoogleSyncWeek
from gtm.modules.marketing_assets import metrics_parse as mp
from gtm.modules.marketing_assets.metrics_models import AssetMetric
from gtm.modules.marketing_assets.metrics_service import _address_map, upsert_many
from gtm.modules.marketing_plan.metric_models import MetricValueRecord
from gtm.modules.tasks.repo import tasks
from gtm.platform import workspace
from gtm.platform.config import get_settings
from gtm.platform.errors import Unprocessable
from gtm.platform.identity import ADMIN_ROLES, UserRecord
from gtm.platform.secrets import seal, unseal
from gtm.platform.types import utc_now_naive

logger = logging.getLogger(__name__)
BRAND_REGEX = r"beacon\.li|beaconli|beacon li|rare bits"  # 'beacon' alone is NOT in it: too broad
SC_SOURCE, GA4_SOURCE = "search_console", "ga4"
SC_TEXT, GA4_TEXT = "Google sync (Search Console)", "Google sync (GA4)"
SYNC_NOTE = "Google sync"
LOOKBACK_WEEKS = 4
UNMATCHED_SHOWN = 20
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


# ---- weeks --------------------------------------------------------------------------------------------------------------------------------------------


def last_full_week(today: date) -> date:
    """The Monday of the last finished Mon-Sun week."""
    return mp.week_of(today) - timedelta(weeks=1)


def _end(week: date) -> date:
    return week + timedelta(days=6)


def _as_of(week: date) -> datetime:
    return datetime.combine(_end(week), datetime.min.time())


# ---- folding Google's rows onto pages ------------------------------------------------------------------------------------------------------------------


def _fold_search(rows: list[dict[str, Any]]) -> dict[str, dict[str, float]]:
    """Page key to clicks, impressions, ctr, position: variants of one page add up, ctr is recomputed, position is weighted by impressions."""
    acc: dict[str, dict[str, float]] = defaultdict(lambda: {"clicks": 0.0, "impressions": 0.0, "pos": 0.0})
    for row in rows:
        key = page_key((row.get("keys") or [None])[0], SITE_HOST)
        if key is None:
            continue
        impressions = float(row.get("impressions") or 0)
        a = acc[key]
        a["clicks"] += float(row.get("clicks") or 0)
        a["impressions"] += impressions
        a["pos"] += float(row.get("position") or 0) * impressions
    return {
        k: {
            "clicks": a["clicks"],
            "impressions": a["impressions"],
            "ctr": a["clicks"] / a["impressions"] if a["impressions"] else 0.0,
            "position": a["pos"] / a["impressions"] if a["impressions"] else 0.0,
        }
        for k, a in acc.items()
    }


def _fold_ga4(rows: list[dict[str, Any]]) -> dict[str, dict[str, float]]:
    acc: dict[str, dict[str, float]] = defaultdict(lambda: {"sessions": 0.0, "key_events": 0.0})
    for row in rows:
        key = page_key(row.get("landingPage"), SITE_HOST)
        if key is None:
            continue
        acc[key]["sessions"] += float(row.get("sessions") or 0)
        acc[key]["key_events"] += float(row.get("keyEvents") or 0)
    return dict(acc)


def _total(rows: list[dict[str, Any]], field: str) -> float:
    return float(rows[0].get(field) or 0) if rows else 0.0


# ---- one week -----------------------------------------------------------------------------------------------------------------------------------------


async def _write_pages(session: AsyncSession, entries: list[dict[str, Any]]) -> tuple[int, int]:
    """Per-page numbers by upsert. A row someone uploaded or typed (it has an upload or an author) is left alone."""
    if not entries:
        return 0, 0
    existing = {
        (r.asset_id, r.week_start, r.source, r.metric): r
        for r in await session.scalars(
            select(AssetMetric).where(
                AssetMetric.asset_id.in_({e["asset_id"] for e in entries}),
                AssetMetric.week_start.in_({e["week_start"] for e in entries}),
                AssetMetric.source.in_({e["source"] for e in entries}),
                AssetMetric.author_id.is_(None),
            )
        )  # fmt: skip
    }
    mine, skipped = [], 0
    for e in entries:
        row = existing.get((e["asset_id"], e["week_start"], e["source"], e["metric"]))
        if row is not None and (
            row.upload_id is not None or row.created_by_id is not None or (row.note or "") != SYNC_NOTE
        ):
            skipped += 1
        else:
            mine.append(e)
    return await upsert_many(session, mine, None), skipped


async def _write_site(
    session: AsyncSession, week: date, values: list[tuple[str, float, str | None, str]]
) -> tuple[int, int]:
    """Site totals into the metric values. This job's own row for the same key and day is replaced; a number someone else entered for it stays."""
    as_of, written, skipped = _as_of(week), 0, 0
    for key, value, unit, source in values:
        rows = (
            await session.scalars(
                select(MetricValueRecord).where(MetricValueRecord.metric_key == key, MetricValueRecord.as_of == as_of)
            )
        ).all()
        if any(not r.source.startswith("Google sync") for r in rows):
            skipped += 1
            continue
        if rows:
            rows[0].value, rows[0].unit, rows[0].source = Decimal(str(round(value, 4))), unit, source
        else:
            session.add(
                MetricValueRecord(
                    metric_key=key,
                    value=Decimal(str(round(value, 4))),
                    unit=unit,
                    as_of=as_of,
                    source=source,
                    note=SYNC_NOTE,
                )
            )
        written += 1
    await session.flush()
    return written, skipped


async def sync_week(session: AsyncSession, client: ReportingClient, week: date, *, dry_run: bool) -> GoogleSyncWeek:
    """Fetch one Mon-Sun week and write it. A dry run does exactly the same reading and matching, then undoes the writes."""
    config = await settings_row(session)
    start, end = week, _end(week)
    site, prop = config.gsc_site, config.ga4_property
    sc_pages = _fold_search(await client.search_analytics(site, start, end, dimensions=["page"]))
    sc_brandless = _fold_search(
        await client.search_analytics(site, start, end, dimensions=["page"], exclude_query_regex=BRAND_REGEX)
    )
    sc_all = await client.search_analytics(site, start, end, dimensions=[])
    sc_nonbrand = await client.search_analytics(site, start, end, dimensions=[], exclude_query_regex=BRAND_REGEX)
    ga_pages = _fold_ga4(
        await client.ga4_report(prop, start, end, dimensions=["landingPage"], metrics=["sessions", "keyEvents"])
    )
    ga_all = await client.ga4_report(prop, start, end, dimensions=[], metrics=["sessions", "keyEvents"])

    addresses = await _address_map(session)
    pages = set(sc_pages) | set(sc_brandless) | set(ga_pages)
    entries: list[dict[str, Any]] = []
    unmatched: list[GoogleSyncUnmatched] = []
    matched = 0
    for key in sorted(pages):
        asset_id = addresses.get(key)
        if asset_id is None:
            unmatched.append(
                GoogleSyncUnmatched(
                    page=key,
                    clicks=sc_pages.get(key, {}).get("clicks", 0),
                    sessions=ga_pages.get(key, {}).get("sessions", 0),
                )
            )
            continue
        matched += 1
        numbers = [
            (SC_SOURCE, m, sc_pages[key][m]) for m in ("clicks", "impressions", "ctr", "position") if key in sc_pages
        ]
        numbers += [
            (SC_SOURCE, f"nonbrand_{m}", sc_brandless[key][m]) for m in ("clicks", "impressions") if key in sc_brandless
        ]
        numbers += [(GA4_SOURCE, m, ga_pages[key][m]) for m in ("sessions", "key_events") if key in ga_pages]
        entries += [
            {
                "asset_id": asset_id,
                "author_id": None,
                "week_start": week,
                "source": s,
                "metric": m,
                "value": Decimal(str(round(v, 4))),
                "note": SYNC_NOTE,
            }
            for s, m, v in numbers
        ]
    unmatched.sort(key=lambda u: (-(u.clicks + u.sessions), u.page))

    site_totals = {
        "search_console_clicks": _total(sc_all, "clicks"), "search_console_nonbrand_clicks": _total(sc_nonbrand, "clicks"), "search_console_impressions": _total(sc_all, "impressions"),
        "search_console_ctr": _total(sc_all, "ctr") * 100, "search_console_avg_position": _total(sc_all, "position"), "ga4_sessions": _total(ga_all, "sessions"), "ga4_key_events": _total(ga_all, "keyEvents"),
    }  # fmt: skip
    site_rows = [
        (
            k,
            v,
            {"search_console_ctr": "percent", "search_console_avg_position": "position"}.get(k, "count"),
            GA4_TEXT if k.startswith("ga4_") else SC_TEXT,
        )
        for k, v in site_totals.items()
    ]

    nested = await session.begin_nested()
    written_pages, skipped_pages = await _write_pages(session, entries)
    written_site, skipped_site = await _write_site(session, week, site_rows)
    result = GoogleSyncWeek(
        week_start=start, week_end=end, dry_run=dry_run, pages_read=len(pages), pages_matched=matched, page_rows_written=written_pages, page_rows_skipped_manual=skipped_pages,
        site_rows_written=written_site, site_rows_skipped_manual=skipped_site, unmatched=unmatched[:UNMATCHED_SHOWN], site=site_totals,
    )  # fmt: skip
    if dry_run:
        await nested.rollback()
    else:
        await nested.commit()
    return result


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
    """One open task for a person per failed week."""
    key = f"google_sync_failed:{week.isoformat()}"
    if await session.scalar(select(tasks.c.id).where(tasks.c.system_key == key, tasks.c.status == "open").limit(1)):
        return
    task_id = uuid.uuid4()
    await session.execute(tasks.insert().values(
        id=task_id, entity_type="marketing", entity_id=task_id, task_type="manual", title=f"Google sync failed for the week of {week:%d %b %Y}"[:500], description=message, status="open",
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
            result.model_dump(mode="json", exclude={"unmatched", "site"}) | {"unmatched": len(result.unmatched)},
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
    """The Tuesday job: the last full week, and any of the 4 weeks before it that never succeeded. Does nothing while the switch is off. Stops at the first failure."""
    config = await settings_row(session)
    last = last_full_week(today)
    if not config.enabled:
        await _record(session, last, "weekly", "skipped", datetime.now(UTC), error="Switched off.")
        await session.commit()
        return {"status": "off"}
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
    for week in sorted(last - timedelta(weeks=i) for i in range(LOOKBACK_WEEKS + 1)):
        if week in done:
            continue
        outcome = await run_week(session, client, week, kind="weekly")
        ran.append(f"{week.isoformat()}:{outcome}")
        if outcome != "ok":
            return {"status": "failed", "weeks": ran}
    return {"status": "ok", "weeks": ran}
