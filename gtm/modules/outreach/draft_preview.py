"""What the writer would really write for one step and one person, asked for from the sequence editor's preview (Rakesh, 13 Nov).

The preview used to fill only the merge fields, so a step the writer writes showed nothing of its own for a real prospect. Now a rep can
ask the writer for it. It is the same agent, given exactly what a real draft's run gives it (``drafter._item``), with a preview row's id
in place of a draft's. Nobody is enrolled, no draft is made, and nothing here can be approved or sent: the answer is kept as a preview
for that rep, step and person, and replaced when they ask again. Each ask is an agent call, so a rep has ``WRITES_PER_HOUR`` of them.
"""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.outreach import draft_check, making
from gtm.modules.outreach.models import DraftPreviewRecord
from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.sequences import rules
from gtm.modules.sequences.models import SequenceRecord, StepRecord
from gtm.modules.sourcing.models import StudioRunRecord
from gtm.platform import workspace
from gtm.platform.auth import Actor
from gtm.platform.errors import Conflict, Unprocessable

_p = DraftPreviewRecord
WRITES_PER_HOUR = 30
WRITING, WRITTEN, FAILED = "writing", "written", "failed"
# A write that never came back stops showing as writing, so it can be asked for again.
GIVE_UP_AFTER = timedelta(minutes=10)
NO_ANSWER = "The writer didn't answer. Ask again."
DIDNT_WRITE = "The writer didn't write this one."
# How long a preview stays on the panel for the rep who asked (Rakesh, 14 Nov: coming back later shows them, not a blank).
KEEP_FOR = timedelta(days=14)
RECENT_PEOPLE = 8


def drafted(sequence: SequenceRecord, step: StepRecord) -> bool:
    """A step the writer writes for each person, rather than the step's own words with fields filled in."""
    return bool(sequence.reviewed and step.kind in ("email", "linkedin") and step.ai_draft)


async def writes_left(session: AsyncSession, user_id: uuid.UUID, now: datetime) -> int:
    used = await session.scalar(
        select(func.count()).select_from(StudioRunRecord).where(StudioRunRecord.started_by_id == user_id, StudioRunRecord.queued_at >= now - timedelta(hours=1), StudioRunRecord.request["mode"].astext == "preview")
    )  # fmt: skip
    return max(WRITES_PER_HOUR - int(used or 0), 0)


async def blocked(session: AsyncSession, actor: Actor, sequence: SequenceRecord) -> str | None:
    """Why this rep can't ask the writer now, or None."""
    from gtm.modules.outreach import drafter, pieces

    if actor.impersonated_by:
        return "Not while viewing as someone else."
    if await drafter.usable_slot(session, sequence.workspace) is None and await pieces.usable_slot(session, sequence.workspace) is None:
        return "The writer is switched off or has no agent yet. An admin can set it in Settings > Agents & Workflows."
    return None


async def ask(session: AsyncSession, actor: Actor, sequence: SequenceRecord, steps: list[tuple[int, StepRecord, str | None]], contact: ProspectRecord, now: datetime) -> int:
    """Ask the writer for these steps, for this person. ``steps``: (step number, step, thread). One run each, as a real draft is. The caller commits."""
    from gtm.modules.outreach import drafter, pieces

    if why := await blocked(session, actor, sequence):
        raise Conflict(why)
    # A step with AI pieces in its own words goes to the piece writer; a step written whole goes to the drafter. Either job may be off.
    slots = {False: await drafter.usable_slot(session, sequence.workspace), True: await pieces.usable_slot(session, sequence.workspace)}
    steps = [(number, step, thread) for number, step, thread in steps if slots[bool(pieces.in_step(sequence, step))] is not None]
    if not steps:
        raise Conflict("The job that writes those steps is switched off. An admin can set it in Settings > Agents & Workflows.")
    rows = {row.step_id: row for row in (await session.scalars(select(_p).where(_p.user_id == actor.user_id, _p.contact_id == contact.id, _p.step_id.in_([step.id for _, step, _ in steps])))).all()}
    wanted = [(number, step, thread) for number, step, thread in steps if not ((row := rows.get(step.id)) is not None and row.status == WRITING and row.asked_at > now - GIVE_UP_AFTER)]
    left = await writes_left(session, actor.user_id, now)
    if len(wanted) > left:
        raise Unprocessable(f"The writer writes {WRITES_PER_HOUR} previews an hour for each person, and you have {left} left. Try again later, or ask for fewer steps.")
    for number, step, thread in wanted:
        row = rows.get(step.id)
        if row is None:
            row = _p(id=uuid.uuid4(), user_id=actor.user_id, sequence_id=sequence.id, step_id=step.id, contact_id=contact.id, asked_at=now, updated_at=now)
            session.add(row)
        row.step_number = number
        slot = slots[False]
        run = pieces.queue_preview(slots[True], row, actor.user_id, number, now) if pieces.in_step(sequence, step) else StudioRunRecord(
            id=uuid.uuid4(), job_slot=slot.key, workflow_id=slot.studio_id, status="queued", is_test=False, started_by_id=actor.user_id, queued_at=now, counts={"drafts": 1}, skipped=[],
            request={"mode": drafter.PREVIEW, "rep_id": str(actor.user_id), "preview_ids": [str(row.id)], "thread": thread, "step_index": number},
        )  # fmt: skip
        session.add(run)
        row.status, row.run_id, row.subject, row.body, row.note, row.asked_at, row.updated_at = WRITING, run.id, None, None, None, now, now
    await session.flush()
    return len(wanted)


async def asked_of(session: AsyncSession, run: StudioRunRecord) -> list[Any]:
    """What a preview run asks the writer for, in the shape a draft's run uses. The preview's own id stands in for the draft's and the campaign's:
    the writer only hands the draft id back, and there is no campaign (Studio session, 13 Nov: keep the request looking like a real one)."""
    from gtm.modules.outreach import drafter

    request = run.request or {}
    ids = [uuid.UUID(value) for value in request.get("preview_ids") or []]
    found = []
    for row in (await session.scalars(select(_p).where(_p.id.in_(ids), _p.run_id == run.id))).all():
        step = await session.get(StepRecord, row.step_id)
        sequence = await session.get(SequenceRecord, row.sequence_id)
        contact = await session.get(ProspectRecord, row.contact_id)
        if step is None or sequence is None or contact is None:
            continue
        channel, thread = making.channel_of(step), request.get("thread")
        found.append(drafter._Asked(
            id=row.id, enrollment_id=row.id, contact_id=contact.id, company_id=contact.company_id, step_index=request.get("step_index"), channel=channel, thread=thread if channel == "email" else None, signal_id=None, avoid=[],
            workspace=sequence.workspace or workspace.SALES, key=drafter.key_for(channel, thread), step=step, sequence=sequence, preview=True,
        ))  # fmt: skip
    return found


def _text(value: Any) -> str | None:
    return value.strip() or None if isinstance(value, str) else None


async def take_in(session: AsyncSession, run: StudioRunRecord, output: dict[str, Any] | None, error: str | None, now: datetime) -> None:
    """The writer's answer goes on the preview, read as a draft's words are. A decline keeps its reason: that's what tells the rep what's missing."""
    raw = (output or {}).get("drafts")
    found = {str(item.get("draft_id")): item for item in raw if isinstance(item, dict)} if isinstance(raw, list) else {}
    rows = (await session.scalars(select(_p).where(_p.run_id == run.id))).all()
    if not found and output and len(rows) == 1 and output.get("body") is not None:
        found = {str(rows[0].id): output}
    for row in rows:
        item = found.get(str(row.id))
        body = _text(item.get("body")) if item else None
        step = await session.get(StepRecord, row.step_id)
        channel = making.channel_of(step) if step is not None else "email"
        row.updated_at = now
        if body is None and channel != "linkedin_connect":
            said = _text(item.get("reason")) if item else None
            row.status, row.note = FAILED, error or (f"Not written: {said}" if said else DIDNT_WRITE)
            continue
        contact = await session.get(ProspectRecord, row.contact_id)
        from gtm.modules.sequences import engine

        signer = await engine.assigned_sender(session, contact)  # the prospect's SDR or AE, never the viewer who asked
        words = draft_check.check_words(body, channel, contact.first_name if contact else None, signer, signed=True).text if body else ""
        thread = (run.request or {}).get("thread")
        row.status, row.note, row.body = WRITTEN, None, words
        row.subject = _text(item.get("subject")) if item and channel == "email" and thread != "reply" else None


async def for_steps(session: AsyncSession, user_id: uuid.UUID, contact_id: uuid.UUID, sequence_id: uuid.UUID, steps: list[tuple[int, uuid.UUID]], now: datetime) -> dict[uuid.UUID, tuple[DraftPreviewRecord, bool]]:
    """This rep's kept previews for this person, by step id, each with whether it was written before the step was last saved.

    ``steps``: (number, id) of the steps shown. A preview is found by its step's id, or, once a save has given the steps new ids, by the
    place the step had in the sequence: the newest one kept for that place."""
    if not steps:
        return {}
    rows = (await session.scalars(
        select(_p).where(_p.user_id == user_id, _p.contact_id == contact_id, _p.sequence_id == sequence_id, _p.asked_at > now - KEEP_FOR).order_by(_p.asked_at.desc())
    )).all()  # fmt: skip
    by_id = {row.step_id: row for row in reversed(rows)}
    by_number: dict[int, DraftPreviewRecord] = {}
    for row in rows:
        if row.step_number is not None:
            by_number.setdefault(row.step_number, row)
    found: dict[uuid.UUID, tuple[DraftPreviewRecord, bool]] = {}
    for number, step_id in steps:
        if step_id in by_id:
            found[step_id] = (by_id[step_id], False)
        elif number in by_number:
            found[step_id] = (by_number[number], True)
    return found


async def recent_people(session: AsyncSession, user_id: uuid.UUID, sequence_id: uuid.UUID, now: datetime) -> list[tuple[uuid.UUID, datetime]]:
    """The people this rep had previews written for in this sequence lately, newest first: (prospect, when)."""
    rows = (await session.execute(
        select(_p.contact_id, func.max(_p.asked_at).label("at")).where(_p.user_id == user_id, _p.sequence_id == sequence_id, _p.asked_at > now - KEEP_FOR)
        .group_by(_p.contact_id).order_by(func.max(_p.asked_at).desc()).limit(RECENT_PEOPLE)
    )).all()  # fmt: skip
    return [(row.contact_id, row.at) for row in rows]


def state_of(row: DraftPreviewRecord, now: datetime) -> tuple[str, str | None]:
    """(status, note) as the screen shows it."""
    if row.status == WRITING and row.asked_at <= now - GIVE_UP_AFTER:
        return FAILED, NO_ANSWER
    return row.status, row.note


def thin(contact: ProspectRecord, account: Any, context: dict[str, Any] | None) -> list[str]:
    """What the writer has little of for this person, said before it writes, so a thin result is no surprise (Rakesh: "show a note in orange")."""
    notes = []
    about = (context or {}).get("account") or {}
    if account is None:
        notes.append("They aren't at an account in the CRM, so there's no company research to write from.")
    elif not about.get("research_summary") and not about.get("older_research"):
        notes.append(f"There's no research on {account.name} yet, so what's written will be general.")
    if not (contact.title or "").strip() and not (contact.linkedin_url or "").strip():
        notes.append("Nothing is known about them beyond their name and email: no title and no LinkedIn address.")
    if not (context or {}).get("signals"):
        notes.append("No signals for them or their company yet.")
    if not rules.can_be_emailed(contact):
        notes.append("Their email can't be sent to (it isn't graded A or B, it bounced, or they asked not to be contacted), so an email step would wait.")
    return notes
