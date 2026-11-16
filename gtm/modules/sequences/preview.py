"""How a sequence plays out for one person: each step's day and time in their own time zone, and the words they'd get."""
from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import false, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts.models import AccountRecord
from gtm.modules.accounts.partner_only import partner_company_ids, partner_only_ids
from gtm.modules.context import service as context_service
from gtm.integrations.gmail import Gmail
from gtm.modules.outreach import draft_preview, pieces, preview_test
from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.sequences import engine, timing
from gtm.modules.sequences.merge import SIGN_OFF, render, values_for
from gtm.modules.sequences.models import SequenceRecord, StepRecord
from gtm.modules.sequences.preview_schemas import PreviewRecent
from gtm.modules.sequences.schemas import Preview, PreviewIn, PreviewItem, PreviewTestIn, PreviewWriteIn, PreviewWritten
from gtm.modules.sequences.service import get, summarize
from gtm.modules.sequences.vocabulary import CONDITIONS
from gtm.platform import workspace
from gtm.platform.auth import Actor
from gtm.platform.errors import NotFound, Unprocessable
from gtm.platform.types import utc_now_naive


def _values(contact: ProspectRecord | None, account: AccountRecord | None, sender: str | None) -> dict[str, str]:
    return values_for(first_name=contact.first_name if contact else "Ada", last_name=contact.last_name if contact else "Example",
                      title=contact.title if contact else "Head of Operations", company=account.name if account else "Example Co",
                      sender_name=sender)  # fmt: skip  # the assigned SDR or AE, never the person previewing


def _version_of(sequence: SequenceRecord, draft: bool) -> uuid.UUID | None:
    return sequence.draft_version_id if draft and sequence.draft_version_id else sequence.current_version_id or sequence.draft_version_id


def _to_write(sequence: SequenceRecord, steps: list[StepRecord], contact: ProspectRecord) -> list[tuple[int, StepRecord, str | None]]:
    """The steps the writer writes for this person, as (number, step, thread): the thread a real draft of it would have."""
    found, earlier_email = [], False
    for number, step in enumerate(steps, start=1):
        if not engine.condition_holds(step, contact):
            continue
        if draft_preview.drafted(sequence, step) or pieces.in_step(sequence, step):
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


def _of_sequence(sequence: SequenceRecord):
    """The example person comes from the sequence's own side: a partner sequence's from Partnerships' companies, a Sales sequence's from any other."""
    if sequence.workspace == workspace.PARTNER:
        return ProspectRecord.company_id.in_(partner_company_ids())
    if sequence.workspace != workspace.SALES:
        return false()  # a workspace with no contacts of its own has no example person
    clause = ProspectRecord.company_id.not_in(partner_only_ids())
    return or_(ProspectRecord.company_id.is_(None), clause)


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
            ((ProspectRecord.sdr_id == actor.user_id) | (ProspectRecord.assigned_to_id == actor.user_id)) & _of_sequence(sequence)).limit(1))).first()  # fmt: skip
    account = await session.get(AccountRecord, contact.company_id) if contact and contact.company_id else None
    tz_name = (contact.timezone if contact else None) or conf["workspace_timezone"]
    tz = timing.zone(tz_name, conf["workspace_timezone"])
    window = engine.window_of(conf, sequence, tz_name)
    sender = await engine.assigned_sender(session, contact)
    values = _values(contact, account, sender)
    base = (body.start_at.astimezone(timing.UTC).replace(tzinfo=None) if body.start_at and body.start_at.tzinfo else body.start_at) or engine.now_utc()
    # What the writer wrote for them when this rep asked, for the steps it writes.
    wrote = await draft_preview.for_steps(session, actor.user_id, contact.id, sequence.id, [(number, step.id) for number, step in enumerate(steps, start=1)], now) if real else {}
    items, thread_subject = [], None
    for number, step in enumerate(steps, start=1):
        summary = summarize(step, number == 1)
        is_drafted, ai_pieces = draft_preview.drafted(sequence, step), pieces.in_step(sequence, step)
        row, earlier = wrote.get(step.id, (None, False)) if is_drafted or ai_pieces else (None, False)
        state = draft_preview.state_of(row, now) if row is not None else None
        written = PreviewWritten(status=state[0], subject=row.subject, body=row.body, note=state[1], asked_at=row.asked_at, earlier=earlier) if row is not None and state is not None else None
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
        items.append(PreviewItem(number=number, kind=step.kind, drafted=is_drafted, ai_pieces=ai_pieces, goal=step.goal if is_drafted else None, written=written, summary=summary, at=base, local=local,
                                 subject=subject or None, body=text or None, skipped=None, missing=missing))  # fmt: skip
    person = " ".join(p for p in (values["first_name"], values["last_name"]) if p)
    recent = await _recent(session, actor, sequence, now)
    if not real:
        return Preview(person=person + ("" if contact else " (an example)"), timezone=tz_name, items=items, recent=recent, signed_as=sender or SIGN_OFF)
    thin = draft_preview.thin(contact, account, await context_service.for_contact(session, contact.id, now)) if any(item.drafted or item.ai_pieces for item in items) else []
    return Preview(
        person=person, signed_as=sender or SIGN_OFF, timezone=tz_name, items=items, real=True, thin=thin, recent=recent, writes_left=await draft_preview.writes_left(session, actor.user_id, now), write_blocked=await draft_preview.blocked(session, actor, sequence),
        test_from=await preview_test.choices(session, actor) if any(item.kind == "email" and not item.skipped for item in items) else [],
    )  # fmt: skip


async def _recent(session: AsyncSession, actor: Actor, sequence: SequenceRecord, now: datetime) -> list[PreviewRecent]:
    people = await draft_preview.recent_people(session, actor.user_id, sequence.id, now)
    if not people:
        return []
    contacts = {c.id: c for c in (await session.scalars(select(ProspectRecord).where(ProspectRecord.id.in_([contact_id for contact_id, _at in people])))).all()}
    return [PreviewRecent(prospect_id=contact_id, name=" ".join(p for p in (contacts[contact_id].first_name, contacts[contact_id].last_name) if p) or contacts[contact_id].email or "Prospect", asked_at=at)
            for contact_id, at in people if contact_id in contacts]  # fmt: skip


async def test_email(session: AsyncSession, actor: Actor, gmail: Gmail, sequence_id: uuid.UUID, body: PreviewTestIn) -> preview_test.TestSent:
    """Send test email (Rakesh, 13 Nov): this email step, as it reads for this prospect, to the rep's own address and nowhere else. What the writer
    wrote for them, or the step's own words filled in; a step with an A and a B sends both, so they can be compared."""
    seen = await preview(session, actor, sequence_id, PreviewIn(prospect_id=body.prospect_id, draft=body.draft))
    item = next((one for one in seen.items if one.number == body.number), None)
    if item is None or item.kind != "email":
        raise Unprocessable("A test email is for an email step.")
    if item.skipped:
        raise Unprocessable(item.skipped)
    sequence = await get(session, actor, sequence_id)
    step = (await engine.steps_of(session, _version_of(sequence, body.draft)))[body.number - 1]
    subject = item.subject or "(no subject yet)"
    if item.drafted or item.ai_pieces:
        if item.written is None or item.written.status != "written" or not (item.written.body or "").strip():
            raise Unprocessable("Have it written for them first, then send the test.")
        mails = [("Test", item.written.subject or subject, item.written.body or "")]
    else:
        if not (item.body or "").strip():
            raise Unprocessable("This step has no words yet.")
        other = step.variant_b if isinstance(step.variant_b, dict) and (step.variant_b.get("subject") or step.variant_b.get("body")) else None
        mails = [("Test A" if other else "Test", subject, item.body or "")]
        if other:
            contact = await session.get(ProspectRecord, body.prospect_id)
            account = await session.get(AccountRecord, contact.company_id) if contact and contact.company_id else None
            values = _values(contact, account, await engine.assigned_sender(session, contact))
            mails.append(("Test B", render(other.get("subject"), values)[0] or subject, render(other.get("body") or step.body, values)[0]))
    about = f"This is a test of step {body.number} of {sequence.name}, as it reads for {seen.person}. Only you got it: nothing went to them."
    return await preview_test.send(session, actor, gmail, mails, from_inbox_id=body.from_inbox_id, about=about, now=utc_now_naive())
