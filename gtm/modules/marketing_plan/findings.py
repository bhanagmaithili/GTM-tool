"""What an audit run found, and what becomes of it.

A finding is kept once per audit by its fingerprint (the one Studio sends, else sha1 of audit, channel and a normalised title). A new one becomes a Marketing
task (source "audit_finding") for the channel's owner, else the motion's lead, else the person who ran the audit. One seen again only has its last-seen moved.
One a later successful run no longer shows is marked Fixed and flagged, and its task is closed. The task goes to the audit's named owner when it has one. A dismissed one stays quiet unless its detail changes. Nothing is sent.
"""
from __future__ import annotations

import hashlib
import re
import uuid
from datetime import timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.marketing_plan import audits_scout
from gtm.modules.marketing_plan import items as items_mod
from gtm.modules.marketing_plan.audit_models import AuditRecord, AuditRunRecord, FindingRecord
from gtm.modules.marketing_plan.models import ChannelRecord, MotionRecord
from gtm.platform.types import utc_now_naive

SEVERITIES = ("low", "medium", "high")
DUE = timedelta(days=7)


def _norm(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", text.lower()).strip()


def fingerprint(audit_key: str, channel: str | None, title: str, sent: Any = None) -> str:
    if isinstance(sent, str) and sent.strip():
        return sent.strip()[:64]
    return hashlib.sha1(f"{audit_key}|{_norm(channel or '')}|{_norm(title)}".encode()).hexdigest()


def _hash(detail: str | None) -> str:
    return hashlib.sha1((detail or "").strip().encode()).hexdigest()


def read(raw: Any) -> list[dict[str, Any]]:
    """The findings in what Studio sent: a list of {title, detail, channel, severity, fingerprint}. Rows with no title are skipped."""
    rows = raw.get("findings") if isinstance(raw, dict) else raw if isinstance(raw, list) else []
    out = []
    for row in rows or []:
        if not isinstance(row, dict) or not str(row.get("title") or "").strip():
            continue
        severity = str(row.get("severity") or "medium").lower()
        out.append({"title": str(row["title"]).strip()[:300], "detail": (str(row["detail"]).strip() if row.get("detail") else None), "channel": (str(row["channel"]).strip()[:200] or None) if row.get("channel") else None,
                    "severity": severity if severity in SEVERITIES else "medium", "fingerprint": row.get("fingerprint"), "raw": row,
                    "asset_ref": (str(row.get("asset_ref") or row.get("asset") or row.get("url") or "").strip()[:2000] or None), "screenshot_url": (str(row.get("screenshot_url") or "").strip()[:2000] or None)})  # fmt: skip
    return out


async def _owner(session: AsyncSession, motion: MotionRecord | None, channel: str | None, fallback: uuid.UUID | None, named: uuid.UUID | None = None) -> uuid.UUID | None:
    if named is not None and await _active(session, named):
        return named
    if motion is not None and channel:
        owner = await session.scalar(select(ChannelRecord.owner_user_id).where(ChannelRecord.motion_id == motion.id, ChannelRecord.name == channel))
        if owner:
            return owner
    if motion is not None:
        for raw in motion.lead_user_ids or []:
            try:
                return uuid.UUID(str(raw))
            except ValueError:
                continue
    return fallback


async def owner_for(session: AsyncSession, audit: AuditRecord, channel: str | None, by: uuid.UUID | None) -> uuid.UUID | None:
    """Who a finding of this audit goes to: the named owner, else the channel's owner, else the motion's lead, else the person who ran it."""
    motion = await session.get(MotionRecord, audit.motion_id) if audit.motion_id else None
    return await _owner(session, motion, channel or audit.channel, by, audit.owner_user_id)


async def _active(session: AsyncSession, user_id: uuid.UUID) -> bool:
    from gtm.modules.intent.reply_tasks import in_marketing

    return await in_marketing(session, user_id) is not None  # a Marketing task for anyone else would not show in their My day


async def close_task(session: AsyncSession, finding: FindingRecord) -> None:
    """The finding's task is done when the finding is: a later check no longer shows it. A task someone already closed stays as they left it."""
    if finding.task_id is None:
        return
    from gtm.modules.tasks.repo import tasks

    now = utc_now_naive()
    await session.execute(tasks.update().where(tasks.c.id == finding.task_id, tasks.c.status == "open").values(status="done", completed_at=now, updated_at=now))


async def _task_is_open(session: AsyncSession, task_id: uuid.UUID | None) -> bool:
    if task_id is None:
        return False
    from gtm.modules.tasks.repo import tasks

    return (await session.scalar(select(tasks.c.status).where(tasks.c.id == task_id))) == "open"


async def _task(session: AsyncSession, audit: AuditRecord, finding: FindingRecord, by: uuid.UUID | None, about: str | None = None) -> uuid.UUID | None:
    """The Marketing task for a finding, under the audit's motion. None while tasks cannot carry a program (the finding is kept either way)."""
    if not await items_mod.writable(session) or audit.motion_id is None:
        return None
    from gtm.modules.tasks.repo import tasks

    motion = await session.get(MotionRecord, audit.motion_id)
    named = audit.owner_user_id
    if about:  # a finding about another audit (did not run on schedule) goes to that audit's named owner
        named = await session.scalar(select(AuditRecord.owner_user_id).where(AuditRecord.key == about)) or named
    owner = await _owner(session, motion, finding.channel or audit.channel, by, named)
    if owner is None:
        return None
    channel = finding.channel or audit.channel
    task_id, now = uuid.uuid4(), utc_now_naive()
    await session.execute(tasks.insert().values(
        id=task_id, entity_type="marketing", entity_id=task_id, task_type="manual", title=f"{audit.name}: {finding.title}"[:500], description=finding.detail, status="open",
        priority="high" if finding.severity == "high" else "medium", source="audit_finding", due_at=now + DUE, assigned_to_id=owner, created_by_id=by,
        program=(motion.program_value or motion.key) if motion else None, channel=channel, action_payload={"item_type": "audit_finding", "finding_id": str(finding.id)},
        created_at=now, updated_at=now, workspace="marketing",
    ))  # fmt: skip
    return task_id


async def apply(session: AsyncSession, audit: AuditRecord, run: AuditRunRecord, raw: Any, *, complete: bool) -> None:
    """Take a run's findings in. ``complete`` is true when the run finished cleanly, so findings it did not show can be marked Fixed."""
    now = utc_now_naive()
    rows = read(raw)
    existing = {f.fingerprint: f for f in await session.scalars(select(FindingRecord).where(FindingRecord.audit_id == audit.id))}
    seen: set[str] = set()
    new = 0
    for row in rows:
        fp = fingerprint(audit.key, row["channel"] or audit.channel, row["title"], row["fingerprint"])
        if fp in seen:
            continue
        seen.add(fp)
        found = existing.get(fp)
        reopen = found is not None and (found.status == "fixed" or (found.status == "dismissed" and found.detail_hash != _hash(row["detail"])))
        if found is None:
            found = FindingRecord(audit_id=audit.id, run_id=run.id, fingerprint=fp, title=row["title"], detail=row["detail"], channel=row["channel"], severity=row["severity"], first_seen_at=now,
                                  asset_ref=row["asset_ref"], screenshot_url=row["screenshot_url"])  # fmt: skip
            session.add(found)
            await session.flush()
            new += 1
        elif reopen:
            found.status, found.closed_at, found.closed_by_id, found.flagged = "open", None, None, False
            found.title, found.detail, found.channel, found.severity = row["title"], row["detail"], row["channel"], row["severity"]
            found.asset_ref, found.screenshot_url = row["asset_ref"], row["screenshot_url"]
            new += 1
        elif found.status == "open":
            found.detail, found.severity = row["detail"] or found.detail, row["severity"]
            found.asset_ref, found.screenshot_url = row["asset_ref"] or found.asset_ref, row["screenshot_url"] or found.screenshot_url
        found.last_run_id, found.last_seen_at = run.id, now
        if audit.key == audits_scout.KEY:  # the scout's finding is a thread to answer: a community card with the answerer's task, not a generic audit task
            if found.status == "open" and found.task_id is None:
                found.task_id = await audits_scout.card_for(session, audit, row["raw"], run.started_by_id)
        elif found.status == "open" and (found.task_id is None or (reopen and not await _task_is_open(session, found.task_id))):  # one task per finding; a person closing it does not make a new one each run
            found.task_id = await _task(session, audit, found, run.started_by_id, str(row["raw"].get("owner_audit") or "") or None)
    fixed = 0
    if complete:
        for fp, found in existing.items():
            if fp not in seen and found.status == "open":
                found.status, found.flagged, found.closed_at = "fixed", True, now
                if audit.key != audits_scout.KEY:  # a card's task is closed by answering or skipping the card, not by the thread leaving the scout's results
                    await close_task(session, found)
                fixed += 1
    run.found, run.new_found, run.fixed = len(seen), new, fixed


async def dismiss(session: AsyncSession, finding: FindingRecord, by: uuid.UUID) -> None:
    if finding.status == "dismissed":
        return
    finding.status, finding.closed_at, finding.closed_by_id, finding.detail_hash = "dismissed", utc_now_naive(), by, _hash(finding.detail)


BLOCKING_AUDITS = ("claims", "claims_site", "website_sanity")


async def open_blocking_findings(session: AsyncSession, *, urls: tuple[str, ...] | list[str] = (), asset_ids: tuple[str, ...] | list[str] = ()) -> list[FindingRecord]:
    """Open high-severity findings of the claims and website-sanity audits about these pages or assets. Empty means 'Assured' (gate G10): the publish flow may show 'Staged - ready to go live'.

    A marketing admin can dismiss a finding (with its reason in the log), which unblocks it. Severity is what the audit said; nothing is re-graded here.
    """
    refs = {r.strip() for r in (*urls, *asset_ids) if r and r.strip()}
    if not refs:
        return []
    keys = list(await session.scalars(select(AuditRecord.id).where(AuditRecord.key.in_(BLOCKING_AUDITS))))
    if not keys:
        return []
    return list(await session.scalars(select(FindingRecord).where(FindingRecord.audit_id.in_(keys), FindingRecord.status == "open", FindingRecord.severity == "high", FindingRecord.asset_ref.in_(refs)).order_by(FindingRecord.first_seen_at)))
