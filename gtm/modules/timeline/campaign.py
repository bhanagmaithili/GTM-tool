"""The campaign timeline's reads and route (spec 37): every touch per person, for an account or a few people, read in one batch."""
from __future__ import annotations

import uuid
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Query
from pydantic import BaseModel, Field
from sqlalchemy import String, Text, case, column, func, select, table
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts.models import AccountRecord
from gtm.modules.accounts.vocabulary import INACTIVE_STATUSES
from gtm.modules.mailboxes import privacy
from gtm.modules.outreach.models import ContactLinkedInLinkRecord, OutreachDraftRecord
from gtm.modules.outreach.vocabulary import OPEN_DRAFT
from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.sequences import engine, rules
from gtm.modules.sequences.models import EnrollmentRecord, RunRecord, StepRecord
from gtm.modules.sequences.merge import render
from gtm.modules.sequences.service import summarize as step_summary
from gtm.modules.timeline import pace as pacing
from gtm.modules.timeline import touches as builder
from gtm.platform.auth import CurrentActor
from gtm.platform.db import DbSession
from gtm.platform.errors import BadRequest
from gtm.platform.identity import UserRecord
from gtm.platform.types import UtcDatetime, utc_now_naive

router = APIRouter(prefix="/campaign-timeline", tags=["timeline"])

MOST_PEOPLE = 300
_TOUCH_TYPES = ("email", "call", "linkedin", "meeting")
_a = table(
    "activities",
    column("id", UUID(as_uuid=True)), column("contact_id", UUID(as_uuid=True)), column("type", String), column("source", String), column("created_at"), column("created_by_id", UUID(as_uuid=True)),
    column("content", Text), column("email_subject", String), column("email_from", String), column("metadata", JSONB),
    column("medium", String), column("email_to", Text), column("email_cc", Text), column("email_bcc", Text),
)  # fmt: skip
_l = ContactLinkedInLinkRecord
_e = EnrollmentRecord
_d = OutreachDraftRecord


class TouchOut(BaseModel):
    number: int = Field(description="Its place in the row, counting any earlier ones left out.")
    channel: Literal["email", "linkedin", "call", "meeting"]
    state: Literal["planned", "sent", "positive", "negative", "meeting"] = Field(description="planned: not sent yet. sent: sent or done, no response yet. A response colours the touch it answers.")
    at: UtcDatetime | None = Field(description="When it happened, or is due. None when it isn't known or isn't scheduled yet.")
    step_name: str | None
    by: str | None
    first_line: str | None = Field(description="The subject, or the first line.")
    reply_label: str | None
    reply_summary: str | None = Field(description="The Reply Agent's summary.")
    activity_id: uuid.UUID | None


class CampaignState(BaseModel):
    label: str = Field(description='"Step 2 of 10", "Paused", "Finished", "Stopped · Opted out".')
    step: int | None
    of: int | None
    next_label: str | None
    next_at: UtcDatetime | None


class PaceStep(BaseModel):
    run_id: uuid.UUID
    kind: str
    number: int
    of: int | None
    name: str | None
    due_at: UtcDatetime | None
    draft_id: uuid.UUID | None = Field(description="Its draft on Review & send, for a reviewed campaign's email or LinkedIn message.")
    sender_id: uuid.UUID | None = Field(description="Whose Review & send it's on.")


class PersonPace(BaseModel):
    state: Literal["late", "on_time", "not_started", "positive", "negative", "replied", "bounced", "meeting", "paused", "finished", "none", "do_not_contact", "opted_out", "account_inactive"]
    late_days: int | None = Field(description="Working days past due, on the oldest step not done.")
    step: PaceStep | None = Field(description="The oldest step still to do.")
    act: Literal["step", "response"] | None = Field(description="What's waiting on the rep: that step, or a response to read.")
    also: PaceStep | None = Field(default=None, description="Another step due now, such as the email beside a manual LinkedIn step.")


class PersonTouches(BaseModel):
    prospect_id: uuid.UUID
    name: str
    title: str | None
    touches: list[TouchOut]
    earlier: int = Field(description="Older touches left off the row.")
    current: CampaignState | None = Field(description="Their latest campaign. None if they've never been in one.")
    pace: PersonPace = Field(description="How it's going with them, and what's waiting on the rep.")


class TimelineSummary(BaseModel):
    people: int
    reached: int
    positive: int
    negative: int
    no_reply: int
    positive_touches: list[int] = Field(description="Which touch number each positive answer landed on.")


class CampaignTimeline(BaseModel):
    summary: TimelineSummary
    rows: list[PersonTouches]


def _summary_for(person: Any) -> Any:
    """A step's summary as a rep reads it, with this person's name in it."""
    return lambda step, first: render(step_summary(step, first), {"first_name": person.first_name, "last_name": person.last_name})[0]


async def _people(session: AsyncSession, account_id: uuid.UUID | None, prospect_ids: list[uuid.UUID]) -> list[ProspectRecord]:
    query = select(ProspectRecord).order_by(ProspectRecord.rank.asc().nulls_last(), func.lower(ProspectRecord.first_name)).limit(MOST_PEOPLE)
    query = query.where(ProspectRecord.company_id == account_id) if account_id else query.where(ProspectRecord.id.in_(prospect_ids))
    return list((await session.scalars(query)).all())


def _latest_enrollments(rows: list[EnrollmentRecord]) -> dict[uuid.UUID, EnrollmentRecord]:
    """Someone's open campaign, else their latest."""
    found: dict[uuid.UUID, EnrollmentRecord] = {}
    for row in sorted(rows, key=lambda item: item.enrolled_at):
        held = found.get(row.contact_id)
        if held is None or held.status not in ("active", "paused", "queued") or row.status in ("active", "paused", "queued"):
            found[row.contact_id] = row
    return found


async def read(session: AsyncSession, people: list[ProspectRecord], viewer: uuid.UUID | None = None) -> list[tuple[ProspectRecord, builder.PersonRow]]:
    """``viewer``: whose drawer it is, so only the emails they're on are in it. Without one (the counts above a list), every touch
    counts but no email says anything (gtm.modules.mailboxes.privacy)."""
    ids = [person.id for person in people]
    if not ids:
        return []
    activities: dict[uuid.UUID, list[Any]] = {}
    seen = privacy.emails_seen(_a, await privacy.viewer(session, viewer))
    for row in await session.execute(
        select(_a.c.id, _a.c.contact_id, _a.c.type, _a.c.source, _a.c.created_at, _a.c.created_by_id, case((seen, func.left(_a.c.content, 200))).label("content"),
               case((seen, _a.c.email_subject)).label("email_subject"), _a.c.email_from, _a.c.metadata)
        .where(_a.c.contact_id.in_(ids), _a.c.type.in_(_TOUCH_TYPES), *([seen] if viewer is not None else []))
    ):  # fmt: skip
        activities.setdefault(row.contact_id, []).append(row)
    enrollments = _latest_enrollments(list((await session.scalars(select(_e).where(_e.contact_id.in_(ids)))).all()))
    picked = list(enrollments.values())
    runs: dict[uuid.UUID, list[RunRecord]] = {}
    tasks: dict[Any, Any] = {}
    steps_by_version: dict[uuid.UUID, list[StepRecord]] = {}
    drafts: dict[uuid.UUID, uuid.UUID] = {}
    if picked:
        for run in await session.scalars(select(RunRecord).where(RunRecord.enrollment_id.in_([e.id for e in picked]))):
            runs.setdefault(run.enrollment_id, []).append(run)
        t = engine.tasks.c
        for row in await session.execute(select(t.enrollment_id, t.step_id, t.status, t.completed_at).where(t.enrollment_id.in_([e.id for e in picked]), t.source == "cadence")):
            tasks[(row.enrollment_id, row.step_id)] = row
        for version in {e.version_id for e in picked if e.version_id}:
            steps_by_version[version] = await engine.steps_of(session, version)
        drafts = dict((await session.execute(select(_d.run_id, _d.id).where(_d.enrollment_id.in_([e.id for e in picked]), _d.run_id.is_not(None), _d.status.in_(OPEN_DRAFT)))).all())
    company_ids = {person.company_id for person in people if person.company_id}
    inactive = set((await session.scalars(select(AccountRecord.id).where(AccountRecord.id.in_(company_ids), AccountRecord.account_status.in_(INACTIVE_STATUSES)))).all()) if company_ids else set()
    links: dict[uuid.UUID, Any] = {}
    for link in await session.scalars(select(_l).where(_l.contact_id.in_(ids))):
        # Any rep's acceptance counts, as the person has accepted someone at Beacon.
        if link.contact_id not in links or link.status in builder.ACCEPTED_LINK:
            links[link.contact_id] = link
    authors = {row.created_by_id for rows in activities.values() for row in rows if row.created_by_id}
    names = dict((await session.execute(select(UserRecord.id, UserRecord.name).where(UserRecord.id.in_(authors)))).all()) if authors else {}
    out = []
    now = utc_now_naive()
    for person in people:
        enrollment = enrollments.get(person.id)
        steps = steps_by_version.get(enrollment.version_id, []) if enrollment and enrollment.version_id else []
        taken = runs.get(enrollment.id, []) if enrollment else []
        summary_of = _summary_for(person)
        row = builder.build(person, activities.get(person.id, []), names, link=links.get(person.id), enrollment=enrollment, steps=steps, runs=taken, tasks=tasks, summary_of=summary_of)
        row.pace = pacing.read(row.touches, enrollment, steps, taken, tasks, drafts, summary_of, now, stop=rules.contact_stop(person), account_active=person.company_id not in inactive)
        out.append((person, row))
    return out


async def rows_by_account(session: AsyncSession, account_ids: list[uuid.UUID]) -> dict[uuid.UUID, list[builder.PersonRow]]:
    """Everyone at these accounts, read together."""
    people = list((await session.scalars(select(ProspectRecord).where(ProspectRecord.company_id.in_(account_ids)))).all())
    found: dict[uuid.UUID, list[builder.PersonRow]] = {}
    for person, row in await read(session, people):
        found.setdefault(person.company_id, []).append(row)
    return found


def _pace_out(pace: pacing.Pace) -> PersonPace:
    def step_out(step: pacing.PaceStep | None) -> PaceStep | None:
        return PaceStep(run_id=step.run_id, kind=step.kind, number=step.number, of=step.of, name=step.name, due_at=step.due_at, draft_id=step.draft_id, sender_id=step.sender_id) if step else None
    return PersonPace(state=pace.state, late_days=pace.late_days, act=pace.act, step=step_out(pace.step), also=step_out(pace.also))  # type: ignore[arg-type]


def _touch_out(touch: builder.Touch, number: int) -> TouchOut:
    return TouchOut(number=number, channel=touch.channel, state=touch.state, at=touch.at, step_name=touch.step_name, by=touch.by, first_line=touch.first_line, reply_label=touch.reply_label, reply_summary=touch.reply_summary, activity_id=touch.activity_id)  # type: ignore[arg-type]


async def timeline_for(session: AsyncSession, people: list[ProspectRecord], viewer: uuid.UUID | None = None) -> CampaignTimeline:
    built = await read(session, people, viewer)
    rows = [
        PersonTouches(
            prospect_id=person.id, name=person.name, title=person.title, earlier=row.earlier,
            touches=[_touch_out(touch, index) for index, touch in enumerate(row.touches, start=row.earlier + 1)],
            current=CampaignState(label=row.current.label, step=row.current.step, of=row.current.of, next_label=row.current.next_label, next_at=row.current.next_at) if row.current else None,
            pace=_pace_out(row.pace),
        )
        for person, row in built
    ]  # fmt: skip
    return CampaignTimeline(summary=TimelineSummary(**builder.summarize([row for _person, row in built])), rows=rows)


@router.get("/summaries", response_model=dict[uuid.UUID, TimelineSummary])
async def get_campaign_timeline_summaries(session: DbSession, _actor: CurrentActor, account_id: Annotated[list[uuid.UUID], Query(description="The accounts on a page of a list.", max_length=100)]) -> dict[uuid.UUID, TimelineSummary]:
    """The line above a People tab, for several accounts at once. An account with nobody at it isn't listed."""
    return {company: TimelineSummary(**builder.summarize(rows)) for company, rows in (await rows_by_account(session, account_id)).items()}


@router.get("", response_model=CampaignTimeline)
async def get_campaign_timeline(
    session: DbSession,
    actor: CurrentActor,
    account_id: uuid.UUID | None = None,
    prospect_id: Annotated[list[uuid.UUID], Query(description="These people, in place of an account. Up to a page of a list at once.", max_length=200)] = [],
) -> CampaignTimeline:
    """Every touch per person, oldest first, for everyone at an account or for the people named."""
    if not account_id and not prospect_id:
        raise BadRequest("Name an account or some people.")
    return await timeline_for(session, await _people(session, account_id, prospect_id), actor.user_id)
