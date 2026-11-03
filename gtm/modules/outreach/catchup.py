"""Go-live day, once (spec 40.8): every outbound step since go-live gets the status it should have had, and what failed because of an old Watchtower goes again.

Changes nothing unless told to apply, and running it again changes nothing more. What a rep decided stays decided: a closed task isn't reopened, a step they skipped or rewrote isn't sent, and nothing goes that a rep didn't approve in those words.
"""
from __future__ import annotations

import uuid
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from sqlalchemy import String, Text, column, or_, select, table, update
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.linkedin_send import queue, versions
from gtm.modules.linkedin_send.models import LinkedInSendItemRecord
from gtm.modules.linkedin_send.vocabulary import APPROVED, BLOCKED, CANCELLED, CONNECT_FIXED_IN, FAILED, NOT_CONNECTED, PROFILE_NOT_FOUND, RETRIED_NOTE, SKIPPED_BY_REP
from gtm.modules.outreach import delivery, making
from gtm.modules.outreach.models import OutreachDraftRecord, SendAttemptRecord
from gtm.modules.outreach.vocabulary import EMAIL_CHANNELS, OPEN_DRAFT, REPLY_CHANNELS
from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.sequences.models import EnrollmentRecord, RunRecord
from gtm.platform.identity import UserRecord

# 2 Nov 2026, 06:00 Pacific.
GO_LIVE = datetime(2026, 11, 2, 14, 0)
NO_CONNECT = "no connect button"
MAY_HAVE_GONE = "This may or may not have gone"
CLOSED_NO_LOG = "This LinkedIn task was closed without a log. If you sent it, mark it done by hand. If you didn't, send it or skip it."
GMAIL_RETRY = "Gmail didn't accept it. Trying again."

_d = OutreachDraftRecord
_e = EnrollmentRecord
_q = LinkedInSendItemRecord
_t = table("tasks", column("id", UUID(as_uuid=True)), column("status", String), column("source", String), column("title", Text), column("assigned_to_id", UUID(as_uuid=True)), column("enrollment_id", UUID(as_uuid=True)), column("step_id", UUID(as_uuid=True)), column("updated_at"), column("delivery_state", String), column("reason_code", String), column("reason_text", Text))
_activities = table("activities", column("contact_id", UUID(as_uuid=True)), column("type", String), column("created_at"))


@dataclass
class Change:
    rep: str
    person: str
    channel: str
    before: str
    after: str
    why: str
    ref: str


@dataclass
class Report:
    before: Counter[tuple[str, str]] = field(default_factory=Counter)
    after: Counter[tuple[str, str]] = field(default_factory=Counter)
    changes: list[Change] = field(default_factory=list)
    left: list[Change] = field(default_factory=list)

    def count(self, rep: str, before: str, after: str) -> None:
        self.before[(rep, before)] += 1
        self.after[(rep, after)] += 1


def _old_watchtower(attempts: list[SendAttemptRecord]) -> bool:
    """Nothing kept which one answered means it answered before this was recorded, when nobody had 0.3.3 running."""
    client = attempts[-1].client if attempts else None
    return client is None or versions.older_than(client, CONNECT_FIXED_IN)


def _old_mistake(item: LinkedInSendItemRecord) -> bool:
    if item.status == FAILED or (item.status == APPROVED and item.attempts > 0):
        return True
    return item.status == NOT_CONNECTED and (item.detail or "").strip().lower().startswith(NO_CONNECT)


def _why_it_stays(draft: OutreachDraftRecord, item: LinkedInSendItemRecord, enrollment: EnrollmentRecord | None, contact: ProspectRecord) -> str | None:
    if draft.status == "discarded" or draft.sent_at is not None:
        return "The rep discarded it, or it's already gone."
    if draft.status == "skipped" and item.status != NOT_CONNECTED:
        return "The rep skipped it."
    if enrollment is None or (enrollment.status != "active" and draft.channel not in REPLY_CHANNELS):
        return "Their campaign is over."
    if contact.do_not_contact:
        return "They're do not contact."
    if (draft.body or "").strip() != (item.text or "").strip():
        return "The words have changed since it was approved, so it needs approving again."
    return None


async def _send_again(session: AsyncSession, draft: OutreachDraftRecord, item: LinkedInSendItemRecord, run: RunRecord | None, attempts: list[SendAttemptRecord], now: datetime) -> None:
    if not attempts:
        # An item back on the queue is one that failed and is due another go.
        queue.record_attempt(session, item, FAILED if item.status == APPROVED else item.status, item.detail, None, item.picked_at, item.updated_at)
    item.status, item.picked_at, item.not_before, item.attempts, item.detail, item.updated_at = APPROVED, None, None, 0, RETRIED_NOTE, now
    # Handed back to the rep after failing, so the approval goes back on: it's the same words.
    draft.approved_by, draft.approved_at = draft.approved_by or item.approved_by, draft.approved_at or item.approved_at
    draft.status, draft.send_note, draft.delivery_state, draft.reason_code, draft.reason_text, draft.updated_at = APPROVED, RETRIED_NOTE, delivery.QUEUED, "watchtower_fix", RETRIED_NOTE, now
    # The campaign has already moved on, so when this goes it ends by itself (engine.advance).
    if run is not None and run.status == "skipped":
        run.status, run.outcome, run.done_at, run.updated_at = "waiting", None, None, now


async def _linkedin(session: AsyncSession, report: Report, since: datetime, *, apply: bool, now: datetime) -> dict[uuid.UUID, Any]:
    rows = (await session.execute(
        select(_q, _d, RunRecord, _e, ProspectRecord, UserRecord.name).join(_d, _d.id == _q.draft_id).outerjoin(RunRecord, RunRecord.id == _d.run_id).outerjoin(_e, _e.id == _d.enrollment_id)
        .join(ProspectRecord, ProspectRecord.id == _q.contact_id).outerjoin(UserRecord, UserRecord.id == _q.rep_user_id)
        .where(_q.status != CANCELLED, _q.approved_at >= since).order_by(_q.approved_at)
    )).all()  # fmt: skip
    # A step approved more than once: only its latest try counts.
    latest = {row[1].id: row for row in rows}
    for item, draft, run, enrollment, contact, name in latest.values():
        attempts = list((await session.scalars(select(SendAttemptRecord).where(SendAttemptRecord.queue_item_id == item.id).order_by(SendAttemptRecord.started_at))).all())
        before = delivery.of_draft(draft, item)
        who, person = name or "No rep", contact.name or "Someone"
        if _old_mistake(item) and _old_watchtower(attempts):
            why_not = _why_it_stays(draft, item, enrollment, contact)
            if why_not is None:
                report.count(who, before, delivery.QUEUED)
                report.changes.append(Change(who, person, draft.channel, before, delivery.QUEUED, RETRIED_NOTE, f"draft {draft.id}"))
                if apply:
                    await _send_again(session, draft, item, run, attempts, now)
                continue
            report.left.append(Change(who, person, draft.channel, before, before, why_not, f"draft {draft.id}"))
        elif item.status in (PROFILE_NOT_FOUND, BLOCKED, NOT_CONNECTED, SKIPPED_BY_REP) and draft.status not in ("discarded", "sent") and draft.delivery_state != delivery.NEEDS_YOU:
            code, words = delivery.linkedin_reason(item.status, item.detail, item.kind)
            report.count(who, before, delivery.NEEDS_YOU)
            report.changes.append(Change(who, person, draft.channel, before, delivery.NEEDS_YOU, words, f"draft {draft.id}"))
            if apply:
                draft.delivery_state, draft.reason_code, draft.reason_text, draft.updated_at = delivery.NEEDS_YOU, code, words, now
            continue
        report.count(who, before, before)
    return latest


async def _tasks(session: AsyncSession, report: Report, since: datetime, *, apply: bool, now: datetime) -> None:
    """A closed manual task on a LinkedIn step: logged is done by hand and is never resent, and not logged is for the rep to say. Our own move to Review & send closed some too, and those aren't the rep's."""
    rows = (await session.execute(
        select(_t.c.id, _t.c.status, _t.c.delivery_state, RunRecord, _e.contact_id, ProspectRecord.first_name, ProspectRecord.last_name, UserRecord.name).select_from(_t)
        .join(RunRecord, (RunRecord.enrollment_id == _t.c.enrollment_id) & (RunRecord.step_id == _t.c.step_id)).join(_e, _e.id == _t.c.enrollment_id).join(ProspectRecord, ProspectRecord.id == _e.contact_id).outerjoin(UserRecord, UserRecord.id == _t.c.assigned_to_id)
        .where(_t.c.source == "cadence", RunRecord.kind == "linkedin", _t.c.status.in_(("completed", "dismissed")), _t.c.updated_at >= since)
    )).all()  # fmt: skip
    for task_id, status, stored, run, contact_id, first, last, name in rows:
        who, person = name or "No rep", " ".join(part for part in (first, last) if part) or "Someone"
        logged = await session.scalar(select(_activities.c.contact_id).where(_activities.c.contact_id == contact_id, _activities.c.type == "linkedin", _activities.c.created_at >= since).limit(1)) is not None
        drafts = (await session.scalars(select(_d).where(_d.run_id == run.id))).all()
        open_ones = [draft for draft in drafts if draft.status in OPEN_DRAFT]
        with_watchtower = await session.scalar(select(_q.id).where(_q.draft_id.in_([draft.id for draft in drafts])).limit(1)) is not None if drafts else False
        if (with_watchtower or open_ones) and not logged:
            continue
        if with_watchtower and not open_ones:
            continue
        before = stored or (delivery.DONE_BY_HAND if status == "completed" else delivery.SKIPPED)
        after, code, words = (delivery.DONE_BY_HAND, "logged_by_hand", None) if logged else (delivery.NEEDS_YOU, "closed_without_log", CLOSED_NO_LOG)
        report.count(who, before, after)
        if stored == after and not open_ones:
            continue
        report.changes.append(Change(who, person, "linkedin_task", before, after, words or "Logged on LinkedIn, so it's never sent again.", f"task {task_id}"))
        if apply:
            await session.execute(update(_t).where(_t.c.id == task_id).values(delivery_state=after, reason_code=code, reason_text=words))
            if logged:
                for draft in open_ones:
                    await queue.cancel_for_draft(session, draft.id, now)
                await making.close_for_run(session, run.id, "done", now)


async def _others(session: AsyncSession, report: Report, since: datetime, seen: set[uuid.UUID], *, apply: bool, now: datetime) -> None:
    """Emails and anything else: a failed send goes again unless it may have gone. What's approved has its real time from the sender, each minute."""
    rows = (await session.execute(
        select(_d, RunRecord, _e, ProspectRecord, UserRecord.name).join(_e, _e.id == _d.enrollment_id).join(ProspectRecord, ProspectRecord.id == _d.contact_id).outerjoin(RunRecord, RunRecord.id == _d.run_id).outerjoin(UserRecord, UserRecord.id == _e.sender_id)
        .where(_d.updated_at >= since, or_(_d.approved_at.is_not(None), _d.status.not_in(("draft", "held"))))
    )).all()  # fmt: skip
    for draft, run, _enrollment, contact, name in rows:
        if draft.id in seen:
            continue
        who, person = name or "No rep", contact.name or "Someone"
        before = delivery.of_draft(draft)
        if draft.status != "failed" or draft.channel not in EMAIL_CHANNELS or draft.bounced_at is not None or draft.sent_at is not None or draft.gmail_message_id:
            report.count(who, before, before)
            continue
        if (draft.error or "").startswith(MAY_HAVE_GONE):
            # A resend could be a second email. Only the rep can look in the Sent folder.
            report.count(who, before, delivery.NEEDS_YOU)
            report.left.append(Change(who, person, draft.channel, before, delivery.NEEDS_YOU, draft.error or "", f"draft {draft.id}"))
            continue
        report.count(who, before, delivery.RETRYING)
        report.changes.append(Change(who, person, draft.channel, before, delivery.RETRYING, GMAIL_RETRY, f"draft {draft.id}"))
        if apply:
            draft.status, draft.error, draft.send_attempts, draft.delivery_state, draft.reason_code, draft.reason_text, draft.updated_at = APPROVED, None, 0, delivery.RETRYING, "gmail_error", GMAIL_RETRY, now
            if run is not None and run.status == "attention":
                run.status, run.attention, run.updated_at = "waiting", None, now


async def run(session: AsyncSession, *, apply: bool, now: datetime, since: datetime = GO_LIVE) -> Report:
    report = Report()
    latest = await _linkedin(session, report, since, apply=apply, now=now)
    await _tasks(session, report, since, apply=apply, now=now)
    await _others(session, report, since, set(latest), apply=apply, now=now)
    await session.flush()
    return report
