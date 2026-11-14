"""Making and closing a step's draft, as the sequence engine moves someone along. Written steps start empty for Studio to fill, unless the step has its own words."""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.outreach import message_check
from gtm.modules.outreach.delivery import DONE_BY_HAND
from gtm.modules.outreach.models import OutreachDraftRecord
from gtm.modules.outreach.vocabulary import OPEN_DRAFT
from gtm.modules.sequences.merge import pieces_in, render
from gtm.modules.sequences.models import EnrollmentRecord, RunRecord, StepRecord
from gtm.modules.sequences.vocabulary import HAND_TOUCH_KINDS, outreach_settings

_d = OutreachDraftRecord
DRAFT_KINDS = frozenset({"email", "call", "linkedin"}) | HAND_TOUCH_KINDS
# Reps work these on Review & send, so they don't also become tasks.
NO_TASK_KINDS = frozenset({"email", "linkedin"}) | HAND_TOUCH_KINDS


def channel_of(step: StepRecord) -> str:
    if step.kind == "email":
        return "email"
    if step.kind == "call":
        return "call_task"
    if step.kind in HAND_TOUCH_KINDS:
        return step.kind
    return "linkedin_connect" if step.linkedin_category == "connection" else "linkedin_message"


NO_WORDS = "This step has no words: it isn't written by AI and the campaign gives it none. Write it here, or Regenerate it."


def blank_draft(enrollment: EnrollmentRecord, run: RunRecord, step: StepRecord, contact_id: uuid.UUID, company_id: uuid.UUID | None, *, thread: str | None, values: dict[str, str], conf: dict[str, Any], now: datetime) -> OutreachDraftRecord:
    channel = channel_of(step)
    subject = body = waiting = None
    if step.kind in HAND_TOUCH_KINDS:
        # The rep's own message, to copy and send from their phone. Never written for them, so it's there at once.
        body = render(step.notes, values)[0].strip() or None if step.notes else None
    elif channel != "call_task" and not step.ai_draft:
        words = step.body if step.kind == "email" else step.notes
        body = render(words, values)[0] if words else None
        if body and pieces_in(body):
            # Its own words with AI pieces in them: it waits, as a written step does, until the pieces are in place (outreach/pieces.py).
            waiting, body = {"pieces": {"words": body}}, None
        if body:
            # Whether the inbox signs it isn't known yet, so a sign-off waits for when it's read or approved.
            kind = "email" if channel == "email" else channel
            body = message_check.check(body, kind=kind, first_name=values.get("first_name"), sender_name=values.get("sender_name"), signed=True).text  # type: ignore[arg-type]
        subject = render(step.subject, values)[0] or None if step.kind == "email" and thread == "new" and step.subject else None
    # A step with no words of its own that the AI doesn't write stays empty: nothing will ever fill it, so the card says so (12 Nov).
    note = NO_WORDS if body is None and waiting is None and (not step.ai_draft or step.kind in HAND_TOUCH_KINDS) and channel not in ("call_task", "linkedin_connect") else None
    return _d(
        id=uuid.uuid4(), enrollment_id=enrollment.id, workspace=enrollment.workspace, run_id=run.id, contact_id=contact_id, account_company_id=company_id, step_index=run.step_number, channel=channel, thread=thread if channel == "email" else None, subject=subject, body=body,
        ps_line=outreach_settings(conf).get("ps_line") if channel == "email" else None, generated_body=body, generated_at=now if body else None, send_via=step.send_via if channel == "email" else None, status="draft", edited=False, needs_refresh=False,
        updated_with_signal=False, error=note, inputs=waiting, created_at=now, updated_at=now,
    )  # fmt: skip


async def close_for_run(session: AsyncSession, run_id: uuid.UUID, run_status: str, at: datetime) -> None:
    """The step's over, however it ended."""
    status = "skipped" if run_status == "skipped" else "sent" if run_status in ("sent", "done") else None
    if status is None:
        return
    # A step that's done with its words still open was done some other way, by hand.
    await session.execute(update(_d).where(_d.run_id == run_id, _d.status.in_(OPEN_DRAFT)).values(status=status, updated_at=at, delivery_state=DONE_BY_HAND if status == "sent" else None, **({"sent_at": at} if status == "sent" else {})))


async def close_for_enrollment(session: AsyncSession, enrollment_id: uuid.UUID, at: datetime) -> None:
    """They've left the campaign, so nothing of theirs can still go."""
    await session.execute(update(_d).where(_d.enrollment_id == enrollment_id, _d.status.in_(OPEN_DRAFT)).values(status="discarded", updated_at=at))
