"""Create a content sequence from a standard template: a DRAFT with its channel set explicitly and its steps, no run, no task, nothing sent (X-5)."""
from __future__ import annotations

import uuid
from datetime import date

from fastapi import APIRouter, Query
from pydantic import BaseModel, Field
from sqlalchemy import select, text

from gtm.modules.content import chains
from gtm.modules.content_sequence_templates import plan_match, templates
from gtm.modules.content_sequences import agent as agent_run
from gtm.modules.content_sequences import service
from gtm.modules.content_sequences.models import ContentSequenceRecord as Seq
from gtm.modules.content_sequences.models import ContentStepRecord as StepRow
from gtm.modules.content_sequences.schemas import ContentSequenceDetail
from gtm.platform.auth import CurrentActor
from gtm.platform.db import DbSession
from gtm.platform.errors import Unprocessable
from gtm.platform.types import utc_now_naive

router = APIRouter(prefix="/content-sequence-templates", tags=["content"])
HEAD_LABEL = "Head approval"


class ContentTemplateStep(BaseModel):
    kind: str
    label: str
    offset_days: int


class ContentTemplateItem(BaseModel):
    key: str
    title: str
    channel: str = Field(description="The channel the sequence is made for. The create call must repeat it, so the channel is chosen on purpose.")
    piece_kind: str
    rhythm: str
    interval_days: int | None
    steps: list[ContentTemplateStep]
    note: str | None = None
    approver_ready: bool = Field(description="Whether the head-of-marketing seat is filled, so the draft can be sent for approval at once.")
    plan_channels: list[str] = Field(default_factory=list, description="The plan's own channel names this template matches (loosely: case, spacing and a trailing '(5)' are ignored). The create call sends one of them as the channel; several means the person chooses.")


class ContentTemplateCreate(BaseModel):
    channel: str = Field(min_length=1, max_length=120, description="One of the plan channels the template matches (as listed in plan_channels), or the template's own channel when the plan has no list.")
    program: str | None = Field(None, max_length=80, description="One of the Marketing programs; the channel is checked against its channels.")
    start_date: date
    name: str | None = Field(None, max_length=200)
    owner_id: uuid.UUID | None = Field(None, description="The plan channel's owner when left out, else you.")


async def head_seat(session: DbSession) -> uuid.UUID | None:
    """Whoever the admin filled the head-of-marketing seat with (the person on the stored chains' Head approval step). No name is kept in code."""
    for steps in (await chains.stored(session)).values():
        for step in steps or []:
            if step.get("label") == HEAD_LABEL and step.get("approver_id"):
                return uuid.UUID(str(step["approver_id"]))
    return None


@router.get("", response_model=list[ContentTemplateItem])
async def list_content_templates(session: DbSession, actor: CurrentActor, program: str | None = Query(None, max_length=80)) -> list[ContentTemplateItem]:
    service.require_marketing(actor)
    ready = await head_seat(session) is not None
    out = []
    for t in templates.ALL:
        _, found = await plan_match.matching(session, t.channel, (program or "").strip() or None)
        out.append(ContentTemplateItem(key=t.key, title=t.title, channel=t.channel, piece_kind=t.piece_kind, rhythm=t.rhythm, interval_days=t.interval_days, note=t.note, approver_ready=ready,
                                       plan_channels=found, steps=[ContentTemplateStep(kind=s.kind, label=s.label, offset_days=s.offset_days) for s in t.steps]))  # fmt: skip
    return out


async def _channel_for(session: DbSession, t: templates.Template, sent: str, program: str | None) -> str:
    """The channel the sequence stores: the plan channel's ACTUAL name. The template's own label is accepted as the confirmation when exactly one plan channel matches."""
    listed, found = await plan_match.matching(session, t.channel, program)
    if found:
        if sent in found:
            return sent
        if len(found) == 1 and plan_match.key_of(sent) == plan_match.key_of(t.channel):
            return found[0]
        raise Unprocessable("Pick the plan channel for this template: " + ", ".join(f"'{name}'" for name in found) + ".")
    if listed:
        _, names = await plan_match.plan_channel_names(session, program)
        raise Unprocessable(f"No channel on the Marketing plan matches '{t.channel}'. The plan's channels are: " + (", ".join(f"'{name}'" for name in names) or "none") + ".")
    if sent != t.channel:
        raise Unprocessable(f"This template is for the channel '{t.channel}'. Repeat it to confirm.")
    return sent  # nobody has set the programs list up yet: any channel text is kept, as before


@router.post("/{key}/create", response_model=ContentSequenceDetail, status_code=201)
async def create_content_sequence_from_template(key: str, body: ContentTemplateCreate, session: DbSession, actor: CurrentActor) -> ContentSequenceDetail:
    service.require_marketing(actor)
    t = templates.BY_KEY.get(key)
    if t is None:
        raise Unprocessable("That template doesn't exist.")
    program = (body.program or "").strip() or None
    channel = await _channel_for(session, t, body.channel.strip(), program)
    await service.check_channel(session, program, channel)
    await service.check_people(session, body.owner_id)
    name = (body.name or "").strip() or t.title
    # One create at a time per template, channel and start date: a second POST in flight (a retry, a double submit) waits here, then sees the first's row below. The lock ends at the commit.
    await session.execute(text("select pg_advisory_xact_lock(hashtextextended(:k, 0))"), {"k": f"x5:{name}|{channel}|{body.start_date}|{t.piece_kind}"})
    existing = await session.scalar(select(Seq).where(Seq.name == name, Seq.channel == channel, Seq.start_date == body.start_date, Seq.piece_kind == t.piece_kind).limit(1))
    if existing is not None:
        return await service.detail(session, actor, existing, utc_now_naive().date())  # the same template on the same start date: the draft that is already there
    now = utc_now_naive()
    owner = body.owner_id or await plan_match.channel_owner(session, channel) or actor.user_id  # the plan channel's owner, else whoever makes it
    seq = Seq(id=uuid.uuid4(), name=name, channel=channel, program=program, piece_kind=t.piece_kind, rhythm=t.rhythm, interval_days=t.interval_days if t.rhythm == "custom" else None,
              start_date=body.start_date, status="draft", owner_id=owner, approver_id=await head_seat(session), created_by_id=actor.user_id, created_at=now, updated_at=now)  # fmt: skip
    session.add(seq)
    await session.flush()
    drafting = await agent_run.switch_on(session)  # a template's agent is set only while Rakesh's agent switch is on: off, every Draft step is a person's, as before
    session.add_all(StepRow(id=uuid.uuid4(), sequence_id=seq.id, position=i + 1, kind=s.kind, label=s.label, user_id=owner, offset_days=s.offset_days, agent=s.agent if drafting else None) for i, s in enumerate(t.steps))
    await session.commit()
    return await service.detail(session, actor, seq, now.date())
