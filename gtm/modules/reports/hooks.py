"""What the classic scheduled jobs, and the previews in Settings → Reports, ask the rebuilt reports.

The classic jobs keep the schedule, the period, the recipients, the send claim, the non-production
allowlist and Gmail delivery. Once a report is switched to the rebuilt version they take its
subject and body from here instead of building their own; until then each call returns None.
"""
from __future__ import annotations

from datetime import UTC, date, datetime
from zoneinfo import ZoneInfo

from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.reports import activity_report, digest, layouts, pod_report
from gtm.modules.reports import settings as report_settings
from gtm.modules.reports.periods import Period
from gtm.modules.reports.render import Email
from gtm.modules.reports.schemas import ActivityPreview, DigestPreview, ReportEmail


def _mail(mail: Email) -> ReportEmail:
    return ReportEmail(subject=mail.subject, html=mail.html, text=mail.text)


def _zone(name: str | None, default: str) -> ZoneInfo:
    try:
        return ZoneInfo(name or default)
    except (KeyError, ValueError):
        return ZoneInfo(default)


async def _switch(session: AsyncSession, report: str) -> tuple[bool, bool]:
    """(sends the rebuilt version, carries the what-changed note)."""
    row = await report_settings.record(session)
    engine, _ = report_settings.engine_of(row, report)
    return engine == "new", report_settings.notes_due(row, report, datetime.now(UTC).date())


async def pod_email(session: AsyncSession, block_key: str, report_type: str, start: date, end: date) -> Email | None:
    """The rebuilt pod email for a classic send (block "sales_report" or "india_sales_report")."""
    pod = pod_report.BLOCK_POD.get(block_key)
    if pod is None:
        return None
    new, notes = await _switch(session, pod)
    if not new:
        return None
    report = await pod_report.build(session, pod, Period(report_type, start, end))
    return layouts.pod_email(report, await report_settings.targets(session), notes=notes)


async def activity_email(session: AsyncSession, start: date, end: date, tz_name: str | None) -> Email | None:
    new, notes = await _switch(session, "activity")
    if not new:
        return None
    report = await activity_report.build(session, start, end, _zone(tz_name, activity_report.DEFAULT_ZONE))
    return layouts.activity_email(report, await report_settings.targets(session), notes=notes)


async def digest_email(session: AsyncSession, start: date, end: date, tz_name: str | None) -> Email | None:
    new, notes = await _switch(session, "digest")
    if not new:
        return None
    return layouts.digest_email(await digest.build(session, start, end, _zone(tz_name, digest.DEFAULT_ZONE)), notes=notes)


async def activity_preview(session: AsyncSession, start: date, end: date) -> ActivityPreview:
    _, notes = await _switch(session, "activity")
    report = await activity_report.build(session, start, end, await activity_report.zone(session))
    return ActivityPreview(report=report, email=_mail(layouts.activity_email(report, await report_settings.targets(session), notes=notes)))


async def digest_preview(session: AsyncSession, start: date, end: date) -> DigestPreview:
    _, notes = await _switch(session, "digest")
    report = await digest.build(session, start, end, await digest.zone(session))
    return DigestPreview(report=report, email=_mail(layouts.digest_email(report, notes=notes)))
