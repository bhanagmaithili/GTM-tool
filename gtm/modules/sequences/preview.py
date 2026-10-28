"""How a sequence plays out for one person: each step's day and time in their own time zone, and the words they'd get."""
from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts.models import AccountRecord
from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.sequences import engine, timing
from gtm.modules.sequences.merge import render, values_for
from gtm.modules.sequences.schemas import Preview, PreviewIn, PreviewItem
from gtm.modules.sequences.service import get, summarize
from gtm.modules.sequences.vocabulary import CONDITIONS
from gtm.platform.auth import Actor
from gtm.platform.errors import NotFound


async def preview(session: AsyncSession, actor: Actor, sequence_id: uuid.UUID, body: PreviewIn) -> Preview:
    sequence = await get(session, actor, sequence_id)
    version_id = sequence.draft_version_id if body.draft and sequence.draft_version_id else sequence.current_version_id or sequence.draft_version_id
    steps = await engine.steps_of(session, version_id)
    conf = await engine.settings(session)
    contact = await session.get(ProspectRecord, body.prospect_id) if body.prospect_id else None
    if body.prospect_id and contact is None:
        raise NotFound("No such prospect.")
    if contact is None:
        contact = (await session.scalars(select(ProspectRecord).where(
            (ProspectRecord.sdr_id == actor.user_id) | (ProspectRecord.assigned_to_id == actor.user_id)).limit(1))).first()  # fmt: skip
    account = await session.get(AccountRecord, contact.company_id) if contact and contact.company_id else None
    tz_name = (contact.timezone if contact else None) or conf["workspace_timezone"]
    tz = timing.zone(tz_name, conf["workspace_timezone"])
    window = timing.window_for(conf, sequence.settings, tz_name)
    values = values_for(first_name=contact.first_name if contact else "Ada", last_name=contact.last_name if contact else "Example",
                        title=contact.title if contact else "Head of Operations", company=account.name if account else "Example Co",
                        sender_name=actor.name)  # fmt: skip
    base = (body.start_at.astimezone(timing.UTC).replace(tzinfo=None) if body.start_at and body.start_at.tzinfo else body.start_at) or engine.now_utc()
    items, thread_subject = [], None
    for number, step in enumerate(steps, start=1):
        summary = summarize(step, number == 1)
        if contact is not None and not engine.condition_holds(step, contact):
            items.append(PreviewItem(number=number, kind=step.kind, summary=summary, at=None, local=None, subject=None, body=None,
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
        items.append(PreviewItem(number=number, kind=step.kind, summary=summary, at=base, local=local, subject=subject or None, body=text or None,
                                 skipped=None, missing=missing))  # fmt: skip
    person = " ".join(p for p in (values["first_name"], values["last_name"]) if p)
    return Preview(person=person + ("" if contact else " (an example)"), timezone=tz_name, items=items)
