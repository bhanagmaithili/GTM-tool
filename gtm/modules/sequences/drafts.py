"""Zippy writing a sequence email for one person, only when someone clicks Draft (paid; the cost shows first).

The step's own instructions, the person and their account, and the emails already sent in the thread go in; a short
plain-text email comes out, which the rep can edit before it goes. Nothing here runs on a schedule.
"""
from __future__ import annotations

import json
import time
import uuid

import anthropic
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.prompts import service as prompts
from gtm.modules.prompts.vocabulary import EMAIL_NEW, EMAIL_REPLY
from gtm.modules.sequences import actions, engine
from gtm.modules.sequences.models import EnrollmentRecord, RunRecord, StepRecord
from gtm.modules.sequences.schemas import DraftEstimate, EnrollmentView
from gtm.modules.sequences.views import enrollment_view
from gtm.platform.ai import log_call, workspace_blocked
from gtm.platform.auth import Actor
from gtm.platform.config import get_settings
from gtm.platform.errors import Forbidden, Unprocessable

FEATURE = "sequence_draft"
# What one draft costs on the default model, shown before anyone clicks (a short prompt and a short email).
ESTIMATE_USD = 0.002
SYSTEM = (
    "You write one short B2B sales email for a sales rep at Beacon.li, as the rep, in the first person. Follow how the team writes and the rep's instructions, both below. "
    'Reply with JSON only: {"subject": "...", "body": "..."}; no subject line in the body, and subject is "" when the email continues an earlier thread.'
)


def estimate(runs: int) -> DraftEstimate:
    return DraftEstimate(runs=runs, estimate_usd=round(runs * ESTIMATE_USD, 4))


async def _prompt(session: AsyncSession, run: RunRecord, step: StepRecord) -> tuple[str, bool]:
    enrollment = await session.get(EnrollmentRecord, run.enrollment_id)
    contact, account, sender = await engine.person(session, enrollment)
    sent = (await session.scalars(select(RunRecord).where(RunRecord.enrollment_id == run.enrollment_id, RunRecord.status == "sent",
                                                          RunRecord.kind == "email").order_by(RunRecord.done_at))).all()  # fmt: skip
    earlier = "\n\n".join(f"Subject: {r.subject}\n{r.body}" for r in sent) or "None yet: this is the first email."
    facts = {
        "name": " ".join(p for p in (contact.first_name, contact.last_name) if p), "title": contact.title,
        "company": account.name if account else None, "industry": getattr(account, "industry", None), "website": getattr(account, "domain", None),
        "rep": sender.name if sender else None,
    }  # fmt: skip
    threaded = bool(sent) and step.thread_reply
    team = await prompts.brief_for(session, EMAIL_REPLY if threaded else EMAIL_NEW)
    return (f"How the team writes:\n{team}\n\nInstructions from the rep: {step.ai_instructions}\n\nAbout them: {json.dumps(facts)}\n\nEmails already sent in this thread:\n{earlier}\n\n"
            f"{'This continues the thread: leave subject empty.' if threaded else 'This starts a new email: write a short subject.'}", threaded)  # fmt: skip


async def draft(session: AsyncSession, actor: Actor, client: anthropic.AsyncAnthropic | None, run_ids: list[uuid.UUID]) -> list[EnrollmentView]:
    if client is None:
        raise Unprocessable("Zippy isn't set up on this workspace (no Claude key).")
    if reason := await workspace_blocked(session):
        raise Forbidden(reason)
    model = get_settings().zippy_model
    touched = {}
    for run_id in run_ids:
        run, enrollment = await actions.run_for(session, actor, run_id)
        await actions._not_reviewed(session, enrollment)
        step = await session.get(StepRecord, run.step_id) if run.step_id else None
        if run.kind != "email" or step is None or not step.ai_instructions or run.status not in ("scheduled", "waiting", "attention"):
            continue
        prompt, threaded = await _prompt(session, run, step)
        started = time.monotonic()
        try:
            reply = await client.messages.create(model=model, max_tokens=600, system=SYSTEM, messages=[{"role": "user", "content": prompt}])
        except anthropic.APIError as error:
            log_call(session, user_id=actor.user_id, feature=FEATURE, model=model, usage=None, latency_ms=int((time.monotonic() - started) * 1000),
                     outcome="error", error=str(error)[:500])  # fmt: skip
            await session.commit()
            raise Unprocessable("Zippy couldn't draft it just now. Try again in a minute.") from None
        log_call(session, user_id=actor.user_id, feature=FEATURE, model=model, usage=reply.usage, latency_ms=int((time.monotonic() - started) * 1000),
                 outcome="ok")  # fmt: skip
        text = "".join(block.text for block in reply.content if getattr(block, "type", "") == "text").strip()
        try:
            data = json.loads(text[text.find("{"): text.rfind("}") + 1])
        except ValueError:
            data = {"subject": "", "body": text}
        run.subject = None if threaded else (str(data.get("subject") or "").strip() or None)
        run.body, run.drafted_by_ai = str(data.get("body") or "").strip(), True
        # Zippy's draft waits for someone to read it and send it, even on a step that otherwise sends on its own.
        run.status, run.attention = "waiting", None
        if run.task_id is None and enrollment.status == "active":
            run.task_id = await engine.task_for(session, enrollment, step, run, engine.now_utc())
        touched[enrollment.id] = enrollment
    await session.commit()
    return [await enrollment_view(session, e) for e in touched.values()]
