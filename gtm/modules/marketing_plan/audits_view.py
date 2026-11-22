"""What the Site audit screen needs from the audit engine, in one read-only place (hand D builds the API on it): the summary tiles, the runs list with the mock's words, and the hidden-findings line.

Findings of the Site audit AND the Website sanity check (the same agent) are listed together. Nothing here writes, sends or spends.
"""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.marketing_plan import audits_schedule, audits_setting, audits_words, findings
from gtm.modules.marketing_plan.audit_models import AuditRecord, AuditRunRecord, FindingRecord

LIST = 10  # runs shown


async def site_audits(session: AsyncSession) -> list[AuditRecord]:
    return list(await session.scalars(select(AuditRecord).where(AuditRecord.key.in_(audits_setting.APPLIES)).order_by(AuditRecord.sort_order)))


def run_state(run: AuditRunRecord) -> str:
    """running | needs_input | failed | done (the run list's status chip)."""
    if run.status == "running":
        return "running"
    said = audits_words.describe(run)
    if said and said["code"] == "needs_input":
        return "needs_input"
    return "failed" if run.status == "failed" else "done"


def pages_checked(run: AuditRunRecord) -> int | None:
    """How many pages the agent says it checked (a count, or the list it sent); None when it did not say."""
    checked = (run.output or {}).get("checked") if isinstance(run.output, dict) else None
    if isinstance(checked, list):
        return len(checked)
    return checked if isinstance(checked, int) and not isinstance(checked, bool) else None


def run_row(run: AuditRunRecord, audit: AuditRecord) -> dict[str, Any]:
    """{id, at, what, status, message, what_to_do}: the refusal words stored on the run when there are some, else the agent's summary or the error; 'No findings: N pages checked on D, nothing wrong.' for a clean run."""
    said = audits_words.describe(run)
    state = run_state(run)
    pages = pages_checked(run)
    if said:
        message, todo = said["text"], said["what_to_do"]
    elif state == "done" and not run.found and pages:
        message, todo = audits_words.no_findings(pages, f"{run.started_at.day} {run.started_at:%b}"), "Nothing."
    elif state == "done":
        message, todo = (run.summary or f"{run.found} findings"), "Shown in Findings."
    elif state == "running":
        message, todo = "Running.", "Wait for it to finish."
    else:
        message, todo = (run.error or "The audit did not finish."), "Run now, or wait."
    out = run.output if isinstance(run.output, dict) else {}
    what = f"{audit.name}, part {out['part']} of {out['of']}" if isinstance(out.get("of"), int) and out["of"] > 1 and out.get("part") else audit.name  # a run of 10 pages is two calls of 5
    return {"id": run.id, "at": run.started_at, "what": what, "status": state, "message": message, "what_to_do": todo, "warnings": list((run.output or {}).get("warnings") or []) if isinstance(run.output, dict) else []}


async def summary(session: AsyncSession, now: datetime | None = None) -> dict[str, Any]:
    """``{next_run, stats{open, high, medium, low, pages_checked, fixed_since}, hidden_count, hidden_level, hidden_text, runs[...]}``.
    ``open`` and the severity counts are the findings a person is shown (open, not hidden below "Show findings at least"); ``fixed_since`` is what the last finished run marked Fixed."""
    audits = await site_audits(session)
    ids = [a.id for a in audits]
    by_id = {a.id: a for a in audits}
    rows = list(await session.scalars(select(FindingRecord).where(FindingRecord.audit_id.in_(ids), FindingRecord.status == "open"))) if ids else []
    shown = [f for f in rows if not (f.meta or {}).get(findings.HIDDEN)]
    runs = list(await session.scalars(select(AuditRunRecord).where(AuditRunRecord.audit_id.in_(ids)).order_by(AuditRunRecord.started_at.desc()).limit(LIST))) if ids else []
    finished = next((r for r in runs if r.status == "succeeded" and audits_words.describe(r) is None), None)
    site = next((a for a in audits if a.key == "site"), None)
    counts = [await findings.hidden_count(session, a) for a in audits]  # (n, level) per audit; the level is the one Technical SEO setting for both
    hidden_total, level = sum(n for n, _ in counts), (counts[0][1] if counts else audits_setting.DEFAULT)
    next_at = await audits_schedule.next_run(session, site, now) if site else None
    return {
        "next_run": next_at,
        "stats": {"open": len(shown), "high": sum(f.severity == "high" for f in shown), "medium": sum(f.severity == "medium" for f in shown), "low": sum(f.severity == "low" for f in shown),
                  "pages_checked": pages_checked(finished) if finished else None, "fixed_since": finished.fixed if finished else 0},
        "hidden_count": hidden_total, "hidden_level": level, "hidden_text": audits_words.hidden(hidden_total, level) if hidden_total else None,
        "runs": [run_row(r, by_id[r.audit_id]) for r in runs],
    }


async def finding_ids_hidden(session: AsyncSession) -> set[uuid.UUID]:
    """The ids of the open findings hidden by the threshold (D shows them behind "Show them")."""
    ids = [a.id for a in await site_audits(session)]
    rows = await session.scalars(select(FindingRecord).where(FindingRecord.audit_id.in_(ids), FindingRecord.status == "open")) if ids else []
    return {f.id for f in rows if (f.meta or {}).get(findings.HIDDEN)}
