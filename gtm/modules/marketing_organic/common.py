"""What both screens share: finding the two channels, turning an audit run into the row a person reads (message and what to do), the next scheduled run. Reads only."""
from __future__ import annotations

import re
import uuid
from datetime import date, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.marketing_organic import refusals
from gtm.modules.marketing_organic.schemas import RunOut
from gtm.modules.marketing_plan import channel_types
from gtm.modules.marketing_plan.audit_models import AuditRecord, AuditRunRecord
from gtm.modules.marketing_plan.models import ChannelRecord
from gtm.platform.types import utc_now_naive

AI_TYPE, AUDIT_TYPE = "ai_answers", "audit"
NEEDS_INPUT = re.compile(r"missing required|not provided|unable to audit|input", re.I)  # the agent said an input was missing (the run 'succeeded' with 0 findings)


async def channel_of(session: AsyncSession, kind: str) -> ChannelRecord | None:
    """The plan channel of this registry type (ai_answers: 'AI answers (AEO)'; audit: 'Technical SEO and site fixes'); the first by sort order."""
    for row in await session.scalars(select(ChannelRecord).order_by(ChannelRecord.sort_order, ChannelRecord.name)):
        entry = channel_types.entry_of(row.name)
        if entry is not None and entry.type == kind:
            return row
    return None


async def audit_of(session: AsyncSession, key: str) -> AuditRecord | None:
    return await session.scalar(select(AuditRecord).where(AuditRecord.key == key))


def run_status(run: AuditRunRecord) -> str:
    if run.status == "running":
        return "running"
    if run.status == "failed":
        return "failed"
    said = (run.summary or "").strip()
    if run.found == 0 and said.startswith(("Monitor not run:", "Gaps cannot be found:")):
        return "failed"  # the monitor refused before any paid call: said in its own words
    return "needs_input" if run.found == 0 and NEEDS_INPUT.search(said) else "done"


def run_row(run: AuditRunRecord, what: str | None = None) -> RunOut:
    """One audit run as the Runs table shows it: the result in Studio's own words, and what the person does next."""
    status = run_status(run)
    if status == "running":
        message, todo = "Running now.", "Wait."
    elif status == "failed":
        message, todo = run.error or (run.summary or "").strip() or refusals.no_answer_in_time(), "Run now, or wait for the next run."
    elif status == "needs_input":
        message, todo = (run.summary or "").strip(), "The builder looks at the preflight; you do nothing."
    else:
        message, todo = (run.summary or f"{run.found} findings, {run.new_found} new, {run.fixed} fixed.").strip(), "Shown above." if run.found else "Nothing."
    return RunOut(id=run.id, at=run.started_at, what=what, status=status, message=message, what_to_do=todo)  # type: ignore[arg-type]


async def runs_of(session: AsyncSession, audits: list[AuditRecord], limit: int = 10) -> list[RunOut]:
    if not audits:
        return []
    names = {a.id: a.name for a in audits}
    rows = await session.scalars(select(AuditRunRecord).where(AuditRunRecord.audit_id.in_(list(names))).order_by(AuditRunRecord.started_at.desc()).limit(limit))
    return [run_row(r, names[r.audit_id]) for r in rows]


def next_run(audit: AuditRecord | None, now: datetime | None = None) -> datetime | None:
    """The next scheduled start (06:00 IST = 00:30 UTC) of a weekly audit; None when it is not weekly or is off."""
    if audit is None or not audit.enabled or audit.schedule != "weekly" or audit.schedule_day is None:
        return None
    now = now or utc_now_naive()
    ahead = (audit.schedule_day - now.weekday()) % 7
    when = (now + timedelta(days=ahead)).replace(hour=0, minute=30, second=0, microsecond=0)
    return when if when > now else when + timedelta(days=7)


def day_of(value: datetime | date | None) -> date | None:
    return value.date() if isinstance(value, datetime) else value


def person_id(value: object) -> uuid.UUID | None:
    try:
        return uuid.UUID(str(value))
    except (ValueError, TypeError):
        return None
