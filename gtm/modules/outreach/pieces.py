"""AI pieces in a step's own words (Rakesh, 14 Nov 2026): ``{{ai: one sentence about their recent work}}`` is written for each person by a
Studio agent, and everything around it goes exactly as the rep wrote it.

A draft made from such a step waits with no body (``making.blank_draft`` keeps its words, merge fields filled, in ``inputs["pieces"]``). Here
it is sent to the piece writer when it is due within a day, and the CRM, not the agent, puts each answer in its place. A piece that comes back
empty, a failed run, or the job being switched off leaves the draft **held for the rep**: the words as they wrote them, the gap still showing,
and a note saying why. Nothing with a gap can be approved: the message check's placeholder stop covers the body, ``actions._subject_gap`` the subject.

The agent is given only what a piece needs: the person's name, title and company, the account's research summary and recent signals. The
contract is the agent's prompt, /data/handover/studio-changes/template-piece-writer.md.
"""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.integrations.studio import StudioError
from gtm.modules.accounts.models import AccountRecord
from gtm.modules.context import service as context_service
from gtm.modules.outreach import draft_check, writing_store
from gtm.modules.outreach.models import DraftPreviewRecord, OutreachDraftRecord
from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.sequences import holds as account_holds
from gtm.modules.sequences import engine, rules
from gtm.modules.sequences.merge import marked, pieces_in, place, render, values_for
from gtm.modules.sequences.models import EnrollmentRecord, RunRecord, SequenceRecord, StepRecord
from gtm.modules.sourcing.models import StudioJobSlotRecord, StudioRunRecord
from gtm.platform import workspace
from gtm.platform.identity import UserRecord

_d, _e, _p = OutreachDraftRecord, EnrollmentRecord, DraftPreviewRecord
SLOTS = {workspace.SALES: "template_pieces", workspace.PARTNER: "partner.template_pieces"}
MODE, PREVIEW = "pieces", "preview"
KEY = "pieces"
SIGNALS_SENT = 8
MAX_TEXT = 600
FIX = "Write the sentence yourself in place of each {{ai: ...}}, or delete it. Nothing is sent with a gap."
OFF = f"AI pieces are switched off, so this wasn't finished for them. {FIX}"
NO_ANSWER = "the writer didn't answer"


def in_step(sequence: SequenceRecord, step: StepRecord) -> int:
    """How many AI pieces this step's own words have. None in a step the writer writes whole, or in a sequence that sends without review."""
    if not sequence.reviewed or step.kind not in ("email", "linkedin") or step.ai_draft:
        return 0
    return len(pieces_in(step.body if step.kind == "email" else step.notes))


async def usable_slot(session: AsyncSession, of: str = workspace.SALES) -> StudioJobSlotRecord | None:
    key = SLOTS.get(of)  # a workspace with no pieces job of its own (Marketing, for now) gets none, never Sales
    slot = await session.get(StudioJobSlotRecord, key) if key else None
    return slot if slot is not None and slot.ready else None


def _words(draft: OutreachDraftRecord) -> str | None:
    kept = (draft.inputs or {}).get(KEY)
    return kept.get("words") if isinstance(kept, dict) else None


def hold(draft: OutreachDraftRecord, why: str, now: datetime, *, partly: str | None = None) -> None:
    """Held for the rep: their words with the gap still showing, and why. Never sent like this."""
    draft.body = draft.generated_body = partly or _words(draft)
    draft.generated_at, draft.error, draft.drafting_run_id, draft.updated_at = now, why, None, now
    draft.inputs = {**(draft.inputs or {}), KEY: {**((draft.inputs or {}).get(KEY) or {}), "held": True}}


def _run(slot: StudioJobSlotRecord, request: dict[str, Any], now: datetime, started_by: uuid.UUID | None = None) -> StudioRunRecord:
    return StudioRunRecord(id=uuid.uuid4(), job_slot=slot.key, workflow_id=slot.studio_id, status="queued", is_test=False, started_by_id=started_by, queued_at=now, counts={"drafts": 1}, skipped=[], request=request)


async def plan(session: AsyncSession, now: datetime, *, allowed: bool) -> int:
    """Queue one small run for each waiting draft due within a day; hold the ones whose workspace has the job switched off."""
    if not allowed:
        return 0
    due = func.coalesce(RunRecord.due_at, _d.created_at)
    rows = (await session.execute(
        select(_d, _e.sender_id).join(_e, _e.id == _d.enrollment_id).join(SequenceRecord, SequenceRecord.id == _e.sequence_id).outerjoin(RunRecord, RunRecord.id == _d.run_id)
        .where(_d.status == "draft", _d.body.is_(None), _d.drafting_run_id.is_(None), _d.error.is_(None), _d.inputs.has_key(KEY), _e.status == "active", SequenceRecord.reviewed.is_(True), due <= now + timedelta(hours=24))
        .order_by(due)
    )).all()  # fmt: skip
    if not rows:
        return 0
    # As for a written step: nothing for an account on hold, or for someone still cooling off from an earlier campaign.
    on_hold = await account_holds.active(session, {draft.account_company_id for draft, _ in rows}, now.date())
    cooling = set((await session.scalars(select(ProspectRecord.id).where(ProspectRecord.cooldown_until > now.date()))).all())
    let_past = await rules.let_past(session, [draft.enrollment_id for draft, _ in rows if draft.contact_id in cooling], rules.COOLDOWN)
    slots = {name: await usable_slot(session, name) for name in workspace.WORKSPACES}
    planned = 0
    for draft, sender in rows:
        if account_holds.on(on_hold, draft.account_company_id) is not None or (draft.contact_id in cooling and draft.enrollment_id not in let_past):
            continue
        slot = slots.get(draft.workspace)
        if slot is None or not _words(draft):
            hold(draft, OFF, now)
            continue
        run = _run(slot, {"mode": MODE, "rep_id": str(sender) if sender else None, "draft_ids": [str(draft.id)]}, now)
        session.add(run)
        await session.flush()
        draft.drafting_run_id = run.id
        planned += 1
    await session.commit()
    return planned


def queue_preview(slot: StudioJobSlotRecord, row: DraftPreviewRecord, actor_id: uuid.UUID, number: int, now: datetime) -> StudioRunRecord:
    """A preview of a step with pieces, for one real person: the same request a draft's run makes, kept as a preview (draft_preview)."""
    return _run(slot, {"mode": PREVIEW, "rep_id": str(actor_id), "preview_ids": [str(row.id)], "step_index": number}, now, actor_id)


async def _item(session: AsyncSession, key: uuid.UUID, channel: str, words: str, contact: ProspectRecord, of: str, rep: UserRecord | None, now: datetime) -> dict[str, Any]:
    account = await session.get(AccountRecord, contact.company_id) if contact.company_id else None
    context = await context_service.for_contact(session, contact.id, now) or {}
    about = context.get("account") or {}
    return {
        "draft_id": str(key), "channel": channel, "fixed_words": marked(words), "pieces": [{"id": piece, "instruction": instruction} for piece, instruction in pieces_in(words)],
        "person": {"name": " ".join(part for part in (contact.first_name, contact.last_name) if part), "title": contact.title, "company": account.name if account else None},
        "account_summary": about.get("research_summary"), "signals": (context.get("signals") or [])[:SIGNALS_SENT], "workspace": of, "rep": {"name": rep.name if rep else None},
        "writing_rules": writing_store.for_agent(await writing_store.load(session), draft_check.kind_of(channel), of),
    }  # fmt: skip


async def _preview_words(session: AsyncSession, row: DraftPreviewRecord) -> tuple[str, str, ProspectRecord, str, UserRecord | None] | None:
    """(channel, words with the merge fields filled, person, workspace, rep) for a preview row, or None if any of it has gone."""
    from gtm.modules.outreach import making

    step, sequence, contact = await session.get(StepRecord, row.step_id), await session.get(SequenceRecord, row.sequence_id), await session.get(ProspectRecord, row.contact_id)
    if step is None or sequence is None or contact is None:
        return None
    account = await session.get(AccountRecord, contact.company_id) if contact.company_id else None
    rep = await session.get(UserRecord, row.user_id)
    values = values_for(first_name=contact.first_name, last_name=contact.last_name, title=contact.title, company=account.name if account else None, sender_name=await engine.assigned_sender(session, contact))  # signed as the prospect's SDR or AE, never the viewer who asked
    return making.channel_of(step), render(step.body if step.kind == "email" else step.notes, values)[0], contact, sequence.workspace or workspace.SALES, rep


async def build(session: AsyncSession, run: StudioRunRecord, now: datetime) -> dict[str, Any]:
    """What the piece writer is given: one item, bare, as its prompt takes it."""
    request = run.request or {}
    if request.get("mode") == PREVIEW:
        row = await session.scalar(select(_p).where(_p.run_id == run.id))
        found = await _preview_words(session, row) if row is not None else None
        if row is None or found is None:
            raise StudioError("That preview has gone since it was asked for.")
        channel, words, contact, of, rep = found
        return {"mode": MODE, **await _item(session, row.id, channel, words, contact, of, rep, now)}
    draft = await session.scalar(select(_d).where(_d.drafting_run_id == run.id, _d.status == "draft"))
    contact = await session.get(ProspectRecord, draft.contact_id) if draft is not None else None
    if draft is None or contact is None or not _words(draft):
        raise StudioError("That draft has gone since this was queued.")
    rep_id = request.get("rep_id")
    return {"mode": MODE, **await _item(session, draft.id, draft.channel, _words(draft), contact, draft.workspace, await session.get(UserRecord, uuid.UUID(rep_id)) if rep_id else None, now)}


def _answers(output: dict[str, Any] | None, key: str) -> tuple[dict[str, str], str | None]:
    """The texts by piece id, and the first reason given for an empty one. A text with braces in it, or far too long, counts as empty."""
    found = output or {}
    if isinstance(found.get("drafts"), list):
        found = next((item for item in found["drafts"] if isinstance(item, dict) and str(item.get("draft_id")) == key), None) or (found["drafts"][0] if len(found["drafts"]) == 1 and isinstance(found["drafts"][0], dict) else {})
    texts, reason = {}, None
    for piece in found.get("pieces") or []:
        if not isinstance(piece, dict):
            continue
        text = " ".join(str(piece.get("text") or "").split())
        if text and "{{" not in text and len(text) <= MAX_TEXT:
            texts[str(piece.get("id"))] = text
        else:
            reason = reason or (" ".join(str(piece.get("reason") or "").split()) or None)
    return texts, reason


def _not_written(reason: str | None) -> str:
    return f"Not written for this person: {(reason or NO_ANSWER).rstrip('.')}. {FIX}"


async def finish(session: AsyncSession, run: StudioRunRecord, *, status: str, output: dict[str, Any] | None, error: str | None, now: datetime, partial: bool = False) -> None:
    """End the run and put its pieces in place, once. Whatever is missing holds the draft for the rep."""
    run.status, run.ended_at, run.error = status, now, error
    if (run.request or {}).get("mode") == PREVIEW:
        await _finish_preview(session, run, output, error, now)
        return
    for draft in (await session.scalars(select(_d).where(_d.drafting_run_id == run.id))).all():
        draft.drafting_run_id = None
        words = _words(draft)
        # What a rep wrote or did in the meantime stays theirs.
        if draft.status != "draft" or draft.edited or draft.body is not None or not words:
            continue
        texts, reason = _answers(None if error else output, str(draft.id))
        text, left = place(words, texts)
        if left:
            hold(draft, _not_written(error or reason), now, partly=text)
            continue
        contact = await session.get(ProspectRecord, draft.contact_id)
        sender_id = await session.scalar(select(_e.sender_id).where(_e.id == draft.enrollment_id))
        sender = await session.get(UserRecord, sender_id) if sender_id else None
        draft.body = draft.generated_body = draft_check.check_words(text, draft.channel, contact.first_name if contact else None, sender.name if sender else None, signed=True).text
        draft.generated_at, draft.error, draft.updated_at = now, None, now
        draft.inputs = {**(draft.inputs or {}), KEY: {"words": words, "filled": texts}}


async def _finish_preview(session: AsyncSession, run: StudioRunRecord, output: dict[str, Any] | None, error: str | None, now: datetime) -> None:
    for row in (await session.scalars(select(_p).where(_p.run_id == run.id))).all():
        found = await _preview_words(session, row)
        row.updated_at, row.subject = now, None
        if found is None:
            row.status, row.note = "failed", "That step or person has gone."
            continue
        channel, words, contact, _of, rep = found
        texts, reason = _answers(None if error else output, str(row.id))
        text, left = place(words, texts)
        if left:
            # The preview shows what a held draft would: the words with the gap, and why.
            row.status, row.body, row.note = "failed", text, _not_written(error or reason)
            continue
        row.status, row.note, row.body = "written", None, draft_check.check_words(text, channel, contact.first_name, await engine.assigned_sender(session, contact), signed=True).text


async def note_failure(session: AsyncSession, run: StudioRunRecord, now: datetime) -> None:
    """A run that ended with nothing to take in: its draft is held, not left looking as if it's being written."""
    for draft in (await session.scalars(select(_d).where(_d.drafting_run_id == run.id))).all():
        if draft.status == "draft" and draft.body is None and not draft.edited:
            hold(draft, _not_written(run.error), now)
        draft.drafting_run_id = None
    for row in (await session.scalars(select(_p).where(_p.run_id == run.id, _p.status == "writing"))).all():
        row.status, row.note, row.updated_at = "failed", _not_written(run.error), now
