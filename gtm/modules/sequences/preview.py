"""How a sequence plays out for one person: each step's day and time in their own time zone, and the words they'd get."""
from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts.models import AccountRecord
from gtm.modules.context import service as context_service
from gtm.modules.outreach import draft_preview
from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.sequences import engine, timing
from gtm.modules.sequences.merge import render, values_for
from gtm.modules.sequences.models import SequenceRecord, StepRecord
from gtm.modules.sequences.schemas import Preview, PreviewIn, PreviewItem, PreviewWriteIn, PreviewWritten
from gtm.modules.sequences.service import get, summarize
from gtm.modules.sequences.vocabulary import CONDITIONS
from gtm.platform.auth import Actor
from gtm.platform.errors import NotFound, Unprocessable
from gtm.platform.types import utc_now_naive


def _version_of(sequence: SequenceRecord, draft: bool) -> uuid.UUID | None:
    return sequence.draft_version_id if draft and sequence.draft_version_id else sequence.current_version_id or sequence.draft_version_id


def _to_write(sequence: SequenceRecord, steps: list[StepRecord], contact: ProspectRecord) -> list[tuple[int, StepRecord, str | None]]:
    """The steps the writer writes for this person, as (number, step, thread): the thread a real draft of it would have."""
    found, earlier_email = [], False
    for number, step in enumerate(steps, start=1):
        if not engine.condition_holds(step, contact):
            continue
        if draft_preview.drafted(sequence, step):
            found.append((number, step, ("reply" if step.thread_reply and earlier_email else "new") if step.kind == "email" else None))
        earlier_email = earlier_email or step.kind == "email"
    return found


async def write(session: AsyncSession, actor: Actor, sequence_id: uuid.UUID, body: PreviewWriteIn) -> Preview:
    """Ask the writer for what it would really write for this prospect, for the steps it writes (Rakesh, 13 Nov). Nobody is enrolled and nothing is
    sent: the answers show in the preview when they come back."""
    sequence = await get(session, actor, sequence_id)
    contact = await session.get(ProspectRecord, body.prospect_id)
    if contact is None:
        raise NotFound("No such prospect.")
    steps = await engine.steps_of(session, _version_of(sequence, body.draft))
    wanted = [item for item in _to_write(sequence, steps, contact) if body.numbers is None or item[0] in body.numbers]
    if not wanted:
        raise Unprocessable("None of those steps is written by the writer for them: a step with its own words shows them already.")
    await draft_preview.ask(session, actor, sequence, wanted, contact, utc_now_naive())
    await session.commit()
    return await preview(session, actor, sequence_id, PreviewIn(prospect_id=body.prospect_id, draft=body.draft))


async def preview(session: AsyncSession, actor: Actor, sequence_id: uuid.UUID, body: PreviewIn) -> Preview:
    sequence = await get(session, actor, sequence_id)
    version_id = _version_of(sequence, body.draft)
    steps = await engine.steps_of(session, version_id)
    now = utc_now_naive()
    conf = await engine.settings(session)
    contact = await session.get(ProspectRecord, body.prospect_id) if body.prospect_id else None
    if body.prospect_id and contact is None:
        raise NotFound("No such prospect.")
    real = contact is not None
    if contact is None:
        contact = (await session.scalars(select(ProspectRecord).where(
            (ProspectRecord.sdr_id == actor.user_id) | (ProspectRecord.assigned_to_id == actor.user_id)).limit(1))).first()  # fmt: skip
    account = await session.get(AccountRecord, contact.company_id) if contact and contact.company_id else None
    tz_name = (contact.timezone if contact else None) or conf["workspace_timezone"]
    tz = timing.zone(tz_name, conf["workspace_timezone"])
    window = engine.window_of(conf, sequence, tz_name)
    values = values_for(first_name=contact.first_name if contact else "Ada", last_name=contact.last_name if contact else "Example",
                        title=contact.title if contact else "Head of Operations", company=account.name if account else "Example Co",
                        sender_name=actor.name)  # fmt: skip
    base = (body.start_at.astimezone(timing.UTC).replace(tzinfo=None) if body.start_at and body.start_at.tzinfo else body.start_at) or engine.now_utc()
    # What the writer wrote for them when this rep asked, for the steps it writes.
    wrote = await draft_preview.for_steps(session, actor.user_id, contact.id, [step.id for step in steps], now) if real else {}
    items, thread_subject = [], None
    for number, step in enumerate(steps, start=1):
        summary = summarize(step, number == 1)
        is_drafted = draft_preview.drafted(sequence, step)
        row = wrote.get(step.id) if is_drafted else None
        state = draft_preview.state_of(row, now) if row is not None else None
        written = PreviewWritten(status=state[0], subject=row.subject, body=row.body, note=state[1], asked_at=row.asked_at) if row is not None and state is not None else None
        if contact is not None and not engine.condition_holds(step, contact):
            items.append(PreviewItem(number=number, kind=step.kind, drafted=is_drafted, summary=summary, at=None, local=None, subject=None, body=None,
                                     skipped=f"Skipped for them: only if {CONDITIONS.get(step.condition or '', step.condition)}.", missing=[]))  # fmt: skip
            continue
        base = timing.due_after(base, step.wait_amount, step.wait_unit, tz, window)
        local = base.replace(tzinfo=timing.UTC).astimezone(tz).strftime("%a %d %b, %H:%M")
        if step.kind == "email":
            subject, missing_subject = render(step.subject, values)
            text, missing_body = render(step.body, values)
            if step.ai_instructions and not (step.body or "").strip():
                text = f"Zippy writes this for each person: {step.ai_instructions}"
            if not subject.strip() or step.thread_reply and thread_subject:
                subject = f"Re: {thread_subject}" if thread_subject else subject
            thread_subject = thread_subject or subject or None
            missing = sorted(set(missing_subject + missing_body))
        else:
            subject, missing_a = render(step.title, values)
            text, missing_b = render(step.notes, values)
            missing = sorted(set(missing_a + missing_b))
        if is_drafted and not (text or "").strip():
            # The writer writes it: there are no words of the step's own, so nothing can be blank for them.
            missing = []
        items.append(PreviewItem(number=number, kind=step.kind, drafted=is_drafted, goal=step.goal if is_drafted else None, written=written, summary=summary, at=base, local=local,
                                 subject=subject or None, body=text or None, skipped=None, missing=missing))  # fmt: skip
    person = " ".join(p for p in (values["first_name"], values["last_name"]) if p)
    if not real:
        return Preview(person=person + ("" if contact else " (an example)"), timezone=tz_name, items=items)
    thin = draft_preview.thin(contact, account, await context_service.for_contact(session, contact.id, now)) if any(item.drafted for item in items) else []
    return Preview(
        person=person, timezone=tz_name, items=items, real=True, thin=thin, writes_left=await draft_preview.writes_left(session, actor.user_id, now), write_blocked=await draft_preview.blocked(session, actor, sequence),
    )  # fmt: skip
