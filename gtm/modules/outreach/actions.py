"""What a rep does to a draft on Review & send. Nothing here sends an email: approving only says it may go (spec 21.6)."""
from __future__ import annotations

import uuid
from datetime import datetime
from difflib import SequenceMatcher

from sqlalchemy import String, Text, column, table
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts.models import AccountRecord
from gtm.modules.outreach import drafter, making, page, system_tasks
from gtm.modules.outreach.models import OutreachDraftRecord
from gtm.modules.outreach.schemas import BulkApprove, BulkResult, BulkSkipped, DraftCard, DraftDetail, DraftEdit, RegenerateDraft
from gtm.modules.outreach.vocabulary import CONNECT_NOTE_LIMIT, LINKEDIN_CHANNELS, WRITTEN_CHANNELS
from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.sequences import actions as sequence_actions
from gtm.modules.sequences import engine, rules
from gtm.modules.sequences.models import EnrollmentRecord, RunRecord, StepRecord
from gtm.platform.auth import Actor
from gtm.platform.errors import NotFound, Unprocessable

_d = OutreachDraftRecord
_activities = table(
    "activities", column("id", UUID(as_uuid=True)), column("type", String), column("medium", String), column("source", String), column("content", Text), column("created_at"), column("created_by_id", UUID(as_uuid=True)), column("contact_id", UUID(as_uuid=True)), column("metadata", JSONB),
)  # fmt: skip


async def _draft(session: AsyncSession, actor: Actor, draft_id: uuid.UUID) -> tuple[OutreachDraftRecord, EnrollmentRecord]:
    draft = await session.get(_d, draft_id)
    if draft is None:
        raise NotFound("That draft isn't there any more.")
    return draft, await sequence_actions.enrollment_for(session, actor, draft.enrollment_id)


def distance(before: str | None, after: str) -> int:
    """How many characters a rep changed."""
    opcodes = SequenceMatcher(None, before or "", after, autojunk=False).get_opcodes()
    return sum(max(i2 - i1, j2 - j1) for tag, i1, i2, j1, j2 in opcodes if tag != "equal")


def _approvable(draft: OutreachDraftRecord, contact: ProspectRecord | None) -> str | None:
    """Why this can't be approved yet, or None."""
    if draft.channel == "call_task":
        return "A call is done from the call screen."
    if draft.status != "draft":
        return "It isn't waiting for review."
    if draft.drafting_run_id:
        return "It's still being rewritten."
    words = (draft.body or "").strip()
    if draft.channel == "linkedin_connect":
        return f"A connection note has to be under {CONNECT_NOTE_LIMIT} characters." if len(words) >= CONNECT_NOTE_LIMIT else None
    if not words:
        return "There's nothing to send yet. Regenerate it, or write your own."
    if draft.channel == "email":
        if contact is None or not rules.can_be_emailed(contact):
            return "Their email can't be sent to: it isn't graded A or B, or it bounced."
        if draft.thread == "new" and not (draft.subject or "").strip():
            return "A new thread needs a subject."
    return None


async def _approve(session: AsyncSession, actor: Actor, draft: OutreachDraftRecord, now: datetime) -> None:
    draft.status, draft.approved_by, draft.approved_at, draft.updated_at = "approved", actor.user_id, now, now
    draft.opened_at = draft.opened_at or now
    if draft.signal_id:
        await system_tasks.close(session, now=now, status="completed", system_key=f"signal_touch:{draft.id}")


async def _card(session: AsyncSession, draft: OutreachDraftRecord) -> DraftCard:
    await session.flush()
    return await page.card_of(session, draft.id)


async def open_draft(session: AsyncSession, actor: Actor, draft_id: uuid.UUID, now: datetime) -> DraftDetail:
    draft, _ = await _draft(session, actor, draft_id)
    draft.opened_at = draft.opened_at or now
    await session.commit()
    return await page.detail_of(session, draft.id, now)


async def edit(session: AsyncSession, actor: Actor, draft_id: uuid.UUID, body: DraftEdit, now: datetime) -> DraftCard:
    draft, _ = await _draft(session, actor, draft_id)
    if draft.status != "draft" or draft.channel not in WRITTEN_CHANNELS:
        raise Unprocessable("Only a draft waiting for review can change.")
    draft.subject = None if draft.thread == "reply" else (body.subject or "").strip() or None
    draft.body = body.body
    draft.edited = draft.generated_body is None or body.body != draft.generated_body
    draft.edit_distance = distance(draft.generated_body, body.body) if draft.edited else None
    draft.updated_at, draft.error = now, None
    card = await _card(session, draft)
    await session.commit()
    return card


async def approve(session: AsyncSession, actor: Actor, draft_id: uuid.UUID, now: datetime) -> DraftCard:
    draft, _ = await _draft(session, actor, draft_id)
    if reason := _approvable(draft, await session.get(ProspectRecord, draft.contact_id)):
        raise Unprocessable(reason)
    await _approve(session, actor, draft, now)
    card = await _card(session, draft)
    await session.commit()
    return card


async def bulk_approve(session: AsyncSession, actor: Actor, body: BulkApprove, now: datetime) -> BulkResult:
    """One step type at a time, and only what someone has actually opened."""
    drafts = [(await _draft(session, actor, draft_id))[0] for draft_id in dict.fromkeys(body.ids)]
    if len({draft.channel for draft in drafts}) > 1:
        raise Unprocessable("Approve one step type at a time.")
    approved = 0
    skipped = []
    for draft in drafts:
        reason = "Open it first." if draft.opened_at is None else _approvable(draft, await session.get(ProspectRecord, draft.contact_id))
        if reason:
            skipped.append(BulkSkipped(id=draft.id, reason=reason))
            continue
        await _approve(session, actor, draft, now)
        approved += 1
    await session.commit()
    return BulkResult(approved=approved, skipped=skipped)


async def unapprove(session: AsyncSession, actor: Actor, draft_id: uuid.UUID, now: datetime) -> DraftCard:
    """Changed their mind before it went."""
    draft, _ = await _draft(session, actor, draft_id)
    if draft.status not in ("approved", "scheduled"):
        raise Unprocessable("It isn't waiting to go.")
    draft.status, draft.approved_by, draft.approved_at, draft.scheduled_for, draft.updated_at = "draft", None, None, None, now
    card = await _card(session, draft)
    await session.commit()
    return card


async def regenerate(session: AsyncSession, actor: Actor, draft_id: uuid.UUID, body: RegenerateDraft, now: datetime) -> DraftCard:
    draft, enrollment = await _draft(session, actor, draft_id)
    if draft.status != "draft" or draft.channel not in WRITTEN_CHANNELS:
        raise Unprocessable("Only a draft waiting for review can be rewritten.")
    await drafter.queue_one(session, draft, enrollment.sender_id, (body.instruction or "").strip() or None, actor.user_id, now)
    card = await _card(session, draft)
    await session.commit()
    return card


async def skip(session: AsyncSession, actor: Actor, draft_id: uuid.UUID, now: datetime) -> None:
    """On to the next step. A signal touch sits outside the schedule, so skipping one just drops it."""
    draft, _ = await _draft(session, actor, draft_id)
    if draft.run_id is None:
        await discard(session, actor, draft_id, now)
        return
    run = await session.get(RunRecord, draft.run_id)
    if run is None or run.status not in ("scheduled", "waiting", "attention", "queued"):
        raise Unprocessable("This step is already over.")
    await engine.skip(session, run)
    await session.commit()


async def discard(session: AsyncSession, actor: Actor, draft_id: uuid.UUID, now: datetime) -> None:
    """Throw these words away. The step stays, and gets written again when it's next looked at."""
    draft, enrollment = await _draft(session, actor, draft_id)
    if draft.status not in ("draft", "approved", "held"):
        raise Unprocessable("It can't be thrown away now.")
    draft.status, draft.drafting_run_id, draft.updated_at = "discarded", None, now
    await session.flush()
    if draft.run_id is None:
        await system_tasks.close(session, now=now, status="dismissed", system_key=f"signal_touch:{draft.id}")
        await session.commit()
        return
    run = await session.get(RunRecord, draft.run_id)
    step = await session.get(StepRecord, run.step_id) if run is not None and run.step_id else None
    if run is not None and step is not None:
        contact = await session.get(ProspectRecord, draft.contact_id)
        account = await session.get(AccountRecord, contact.company_id) if contact and contact.company_id else None
        sender, conf = await engine.person(session, enrollment), await engine.settings(session)
        session.add(making.blank_draft(enrollment, run, step, draft.contact_id, draft.account_company_id, thread=draft.thread, values=engine.merge_values(contact, account, sender[2]), conf=conf, now=now))
    await session.commit()


async def mark_sent(session: AsyncSession, actor: Actor, draft_id: uuid.UUID, now: datetime) -> None:
    """A LinkedIn step the rep copied and sent by hand. It's logged like any touch, and the campaign moves on."""
    draft, _ = await _draft(session, actor, draft_id)
    if draft.channel not in LINKEDIN_CHANNELS:
        raise Unprocessable("Only a LinkedIn step is marked sent by hand.")
    if draft.status != "approved":
        raise Unprocessable("Approve it first.")
    draft.status, draft.sent_at, draft.updated_at = "sent", now, now
    contact = await session.get(ProspectRecord, draft.contact_id)
    activity_id = uuid.uuid4()
    await session.execute(_activities.insert().values(
        id=activity_id, type="linkedin", medium="linkedin", source="campaign", content=draft.body, created_at=now, created_by_id=actor.user_id, contact_id=draft.contact_id, metadata={"event": draft.channel, "step_index": draft.step_index, "draft_id": str(draft.id)},
    ))  # fmt: skip
    if contact is not None:
        contact.linkedin_last_at = now
        if draft.channel == "linkedin_connect" and (contact.linkedin_status or "none") == "none":
            contact.linkedin_status = "sent"
    if draft.signal_id:
        await system_tasks.close(session, now=now, status="completed", system_key=f"signal_touch:{draft.id}")
    run = await session.get(RunRecord, draft.run_id) if draft.run_id else None
    if run is not None:
        run.activity_id = activity_id
        await engine.advance(session, run, status="done", outcome="sent", at=now)
    await session.commit()
