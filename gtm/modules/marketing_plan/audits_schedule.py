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

from gtm.modules.marketing_plan import audits_run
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


async def due(session: AsyncSession, now: datetime | None = None) -> list[AuditRecord]:
    now = now or utc_now_naive()
    out = []
    for audit in await session.scalars(select(AuditRecord).where(AuditRecord.schedule.in_(TIMED), AuditRecord.enabled.is_(True)).order_by(AuditRecord.sort_order)):
        since = period_start(audit.schedule, audit.schedule_day, now)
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
