"""Sequences: the library and builder, enrolling people, one person's sequence, and Settings → Sequences.

Everyone sees the team's shared sequences and their own; their owner or an admin changes one. Adding someone needs
their AE or SDR, or an admin. Emails go out from the classic worker (app/tasks/sequence_runner.py), never from here.
"""
from __future__ import annotations

import uuid
from typing import Literal

from fastapi import APIRouter, Query
from pydantic import BaseModel

from gtm.modules.accounts import segment
from gtm.modules.sequences import actions, bulk, drafts, enroll, manage, service, template_writer, views, step_people
from gtm.modules.sequences.template_schemas import TemplateAsk, TemplateDraft, TemplateWriterState
from gtm.modules.sequences.bulk_schemas import PeopleBulkIn, PeopleBulkResult, PeopleMoveIn
from gtm.modules.outreach.inboxes_api import GoogleMail
from gtm.modules.outreach.preview_test import TestSent
from gtm.modules.sequences.preview import preview, test_email as preview_test_email, write as write_preview
from gtm.modules.sequences.schemas import (
    DraftEstimate, DraftRequest, DraftSave, EnrollCheck, EnrollCheckIn, EnrollIn, EnrollmentView, LeftOut, LeftOutIn, PeoplePage, Preview, PreviewIn, PreviewTestIn, PreviewWriteIn,
    ProspectSequences, Publish, Results, RunEdit, SendingSettings, SendingView, SequenceCreate, SequenceDetail, SequencePatch,
    SequenceSummary, Template,
)  # fmt: skip
from gtm.platform.ai import Claude
from gtm.platform.auth import CurrentActor
from gtm.platform.db import DbSession
from gtm.platform.types import utc_now_naive

router = APIRouter(prefix="/sequences", tags=["sequences"])


class StatusChange(BaseModel):
    status: Literal["active", "paused", "archived"]


class ToneChange(BaseModel):
    tone: Literal["positive", "neutral", "negative"] | None


@router.get("", response_model=list[SequenceSummary])
async def list_sequences(
    session: DbSession, actor: CurrentActor, scope: Literal["all", "mine", "archived"] = "all",
    designation: list[str] | None = Query(None, description="Only sequences with someone whose job title is one of these (any case)."),
    designation_contains: str | None = Query(None, max_length=100, description="Only sequences with someone whose title has these words."),
) -> list[SequenceSummary]:
    """The team's shared sequences and yours, most recently changed first."""
    return await service.list_sequences(session, actor, scope, designation, designation_contains)


@router.get("/templates", response_model=list[Template])
async def list_sequence_templates(_actor: CurrentActor) -> list[Template]:
    return service.templates()


@router.post("", response_model=SequenceDetail, status_code=201)
async def create_sequence(body: SequenceCreate, session: DbSession, actor: CurrentActor) -> SequenceDetail:
    return await service.create(session, actor, name=body.name, template=body.template, description=body.description, shared=body.shared)


@router.get("/settings", response_model=SendingView)
async def get_sending_settings(session: DbSession, actor: CurrentActor) -> SendingView:
    """The workspace's sending rules and each mailbox's health over the last 7 days."""
    return await manage.sending_view(session, actor)


@router.put("/settings", response_model=SendingView)
async def save_sending_settings(body: SendingSettings, session: DbSession, actor: CurrentActor) -> SendingView:
    return await manage.save_sending(session, actor, body)


@router.post("/settings/mailboxes/{user_id}/resume", response_model=SendingView)
async def resume_mailbox(user_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> SendingView:
    return await manage.resume_sender(session, actor, user_id)


@router.get("/prospects/{prospect_id}", response_model=ProspectSequences)
async def get_prospect_sequences(prospect_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> ProspectSequences:
    """One prospect's sequence: each step done, now and next; earlier sequences; and whether they can join one."""
    return await views.prospect(session, actor, prospect_id)


@router.post("/enrollments/{enrollment_id}/pause", response_model=EnrollmentView)
async def pause_enrollment(enrollment_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> EnrollmentView:
    return await actions.pause(session, actor, enrollment_id)


@router.post("/enrollments/{enrollment_id}/resume", response_model=EnrollmentView)
async def resume_enrollment(enrollment_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> EnrollmentView:
    return await actions.resume(session, actor, enrollment_id)


@router.post("/enrollments/{enrollment_id}/remove", response_model=EnrollmentView)
async def remove_enrollment(enrollment_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> EnrollmentView:
    return await actions.remove(session, actor, enrollment_id)


@router.put("/enrollments/{enrollment_id}/tone", response_model=EnrollmentView)
async def set_reply_tone(enrollment_id: uuid.UUID, body: ToneChange, session: DbSession, actor: CurrentActor) -> EnrollmentView:
    return await actions.tone(session, actor, enrollment_id, body.tone)


@router.put("/runs/{run_id}", response_model=EnrollmentView)
async def edit_step_email(run_id: uuid.UUID, body: RunEdit, session: DbSession, actor: CurrentActor) -> EnrollmentView:
    return await actions.edit(session, actor, run_id, body)


@router.post("/runs/{run_id}/send", response_model=EnrollmentView)
async def send_step_email(run_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> EnrollmentView:
    """Approve the email: it goes within a minute, through the same checks as every send."""
    return await actions.send(session, actor, run_id)


@router.post("/runs/{run_id}/skip", response_model=EnrollmentView)
async def skip_step(run_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> EnrollmentView:
    return await actions.skip(session, actor, run_id)


@router.post("/runs/{run_id}/retry", response_model=EnrollmentView)
async def retry_step(run_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> EnrollmentView:
    return await actions.retry(session, actor, run_id)


@router.post("/drafts/estimate", response_model=DraftEstimate)
async def estimate_drafts(body: DraftRequest, _actor: CurrentActor) -> DraftEstimate:
    """What drafting these emails with Zippy would cost, before anyone clicks."""
    return drafts.estimate(len(body.run_ids))


@router.post("/drafts", response_model=list[EnrollmentView])
async def draft_with_zippy(body: DraftRequest, session: DbSession, actor: CurrentActor, client: Claude) -> list[EnrollmentView]:
    """Zippy writes each email from its step's instructions. Paid: only on a click, with the cost shown first."""
    return await drafts.draft(session, actor, client, body.run_ids)


@router.get("/template-writer", response_model=TemplateWriterState)
async def get_template_writer(session: DbSession, actor: CurrentActor) -> TemplateWriterState:
    """Whether "Write with AI" can be used in the step editor, and the variables a template can hold."""
    return await template_writer.state(session, actor)


@router.get("/template-writer/{draft_id}", response_model=TemplateDraft)
async def read_written_template(draft_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> TemplateDraft:
    """Where a template the writer was asked for stands: writing, written, or why not."""
    return await template_writer.read(session, actor, draft_id, utc_now_naive())


@router.post("/{sequence_id}/template-writer", response_model=TemplateDraft, status_code=201)
async def write_template(sequence_id: uuid.UUID, body: TemplateAsk, session: DbSession, actor: CurrentActor) -> TemplateDraft:
    """Ask the template writer for a step's words from the rep's description. Nothing is saved to the sequence."""
    return await template_writer.ask(session, actor, sequence_id, body, utc_now_naive())


@router.get("/{sequence_id}", response_model=SequenceDetail)
async def get_sequence_detail(sequence_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> SequenceDetail:
    return await service.detail(session, actor, sequence_id)


@router.patch("/{sequence_id}", response_model=SequenceDetail)
async def update_sequence(sequence_id: uuid.UUID, body: SequencePatch, session: DbSession, actor: CurrentActor) -> SequenceDetail:
    return await manage.patch(session, actor, sequence_id, body)


@router.post("/{sequence_id}/draft", response_model=SequenceDetail)
async def start_sequence_draft(sequence_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> SequenceDetail:
    """Start editing: a draft copy of the live steps. People already in it keep their version."""
    return await service.start_draft(session, actor, sequence_id)


@router.put("/{sequence_id}/draft", response_model=SequenceDetail)
async def save_sequence_draft(sequence_id: uuid.UUID, body: DraftSave, session: DbSession, actor: CurrentActor) -> SequenceDetail:
    return await service.save_draft(session, actor, sequence_id, body.steps)


@router.delete("/{sequence_id}/draft", response_model=SequenceDetail)
async def discard_sequence_draft(sequence_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> SequenceDetail:
    return await service.discard_draft(session, actor, sequence_id)


@router.post("/{sequence_id}/publish", response_model=SequenceDetail)
async def publish_sequence(sequence_id: uuid.UUID, body: Publish, session: DbSession, actor: CurrentActor) -> SequenceDetail:
    """The draft becomes the version new people join."""
    return await service.publish(session, actor, sequence_id, body.note)


@router.post("/{sequence_id}/clone", response_model=SequenceDetail, status_code=201)
async def clone_sequence(sequence_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> SequenceDetail:
    return await manage.clone(session, actor, sequence_id)


@router.post("/{sequence_id}/status", response_model=SequenceDetail)
async def set_sequence_status(sequence_id: uuid.UUID, body: StatusChange, session: DbSession, actor: CurrentActor) -> SequenceDetail:
    return await manage.set_status(session, actor, sequence_id, body.status)


@router.get("/{sequence_id}/people", response_model=PeoplePage)
async def list_sequence_people(sequence_id: uuid.UUID, session: DbSession, actor: CurrentActor, status: str | None = None,
                               q: str | None = Query(None, max_length=200), mine: bool = Query(False, description="Only people I'm the AE, SDR or sender of."),
                               ae: list[uuid.UUID] | None = Query(None), sdr: list[uuid.UUID] | None = Query(None), rep: list[uuid.UUID] | None = Query(None, description="The rep sending."),
                               missing: Literal["phone", "linkedin"] | None = Query(None, description="Only people still in the campaign with no phone, or no LinkedIn address."),
                               designation: list[str] | None = Query(None, description="Only people with one of these job titles (any case)."),
                               designation_contains: str | None = Query(None, max_length=100, description="Only people whose title has these words; VP, SVP and EVP read as vice president."),
                               tag: list[uuid.UUID] | None = Query(None, description="Only people who carry one of these rep tags (their own, or their account's)."),
                               limit: int = Query(100, ge=1, le=500), offset: int = Query(0, ge=0)) -> PeoplePage:  # fmt: skip
    """Everyone in the campaign, and how many at each state, for the people picked: all, mine, or by AE, SDR or rep, or by job title."""
    who = views.whose(actor, mine=mine, ae=ae, sdr=sdr, rep=rep, designation=designation, designation_contains=designation_contains, tag=tag)
    return await views.people(session, actor, sequence_id, status, q, who, missing, limit, offset)


@router.post("/{sequence_id}/people/take-out", response_model=PeopleBulkResult)
async def take_people_out(sequence_id: uuid.UUID, body: PeopleBulkIn, session: DbSession, actor: CurrentActor) -> PeopleBulkResult:
    """Several people taken out of the sequence at once. Those you may not change are left, and listed."""
    return await bulk.take_out(session, actor, sequence_id, body)


@router.post("/{sequence_id}/people/move/check", response_model=PeopleBulkResult)
async def check_people_move(sequence_id: uuid.UUID, body: PeopleMoveIn, session: DbSession, actor: CurrentActor) -> PeopleBulkResult:
    """Who would move to the other sequence and who would stay, and why. Changes nothing."""
    return await bulk.move_check(session, actor, sequence_id, body)


@router.post("/{sequence_id}/people/move", response_model=PeopleBulkResult)
async def move_people(sequence_id: uuid.UUID, body: PeopleMoveIn, session: DbSession, actor: CurrentActor) -> PeopleBulkResult:
    """Move several people to another sequence: taken out here, and started at step 1 there with the same rep sending."""
    return await bulk.move(session, actor, sequence_id, body)


@router.get("/{sequence_id}/results", response_model=Results)
async def get_sequence_results(
    sequence_id: uuid.UUID, session: DbSession, actor: CurrentActor,
    abm_tier: list[segment.TierValue] = Query([], description="Only people at accounts on this ABM tier; __empty__ = not on the hunt list."),
    segment_motion: list[segment.SegmentValue] = Query([], alias="segment", description="Only people at accounts in this segment (the account's Sales motion); __empty__ = not set."),
) -> Results:
    """What the sequence did, optionally for the Tier 1 (or another tier) and segment accounts only. Read only."""
    return await views.results(session, actor, sequence_id, tuple(abm_tier), tuple(segment_motion))


@router.get("/{sequence_id}/results/steps/{number}/people", response_model=step_people.StepPeople)
async def list_sequence_step_people(
    sequence_id: uuid.UUID, number: int, session: DbSession, actor: CurrentActor,
    state: step_people.StepState = Query("reached", description="Which of the step's numbers to name: reached, done, waiting, skipped, replies, meetings, bounced, or to_come (still in the campaign, not at this step yet)."),
    abm_tier: list[segment.TierValue] = Query([], description="As on the results."),
    segment_motion: list[segment.SegmentValue] = Query([], alias="segment", description="As on the results."),
) -> step_people.StepPeople:
    """The people behind one number of one step on the Results tab, by name. Its total is that number. Read only."""
    return await step_people.people_at(session, actor, sequence_id, number, state, tuple(abm_tier), tuple(segment_motion))


@router.post("/{sequence_id}/preview", response_model=Preview)
async def preview_sequence(sequence_id: uuid.UUID, body: PreviewIn, session: DbSession, actor: CurrentActor) -> Preview:
    """How it plays out for one person (or an example), in their time zone."""
    return await preview(session, actor, sequence_id, body)


@router.post("/{sequence_id}/preview/write", response_model=Preview)
async def write_sequence_preview(sequence_id: uuid.UUID, body: PreviewWriteIn, session: DbSession, actor: CurrentActor) -> Preview:
    """Ask the writer for what it would really write for this prospect. Nobody is enrolled; the answers show in the preview within about a minute."""
    return await write_preview(session, actor, sequence_id, body)


@router.post("/{sequence_id}/preview/test-email", response_model=TestSent)
async def send_sequence_test_email(sequence_id: uuid.UUID, body: PreviewTestIn, session: DbSession, actor: CurrentActor, gmail: GoogleMail) -> TestSent:
    """Send test email: one email step, as it reads for this prospect, to your own address only. Nothing goes to the prospect, and nothing is counted or logged."""
    return await preview_test_email(session, actor, gmail, sequence_id, body)


@router.post("/left-out", response_model=list[LeftOut])
async def enroll_left_out(body: LeftOutIn, session: DbSession, actor: CurrentActor) -> list[LeftOut]:
    """Who nobody can add to any sequence, to list before one is picked."""
    return await enroll.left_out(session, body.prospect_ids)


@router.post("/{sequence_id}/enroll/check", response_model=list[EnrollCheck])
async def check_enrollment(sequence_id: uuid.UUID, body: EnrollCheckIn, session: DbSession, actor: CurrentActor) -> list[EnrollCheck]:
    return await enroll.check(session, actor, sequence_id, body.prospect_ids, body.send_as, body.everyone)


@router.post("/{sequence_id}/enroll", response_model=enroll.EnrollResult)
async def enroll_people(sequence_id: uuid.UUID, body: EnrollIn, session: DbSession, actor: CurrentActor) -> enroll.EnrollResult:
    return await enroll.enroll(session, actor, sequence_id, body)
