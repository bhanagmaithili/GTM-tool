"""When audits run by themselves. One hourly beat asks which audits are due; the run itself is the ordinary ``audits_run.start``.

Schedules: daily, weekly (on ``schedule_day``, 0 = Monday), monthly (the first), and the event ones (``before_event``, ``before_publish``, ``after_posted``, ``after_import``, ``after_event``, ``after_deploy``) that run only when
that part of the CRM calls ``trigger``. An audit is due once per period: any run since the period began, however it ended, counts, so a failing audit does not
retry every hour and spend Studio. Everything here is behind the audit switch and the audit's own switch, both OFF until Rakesh turns them on. Nothing is sent.
"""
from __future__ import annotations

import logging
from datetime import datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.marketing_plan import audits_run, audits_setting
from gtm.modules.marketing_plan.audit_models import AuditRecord, AuditRunRecord
from gtm.platform.errors import Unprocessable
from gtm.platform.types import utc_now_naive

logger = logging.getLogger(__name__)
EVENT_SCHEDULES = ("before_event", "before_publish", "after_posted", "after_import", "after_event", "after_deploy")  # run only when that part of the CRM calls trigger
SCHEDULES = ("manual", "daily", "weekly", "monthly", *EVENT_SCHEDULES)
TIMED = ("daily", "weekly", "monthly")


def period_start(schedule: str, day: int | None, now: datetime) -> datetime | None:
    """When the period that ``now`` is in began (UTC); None for a schedule that is not timed."""
    midnight = now.replace(hour=0, minute=0, second=0, microsecond=0)
    if schedule == "daily":
        return midnight
    if schedule == "weekly":
        return midnight - timedelta(days=(now.weekday() - (day or 0)) % 7)
    if schedule == "monthly":
        return midnight.replace(day=1)
    return None


async def effective(session: AsyncSession, audit: AuditRecord) -> tuple[str, int | None]:
    """(schedule, weekday) an audit really follows: the site audits take the Technical SEO channel's Audit > Run (Weekly on Monday | Monthly); every other audit keeps its own row. No fortnightly, no re-check setting: a re-check is the next scheduled run."""
    if audit.key in audits_setting.APPLIES and audit.schedule in ("weekly", "monthly"):
        run = (await audits_setting.read(session, audit)).run
        return (run, 0 if run == "weekly" else None)
    return audit.schedule, audit.schedule_day


def next_start(schedule: str, day: int | None, now: datetime) -> datetime | None:
    """The beginning of the next period after the one ``now`` is in (UTC); the hourly beat runs the audit at its first tick after it (about 06:00 IST for a Monday)."""
    began = period_start(schedule, day, now)
    if began is None:
        return None
    if schedule == "daily":
        return began + timedelta(days=1)
    if schedule == "weekly":
        return began + timedelta(days=7)
    return (began.replace(day=28) + timedelta(days=4)).replace(day=1)


async def next_run(session: AsyncSession, audit: AuditRecord, now: datetime | None = None) -> datetime | None:
    """When this audit will next start by itself (None for a manual or event-driven one, or while it is off): the next period's start, or this period's own when nothing has run in it yet."""
    now = now or utc_now_naive()
    schedule, day = await effective(session, audit)
    began = period_start(schedule, day, now)
    if began is None or not audit.enabled:
        return None
    ran = await session.scalar(select(func.count()).select_from(AuditRunRecord).where(AuditRunRecord.audit_id == audit.id, AuditRunRecord.started_at >= began))
    return began if not ran else next_start(schedule, day, now)


async def due(session: AsyncSession, now: datetime | None = None) -> list[AuditRecord]:
    now = now or utc_now_naive()
    out = []
    for audit in await session.scalars(select(AuditRecord).where(AuditRecord.schedule.in_(TIMED), AuditRecord.enabled.is_(True)).order_by(AuditRecord.sort_order)):
        schedule, day = await effective(session, audit)
        since = period_start(schedule, day, now)
        if since is None:
            continue
        ran = await session.scalar(select(func.count()).select_from(AuditRunRecord).where(AuditRunRecord.audit_id == audit.id, AuditRunRecord.started_at >= since))
        if not ran:
            out.append(audit)
    return out


async def _start_all(session: AsyncSession, audits: list[AuditRecord], event: dict | None = None, subject: dict | None = None) -> list[str]:
    started = []
    for audit in audits:
        key, audit_id = audit.key, audit.id
        try:
            await audits_run.start(session, audit, None, event=event, subject=subject)
            started.append(key)
        except Unprocessable as why:  # switched off, no agent id yet, already running: skipped without noise
            await session.rollback()
            logger.info("Audit %s not started: %s", key, why.detail)
        except Exception as problem:  # noqa: BLE001  one audit that breaks must not stop the others, nor be retried every hour: a failed run row counts as this period's run
            await session.rollback()
            logger.exception("Audit %s could not be started", key)
            now = utc_now_naive()
            session.add(AuditRunRecord(audit_id=audit_id, status="failed", started_at=now, ended_at=now, error=f"The audit could not be started ({type(problem).__name__}). Ask an admin to check the audit settings."))
            await session.commit()
    return started


async def run_due(session: AsyncSession, now: datetime | None = None) -> list[str]:
    """Start every timed audit that is due. Returns the keys started. Does nothing while the audit switch is off."""
    if not await audits_run.enabled(session):
        return []
    return await _start_all(session, await due(session, now))


async def trigger(session: AsyncSession, schedule: str, event: dict | None = None, subject: dict | None = None) -> list[str]:
    """Start the audits set to run at an event moment (``before_event``, ``before_publish``, ``after_posted``, ``after_import``, ``after_event``, ``after_deploy``). Called by the Events or publish code when that moment comes."""
    if schedule not in EVENT_SCHEDULES or not await audits_run.enabled(session):
        return []
    audits = list(await session.scalars(select(AuditRecord).where(AuditRecord.schedule == schedule, AuditRecord.enabled.is_(True)).order_by(AuditRecord.sort_order)))
    return await _start_all(session, audits, event, subject)
