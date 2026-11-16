"""The weekly assurance report (X-10) and the check that an audit did not run on schedule.

Everything is computed from audit runs and findings (their timestamps), so there is no snapshot table: open at the end of a week = first seen by then and not closed by then.
An audit that ran is shown with when, how it ended, findings new / still open / fixed this week, the open ones by severity, and the trend (open now minus open at the end of last week).
"""
from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.marketing_plan import audits_schedule
from gtm.modules.marketing_plan.audit_models import AuditRecord, AuditRunRecord, FindingRecord
from gtm.platform.types import utc_now_naive

GRACE = timedelta(days=1)  # how late a scheduled run may be before it is a finding
FAILS_IN_A_ROW = 2


def week_of(day: date | None = None) -> datetime:
    """Monday 00:00 of the week that holds ``day`` (default: today), UTC."""
    day = day or utc_now_naive().date()
    return datetime.combine(day - timedelta(days=day.weekday()), datetime.min.time())


def _open_at(findings: list[FindingRecord], moment: datetime) -> list[FindingRecord]:
    return [f for f in findings if f.first_seen_at < moment and (f.closed_at is None or f.closed_at >= moment)]


async def report(session: AsyncSession, week: date | None = None) -> dict[str, Any]:
    start = week_of(week)
    end = start + timedelta(days=7)
    rows = []
    for audit in await session.scalars(select(AuditRecord).where(AuditRecord.enabled.is_(True)).order_by(AuditRecord.sort_order, AuditRecord.name)):
        runs = list(await session.scalars(select(AuditRunRecord).where(AuditRunRecord.audit_id == audit.id).order_by(AuditRunRecord.started_at.desc()).limit(10)))
        findings = list(await session.scalars(select(FindingRecord).where(FindingRecord.audit_id == audit.id)))
        if not runs and not findings:
            continue
        mine = [r for r in runs if start <= r.started_at < end]
        open_now = _open_at(findings, end)
        open_before = _open_at(findings, start)
        late = await missed(session, audit)
        rows.append({
            "key": audit.key, "name": audit.name, "slot": audit.slot, "schedule": audit.schedule, "owner_id": audit.owner_user_id,
            "last_run_at": runs[0].started_at if runs else None, "last_status": runs[0].status if runs else None, "runs_this_week": len(mine),
            "failed_in_a_row": failing(runs), "late": late,
            "new": sum(1 for f in findings if start <= f.first_seen_at < end), "fixed": sum(1 for f in findings if f.status == "fixed" and f.closed_at and start <= f.closed_at < end),
            "open": len(open_now), "high": sum(1 for f in open_now if f.severity == "high"), "medium": sum(1 for f in open_now if f.severity == "medium"), "low": sum(1 for f in open_now if f.severity == "low"),
            "trend": len(open_now) - len(open_before),
        })  # fmt: skip
    return {"week_start": start.date(), "rows": rows}


def failing(runs: list[AuditRunRecord]) -> int:
    """How many of the latest runs in a row failed."""
    n = 0
    for run in runs:
        if run.status == "failed":
            n += 1
        elif run.status == "succeeded":
            break
    return n


async def missed(session: AsyncSession, audit: AuditRecord, now: datetime | None = None) -> bool:
    """A timed audit that is on, has an agent (or is a CRM report) and has had no run since its period began plus the grace."""
    from gtm.modules.marketing_plan import audits_run

    now = now or utc_now_naive()
    if audit.schedule not in audits_schedule.TIMED or not audit.enabled or audit.key == "assurance_schedule":
        return False
    if audits_run.blocked(audit, await audits_run.enabled(session)):  # switched off, blocked or no agent: nothing could run, so it is not late
        return False
    return not await session.scalar(select(AuditRunRecord.id).where(AuditRunRecord.audit_id == audit.id, AuditRunRecord.started_at >= expected_since(audit, now)).limit(1))


def expected_since(audit: AuditRecord, now: datetime) -> datetime:
    """The start of the period a run is owed for: this period once the grace has passed, else the one before (a daily audit is only late after a whole day with no run)."""
    since = audits_schedule.period_start(audit.schedule, audit.schedule_day, now) or now
    if now >= since + GRACE:
        return since
    return audits_schedule.period_start(audit.schedule, audit.schedule_day, since - timedelta(seconds=1)) or since


async def schedule_findings(session: AsyncSession) -> dict[str, Any]:
    """The CRM report ``assurance_schedule``: one finding for every audit that did not run on schedule, and for every audit whose last runs failed twice in a row. Each closes itself when the audit has run (or run well)."""
    now = utc_now_naive()
    rows = []
    for audit in await session.scalars(select(AuditRecord).where(AuditRecord.key != "assurance_schedule", AuditRecord.enabled.is_(True))):
        since = expected_since(audit, now) if audit.schedule in audits_schedule.TIMED else now
        if await missed(session, audit, now):
            rows.append({"title": f"Did not run on schedule: {audit.name}", "detail": f"{audit.name} is set to run {audit.schedule.replace('_', ' ')} and has not run since {since:%d %b}.", "severity": "medium", "channel": audit.channel,
                         "fingerprint": f"assurance:late:{audit.key}:{since:%Y%m%d}", "owner_audit": audit.key})  # fmt: skip
        runs = list(await session.scalars(select(AuditRunRecord).where(AuditRunRecord.audit_id == audit.id).order_by(AuditRunRecord.started_at.desc()).limit(5)))
        if failing(runs) >= FAILS_IN_A_ROW:
            rows.append({"title": f"Failed {failing(runs)} times in a row: {audit.name}", "detail": f"Last error: {(runs[0].error or 'none given')[:300]}", "severity": "high", "channel": audit.channel,
                         "fingerprint": f"assurance:failing:{audit.key}", "owner_audit": audit.key})  # fmt: skip
    return {"findings": rows, "summary": f"{len(rows)} audits late or failing.", "complete": True}
