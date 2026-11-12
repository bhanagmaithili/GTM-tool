"""An agent writing the words (spec 21.5 and 29.3): what's due in the next 24 hours each night, whatever's due now as it comes up, and one on demand.

Each draft is its own ``runAgent`` call, so a nightly batch is many small runs, started at most 20 a minute. Each item's ``team_prompt`` is how the
team wants that kind of text written (Settings → Prompts), samples included, and the agent has to use it. The output shape isn't in the spec. This
is what the CRM reads until the Studio team confirms it: ``{"subject": "", "body": "", "inputs": {"signal_ids": [], "research_fields": [], "touches": []}}``.
"""
from __future__ import annotations

import json
import uuid
from datetime import datetime, timedelta
from itertools import islice
from typing import Any

from sqlalchemy import func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.integrations.studio import StudioError
from gtm.modules.context import service as context_service
from gtm.modules.faq import service as faq_service
from gtm.modules.outreach import draft_check, rep_learning, writing_rules, writing_store
from gtm.modules.outreach import settings as outreach_settings_module
from gtm.modules.outreach.models import OutreachDraftRecord
from gtm.modules.outreach.vocabulary import DRAFT_BATCH, DRAFTER_SLOTS, REPLY_CHANNELS, STYLE_EXAMPLES, WRITTEN_CHANNELS
from gtm.modules.prompts import service as prompts
from gtm.modules.prompts import versions as prompt_versions
from gtm.modules.prompts.vocabulary import EMAIL_NEW, EMAIL_REPLY, LINKEDIN_CONNECT, LINKEDIN_MESSAGE, SIGNAL_TOUCH, VOICE
from gtm.modules.prospect_runs.vocabulary import SLOT as PROSPECT_SLOT
from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.sales_library import my_templates, service as library
from gtm.modules.sequences import engine, rules, timing
from gtm.modules.sequences import holds as account_holds
from gtm.modules.sequences.models import EnrollmentRecord, RunRecord, SequenceRecord, StepRecord
from gtm.modules.sourcing.models import StudioJobSlotRecord, StudioRunRecord
from gtm.modules.sourcing.vocabulary import ACTIVE_RUN_STATES
from gtm.platform import workspace
from gtm.platform.errors import Conflict
from gtm.platform.identity import UserRecord

_d = OutreachDraftRecord
_e = EnrollmentRecord
# When the nightly batch goes, in the workspace's time zone.
NIGHTLY_HOUR = 1


def prompt_key(draft: OutreachDraftRecord) -> str:
    """Which of Settings → Prompts this piece of text follows."""
    if draft.channel in REPLY_CHANNELS:
        return EMAIL_REPLY
    if draft.run_id is None:
        return SIGNAL_TOUCH
    if draft.channel == "linkedin_connect":
        return LINKEDIN_CONNECT
    if draft.channel == "linkedin_message":
        return LINKEDIN_MESSAGE
    return EMAIL_REPLY if draft.thread == "reply" else EMAIL_NEW


async def usable_slot(session: AsyncSession, of: str = workspace.SALES) -> StudioJobSlotRecord | None:
    """The drafter for a workspace's drafts, once it's on. Partnerships' drafts wait for their own agent."""
    slot = await session.get(StudioJobSlotRecord, DRAFTER_SLOTS[of])
    return slot if slot is not None and slot.ready else None


async def _queue(session: AsyncSession, slot: StudioJobSlotRecord, drafts: list[OutreachDraftRecord], rep_id: uuid.UUID | None, mode: str, now: datetime, *, instruction: str | None = None, started_by: uuid.UUID | None = None) -> StudioRunRecord:
    run = StudioRunRecord(
        id=uuid.uuid4(), job_slot=slot.key, workflow_id=slot.studio_id, status="queued", is_test=False, started_by_id=started_by, queued_at=now, counts={"drafts": len(drafts)}, skipped=[],
        request={"mode": mode, "rep_id": str(rep_id) if rep_id else None, "draft_ids": [str(draft.id) for draft in drafts], **({"instruction": instruction} if instruction else {})},
    )  # fmt: skip
    session.add(run)
    await session.flush()
    for draft in drafts:
        draft.drafting_run_id, draft.error = run.id, None
    return run


async def _companies_being_rechecked(session: AsyncSession) -> set[str]:
    """Prospecting re-checks an account on assignment, and its drafts wait for that (spec 20.2)."""
    rows = await session.scalars(select(StudioRunRecord.request["company_id"].astext).where(StudioRunRecord.job_slot == PROSPECT_SLOT, StudioRunRecord.status.in_(ACTIVE_RUN_STATES)))
    return set(rows.all())


async def plan(session: AsyncSession, now: datetime, *, allowed: bool) -> int:
    slots = {name: slot for name in workspace.WORKSPACES if (slot := await usable_slot(session, name)) is not None}
    if not allowed or not slots:
        await session.commit()
        return 0
    conf = await engine.settings(session)
    state = await outreach_settings_module.state_of(session)
    local = now.replace(tzinfo=timing.UTC).astimezone(timing.zone(conf.get("workspace_timezone")))
    today = local.date().isoformat()
    nightly = local.hour >= NIGHTLY_HOUR and state.get("last_batch_on") != today
    horizon = now + timedelta(hours=24) if nightly else now
    due = func.coalesce(RunRecord.due_at, _d.created_at)
    rows = (await session.execute(
        select(_d, _e.sender_id).join(_e, _e.id == _d.enrollment_id).join(SequenceRecord, SequenceRecord.id == _e.sequence_id).outerjoin(RunRecord, RunRecord.id == _d.run_id).outerjoin(StepRecord, StepRecord.id == RunRecord.step_id)
        .where(_d.status == "draft", _d.channel.in_(WRITTEN_CHANNELS), _d.drafting_run_id.is_(None), _e.status == "active", SequenceRecord.reviewed.is_(True), or_(_d.body.is_(None), _d.needs_refresh.is_(True)), or_(StepRecord.ai_draft.is_(True), _d.run_id.is_(None)), due <= horizon,
               _d.workspace.in_(list(slots)), *(() if nightly else (_d.error.is_(None),)))
        .order_by(due)
    )).all()  # fmt: skip
    waiting = await _companies_being_rechecked(session)
    # Nothing is written for an account its rep has put on hold (outreach/holds.py).
    on_hold = await account_holds.active(session, {draft.account_company_id for draft, _ in rows}, now.date())
    # Emailed lately, by an earlier campaign: nothing new is written for them before this date (spec 31.6), unless someone added them to this one anyway.
    cooling = set((await session.scalars(select(ProspectRecord.id).where(ProspectRecord.cooldown_until > now.date()))).all())
    let_past = await rules.let_past(session, [draft.enrollment_id for draft, _ in rows if draft.contact_id in cooling], rules.COOLDOWN)
    # A batch is one rep's drafts in one workspace, written by that workspace's agent.
    by_rep: dict[tuple[str, uuid.UUID | None], list[OutreachDraftRecord]] = {}
    for draft, sender in rows:
        if str(draft.account_company_id) not in waiting and account_holds.on(on_hold, draft.account_company_id) is None and (draft.contact_id not in cooling or draft.enrollment_id in let_past):
            by_rep.setdefault((draft.workspace, sender), []).append(draft)
    planned = 0
    for (name, rep_id), drafts in by_rep.items():
        items = iter(drafts)
        while chunk := list(islice(items, DRAFT_BATCH)):
            await _queue(session, slots[name], chunk, rep_id, "batch", now)
            planned += 1
    if nightly:
        await outreach_settings_module.save_state(session, {"last_batch_on": today})
    await session.commit()
    return planned


async def queue_one(session: AsyncSession, draft: OutreachDraftRecord, rep_id: uuid.UUID | None, instruction: str | None, actor_id: uuid.UUID, now: datetime) -> StudioRunRecord:
    """A rep asked for this one, so it starts within a minute, whatever the schedule says."""
    slot = await usable_slot(session, draft.workspace)
    if slot is None:
        which = "partner outreach drafter" if draft.workspace == workspace.PARTNER else "outreach drafter"
        raise Conflict(f"The {which} job is switched off or has no agent ID. An admin can set it in Settings → Agents & Workflows.")
    if draft.drafting_run_id:
        raise Conflict("It's already being rewritten.")
    return await _queue(session, slot, [draft], rep_id, "single", now, instruction=instruction, started_by=actor_id)


async def _style_examples(session: AsyncSession, rep_id: uuid.UUID | None) -> list[dict[str, Any]]:
    if rep_id is None:
        return []
    rows = (await session.execute(
        select(_d.channel, _d.generated_body, _d.body).join(_e, _e.id == _d.enrollment_id).where(_e.sender_id == rep_id, _d.edited.is_(True), _d.status.in_(("approved", "scheduled", "sent")), _d.generated_body.is_not(None)).order_by(_d.approved_at.desc().nulls_last()).limit(STYLE_EXAMPLES)
    )).all()  # fmt: skip
    return [{"channel": channel, "before": before, "after": after} for channel, before, after in rows]


async def build(session: AsyncSession, run: StudioRunRecord, now: datetime) -> dict[str, Any]:
    request = run.request or {}
    ids = [uuid.UUID(value) for value in request.get("draft_ids") or []]
    drafts = (await session.scalars(select(_d).where(_d.id.in_(ids), _d.status == "draft"))).all()
    if not drafts:
        raise StudioError("Those drafts have gone since this was queued.")
    rep_id = uuid.UUID(request["rep_id"]) if request.get("rep_id") else None
    rep = await session.get(UserRecord, rep_id) if rep_id else None
    written = await prompts.load_all(session)
    rules = await writing_store.load(session)
    # Which version wrote each one, whatever's active by the time it comes back.
    active = await prompt_versions.active_map(session, [prompt_key(draft) for draft in drafts])
    run.request = {**request, "prompt_versions": {key: value.version for key, value in active.items()}}
    # A rep who switched Personalized on for campaign replies (Sales Library > My templates) has their own wording added.
    own_words = (await my_templates.for_writers(session, [rep_id])).get(rep_id, {}) if rep_id else {}
    items = []
    learned: dict[str, dict[str, list]] = {}
    for draft in drafts:
        enrollment = await session.get(_e, draft.enrollment_id)
        sequence = await session.get(SequenceRecord, enrollment.sequence_id) if enrollment else None
        steprun = await session.get(RunRecord, draft.run_id) if draft.run_id else None
        step = await session.get(StepRecord, steprun.step_id) if steprun is not None and steprun.step_id else None
        template = (sequence.settings or {}).get("general_prompt") if sequence is not None else None
        key, kind = prompt_key(draft), draft_check.kind_of(draft.channel)
        if kind not in learned:
            learned[kind] = await rep_learning.for_item(session, rep_id, kind)
        items.append({
            "draft_id": str(draft.id), "enrollment_id": str(draft.enrollment_id), "contact_id": str(draft.contact_id), "account_company_id": str(draft.account_company_id) if draft.account_company_id else None, "step_index": draft.step_index, "channel": draft.channel,
            "thread": draft.thread, "goal": step.goal if step is not None else "Answer their reply." if draft.channel in REPLY_CHANNELS else "A short touch built around the new signal.", "prompt_hint": step.ai_instructions if step is not None else None, "prompt_key": key, "team_prompt": my_templates.with_own(prompts.compose(written[VOICE], written[key], template=template), own_words.get(key) if draft.channel in REPLY_CHANNELS else None),
            "signal_id": str(draft.signal_id) if draft.signal_id else None, "context": await context_service.for_contact(session, draft.contact_id, now), "avoid": (draft.inputs or {}).get("avoid") or [], "writing_rules": writing_store.for_agent(rules, draft_check.kind_of(draft.channel), draft.workspace),
            **learned[kind], "faq_rule": faq_service.FAQ_RULE, "faqs": await faq_service.for_generation(session, draft.workspace, f"{step.goal or ''} {step.ai_instructions or ''}" if step is not None else None),
        })  # fmt: skip
    data = {
        "rep": {"id": str(rep.id), "name": rep.name, "email": rep.email} if rep else None, "rep_style_examples": await _style_examples(session, rep_id), "instruction": request.get("instruction"), "items": items,
        **await library_for(session, drafts[0].workspace),
    }  # fmt: skip
    return {"mode": request.get("mode"), "rep_id": request.get("rep_id"), "batch_size": len(items), "instruction": request.get("instruction"), "data": json.dumps(data, default=str)}


async def library_for(session: AsyncSession, of: str) -> dict[str, Any]:
    """What a run may quote. Partnerships' agents get only its own tab of the library, and nothing until it's there; the
    sales facts and proof points are for selling to customers (46.10, Rakesh 3 Nov)."""
    if of == workspace.PARTNER:
        return await library.partner_for_run(session)
    facts, _ = await library.facts_for_run(session)
    return {"beacon_facts": facts, "proof_points": await library.proof_for_run(session)}


def _text(value: Any) -> str | None:
    return value.strip() or None if isinstance(value, str) else None


async def finish(session: AsyncSession, run: StudioRunRecord, *, status: str, output: dict[str, Any] | None, error: str | None, now: datetime, partial: bool = False) -> None:
    """End a run and take in its drafts, once. What a rep has edited since stays theirs, unless they asked for this rewrite."""
    run.status, run.ended_at, run.error = status, now, error
    request = run.request or {}
    asked = request.get("mode") == "single"
    written = 0
    raw = (output or {}).get("drafts")
    found = {str(item.get("draft_id")): item for item in raw if isinstance(item, dict)} if isinstance(raw, list) else {}
    drafts = (await session.scalars(select(_d).where(_d.drafting_run_id == run.id))).all()
    rules = await writing_store.load(session)
    # An agent writes one draft, so its answer needn't say which.
    if not found and output and len(drafts) == 1 and output.get("body") is not None:
        found = {str(drafts[0].id): output}
    for draft in drafts:
        draft.drafting_run_id = None
        item = found.get(str(draft.id))
        body = _text(item.get("body")) if item else None
        if draft.status != "draft" or (draft.edited and not asked):
            continue
        if body is None and draft.channel != "linkedin_connect":
            # The agent can decline, and what it says it needs is what the rep can act on.
            said = _text(item.get("reason")) if item else None
            draft.error = error or (f"Not written: {said}" if said else "Studio didn't write this one. Regenerate it, or write your own.")
            continue
        draft.subject = None if draft.thread == "reply" else _text(item.get("subject")) if item else None
        checked = await draft_check.for_draft(session, draft, now, words=body) if body else None
        body = checked.text if checked is not None else body
        draft.body, draft.generated_body, draft.generated_at = body or "", body or "", now
        draft.edited, draft.edit_distance, draft.error = False, None, None
        draft.prompt_key = prompt_key(draft)
        draft.prompt_version = (request.get("prompt_versions") or {}).get(draft.prompt_key)
        answers, retried = (draft.inputs or {}).get("answers"), bool((draft.inputs or {}).get(writing_store.RETRIED))
        draft.inputs = item.get("inputs") if item and isinstance(item.get("inputs"), dict) else None
        if answers:
            draft.inputs = {**(draft.inputs or {}), "answers": answers}
        if draft.needs_refresh and not retried:
            draft.updated_with_signal = True
        draft.needs_refresh = False
        if notes := await faq_service.notes_from(session, item):
            draft.inputs = {**(draft.inputs or {}), **notes}
        await _writing_rules(session, draft, body, rules, retried, now)
        draft.updated_at = now
        written += 1
    run.counts = {**(run.counts or {}), "written": written, "partial": partial}


async def _writing_rules(session: AsyncSession, draft: OutreachDraftRecord, body: str | None, rules: writing_rules.Rules, retried: bool, now: datetime) -> None:
    """Holds the agent's words to the writing rules. What it broke is logged and shown to the rep as flags, and never stops a send.
    With the retry switch on (off unless an admin turns it on, as it spends agent credits) it's asked once more, told what to avoid."""
    found = writing_rules.problems(body, draft_check.kind_of(draft.channel), rules, draft.workspace) if body else []
    if retried:
        draft.inputs = {**(draft.inputs or {}), writing_store.RETRIED: True}
    if not found:
        return
    writing_store.log(session, draft.id, draft_check.kind_of(draft.channel), found, retried=retried, now=now)
    draft.inputs = {**(draft.inputs or {}), draft_check.WRITING_FLAGS: [item.flag for item in found]}
    if rules.retry and not retried:
        draft.inputs = {**draft.inputs, writing_store.RETRIED: True, "avoid": writing_rules.avoid_list(found)}
        draft.needs_refresh = True


async def note_failure(session: AsyncSession, run: StudioRunRecord) -> None:
    await session.execute(update(_d).where(_d.drafting_run_id == run.id).values(drafting_run_id=None, error=run.error or "Studio didn't write this one."))
