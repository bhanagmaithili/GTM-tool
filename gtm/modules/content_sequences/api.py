"""Marketing's content sequences: a repeating content job as steps, approved by one person, run once per period by a daily runner that only makes tasks and a draft piece."""
from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Query
from sqlalchemy import delete, select

from gtm.modules.content import competitor, readable
from gtm.modules.content_sequences import agent, brief_inputs, measure_settings_api, overview, package_again, redraft, review_load, rows_api, run_steps, run_steps_api, runner, service, theme_block
from gtm.modules.content_sequences.models import ContentRunRecord as Run
from gtm.modules.content_sequences.run_seq import require_seq
from gtm.modules.content_sequences.models import ContentSequenceRecord as ContentSeq
from gtm.modules.content_sequences.models import ContentStepRecord as ContentStep
from gtm.modules.content_sequences.schemas import ContentRunChange, ContentRunItem, ContentSequenceApprove, ContentSequenceNote, ContentSeqStatus, ContentSequenceChange, ContentSequenceCreate, ContentSequenceDetail, ContentSequenceItem, ContentSequenceSettings, ContentSequenceSettingsChange, ContentStepIn
from gtm.modules.sourcing.settings import load as load_settings
from gtm.platform.auth import CurrentActor
from gtm.platform.db import DbSession
from gtm.platform.errors import Conflict, NotFound, Unprocessable
from gtm.modules.marketing_backlog import theme as backlog_theme
from gtm.platform.types import utc_now_naive

router = APIRouter(prefix="/content-sequences", tags=["content"])
router.include_router(measure_settings_api.router)  # S3: /measure-days
router.include_router(review_load.router)
router.include_router(rows_api.router)  # /rows: the Sequences page
router.include_router(run_steps_api.router)  # /runs/{id}/steps: a run's own copy of the steps (Phase 1 track H)
router.include_router(theme_block.router)  # /theme-tasks/{id}, /runs/{id}/theme-and-start, /runs/{id}/skip-period: the My day Choose-the-theme block
router.include_router(overview.router)  # fixed paths (/runs/in-progress, /by-channel) first, so /{sequence_id} never swallows them


def _today():
    return utc_now_naive().date()


@router.get("", response_model=list[ContentSequenceItem])
async def list_content_sequences(session: DbSession, actor: CurrentActor, status: Annotated[ContentSeqStatus | None, Query()] = None) -> list[ContentSequenceItem]:
    service.require_marketing(actor)
    query = select(ContentSeq).order_by(ContentSeq.name, ContentSeq.id)
    if status:
        query = query.where(ContentSeq.status == status)
    return await service.items(session, actor, list((await session.scalars(query)).all()), _today())


@router.get("/settings", response_model=ContentSequenceSettings)
async def get_content_sequence_settings(session: DbSession, actor: CurrentActor) -> ContentSequenceSettings:
    service.require_marketing(actor)
    return await _settings(session)


async def _settings(session: DbSession) -> ContentSequenceSettings:
    return ContentSequenceSettings(runner_on=await runner.runner_on(session), agent_on=await agent.switch_on(session), agent_ready=await agent.slots_ready(session), comparison_competitor_on=await competitor.switch_on(session), readable_drafts_on=await readable.switch_on(session))


@router.put("/settings", response_model=ContentSequenceSettings)
async def put_content_sequence_settings(body: ContentSequenceSettingsChange, session: DbSession, actor: CurrentActor) -> ContentSequenceSettings:
    """Admins only: turn the daily runner, and agent drafting (every agent draft is a Studio run that spends tokens), on or off. Both default off."""
    service.require_marketing(actor)
    service.need(actor.is_admin, "Only an admin changes these settings.")
    row = await load_settings(session)
    if body.runner_on is not None:
        row.event_sweeps = {**(row.event_sweeps or {}), runner.SETTING_KEY: body.runner_on}
    if body.agent_on is not None:
        row.event_sweeps = {**(row.event_sweeps or {}), agent.SWITCH_KEY: body.agent_on}
    if body.comparison_competitor_on is not None:
        await competitor.set_on(session, body.comparison_competitor_on)
    if body.readable_drafts_on is not None:
        await readable.set_on(session, body.readable_drafts_on)
    if body.runner_on is not None or body.agent_on is not None or body.comparison_competitor_on is not None or body.readable_drafts_on is not None:
        await session.commit()
    return await _settings(session)


@router.post("", response_model=ContentSequenceDetail, status_code=201)
async def create_content_sequence(body: ContentSequenceCreate, session: DbSession, actor: CurrentActor) -> ContentSequenceDetail:
    service.require_marketing(actor)
    service.check_rhythm(body.rhythm, body.interval_days)
    await service.check_people(session, body.owner_id, body.approver_id, body.second_approver_id)
    await service.check_channel(session, (body.program or "").strip() or None, (body.channel or "").strip() or None)
    now = utc_now_naive()
    seq = ContentSeq(id=uuid.uuid4(), name=body.name.strip(), channel=(body.channel or "").strip() or None, program=(body.program or "").strip() or None, piece_kind=body.piece_kind, theme_request=(body.theme_request or "").strip() or None, persona=(body.persona or "").strip() or None, motion=(body.motion or "").strip() or None, rhythm=body.rhythm,
                   interval_days=body.interval_days if body.rhythm == "custom" else None, start_date=body.start_date, status="draft", owner_id=body.owner_id or actor.user_id,
                   approver_id=body.approver_id, approver_role=None if body.approver_id else body.approver_role, second_approver_id=body.second_approver_id,
                   second_approver_role=None if body.second_approver_id else body.second_approver_role, created_by_id=actor.user_id, created_at=now, updated_at=now)  # fmt: skip
    if not seq.name:
        raise Unprocessable("A sequence needs a name.")
    session.add(seq)
    await session.commit()
    return await service.detail(session, actor, seq, _today())


@router.patch("/runs/{run_id}", response_model=ContentRunItem)
async def change_content_run(run_id: uuid.UUID, body: ContentRunChange, session: DbSession, actor: CurrentActor) -> ContentRunItem:
    """Fill in what the theme step asks for: the theme, notes and references of one period. Anyone on the Marketing team may."""
    service.require_marketing(actor)
    run = await session.get(Run, run_id)
    if run is None:
        raise NotFound("That run doesn't exist.")
    for field, value in body.model_dump(exclude_unset=True).items():
        setattr(run, field, (value or "").strip() or None)
    if "theme" in body.model_dump(exclude_unset=True):
        await backlog_theme.adopt(session, await require_seq(session, run), run, utc_now_naive())  # a theme in the words of an Accepted idea uses that idea
    await session.commit()
    return service.run_item(run)


@router.post("/runs/{run_id}/draft", response_model=ContentRunItem)
async def draft_content_run_now(run_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> ContentRunItem:
    """Start the Studio agent for this period now (instead of waiting for the daily runner). Its owner, creator or an admin; only while agent drafting is on and the theme is in. The draft lands in Review and send."""
    service.require_marketing(actor)
    run = await session.get(Run, run_id)
    if run is None:
        raise NotFound("That run doesn't exist.")
    seq = await require_seq(session, run)
    service.need(service.may_edit(actor, seq), "Only its owner, its creator or an admin can start the agent.")
    service.need_status(seq, "approved")
    why = await agent.start_draft(session, seq, run, await run_steps.steps_for(session, seq.id, run), utc_now_naive())
    if why is not None:
        await session.commit()  # keeps a "waiting for the theme" note; nothing else changed
        raise Conflict(why)
    await session.commit()
    return service.run_item(run)


@router.post("/runs/{run_id}/redraft", response_model=ContentRunItem)
async def redraft_content_run(run_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> ContentRunItem:
    """A second paid pipeline draft for a run the agent already drafted: its owner, creator or an admin. It replaces the draft in the same piece while that is still a draft; the old one stays in History."""
    service.require_marketing(actor)
    run = await session.get(Run, run_id, with_for_update=True)  # one press, one paid run: a second press waits here, then finds the run queued
    if run is None:
        raise NotFound("That run doesn't exist.")
    seq = await require_seq(session, run)
    service.need(service.may_edit(actor, seq), "Only its owner, its creator or an admin can redraft it.")
    service.need_status(seq, "approved")
    why = await redraft.start(session, seq, run, await run_steps.steps_for(session, seq.id, run), utc_now_naive())
    if why is not None:
        await session.rollback()
        raise Conflict(why)
    await session.commit()
    return service.run_item(run)


@router.post("/runs/{run_id}/package-again", response_model=ContentRunItem)
async def package_again_content_run(run_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> ContentRunItem:
    """One paid Studio package run again for a run whose packaging failed (its owner, creator or an admin). Only the package step re-runs on the approved piece; the piece is not changed."""
    service.require_marketing(actor)
    run = await session.get(Run, run_id, with_for_update=True)  # one press, one paid run: a second press waits here, then finds the run queued
    if run is None:
        raise NotFound("That run doesn't exist.")
    seq = await require_seq(session, run)
    service.need(service.may_edit(actor, seq), "Only its owner, its creator or an admin can package it again.")
    service.need_status(seq, "approved")
    why = await package_again.start(session, seq, run, await run_steps.steps_for(session, seq.id, run), utc_now_naive())
    if why is not None:
        await session.rollback()
        raise Conflict(why)
    await session.commit()
    return service.run_item(run)


@router.get("/{sequence_id}", response_model=ContentSequenceDetail)
async def get_content_sequence(sequence_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> ContentSequenceDetail:
    service.require_marketing(actor)
    return await service.detail(session, actor, await service.get(session, sequence_id), _today())


@router.patch("/{sequence_id}", response_model=ContentSequenceDetail)
async def change_content_sequence(sequence_id: uuid.UUID, body: ContentSequenceChange, session: DbSession, actor: CurrentActor) -> ContentSequenceDetail:
    """Its owner, creator or an admin edits it; a change to an approved sequence sends it back to awaiting approval."""
    service.require_marketing(actor)
    seq = await service.get(session, sequence_id)
    service.need(service.may_edit(actor, seq), "Only its owner, its creator or an admin can change it.")
    sent = body.model_dump(exclude_unset=True)
    if "owner_id" in sent and sent["owner_id"] is None:
        raise Unprocessable("A sequence needs an owner.")  # the drawer picks a person; an empty owner would leave nobody to approve for
    service.check_rhythm(sent.get("rhythm", seq.rhythm), sent.get("interval_days", seq.interval_days))
    await service.check_people(session, sent.get("owner_id"), sent.get("approver_id"), sent.get("second_approver_id"))
    for who, role in (("approver_id", "approver_role"), ("second_approver_id", "second_approver_role")):  # naming a person clears the role, and the other way round
        if sent.get(who) is not None and role not in sent:
            sent[role] = None
        elif sent.get(role) is not None and who not in sent:
            sent[who] = None
    if "program" in sent or "channel" in sent:
        await service.check_channel(session, ((sent["program"] if "program" in sent else seq.program) or "").strip() or None, ((sent["channel"] if "channel" in sent else seq.channel) or "").strip() or None)
    for field, value in sent.items():
        if field in ("name", "channel", "program", "theme_request", "persona", "motion") and isinstance(value, str):
            value = value.strip() or None
            if field == "name" and not value:
                raise Unprocessable("A sequence needs a name.")
        setattr(seq, field, value)
    if seq.rhythm != "custom":
        seq.interval_days = None
    if sent:
        service.reopen(seq)
    await session.commit()
    return await service.detail(session, actor, seq, _today())


@router.put("/{sequence_id}/steps", response_model=ContentSequenceDetail)
async def put_content_sequence_steps(sequence_id: uuid.UUID, body: list[ContentStepIn], session: DbSession, actor: CurrentActor) -> ContentSequenceDetail:
    """Replace the steps, in order. A Measure step's days count from the day the piece is posted. A change to an approved sequence sends it back to awaiting approval."""
    service.require_marketing(actor)
    seq = await service.get(session, sequence_id)
    service.need(service.may_edit(actor, seq), "Only its owner, its creator or an admin can change it.")
    if len(body) > 20:
        raise Unprocessable("A sequence has at most 20 steps.")
    if any(step.kind not in (*service.S1_KINDS, "measure") for step in body):
        raise Unprocessable("That kind of step isn't available.")
    if sum(step.kind == "measure" for step in body) > 1:
        raise Unprocessable("A sequence has one Measure step.")
    if any(step.agent and step.kind != "agent" for step in body):
        raise Unprocessable("Only a Draft step can name an agent.")
    if any(step.approver_id and step.kind != "approve" for step in body):
        raise Unprocessable("Only an Approve step has its own approver.")
    await service.check_people(session, *[i for step in body for i in (step.user_id, step.approver_id)])
    for channel in {(step.channel or "").strip() for step in body} - {""}:
        await service.check_channel(session, seq.program, channel)
    before = await service.steps_of(session, seq.id)
    ids = []  # a step that is kept (same kind and title, even if moved) keeps its id, so the tasks already made for it stay attached
    for s in body:
        match = next((o for o in before if o.kind == s.kind and (o.label or None) == ((s.label or "").strip() or None)), None)
        if match is not None:
            before.remove(match)
        ids.append(match.id if match else uuid.uuid4())
    await session.execute(delete(ContentStep).where(ContentStep.sequence_id == seq.id))
    await session.flush()
    session.add_all(ContentStep(id=ids[i], sequence_id=seq.id, position=i + 1, kind=s.kind, label=(s.label or "").strip() or None, user_id=s.user_id, offset_days=s.offset_days, channel=(s.channel or "").strip() or None, approver_id=s.approver_id, agent=s.agent) for i, s in enumerate(body))
    service.reopen(seq)
    await session.commit()
    return await service.detail(session, actor, seq, _today())


@router.post("/{sequence_id}/submit", response_model=ContentSequenceDetail)
async def submit_content_sequence(sequence_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> ContentSequenceDetail:
    """Ask its approver to approve it. Needs an approver and at least one step."""
    service.require_marketing(actor)
    seq = await service.get(session, sequence_id)
    service.need(service.may_edit(actor, seq), "Only its owner, its creator or an admin can send it for approval.")
    service.need_status(seq, "draft", "paused")
    await service.resolve_approvers(session, seq)
    if not await service.steps_of(session, seq.id):
        raise Unprocessable("Add at least one step first.")
    seq.status, seq.approval_stage, seq.updated_at = "awaiting_approval", 0, utc_now_naive()
    await session.commit()
    return await service.detail(session, actor, seq, _today())


@router.post("/{sequence_id}/approve", response_model=ContentSequenceDetail)
async def approve_content_sequence(sequence_id: uuid.UUID, session: DbSession, actor: CurrentActor, body: ContentSequenceApprove | None = None) -> ContentSequenceDetail:
    """Its approver or an admin; with a second approver, the approver first and then the second one. Not its owner, unless an admin. A sequence whose Draft step has an agent needs a motion (M1 to M5) and a persona: say them here or have them written on it."""
    service.require_marketing(actor)
    seq = await service.get(session, sequence_id)
    service.need(service.may_decide(actor, seq), "Only the person whose turn it is, or an admin, can approve it.")
    service.need_status(seq, "awaiting_approval")
    if service.reviews_own(actor, seq):
        raise Conflict("Someone else has to approve this.")
    if (gap := await brief_inputs.approval_gap(session, seq, body)) is not None:
        raise Unprocessable(gap)
    now = utc_now_naive()
    if seq.approval_stage == 0 and seq.second_approver_id is not None:
        seq.approval_stage, seq.updated_at = 1, now  # the first approval is in; the second approver is next
        await session.commit()
        return await service.detail(session, actor, seq, _today())
    seq.approval_stage = 0
    seq.status, seq.approved_at, seq.approved_by_id, seq.updated_at = "approved", now, actor.user_id, now
    await session.commit()
    return await service.detail(session, actor, seq, _today())


@router.post("/{sequence_id}/send-back", response_model=ContentSequenceDetail)
async def send_back_content_sequence(sequence_id: uuid.UUID, body: ContentSequenceNote, session: DbSession, actor: CurrentActor) -> ContentSequenceDetail:
    """Its approver or an admin returns it to draft, with a note."""
    service.require_marketing(actor)
    seq = await service.get(session, sequence_id)
    service.need(service.may_decide(actor, seq), "Only the person whose turn it is, or an admin, can send it back.")
    service.need_status(seq, "awaiting_approval")
    if service.reviews_own(actor, seq):
        raise Conflict("Someone else has to approve this.")
    if not (body.note or "").strip():
        raise Unprocessable("ContentSequenceNote what to change.")
    seq.status, seq.approval_stage, seq.updated_at = "draft", 0, utc_now_naive()
    await session.commit()
    return await service.detail(session, actor, seq, _today())


@router.post("/{sequence_id}/pause", response_model=ContentSequenceDetail)
async def pause_content_sequence(sequence_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> ContentSequenceDetail:
    """Stop new runs. Resuming needs approval again (send it for approval)."""
    service.require_marketing(actor)
    seq = await service.get(session, sequence_id)
    service.need(service.may_edit(actor, seq), "Only its owner, its creator or an admin can pause it.")
    service.need_status(seq, "approved")
    seq.status, seq.approved_at, seq.approved_by_id, seq.approval_stage, seq.updated_at = "paused", None, None, 0, utc_now_naive()
    await session.commit()
    return await service.detail(session, actor, seq, _today())
